import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
import glob
from itertools import groupby
import json
import logging
import os
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path
import subprocess
from dry_pipe import DryPipe
from dry_pipe.cli import enforce_primary_group, Cli as DrypipeCli
from openprot_pipelines.mass_spec.dag_dmo import DmoParams
from openprot_pipelines.mass_spec.dmo_src.dmo_search_utils import get_dmo_params
from openprot_pipelines.mass_spec.dmo_src.mgf import validate_needs_title_fixing, peek_first_title
from openprot_pipelines.mass_spec.msfragger_peptide_count import parse_params, count_relevant_params, modified_peptide_count
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk, has_too_many_mods
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.utils import BashScript, SqliteHelper


HOME_WORK_DIR="ip40:/project/def-xroucou/openprot-v3"

class Cli:


    def __init__(self, args):
        self.args = args
        self.parser = argparse.ArgumentParser(
            description="CLI mass spec janitoring !"
        )

        self.parser.add_argument(
            '--v', '-v',
            action='store_true', default=False, help="verbose (logging_level.INFO)"
        )

        self.parser.add_argument(
            '--dry-run',
            action='store_true', default=False, help="don't do anything, implies -v"
        )

        self.cmd_funcs = {}

        self.subparsers = self.parser.add_subparsers(required=True, dest='command')

        def base_dir(parser):
            parser.add_argument(
                '--base-dir',
                type=Path,
                default=Path("/scratch/maxl/openprot-v3")
            )

        def chose_generator(parser): 
            parser.add_argument('--generator', '-g', required=True, choices=['ms', 'msdmo'], help="")

        def chunk(parser):
            parser.add_argument('--chunk', default=None)

        def exp(parser):
            parser.add_argument('--exp', default=None)

        self.add_subparser("gen-pipelines", base_dir, chose_generator, chunk, exp)

        self.add_subparser("work-table")

        self.add_subparser("site-status", base_dir, chose_generator)

        self.add_subparser("site-summary", base_dir)

        self.add_subparser("report-all")
        self.add_subparser("report-summary")        

        self.add_subparser("too-many-check")

        self.add_subparser("gen-tmms", base_dir, chunk)

        self.add_subparser("validate-chunks-mgfs-for-dmo")

        self.add_subparser("validate-title-check-dmo")        

        def process_pool_size(parser):
            parser.add_argument(
                '--process-pool-size', '-p',
                type=int,
                default=8,
                help="number of 'drypipe status-db' processes to run in parallel"
            )

        def db_file(parser):
            parser.add_argument(
                '--db-file', '--db',
                type=Path,
                default=None,
                help="consolidated sqlite db, defaults to <base-dir>/all-status.db"
            )

        def rerun_result_existence_report(parser):
            parser.add_argument(
                '--rerun-result-existence-report',
                action='store_true',
                default=False,
                help="regenerate each pipeline instance's tasks-with-output.tsv before building the db"
            )

        def ignore_digest_failures(parser):
            parser.add_argument(
                '--ignore-digest-failures',
                action='store_true',
                default=False,
                help="build the db and exit 0 even when pipeline instances digested to no task rows"
            )

        self.add_subparser(
            "all-status-db", base_dir, chunk, process_pool_size, db_file,
            rerun_result_existence_report, ignore_digest_failures
        )

        def final_rsync_dst(parser):
            parser.add_argument(
                '--dst',
                type=Path,
                default=Path("/openprot-pipelines-ssd/v3.0")
            )

        def final_rsync_src(parser):
            parser.add_argument(
                '--src',
                type=Path,
                default=Path("/project/def-xroucou/openprot-v3")
            )            

        def final_rsync_options(parser):
            parser.add_argument(
                '--options',
                type=str,
                default=""
            )            

        self.add_subparser("gen-final-rsync", final_rsync_src, final_rsync_dst, final_rsync_options)

        def dir(parser):
            parser.add_argument(
                '--dir',
                type=Path,
                required=True                
            )

        self.add_subparser("gen-dmo-args-combos", dir)

        self.add_subparser("msfragger-peptide-counts", base_dir)

        self.logger = logging.getLogger(__name__)
        self.logger.handlers.clear()
        stdout_handler = logging.StreamHandler(sys.stdout)
        self.logger.addHandler(stdout_handler)
        stdout_handler.setFormatter(logging.Formatter('%(asctime)s - %(message)s', datefmt='%H:%M:%S'))


    def add_subparser(self, name, *optional_args, **kwargs):
        parser = self.subparsers.add_parser(name, **kwargs)

        for a in optional_args:
            a(parser)

        method_name = name.replace("-", "_")
        m = getattr(self, method_name, None)

        if m is None:
            raise Exception(f"Needs method {method_name} for command {name}")

        self.cmd_funcs[name] = m

    def invoke(self):

        try:
            self.parsed_args = self.parser.parse_args(self.args)

            if self.parsed_args.command not in ["site-summary", "site-status"]:
                enforce_primary_group()

            if self.parsed_args.v:
                self.logger.setLevel(logging.DEBUG)
            else:
                self.logger.setLevel(logging.INFO)

            self.logger.info("command: %s", self.parsed_args.command)

            self.cmd_funcs[self.parsed_args.command]()            

        except Exception as e:
            self.logger.exception(e)
            raise e
        
    def work_table(self):

        def s(chunk):
            return chunk.species_sn, chunk.name

        for chunk in sorted(StudiesWorkChunk.all_work_chunks(), key=s):

            experiments = chunk.experiments_as_list()
            n_exp = len(experiments)

            dmo_count = len([
                e for e in experiments
                if not has_too_many_mods(e)
            ])            
            row = [chunk.species_sn, chunk.name, str(n_exp), str(dmo_count)]
            print("\t".join(row))


    def get_base_dir(self):        
        return self.parsed_args.base_dir

    def generator_module_func(self):        
        if self.parsed_args.generator == 'ms':
            return "openprot_pipelines.mass_spec.dag:dag_v3"
        else:
            return "openprot_pipelines.mass_spec.dag_dmo:dag_v3"
        
    def ms_or_dmo(self):
        if self.parsed_args.generator == 'ms':
            return "ms"
        if self.parsed_args.generator == 'msdmo':
            return "msdmo"        
        raise Exception(f"unknown {self.parsed_args.generator}")


    def report_dir(self) -> Path:
        return self.get_base_dir().joinpath("reports")

    def gen_final_report_if_not_exists(self, generator, cluster_name, chunk_name, pid):

        final_count = pid.joinpath(f"final-count-{generator}-{cluster_name}-{chunk_name}.tsv")

        final_count_copy = Path(self.report_dir(), final_count.name)

        if final_count.exists():

            if not final_count_copy.exists():
                shutil.copy(final_count, final_count_copy)
            return

        completed_count = 0
        tasks_total = 0
        with os.scandir(pid.joinpath("output")) as output_root_iterator:
            for task_output in output_root_iterator:
                if task_output.is_dir():
                    tasks_total += 1
                    with os.scandir(task_output.path) as i:
                        for f in i:                            
                            if f.is_file() and f.name == "ms2out.psms.tsv":
                                completed_count += 1

        sn = chunk_name[:2]

        with open(final_count, "w") as z:
            z.write(f"{generator}\t{chunk_name}\t{cluster_name}\t{sn}\t{completed_count}\t{tasks_total}\n")
        
        shutil.copy(final_count, final_count_copy)

    def site_summary(self):

        cluster_name = os.environ['CLUSTER_NAME']                
        base_dir = self.get_base_dir()



        def get_states(d, is_dmo):
            def get_state(state_name):
                if d.joinpath(state_name).exists():
                    if is_dmo:
                        return 2
                    else:
                        return 1
                return ""

            def g0():
                yield get_state("active")
                yield get_state("completed")
                yield get_state("archived")
                yield get_state("purged")
                yield get_state("exported")
            return list(g0())
            

        def g():
            for chunk in StudiesWorkChunk.all_work_chunks():
                cs = Path(base_dir, "ms", chunk.name)
                cs_filter = Path(base_dir, "ms", f"{chunk.name}-filter")

                cs_states = get_states(cs, False)                

                if cs_states[0] != "":                    
                    #cs_site = True
                    yield [cluster_name, f"{chunk.name}-cs"] + cs_states + get_states(cs_filter, False)
                else:
                    #cs_site = False
                    continue

                dmo = Path(base_dir, "msdmo", chunk.name)
                dmo_filter = Path(base_dir, "msdmo", f"{chunk.name}-filter")

                dmo_states = get_states(dmo, True)
                
                yield [cluster_name, f"{chunk.name}-dmo"] + dmo_states + get_states(dmo_filter, True)
            
        with open(base_dir.joinpath("reports").joinpath(f"site-summary-{cluster_name}.tsv"), "w") as f:
            for row in g():
                line = "\t".join(map(str, row))
                f.write(f"{line}\n")



    def site_status(self):        

        cluster_name = os.environ['CLUSTER_NAME']

        self.report_dir().mkdir(exist_ok=True)
        
        if self.parsed_args.generator == 'ms':
            from openprot_pipelines.mass_spec.dag import dag_v3 as cs_dag
            pipeline = DryPipe.create_pipeline(cs_dag)
        else:
            from openprot_pipelines.mass_spec.dag_dmo import dag_v3 as dmo_dag
            pipeline = DryPipe.create_pipeline(dmo_dag)                

        for chunk in StudiesWorkChunk.all_work_chunks():                

            pid = Path(self.get_base_dir(), self.ms_or_dmo(), chunk.name)

            is_active = pid.joinpath("active")

            if not is_active.exists():
                continue

            is_completed = pid.joinpath("completed")

            if is_completed.exists():
                self.gen_final_report_if_not_exists(self.parsed_args.generator, cluster_name, chunk.name, pid)
                    
            prog_tsv = self.report_dir().joinpath(f"progress-{self.parsed_args.generator}-{cluster_name}-{chunk.name}.tsv")

            if prog_tsv.exists() and is_completed.exists() and prog_tsv.stat().st_mtime > is_completed.stat().st_mtime:
                print(f"{prog_tsv} exists and was created after completion, will skip")
                continue                

            if not pid.joinpath(".drypipe").exists():
                print(f"completed flag exists, but .drypipe has been deleted (likely archived), will not regenerate")
                continue
            
            print(f"creating report: {prog_tsv}")

            with open(prog_tsv, "w") as progress_tsv:                
                                

                pipeline_instance = pipeline.create_pipeline_instance(pid)

                for state_file in pipeline_instance.iterate_key_state_steps():                

                    #"ms-HS-TCGA_BRCA-TCGA_E2-A159_A2-A0T3_A2-A0YD_117C_W_BI_20130823_H-PM_fA.TnP-s2"
                    # f"ms-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}"

                    task_key, state, step = state_file.key_state_step()
                    key_parts = task_key.split("-")

                    if len(key_parts) < 3:
                        continue

                    sn = key_parts[1]
                    study = key_parts[2]                    

                    progress_tsv.write("\t".join([
                        cluster_name, chunk.name, study, sn, state, "" if step is None else f"{step}", task_key
                    ]))                    
                    progress_tsv.write("\n")

            if is_completed.exists():
                last_copy = pid.joinpath("last-report.tsv")
                print(f"last report, will save in {last_copy}")
                shutil.copy(prog_tsv, last_copy)
                

    def report_summary(self):
        repo_root = Path(__file__).parent.parent.parent.parent.absolute()
        report_dir = repo_root.joinpath("report-all")
        report_dir.mkdir(exist_ok=True)

        clusters = [
            "rorqual", 
            "fir",  
            #"nibi", 
            "narval"
        ]

        all_summary_report = report_dir.joinpath(f"summary.tsv")

        def fetch():
                
            for host in clusters:

                summary_report = report_dir.joinpath(f"site-summary-{host}.tsv")
                if summary_report.exists():
                    summary_report.unlink()


                cmd = f'ssh {host} "/scratch/maxl/openprot-v3/summary.sh"'
                print(cmd)
                subprocess.run(cmd, shell=True)
                cmd = f"scp {host}:/scratch/maxl/openprot-v3/reports/{summary_report.name} {report_dir}/"
                print(cmd)
                subprocess.run(cmd, shell=True)

        fetch()

        print(f"fetching done")
        cmd = f"cat {report_dir}/site-summary-*.tsv > {all_summary_report}"
        subprocess.run(cmd, shell=True)


    def report_all(self):

        repo_root = Path(__file__).parent.parent.parent.parent.absolute()

        report_dir = repo_root.joinpath("report-all")

        report_dir.mkdir(exist_ok=True)

        db_file = report_dir.joinpath("ms-status.db")

        db_file.unlink(missing_ok=True)

        clusters = [
            "rorqual", 
            "fir", 
            "nibi", "narval"
        ]

        def fetch():

            
            for host in clusters:

                for r in report_dir.glob("*.tsv"):
                    if f"-{host}-" in r.name:
                        r.unlink()


                cmd = f'ssh {host} "/scratch/maxl/openprot-v3/report.sh"'
                print(cmd)
                subprocess.run(cmd, shell=True)
                cmd = f"scp {host}:/scratch/maxl/openprot-v3/reports/*.tsv {report_dir}/"
                print(cmd)
                subprocess.run(cmd, shell=True)

        fetch()

        with SqliteHelper(db_file, delete_if_exists=True) as h:

            h.execute("""
                create table ms_tasks (
                    cluster_name text, 
                    work_chunk text, 
                    study text, 
                    sn text, 
                    state text, 
                    step int, 
                    task_key text
                )
                """)

            # z.write(f"{generator}\t{chunk_name}\t{cluster_name}\t{sn}\t{completed_count}\t{tasks_total}\n")
            h.execute("""
                create table final_counts (
                    cs_or_dmo text, 
                    work_chunk text, 
                    cluster_name text, 
                    sn text, 
                    completed int,
                    total int
                )
                """)

            h.swallow_tsv_files("ms_tasks", report_dir.glob("progress-ms-*.tsv"), verbose=True)

            h.swallow_tsv_files("final_counts", report_dir.glob("final-count-*.tsv"), verbose=True)

            h.commit()

        with SqliteHelper(db_file, delete_if_exists=False) as h:

            h.execute("""
                create table ms_tasks_totals (            
                  work_chunk text, 
                  cs_count int,
                  dmo_count int
                )
            """)

            for chunk in StudiesWorkChunk.all_work_chunks():

                experiments = chunk.experiments_as_list()
                n_exp_count = len(experiments)

                dmo_count = len([
                    e for e in experiments
                    if not has_too_many_mods(e)
                ])                        

                h.execute(f"insert into ms_tasks_totals values ('{chunk.name}', {n_exp_count}, {dmo_count})")

        
    def export_results(self):

        base_dir = self.get_base_dir()

        def gen_pids_to_export():
            for chunk in StudiesWorkChunk.all_work_chunks():                

                for cs_or_dmo in ["ms", "msdmp"]:                    
                    pid = Path(base_dir, cs_or_dmo, chunk.name)

                    if pid.joinpath("completed").exists():
                        if pid.joinpath("downloaded").exists():
                            print(f"{pid} already downloaded, will skip")
                        else:
                            yield cs_or_dmo, pid

        
        for cs_or_dmo, pid in gen_pids_to_export():

            sub_dir = f"{cs_or_dmo}/{pid.name}"
            print(f"will rsync {sub_dir}")
            cmd = f"rsync -a --partial --info=progress2 {pid}/output {pid}/.drypipe  ip40:/project/def-xroucou/openprot-v3/{sub_dir}/"
            subprocess.run(cmd, shell=True)
    

    def gen_pipelines(self):

        slurm_account = os.environ.get("SLURM_ACCOUNT", "def-xroucou")
                
        total = 0        

        for chunk in StudiesWorkChunk.all_work_chunks():            

            if self.parsed_args.chunk is not None:
                if not self.parsed_args.chunk.endswith(chunk.name):
                    print(f"will skip {chunk.name}")
                    continue

            experiments = chunk.experiments_as_list()
            total += len(experiments)
            self.create_sub_pipeline_ms_or_dmo(chunk, experiments, slurm_account)

            self.create_filter_pipeline_ms_or_dmo(chunk, slurm_account)
            
        print(f"TOTAL experiments: {total}")

        site_base_dir = Path(self.get_base_dir())

        arc_pipeline_dir = site_base_dir.joinpath("arc")

        arc_pipeline_dir.mkdir(exist_ok=True)

        env_arc = arc_pipeline_dir.joinpath("env-arc.sh")

        with BashScript.writer(env_arc) as _env_arc:
            _env_arc.write(f"export DRYPIPE_PIPELINE_INSTANCE_DIR={arc_pipeline_dir}\n")
            _env_arc.write(f"export DRYPIPE_PIPELINE_GENERATOR=openprot_pipelines.mass_spec.archive_dag:dag\n")
            _env_arc.write(f". ../env.sh\n")

    def prepare_dmo_args(self, experiments, all_args_dir):

        import yaml        

        all_args_dir.mkdir(exist_ok=True)

        this_dir = Path(__file__).parent

        dmo_params = DmoParams()        

        unimod_mininfo = dmo_params.unimod_mininfo  # pre-parsed DataFrame, read once in DmoParams

        with open(this_dir.joinpath("dmo_params/msfragger/Mass-Offset-CommonPTMs_FPv23_ptm1.workflow"), 'r') as file:
            fp_params = file.readlines()


        msfrg_params_file = this_dir.joinpath("dmo_params/msfragger/closed_fragger_MFv42.params")
        openprot_params_map_file = this_dir.joinpath('dmo_params/maps/smaplesheet_openprot_param_map.yaml')

        with open(msfrg_params_file, 'r') as file:
            mf_params = file.readlines()
        
        openprot_params_map = yaml.safe_load(open(openprot_params_map_file, "r"))

        def process_experiment(experiment):

            enzyme = experiment.normalized_enzyme_list

            try:
                searchgui_args = gen_searchgui_args_from_samplesheet_row(experiment)
            except Exception as ex:
                raise Exception(f"bad samplesheet line in study {experiment}, {ex}")

            dmo_args = dmo_params.gen_dmo_args_from_searchgui_args(experiment, searchgui_args)
            dmo_args_var_dmo = dmo_args['var_dmo']

            num_threads = dmo_args['num_threads']
            output_format = dmo_args['output_format']
            decoy_prefix = dmo_args['decoy_prefix']
            fixmods_list = ', '.join(dmo_args['fixmods_list'])
            variable_mods_list = ', '.join(dmo_args['variable_mods_list'])
            ms_type = dmo_args['ms_type']
            enzyme_msfr = dmo_args['enzyme_msfr']

            frag_params_file = f"frag-{experiment.dataset_identifier}-{experiment.experiment_name}-{enzyme}.params"

            msfrg_dmo_params_file =  all_args_dir.joinpath(frag_params_file).__str__()

            get_dmo_params.func(
                fp_params,
                mf_params,
                msfrg_dmo_params_file,
                #custom_params,
                openprot_params_map,
                #unimod_table,
                unimod_mininfo,
                dmo_args_var_dmo,
                num_threads,
                output_format,
                decoy_prefix,
                fixmods_list,
                variable_mods_list,
                ms_type,
                enzyme_msfr
            )            


        c = 0
        for exp in experiments:
            try:
                c += 1
                process_experiment(exp)
            except Exception as ex:
                print(f"!!!!!!!! {exp}\n{ex}")
                raise ex

        print(f"wrote {c} dmo param files")


    def create_filter_pipeline_ms_or_dmo(self, chunk, slurm_account):

        pid = Path(self.get_base_dir(), self.ms_or_dmo(), f"{chunk.name}-filter")

        home_dir_filter_chunk = f"{HOME_WORK_DIR}/{self.ms_or_dmo()}/{chunk.name}-filter"

        pid.mkdir(parents=True, exist_ok=True)        

        with BashScript.writer(pid.joinpath(f"env.sh")) as env_file:
            env_file.write(f"export DRYPIPE_PIPELINE_INSTANCE_DIR={pid}\n")
            env_file.write(f"export DRYPIPE_PIPELINE_GENERATOR=openprot_pipelines.mass_spec.entrapment_filtration:dag\n")
            env_file.write(f"export DRYPIPE_TASK_KEY=filter-array\n")
            env_file.write(f"export DRYPIPE_RSYNC_PULL_FROM={home_dir_filter_chunk}\n")
            env_file.write(f"export DRYPIPE_RSYNC_PUSH_TO={home_dir_filter_chunk}\n")
            env_file.write(f"export DRYPIPE_RSYNC_PUSH_CHOWN=$USER:def-xroucou\n")

            ms_pid = Path(self.get_base_dir(), self.ms_or_dmo(), f"{chunk.name}")

            env_file.write(f"export MS_OR_MSDMO={self.ms_or_dmo()}\n")

            env_file.write(f"export MS_PID={ms_pid}\n")

            env_file.write(f". ../../env.sh\n")
            env_file.write(". ./options.sh\n")


        work_chunk_options = pid.joinpath("options.sh")
        with BashScript.writer(work_chunk_options) as wcf:
            wcf.write(
                textwrap.dedent(
                f"""export SBATCH_OPTIONS="--account={slurm_account} --mem=18G --cpus-per-task=2 --time=30:00"
export OP_JAVA_TOOL_OPTIONS="-Xms128M -Xmx8G -XX:+ExitOnOutOfMemoryError"
""")
            )

        entrap_pipeline_instance_dir = "/project/def-xroucou/openprot-v3/ms/entrap"

        sn = chunk.species_sn

        def files_to_fetch():
                        
            for enzyme in chunk.enzymes_combos_in_chunk():
                entrap_task_dir = f"output/entrap-{sn}-{enzyme}"
                yield f"{entrap_task_dir}/prot_db_1.txt"
                yield f"{entrap_task_dir}/prot_db_2.txt"
                yield f"{entrap_task_dir}/prot_db_3.txt"
                yield f"{entrap_task_dir}/prots-{sn}-{enzyme}-s1.fasta"
                yield f"{entrap_task_dir}/prots-{sn}-{enzyme}-s2.fasta"
                yield f"{entrap_task_dir}/prots-{sn}-{enzyme}-s3.fasta"
                yield f"{entrap_task_dir}/digested_db.txt"
                yield f"{entrap_task_dir}/term_nt_map_ct.tsv"                                        
                yield f"output/can-seq.{sn}/canonicals_seq.pkl"                

        files_to_import = pid.joinpath("files-to-import.txt")
        with open(files_to_import, "w") as wcf:
            for f in files_to_fetch():
                wcf.write(f"{f}\n")        


        
        with BashScript.writer(pid.joinpath("import.sh")) as i:

            dst = "/scratch/maxl/openprot-v3/prot-dbs"            
            i.write(f'rsync -avP --files-from={files_to_import.absolute()} ip40:{entrap_pipeline_instance_dir} {dst}\n\n')

            dst = f"{dst}/output/pg_gen-prot-fasta-for-species.{sn}/"

            i.write(f"rsync -avP ip40:/project/def-xroucou/openprot-v3/pg/output/pg_gen-prot-fasta-for-species.{sn}/proteome-{sn}.fasta {dst}\n")

            i.write(f"touch {pid.absolute()}/active")

        self.export_script(chunk, pid, is_filter=True)


    def export_script(self, chunk, pid, is_filter):

        with BashScript.writer(pid.joinpath("export.sh")) as i:
            i.write("set -ex\n\n")

            filter_suffix = "-filter" if is_filter else ""

            dst_folder = f"/project/def-xroucou/openprot-v3/{self.ms_or_dmo()}/{chunk.name}{filter_suffix}/"
            dst = f"ip40:{dst_folder}"

            output_dir = f"{pid.absolute()}/output"


            if is_filter:
                i.write(f'rsync -ra --stats --chown=$USER:def-xroucou {output_dir} {dst}\n\n')
            else:
                i.write(
f"""
rsync -ra --stats -m \\
  --chown=$USER:def-xroucou \\
  --include='*/' \\
  --include='ms2out.psms.tsv' \\
  --include='*_Extended_PSM_Annotation_Report.txt' \\
  --include='*_Certificate_of_Analysis.txt' \\
  --exclude='*' \\
  {output_dir} {dst}
"""
)

            drypipe_dir = f"{pid.absolute()}/.drypipe"
            i.write(f'rsync -ra --stats --chown=$USER:def-xroucou {drypipe_dir} {dst}\n\n')

            #i.write(f'rm -Rf {drypipe_dir}\n\n')

            if is_filter:
                i.write(f'rm -Rf {output_dir}\n\n')

            i.write(f'ssh ip40 "touch {dst_folder}done"\n\n')            

            i. write(f'touch {pid.joinpath("exported")}\n')


    def create_sub_pipeline_ms_or_dmo(self, chunk, experiments, slurm_account):
        
        pid = Path(self.get_base_dir(), self.ms_or_dmo(), chunk.name)

        pid.mkdir(parents=True, exist_ok=True)

        
        with open(pid.joinpath("mgf-list.txt"), "w") as sync_list_file:
            for e in experiments:
                sync_list_file.write(e.dataset_path)
                sync_list_file.write('\n')

        

        home_dir_chunk = f"{HOME_WORK_DIR}/{self.ms_or_dmo()}/{chunk.name}"
                

        env_script = pid.joinpath(f"env-{chunk.name}.sh")
        with BashScript.writer(env_script) as env_file:
            env_file.write(f"export DRYPIPE_PIPELINE_INSTANCE_DIR={pid}\n")
            env_file.write(f"export DRYPIPE_PIPELINE_GENERATOR={self.generator_module_func()}\n")
            env_file.write(f"export MS_MGF_DIR={pid}/mgfs\n")
            env_file.write(f"export MS_PROT_DBS={pid}/prot-dbs\n")
            env_file.write(f"export DRYPIPE_TASK_KEY={self.ms_or_dmo()}-array\n")
            env_file.write(f"export DRYPIPE_RSYNC_PULL_FROM={home_dir_chunk}\n")
            env_file.write(f"export DRYPIPE_RSYNC_PUSH_TO={home_dir_chunk}\n")
            env_file.write(f"export DRYPIPE_RSYNC_PUSH_CHOWN=$USER:def-xroucou\n")

            env_file.write(f". ../../env.sh\n")
            env_file.write(". ./work-chunk-options.sh\n")
            env_file.write("# restric example : export MS_WHITE_LIST_EXPERIMENT_FILTER=<example white list of mgf names>")


        work_chunk_options = pid.joinpath("work-chunk-options.sh")
        with BashScript.writer(work_chunk_options) as wcf:
            wcf.write(
                textwrap.dedent(
                f"""export SBATCH_OPTIONS="--account={slurm_account} --mem=20G --cpus-per-task=5 --time=10:00:00 --tmp=20G"
export OP_JAVA_TOOL_OPTIONS="-Xms128M -Xmx14G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"
export DMO_OPTIONS="--mem=90G --cpus-per-task=25 --time=4:00:00"
""")
            )

        sn = chunk.species_sn
        print(f"{chunk.name}, {len(experiments)}")


        with open(pid.joinpath("entrap-dbs.txt"), "w") as edb_txt:
            for enzyme in chunk.enzymes_combos_in_chunk():
                for seed in ["s0", "s1", "s2", "s3"]:
                    edb_txt.write(f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta\n")
                    edb_txt.write(f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi\n")            
        


        rsync_import = pid.joinpath("rsync-import.sh")
        with BashScript.writer(rsync_import) as f:
            f.write(f"set -xe\n\n")

            f.write(f". ./{env_script.name}\n\n")

            def write_download_cmd(files_from, src, dst):
                f.write(
                    f'rsync -a --stats --files-from={files_from} ip40:{src} {dst}\n\n'
                )

            if self.ms_or_dmo() == "msdmo":
                f.write(f"ln -sf {self.get_base_dir()}/ms/{chunk.name}/mgfs .\n\n")

            write_download_cmd(
                "./mgf-list.txt",
                "/home-vhost32/xroucou_group/no_backup/public_data/",
                "./mgfs/"
            )

            write_download_cmd(
                "./entrap-dbs.txt",
                "/project/def-xroucou/openprot-v3/ms/entrap/",
                "../../prot-dbs/"
            )

            f.write(f"ln -sf {self.get_base_dir()}/prot-dbs .\n")


            f.write(f"mscli gen-pipelines -g=msdmo --chunk={chunk.name}\n\n")

            f.write(f"drypipe prepare\n\n")

            f.write(f"touch {pid.absolute()}/active\n")

            if self.ms_or_dmo() == "msdmo":
                f.write(f'echo "launch DMO batch with : "\n')
                f.write(f'echo drypipe array-submit -k msdmo-array --stop-after-step=0 --tasks-per-job=7 --sbatch-options="--mem=90G --cpus-per-task=25 --time=1:20:00"\n')


        self.export_script(chunk, pid, is_filter=False)

        if self.is_dmo() and self.parsed_args.chunk is not None:

            def g():
                for exp in chunk.experiments_as_list():

                    if self.parsed_args.exp is not None:
                        if self.parsed_args.exp != exp.experiment_name:
                            continue            
                    yield exp

            all_args_dir = Path(pid.joinpath("msfragger-args").absolute())

            self.prepare_dmo_args(g(), all_args_dir)


    def validate_title_check_dmo(self):

        def all_mgfs():
            base_dir = "/home-vhost32/xroucou_group/no_backup/public_data"

            for chunk in StudiesWorkChunk.all_work_chunks():
                for e in chunk.experiments():                
                    p = Path(base_dir, e.dataset_path)
                    if p.exists():
                        yield p
                    else:
                        print(f"missing {p}")

        validate_needs_title_fixing(all_mgfs())

    def validate_chunks_mgfs_for_dmo(self):        

        base_dir = "/home-vhost32/xroucou_group/no_backup/public_data"

        ready_count = 0
        chunk_count = 0

        for chunk in StudiesWorkChunk.all_work_chunks():
            chunk_count += 1
            total = 0
            bad = 0
            missing = 0
            sample_bad_title = None

            for e in chunk.experiments():
                total += 1
                mgf = Path(base_dir, e.dataset_path)
                if not mgf.exists():
                    missing += 1
                else:
                    bad_title = peek_first_title(mgf)
                    if bad_title is not None:
                        bad += 1
                        if sample_bad_title is None:
                            sample_bad_title = bad_title

            # a chunk is only submittable when every one of its mgfs is there and parseable
            if bad == 0 and missing == 0:
                ready_count += 1
                print(f"{chunk.name}\tok\t\t{total} mgfs")
            else:
                print(
                    f"{chunk.name}\tbad"
                    f"\t{sample_bad_title if sample_bad_title is not None else ''}"
                    f"\t{total} mgfs, {bad} bad titles, {missing} missing"
                )

        print(f"# {ready_count} of {chunk_count} chunks ready to submit")



    def is_dmo(self):
        return self.ms_or_dmo() == "msdmo"

    def pick_(self):

        def has_carbamido_in_all_experiments(chunk):
            for e in chunk.experiments():
                if "arbamido" not in e.fixmods_list:
                    return False
            return True

        
        for chunk in StudiesWorkChunk.all_work_chunks():                
            if has_carbamido_in_all_experiments(chunk):  
                print(f"--> {chunk.name}")


        for chunk in StudiesWorkChunk.all_work_chunks():                
            if not has_carbamido_in_all_experiments(chunk):  
                print(f"!!! {chunk.name}")

            
    def gen_dmo_args_combos(self):
        import pandas as pd
        
        data = pd.concat([pd.read_csv(f, sep="\t") for f in StudiesWorkChunk.all_ms_sample_sheets()], ignore_index=True)

        all_exp_names = [
            experiment_name
            for experiment_name in data.drop_duplicates(["fixmods_list","variable_mods_list"])["experiment_name"]
        ]        

        all_exp_names_set = set(all_exp_names)

        if len(all_exp_names) > len(all_exp_names_set):
            raise Exception(f"ambiguous")


        def g():
            for chunk in StudiesWorkChunk.all_work_chunks():
                for exp in chunk.experiments():
                    if exp.experiment_name in all_exp_names_set:
                        yield exp
        

        self.prepare_dmo_args(g(), self.parsed_args.dir)

    def too_many_check(self):

        def g():
            for chunk in StudiesWorkChunk.all_work_chunks():
                
                for experiment in chunk.experiments():                    
                    if has_too_many_mods(experiment):
                        tmm = 1
                    else:
                        tmm = 0

                    yield (chunk.name, experiment.species_sn, experiment.dataset_identifier), tmm, 1
        def k(t):
            return t[0]

        print(f"chunk\tspecies\tstudy\ttoo many mods\texp in study")
        
        for chunk_study_sn, exps in  groupby(sorted(g(), key=k), key=k):
            exps = list(exps)
            tmm = sum([tmm[1] for tmm in exps])

            if tmm == 0:
                continue

            tot = sum([tmm[2] for tmm in exps])
            l = "\t".join([
                str(o) for o in list(chunk_study_sn) + [tmm, tot]
            ])
            
            print(f"{l}")


    def gen_tmms(self):

        def tmm_task_keys(chunk):
            for experiment in chunk.experiments():
                if has_too_many_mods(experiment):
                    for seed in ["s0", "s1", "s2", "s3"]:
                        yield f"msdmo-{experiment.species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{experiment.normalized_enzyme_list}-{seed}"

        for chunk in StudiesWorkChunk.all_work_chunks():
            if self.parsed_args.chunk is not None and not self.parsed_args.chunk.endswith(chunk.name):
                continue

            keys = list(tmm_task_keys(chunk))
            if len(keys) == 0:
                continue

            pid = Path(self.get_base_dir(), "msdmo", chunk.name)
            if not pid.exists():
                raise Exception(f"pipeline instance dir {pid} does not exist")

            tmms_tsv = pid.joinpath("tmms.tsv")
            with open(tmms_tsv, "w") as f:
                for key in keys:
                    f.write(f"{key}\n")

            self.logger.info("wrote %s keys to %s", len(keys), tmms_tsv)


    def gen_final_rsync(self):

        pwd = os.environ.get("PWD")

        if not pwd:
            raise Exception(f"PWD is empty or none: {pwd}")
        pwd = Path(pwd)

        final_rsynch = pwd.joinpath("final-rsync.sh")

        src = self.parsed_args.src
        dst = self.parsed_args.dst
        if self.parsed_args.options:
            options = self.parsed_args.options
        else:
            options = ""

        def chunks_ready():
            for done_file in glob.glob(f"{src}/ms*/*/done"):
                chunk_path = Path(done_file).parent

                if chunk_path.name.endswith("-filter"):
                    continue

                yield str(chunk_path.relative_to(src))

        final_rsynch_txt = pwd.joinpath("final-rsync.txt")

        chunk_count = 0

        with open(final_rsynch_txt, "w") as f:
            for chunk in sorted(chunks_ready()):
                if not Path(src, chunk, "output").exists():
                    raise Exception(f"chunk {chunk} is done, but has no output dir")                    

                chunk_count += 1
                f.write(f"{chunk}/output\n")

        self.logger.info(f"{chunk_count} ready chunks listed in {final_rsynch_txt}")

        with BashScript.writer(final_rsynch) as f:

            f.line("set -ex")

            f.code_block(
                f"""rsync -ar --stats {options} \\
                --chown=$USER:def-xroucou \\
                --files-from={final_rsynch_txt} \\
                --include='/*/' \\
                --include='/*/*/' \\
                --include='/*/*/output/' \\
                --include='/*/*/output/*-s0/' \\
                --include='/*/*/output/*-s0/*_Extended_PSM_Annotation_Report.txt' \\
                --exclude='*' \\
                {src}/ {dst}/"""
            )

    def all_status_db(self):


        def status_db_tsv_files(pid):
            return [
                pid.joinpath(".drypipe", "task_status.tsv"),
                pid.joinpath(".drypipe", "instance_status.tsv")
            ]


        def run_status_db_cmd(pid, instance_name, generator, env):                        

            if not pid.exists():
                return pid, None, "missing pipeline instance dir"

            # a tsv left by a previous sweep must not be swallowed when this run fails
            for f in status_db_tsv_files(pid):
                f.unlink(missing_ok=True)


            cmd = [
                sys.executable, "-m", "dry_pipe.cli", "status-db",
                "-pid", str(pid),
                "-g", generator,
                "--instance-name", instance_name,
                "--tsv",
                "--lean",
                "--log-classifier", "openprot_pipelines.mass_spec.log_classifier:ms_error_classifier"
            ]

            r = subprocess.run(
                cmd,
                env={**os.environ, **env},
                capture_output=True,
                text=True
            )

            if r.returncode != 0:
                return pid, r.returncode, r.stderr

            return pid, 0, None        

        base_dir = self.get_base_dir()

        def g():
            for chunk in StudiesWorkChunk.all_work_chunks():
                if self.parsed_args.chunk is not None:
                    if not self.parsed_args.chunk.endswith(chunk.name):                        
                        continue                

                ms_pid = Path(self.get_base_dir(), "ms", chunk.name)
                ms_filter_pid = Path(self.get_base_dir(), "ms", f"{chunk.name}-filter")

                msdmo_pid = Path(self.get_base_dir(), "msdmo", chunk.name)
                msdmo_filter_pid = Path(self.get_base_dir(), "msdmo", f"{chunk.name}-filter")            

                def g00():
                    yield ms_pid,           "openprot_pipelines.mass_spec.dag:dag_v3", {}
                    yield ms_filter_pid,    "openprot_pipelines.mass_spec.entrapment_filtration:dag", {"MS_OR_MSDMO": "ms"}

                    yield msdmo_pid,        "openprot_pipelines.mass_spec.dag_dmo:dag_v3", {}
                    yield msdmo_filter_pid, "openprot_pipelines.mass_spec.entrapment_filtration:dag", {"MS_OR_MSDMO": "msdmo"}

                def instance_name(pid):
                    return f"{chunk.species_sn}-{pid.parent.name}-{pid.name}"                    

                for pid, g, env in g00():
                    yield pid, instance_name(pid), g, env


        if self.parsed_args.rerun_result_existence_report:
            # gen_results_existence_report is a generator, nothing runs until it is iterated
            reports = list(self.gen_results_existence_report())
            self.logger.info("regenerated %s result existence reports", len(reports))

        status_db_cmds = list(g())

        pool_size = self.parsed_args.process_pool_size

        self.logger.info(
            "will run status-db on %s pipeline instances, %s processes at a time",
            len(status_db_cmds), pool_size
        )

        def run_all():
            if pool_size <= 1:
                for pid, instance_name, g, env in status_db_cmds:
                    yield run_status_db_cmd(pid, instance_name, g, env)
                return

            with ThreadPoolExecutor(max_workers=pool_size) as executor:
                futures = [
                    executor.submit(run_status_db_cmd, pid, instance_name, g, env)
                    for pid, instance_name, g, env in status_db_cmds
                ]
                for f in as_completed(futures):
                    yield f.result()

        results = []

        for result in run_all():

            pid, exit_code, error = result

            results.append(result)

            if exit_code is None:
                self.logger.debug("no pipeline instance dir: %s", pid)
            elif exit_code != 0:
                self.logger.warning(
                    "status-db failed for %s, exit code %s:\n%s", pid, exit_code, error
                )
            else:
                self.logger.info(
                    "%s/%s status-db done: %s", len(results), len(status_db_cmds), pid
                )

        swallowable_pids = [
            pid
            for pid, exit_code, _ in results
            if exit_code == 0
        ]

        failed_count = len([1 for _, exit_code, _ in results if exit_code not in [0, None]])
        missing_count = len([1 for _, exit_code, _ in results if exit_code is None])

        db_file = self.parsed_args.db_file

        if db_file is None:
            db_file = base_dir.joinpath("all-status.db")

        db_file.parent.mkdir(parents=True, exist_ok=True)

        # drypipe owns the task_status and instance_status schema, --empty-db creates it
        # (deleting db_file first), so the --tsv files can be swallowed into it
        subprocess.run(
            [sys.executable, "-m", "dry_pipe.cli", "status-db", "--empty-db", str(db_file)],
            check=True
        )

        
        #sqlean_regex = Path(os.environ["SQLEAN_HOME"], "regexp.so")

        with SqliteHelper(db_file, delete_if_exists=False) as h:

            def tsvs_of(idx):
                return [str(status_db_tsv_files(pid)[idx]) for pid in swallowable_pids]

            h.swallow_tsv_files("task_status", tsvs_of(0), verbose=self.parsed_args.v)
            h.swallow_tsv_files("instance_status", tsvs_of(1), verbose=self.parsed_args.v)

            h.commit()            

            # a failing digest records itself in instance_status and exits 0, so a broken
            # instance is invisible in the exit codes above: the only place it shows is here
            for state, cnt in h.execute(
                "select state, count(*) from instance_status group by 1 order by 2 desc"
            ).fetchall():
                self.logger.info("instance_status: %s x '%s'", cnt, state)

            bad_instances = h.execute(
                "select instance_name, state, error from instance_status where state <> 'ok'"
            ).fetchall()

            for instance_name, state, _ in bad_instances:
                self.logger.error("%s digested to '%s', contributed no task rows", instance_name, state)

            if bad_instances:
                # the tracebacks are usually the same one repeated, so log a single sample
                name, _, error = bad_instances[0]
                self.logger.error("sample digest failure, %s:\n%s", name, (error or "").strip())

            instances_with_rows = h.execute(
                "select count(distinct instance_name) from task_status"
            ).fetchone()[0]

            h.execute(
                "create unique index task_status_instance_name_key_unique "
                "on task_status (instance_name, key)"
            )

            # added after the swallow: .import would otherwise have to fill a 7th column
            h.execute("alter table task_status add column has_result int not null default 0")

            result_reports = [
                pid.joinpath("tasks-with-output.tsv") for pid in swallowable_pids
            ]

            existing_reports = [str(f) for f in result_reports if f.exists()]

            # an empty list sends sqlite3 nothing but '.mode tabs', which succeeds and
            # imports nothing, leaving has_result = 0 everywhere with no other trace
            if not existing_reports:
                self.logger.warning(
                    "none of the %s tasks-with-output.tsv reports exist, has_result will be 0 for "
                    "every task -- pass --rerun-result-existence-report to generate them",
                    len(result_reports)
                )
            elif len(existing_reports) < len(result_reports):
                self.logger.warning(
                    "%s of %s tasks-with-output.tsv reports exist, has_result covers only those",
                    len(existing_reports), len(result_reports)
                )
            else:
                self.logger.info("%s tasks-with-output.tsv reports found", len(existing_reports))

            h.execute("create table tasks_with_output (key text)")

            h.swallow_tsv_files(
                "tasks_with_output",
                existing_reports,
                verbose=self.parsed_args.v
            )

            h.execute(
                "update task_status set has_result = 1 "
                "where key in (select key from tasks_with_output)"
            )

            has_result_count = h.execute(
                "select count(*) from task_status where has_result = 1"
            ).fetchone()[0]

            #h.execute("drop table tasks_with_output")

            h.executemany(
                "insert into task_status (instance_name, key, state, log_signature) "
                "values (?, ?, 'waiting', 'F_MSFRAGGER_MGF_TOO_LARGE_PREDICTED') "
                "on conflict (instance_name, key) do update set log_signature = excluded.log_signature "
                "where has_result = 0",
                self.iterate_known_non_completable_task_keys()
            )

            h.executemany(
                "insert into task_status (instance_name, key, state, log_signature) "
                "values (?, ?, 'waiting', 'F_TOO_MANY_PEPS_PREDICTED') "
                "on conflict (instance_name, key) do update set log_signature = excluded.log_signature "
                "where has_result = 0",
                self.iterate_too_many_peptides_predicted_task_keys()
            )

            h.commit()

            h.execute_block("""                
                create table species as select distinct substr(t.instance_name, 0, 3) sn from task_status t;

                alter table task_status add column chunk text;
                alter table task_status add column study text;
                alter table task_status add column ptype text;
                alter table task_status add column sn text;                
                alter table task_status add column has_s0 int;
                alter table task_status add column seed_count int;

                delete from task_status where  key like '%-array';

                update task_status set chunk = instance_name;
                update task_status set chunk = substr(chunk, instr(chunk, '-') + 1);
                update task_status set chunk = substr(chunk, instr(chunk, '-') + 1);
                update task_status set chunk = substr(chunk, 1, length(chunk) - 7) where chunk like '%-filter';

            """)

            def sn_and_ptype(instance_name):
                sn, ptype = instance_name.split("-")[:2]
                if instance_name.endswith("-filter"):
                    ptype = f"{ptype}-filter"
                return sn, ptype, instance_name

            instance_names = [
                row[0]
                for row in h.execute("select distinct instance_name from task_status").fetchall()
            ]

            h.executemany(
                "update task_status set sn = ?, ptype = ? where instance_name = ?",
                [sn_and_ptype(n) for n in instance_names]
            )

            h.executemany(
                "update task_status set study = ? where instance_name = ? and key = ?",
                [
                    [
                        k.split("-")[2], 
                        n, 
                        k
                    ]
                    for n, k in h.execute("select instance_name, key from task_status where instance_name not like '%-filter'").fetchall()
                ]
            )

            h.executemany(
                "update task_status set study = ? where instance_name = ? and key = ?",
                [
                    [
                        k.split("-")[3], 
                        n, 
                        k
                    ]
                    for n, k in h.execute("select instance_name, key from task_status where instance_name like '%-filter'").fetchall()
                ]
            )


            h.execute("""
                create table chunks (
                    chunk text,
                    expected_cs int,
                    expected_cs_filter int,
                    expected_dmo int,
                    expected_dmo_filter int
                )
            """)

            h.executemany(
                "insert into chunks values (?, ?, ?, ?, ?)",
                list(self.expected_results_per_chunk())
            )            

            h.commit()

            task_count = h.execute("select count(*) from task_status").fetchone()[0]

            completed_tasks = 0
            not_fixable_tasks = 0
            
            completed_tasks_file_or_not_fixable = base_dir.joinpath("completed-phase1-or-not-fixable.tsv")

            with open(completed_tasks_file_or_not_fixable, "w") as f:
                for key, cnt in h.execute(
                    "select t.key, count(*) cnt from task_status t "
                    "where (t.ptype not like '%-filter' and t.has_result = 1) "
                    "or (t.ptype like '%-filter' and t.state = 'completed') "
                    "group by 1"
                ).fetchall():
                    if cnt != 1:
                        raise Exception(f"expected one row got {cnt} for {key}")

                    completed_tasks += 1

                    f.write(f"{key}\n")

                f.write("# fatal errors\n")

                for (key,) in h.execute(
                    "select t.key from task_status t where t.log_signature in ('F_JAVA_ARRAY_BUST', 'F_MSFRAGGER_MGF_TOO_LARGE_PREDICTED', 'F_TOO_MANY_PEPS_PREDICTED')"
                ).fetchall():

                    not_fixable_tasks += 1

                    f.write(f"{key}\n")

            self.logger.info(
                f"%s  (ms and msmo) completed, %s non fixable tasks, keys written to %s", 
                completed_tasks, not_fixable_tasks, completed_tasks_file_or_not_fixable
            )


            def gen_fixable_non_completed_filtration_tasks():
                


                for key, chunk, ptype in h.execute(
                    "select ts.key, ts.chunk, ts.ptype from task_status ts where ts.ptype like '%-filter' and ts.state <> 'completed'"
                ).fetchall():

                    ms_od_msdmo = ptype.split("-")[0]

                    def relative_to_chunk(i):                    
                        return Path(
                            base_dir,
                            Path(i).relative_to("/scratch/maxl/openprot-v3")
                        )

                    pid_dir = Path(base_dir, ms_od_msdmo, f"{chunk}-filter", ".drypipe")

                    tc = Path(pid_dir, key, "task-conf.json")

                    if not tc.exists():
                        continue

                    with open(tc) as f:
                        tc = json.load(f)
                        files = {i["name"]: i["file_name"] for i in tc["inputs"]}

                        s0 = relative_to_chunk(files["m2r_psms_0"])
                        s1 = relative_to_chunk(files["m2r_psms_1"])
                        s2 = relative_to_chunk(files["m2r_psms_2"])
                        s3 = relative_to_chunk(files["m2r_psms_3"])

                        s0_exists = 0
                        available_seeds = 0

                        if s0.exists():
                            s0_exists += 1
                        if s1.exists():
                            available_seeds += 1
                        if s2.exists():
                            available_seeds += 1
                        if s3.exists():
                            available_seeds += 1

                        yield s0_exists, available_seeds, key, ptype

            self.logger.info("will scan incomplete seeds tasks for filtration pipelines")
                             
            h.executemany(
                "update task_status set has_s0 = ?, seed_count = ? where key = ? and ptype = ?",
                gen_fixable_non_completed_filtration_tasks()
            )            
            h.commit()


        self.logger.info(
            "%s: %s tasks from %s pipeline instances that produced rows "
            "(%s digested, %s digested to nothing, %s failed, %s not on this site)",
            db_file, task_count, instances_with_rows,
            len(swallowable_pids), len(bad_instances), failed_count, missing_count
        )

        self.logger.info("%s of %s tasks have a result file", has_result_count, task_count)

        if bad_instances and not self.parsed_args.ignore_digest_failures:
            raise Exception(
                f"{len(bad_instances)} of {len(swallowable_pids)} pipeline instances digested to no "
                f"task rows, {db_file} is incomplete. Inspect with:\n"
                f"  sqlite3 {db_file} \"select instance_name, error from instance_status "
                f"where state <> 'ok' limit 1\"\n"
                f"Pass --ignore-digest-failures to build it anyway."
            )

        
    

    def gen_results_existence_report(self):        

        def results_existence_report(pid):
            tsv_f = pid.joinpath("tasks-with-output.tsv")
            with open(tsv_f, "w") as res:                
                for tsv in glob.glob(f"{pid}/output/*/ms2out.psms.tsv"):
                    res.write(f"{Path(tsv).parent.name}\n")

            return tsv_f

        def g():
            for chunk in StudiesWorkChunk.all_work_chunks():
                if self.parsed_args.chunk is not None:
                    if not self.parsed_args.chunk.endswith(chunk.name):                        
                        continue                
                
                yield Path(self.get_base_dir(), "ms", chunk.name)
                yield Path(self.get_base_dir(), "msdmo", chunk.name)

        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [
                executor.submit(results_existence_report, pid) for pid in g()
            ]
            for f in as_completed(futures):
                yield f.result()


    def iterate_known_non_completable_task_keys(self):

        mgf_base_dir = "/home-vhost32/xroucou_group/no_backup/public_data"

        for chunk in StudiesWorkChunk.all_work_chunks():
            for e in chunk.experiments():
                mgf = Path(mgf_base_dir, e.dataset_path)
                # msfragger refuses mgfs larger than 2GB
                if mgf.exists() and mgf.stat().st_size > 2e9:
                    for seed in ["s0", "s1", "s2", "s3"]:
                        yield (
                            f"{chunk.species_sn}-msdmo-{chunk.name}",
                            f"msdmo-{e.species_sn}-{e.dataset_identifier}-{e.experiment_name}.{e.normalized_enzyme_list}-{seed}"
                        )


    def msfragger_param_groups(self):
        """(species, enzyme, params, [(chunk, experiment)]), experiments sharing mods and enzyme share their params"""

        dmo_params = DmoParams()

        def mods_and_enzyme(e):
            a = dmo_params.gen_dmo_args_from_searchgui_args(e, gen_searchgui_args_from_samplesheet_row(e))
            return (
                e.species_sn, e.normalized_enzyme_list,
                repr(a["var_dmo"]), repr(a["fixmods_list"]), repr(a["variable_mods_list"]), a["enzyme_msfr"]
            )

        def chunks_and_experiments():
            for chunk in StudiesWorkChunk.all_work_chunks():
                for e in chunk.experiments():
                    if not has_too_many_mods(e):
                        yield chunk, e

        experiments_per_group = defaultdict(list)
        for chunk, e in chunks_and_experiments():
            experiments_per_group[mods_and_enzyme(e)].append((chunk, e))

        with tempfile.TemporaryDirectory() as args_dir:

            # the params of one experiment stand for its group
            self.prepare_dmo_args((g[0][1] for g in experiments_per_group.values()), Path(args_dir))

            def g():
                for (sn, enzyme, *_), chunks_and_exps in experiments_per_group.items():
                    e = chunks_and_exps[0][1]
                    params_file = Path(args_dir, f"frag-{e.dataset_identifier}-{e.experiment_name}-{enzyme}.params")
                    yield sn, enzyme, parse_params(params_file), chunks_and_exps

            return list(g())


    def shard_fasta(self, sn, enzyme, seed):
        return f"/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta"


    def msfragger_peptide_counts(self, param_groups=None):
        """
        modified peptide count per (shard fasta, count relevant params), cached in msfragger-peptide-counts.tsv:
        a count takes minutes, and is shared by all experiments having the same mods and enzyme
        """

        counts_file = Path(self.get_base_dir(), "msdmo", "msfragger-peptide-counts.tsv")

        def load_counts():
            if not counts_file.exists():
                return {}
            with open(counts_file) as f:
                return {
                    (fasta, relevant_params): int(count)
                    for fasta, relevant_params, count in (line.rstrip("\n").split("\t") for line in f)
                }

        counts = load_counts()

        def missing_counts():
            for sn, enzyme, params, _ in param_groups or self.msfragger_param_groups():
                for seed in ["s0", "s1", "s2", "s3"]:
                    k = (self.shard_fasta(sn, enzyme, seed), count_relevant_params(params))
                    if k not in counts:
                        yield k, params

        params_per_missing_count = dict(missing_counts())

        self.logger.info("%s peptide counts cached, %s to compute", len(counts), len(params_per_missing_count))

        # a count peaks at ~16G on full shards
        with ProcessPoolExecutor(max_workers=6) as executor:
            futures = {
                executor.submit(modified_peptide_count, params, fasta): (fasta, relevant_params)
                for (fasta, relevant_params), params in params_per_missing_count.items()
            }
            for i, f in enumerate(as_completed(futures), 1):
                k = futures[f]
                _, counts[k] = f.result()
                with open(counts_file, "a") as out:
                    out.write(f"{k[0]}\t{k[1]}\t{counts[k]}\n")
                self.logger.info("%s/%s %s %s", i, len(futures), counts[k], k[0])

        return counts


    def iterate_too_many_peptides_predicted_task_keys(self):

        param_groups = self.msfragger_param_groups()
        counts = self.msfragger_peptide_counts(param_groups)

        # msfragger indexes peptides with a java int
        msfragger_max_peptides = 2**31 - 1

        for sn, enzyme, params, chunks_and_exps in param_groups:
            for seed in ["s0", "s1", "s2", "s3"]:
                if counts[(self.shard_fasta(sn, enzyme, seed), count_relevant_params(params))] > msfragger_max_peptides:
                    for chunk, e in chunks_and_exps:
                        yield (
                            f"{chunk.species_sn}-msdmo-{chunk.name}",
                            f"msdmo-{e.species_sn}-{e.dataset_identifier}-{e.experiment_name}.{enzyme}-{seed}"
                        )


    def expected_results_per_chunk(self):

        for chunk in StudiesWorkChunk.all_work_chunks():

            experiments = chunk.experiments_as_list()
            dmo_experiment_count = len([
                e for e in experiments
                if not has_too_many_mods(e)
            ])

            experiments_count = len(experiments)
            yield (
                chunk.name, 
                experiments_count * 4,  # expected cs 
                experiments_count,      # expected cs filter
                dmo_experiment_count * 4, # expected dmo
                dmo_experiment_count      # expected dmo filter
            )



def run(args):
    Cli(args).invoke()

if __name__ == '__main__':
    run(sys.argv[1:])
