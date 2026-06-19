import argparse
import logging
import os
import sys
import textwrap
from pathlib import Path
import subprocess
from dry_pipe import DryPipe
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk, has_too_many_mods
from openprot_pipelines.utils import SqliteHelper



def experiment_set_for_perf_test():
    exp_list = """
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f23	6862
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f24	6524
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f13	6193
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f06	5747
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f15	5483
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f12	5091
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f23	4840
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f07	4645
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f05	4429
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f14	4344
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f06	4266
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f20	3703
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f04	3658
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f22	3304
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f21	3131
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f09	2838
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f19	2647
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f04	2456
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f05	2413
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f05	1951
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f11	1923
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f12	1888
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f03	1765
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f07	1457
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_fA	1302
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f24	1176
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f14	1050
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f16	887
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f10	871
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f21	857
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f22	803
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f08	748
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f10	700
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f08	658
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f09	560
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f07	546
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f06	516
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f15	505
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f03	417
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f02	408
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f18	402
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f04	395
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f03	385
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f11	351
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f22	325
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_fA	285
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f11	272
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f01	245
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_fA	220
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f17	202
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f21	193
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f10	189
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f01	157
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f11	106
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f05	104
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f12	103
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f02	102
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f13	97
    """.strip()

    def g():
        for e in exp_list.split("\n"):
            name, cnt = e.split("\t")
            yield name.strip()

    return set(g())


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

        def base_ms_dir(parser):
            parser.add_argument(
                '--base-ms-dir',
                type=Path,
                default=Path("/scratch/maxl/openprot-v3")
            )

        def chose_generator(parser):
            parser.add_argument('--generator', '-g', required=True, choices=['ms', 'dmo'], help="")

        self.add_subparser("create-sub-pipelines", base_ms_dir, chose_generator)

        self.add_subparser("work-table")

        self.add_subparser("site-status", base_ms_dir, chose_generator)

        self.add_subparser("report-all")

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


    def base_dir_and_generator(self):
        base_dir = self.parsed_args.base_ms_dir        

        if str(base_dir) != "/scratch/maxl/openprot-v3":
            raise Exception(f"non standard base dir supported yet : {base_dir} != '/scratch/maxl/openprot-v3'")                


        if self.parsed_args.generator == 'ms':
            pipeline_gen = "openprot_pipelines.mass_spec.dag:dag_v3"
            base_dir = Path(base_dir, "ms")
        else:
            pipeline_gen = "openprot_pipelines.mass_spec.dag_dmo:dag_v3"
            base_dir = Path(base_dir, "msdmo")

        return base_dir, pipeline_gen

    def site_status(self):

        base_dir, pipeline_gen = self.base_dir_and_generator()

        cluster_name = os.environ['CLUSTER_NAME']

        
        if self.parsed_args.generator == 'ms':
            from openprot_pipelines.mass_spec.dag import dag_v3 as cs_dag
            pipeline = DryPipe.create_pipeline(cs_dag)
        else:
            from openprot_pipelines.mass_spec.dag_dmo import dag_v3 as dmo_dag
            pipeline = DryPipe.create_pipeline(dmo_dag)
        
        prog_tsv = Path(base_dir).parent.joinpath(f"progress-{self.parsed_args.generator}-{cluster_name}.tsv")

        print(f"will dump report {prog_tsv}")

        with open(prog_tsv, "w") as progress_tsv:

            for chunk in StudiesWorkChunk.all_work_chunks():                

                pid = Path(base_dir, chunk.name)

                is_active = pid.joinpath("active")

                if not is_active.exists():
                    continue

                print(f"dumping {chunk.name}")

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
                

    def report_all(self):

        repo_root = Path(__file__).parent.parent.parent.parent.absolute()

        report_dir = repo_root.joinpath("report-all")

        report_dir.mkdir(exist_ok=True)
        
        for host in ["rorqual", "fir", "nibi", "narval"]:

            cmd = f'ssh {host} "/scratch/maxl/openprot-v3/report.sh"'
            print(cmd)
            subprocess.run(cmd, shell=True)
            cmd = f"scp {host}:/scratch/maxl/openprot-v3/progress-ms-*.tsv {report_dir}/"
            print(cmd)
            subprocess.run(cmd, shell=True)

        create_table = """
        create table ms_tasks (
            cluster_name text, 
            work_chunk text, 
            study text, 
            sn text, 
            state text, 
            step int, 
            task_key text
        )
        """

        with SqliteHelper(report_dir.joinpath("ms-status.db"), delete_if_exists=True) as h:

            h.execute(create_table)

            h.swallow_tsv_files("ms_tasks", report_dir.glob("progress-ms-*.tsv"))

            h.commit()

        


    def create_sub_pipelines(self):

        base_dir, pipeline_gen = self.base_dir_and_generator()
        
        dry_run = self.parsed_args.dry_run

        print(f"will create sub pipelines in {base_dir}")
        total = 0

        for chunk in StudiesWorkChunk.all_work_chunks():
            experiments = chunk.experiments_as_list()
            total += len(experiments)

            pid = Path(base_dir, chunk.name)
            if not dry_run:
                pid.mkdir(parents=True, exist_ok=True)
            else:
                print(f"will (NOT) create {chunk.name} (--dry-run)")

            if not dry_run:
                with open(pid.joinpath("mgf-list.txt"), "w") as sync_list_file:
                    for e in experiments:
                        sync_list_file.write(e.dataset_path)
                        sync_list_file.write('\n')

                with open(pid.joinpath(f"env-{chunk.name}.sh"), "w") as env_file:
                    env_file.write("#!/bin/bash\n\n")
                    env_file.write(f"export DRYPIPE_PIPELINE_INSTANCE_DIR={pid}\n")
                    env_file.write(f"export DRYPIPE_PIPELINE_GENERATOR={pipeline_gen}\n")
                    env_file.write(f"export MS_MGF_DIR={pid}/mgfs\n")
                    env_file.write(f"export MS_PROT_DBS={pid}/prot-dbs\n")

                    env_file.write(f". ../../env.sh\n")
                    env_file.write(". ./work-chunk-options.sh\n")

                with open(pid.joinpath("work-chunk-options.sh"), "w") as wcf:
                    wcf.write(
                        textwrap.dedent(
                        """#!/bin/bash
if [[ ! -v SLURM_ACCOUNT ]]; then
    export SLURM_ACCOUNT="def-xroucou"
fi

export SBATCH_OPTIONS="--account=$SLURM_ACCOUNT --mem=20G --cpus-per-task=5 --time=12:00:00 --tmp=19G"
export OP_JAVA_TOOL_OPTIONS="-Xms128M -Xmx14G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"                    
""")
                    )


                if chunk.name == "HS-1-TCGA_BRCA":
                    s1 = experiment_set_for_perf_test()
                    with open(pid.joinpath("perf-set.tsv"), "w") as f:
                        f.write("\n".join(s1))

            sn = chunk.species_sn

            if not dry_run:
                with open(pid.joinpath("entrap-dbs.txt"), "w") as edb_txt:
                    for enzyme in chunk.enzymes_combos_in_chunk():
                        for seed in ["s0", "s1", "s2", "s3"]:
                            edb_txt.write(f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta\n")
                            edb_txt.write(f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi\n")            
                

                with open(pid.joinpath("readme.md"), "w") as f:
                    f.write(f"## enzymes in this work chunk {chunk.name} :\n")
                    for enz in chunk.enzymes_combos_in_chunk():
                        f.write(f"{enz}\n")

                    f.write(f"### rsync -v --files-from=mgf-list.txt  /home-vhost32/xroucou_group/no_backup/public_data/ ./mgfs\n")


                with open(pid.joinpath("rsync-import.sh"), "w") as f:
                    f.write("#!/bin/bash\n\n")

                    user = os.environ.get("USER")
                    host = "ip40.ccs.usherbrooke.ca"

                    user_at_host = f"{user}@{host}"
                    tunnel = f'ssh -M -S ~/.ssh/rsync-ssh-share -fN {user_at_host}'

                    f.write(f"# tunnel:   {tunnel}\n\n")


                    tunnel_arg = '-e "ssh -o ControlPath=~/.ssh/rsync-ssh-share"'


                    def write_download_cmd(files_from, src, dst):
                        f.write(
                            f'rsync -avz --files-from={files_from} {tunnel_arg} {user}@{host}:{src} {dst}\n\n'
                        )

                    write_download_cmd(
                        "./mgf-list.txt",
                        "/home-vhost32/xroucou_group/no_backup/public_data/",
                        "./mgfs/"
                    )

                    write_download_cmd(
                        "./entrap-dbs.txt",
                        "/project/def-xroucou/openprot-v3/ms/entrap/",
                        "./prot-dbs/"
                    )

                    f.write("Export .fmi back home : \n\n");

                    for enzyme in chunk.enzymes_combos_in_chunk():
                        for seed in ["s0", "s1", "s2", "s3"]:
                            f.write(f"scp prot-dbs/output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi {user_at_host}:/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn}-{enzyme}/\n")



            print(f"{chunk.name}, {len(experiments)}")
        print(f"TOTAL experiments: {total}")



def run(args):
    Cli(args).invoke()

if __name__ == '__main__':
    run(sys.argv[1:])
