import os

import logging
import sqlite3
from pathlib import Path

from dry_pipe import TaskConf, DryPipe
from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.mass_spec import funcs
from openprot_pipelines.mass_spec.ms2_rescore_config import make_m2r_config
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
from openprot_pipelines.task_confs import main_task_conf
from openprot_pipelines.utils import SqliteHelper, get_mandatory_path_var
from openprot_pipelines.mass_spec.dmo_src.make_ms2r_config import make_ms2r_config

logger = logging.getLogger(__name__)



def analysis_task_key_func(dataset_identifier, experiment_name, prot_fasta_short_name, sn):
    return f"ms_analysis-{dataset_identifier}-{experiment_name}-{prot_fasta_short_name}.{sn}"


def ms_anaysis_task(dsl, task_key, experiment, prot_fasta, prot_fmi, spectra_file, task_conf_func, java_max_mem_in_gb):

    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name
    search_gui_java_options = "$__scratch_dir/compomics-tools/SearchGUI-4.3.15/resources/conf/JavaOptions.txt"
    pepshake_java_options = "$__scratch_dir/compomics-tools/SearchGUI-4.3.15/resources/conf/JavaOptions.txt"

    dataset_identifier = experiment.dataset_identifier
    experiment_name = experiment.experiment_name

    try:
        searchgui_args = gen_searchgui_args_from_samplesheet_row(experiment)
    except Exception as ex:
        msg = f"bad samplesheet line in study %s, experiment %s ", experiment.dataset_identifier, experiment.experiment_name
        logger.error(msg)
        raise ex

    return dsl.task(
        key=task_key,
        task_conf=task_conf_func,
        is_slurm_array_child=True
    ).inputs(
        in_dataset_identifier=dataset_identifier,
        dataset_name=experiment_name,
        search_db=prot_fasta,
        search_fmi=prot_fmi,
        spectra_file=spectra_file,
        enzyme=searchgui_args['enzyme'],
        COMPOMICS_HOME=COMPOMICS_HOME,
        enzyme_list=experiment.enzyme_list,
        msgf_protocol=experiment.msgf_protocol,
        msgf_fragmentation=experiment.msgf_fragmentation,
        java_big_mem_options=f"-Xmx{java_max_mem_in_gb}G",
        modFactory='$__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json',
        compomics_dir_name=compomics_dir_name,
        sgui_name="SearchGUI-4.3.15",
        search_gui_java_options=search_gui_java_options,
        pepshake_java_options=pepshake_java_options,
        config_schema_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_schema.json',
        config_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_default.json',
        ms2pip_model_dir="/scratch/maxl/ms2pip-models",
        ms2rescore_venv=os.environ['MS2_VENV'],
        LOCAL_UNIMOD_TABLE=os.environ['LOCAL_UNIMOD_TABLE']
    ).outputs(
        searchgui_id_param=dsl.file('id_params.par'),
        searchgui_out=dsl.file('searchgui_out.zip'),        
        lean_peptideshaker_out=dsl.file('lean_peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt"),
        converted_peptideshaker_report=dsl.file("converted-pepshake.tsv"),
        filtered_peptideshaker_report=dsl.file("filtered-pepshake.tsv"),
        m2r_config_schema=dsl.file("config_schema.json"),
        m2r_config=dsl.file("config_default.json")
    ).calls("""
        #!/bin/bash                    
        set -exu                                         
        
        source $__pipeline_code_dir/ms-bash-helpers.sh                             

        prepareCompomicsTools
        copyFastaAndSpectra
            
        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER
        
        cp $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json $MOD_FACT_FOLDER                          

        java -Duser.home=$JAVA_USER_HOME -cp $searchgui_jar_path eu.isas.searchgui.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -use_log_folder 0

        java -Duser.home=$JAVA_USER_HOME -cp $searchgui_jar_path eu.isas.searchgui.cmd.IdentificationParametersCLI \\
            -fixed_mods {fixed_mods} \\
            -digestion 2 \\
            -enzyme '{enzyme}' \\
            -max_charge {max_charge} \\
            -xtandem_min_frag_mz {xtandem_min_frag_mz} \\
            -myrimatch_num_ptms {myrimatch_num_ptms} \\
            -ms_amanda_instrument {ms_amanda_instrument} \\
            -comet_num_ptms {comet_num_ptms} \\
            -comet_remove_meth {comet_remove_meth} \\
            -variable_mods {variable_mods} \\
            -frag_tol {frag_tol} \\
            -frag_ppm {frag_ppm} \\
            -prec_tol {prec_tol} \\
            -prec_ppm {prec_ppm} \\
            -msgf_instrument {msgf_instrument} \\
            -msgf_protocol {msgf_protocol} \\
            -msgf_fragmentation {msgf_fragmentation} \\
            -use_log_folder 0 \\
            -out $searchgui_id_param
        
        
        java -Duser.home=$JAVA_USER_HOME -cp $searchgui_jar_path eu.isas.searchgui.cmd.SearchCLI \\
            -spectrum_files $local_spectra \\
            -fasta_file $local_search_db \\
            -output_folder $__task_output_dir \\
            -id_params $searchgui_id_param \\
            -andromeda 0 \\
            -omssa 0 \\
            -xtandem 1 \\
            -msgf 1 \\
            -ms_amanda 0 \\
            -myrimatch 0 \\
            -comet {use_commet} \\
            -tide 0 \\
            -protein_fdr 1 \\
            -use_log_folder 0            
    """.format(
        **searchgui_args
    )).calls(f"""
        #!/bin/bash
        set -exu
        
        source $__pipeline_code_dir/ms-bash-helpers.sh
                
        prepareCompomicsTools
        copyFastaAndSpectra
                
        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER        
        cp $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json $MOD_FACT_FOLDER
                
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -use_log_folder 0
        
        local_searchgui_out=$tmp_dir/searchgui_out.zip
        cp $searchgui_out $local_searchgui_out
             
        local_peptideshaker_out=$__scratch_dir/peptideshaker_out.psdb.zip                
    
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
            -project_type 0 \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -reference $dataset_name \\
            -fasta_file $local_search_db \\
            -identification_files $local_searchgui_out \\
            -spectrum_files $local_spectra \\
            -out $__task_output_dir/peptideshaker_out.psdb \\
            -use_log_folder 0 \\
            -zip $local_peptideshaker_out

        echo "Sanity check PeptideShakerCLI with ls on outputs:  peptideshaker_out.psdb.zip and searchgui_out.zip"        
        ls $__task_output_dir/searchgui_out.zip
        ls $local_peptideshaker_out
        
        # DANGER: POTENTIAL RACE CONDITION (possible even if unlikely): 
        # each .fmi should be pre generated with by running a single MS task (for each .fmi), before running in mass
        if [ ! -f "$search_fmi" ]; then
            echo "will save FMI $search_fmi"
            cp $tmp_dir/db.fmi $search_fmi
        fi
             
        # will create $lean_peptideshaker_out, by removing db.fasta and db.fmi from $local_peptideshaker_out
        trimPepShakeZip

        echo "created trimmed pepshake output: $lean_peptideshaker_out"
        ls $lean_peptideshaker_out
             
        echo "peptideshaker done."
    """).calls(
        """                    
        #!/bin/bash
        set -exu
        
        source $__pipeline_code_dir/ms-bash-helpers.sh
        
        prepareCompomicsTools        

        # will recreate $local_peptideshaker_out, by adding db.fasta and fmi.fasta to lean_peptideshaker_out :
        # unless $local_peptideshaker_out already exists (the normal case, when no crash between this and the previous step)
        fixPepShakeZip

        export tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir                
            
        java -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI -temp_folder $tmp_dir
                
        JAVA_USER_HOME=$__scratch_dir/compomics
                
        mkdir -p $JAVA_USER_HOME/.peptideshaker
        cp $__pipeline_code_dir/exportFactory.json $JAVA_USER_HOME/.peptideshaker                        
        
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.ReportCLI \\
            -in $local_peptideshaker_out \\
            -out_reports $__task_output_dir \\
            -use_log_folder 0 \\
            -reports "0,13"
            
        # ensure a fail if $peptideshaker_report doesn't exist
        ls $peptideshaker_report
        
        awk 'NR==1 || /^[0-9]+\\t/' $peptideshaker_report > $filtered_peptideshaker_report
            
    """).calls(
        convert_report
    ).calls(
        make_ms2r_config
    ).calls("""
        #!/bin/bash
        set -xe                
        
        module load StdEnv/2023
        module load gcc/12.3
        module load python/3.11
        module load scipy-stack/2026a
        module load arrow/23.0.1
        module load percolator/3.8
        
        source $ms2rescore_venv/bin/activate

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
        local_spectra=$tmp_dir/local_spectra.mgf            
        
        if [ ! -f "$local_spectra" ]; then
            cp $spectra_file $local_spectra
        fi     
        
        export HOME=$__scratch_dir
        
        mkdir -p $HOME/.ms2pip
        
        #cp $ms2pip_model_dir/* $HOME/.ms2pip/
        if [ -r "$ms2pip_model_dir" ] && [ -w "$HOME/.ms2pip" ]; then
            cp "$ms2pip_model_dir"/* "$HOME/.ms2pip/"
        fi
        
        echo "Run MS2Rescore"
        date

        ms2rescore -c $m2r_config \\
           -n 7 \\
           -t tsv \\
           -l info \\
           -p $converted_peptideshaker_report \\
           -s $local_spectra \\
           -o $__task_output_dir/ms2out

        echo "Sanity check of MS2Rescore and Percolator"
        date
        ls $__task_output_dir/ms2out.psms.tsv
        ls $__task_output_dir/*percolator* 
                          
    """)()



def dag_gen(dsl):

    COMPOMICS_HOME = get_mandatory_path_var("COMPOMICS_HOME")

    MS_MGF_DIR = get_mandatory_path_var("MS_MGF_DIR")

    MS_BATCH = os.environ.get("MS_BATCH")

    if MS_BATCH is not None:
        print(f"BATCH filter present, will only run/prepare : experiment.batch = '{MS_BATCH}'")
    else:
        raise Exception(f"MS_BATCH env var mandatory")

    pipeline_conf = OpenProtPipelineConf(dsl.pipeline_instance.pipeline_instance_dir)

    pg_pipeline_instance_dir = os.environ["pg_pipeline_instance_dir"]

    digest_sample_sheets = dsl.task(
        key=f"ms_digest-samplesheets.all",
        task_conf=main_task_conf
    ).produces(
        ms_studies_db=dsl.file(f"ms-studies-meta-data.db"),
        studies_count=dsl.var(int),
        experiment_count=dsl.var(int)
    ).calls(
        funcs.digest_sample_sheets
    )()

    yield dsl.task(
        key=f"ms_create-peptide-test-set.all",
        task_conf=main_task_conf
    ).produces(
        test_peptides_db=dsl.file("test_peptides.db"),
        test_peptides_tsv=dsl.file("test_peptides.tsv")
    ).calls(
        funcs.create_test_set_tsv_from_postgres
    )()

    yield digest_sample_sheets

    for sn in pipeline_conf.all_species_sns():
        yield dsl.task(
            f"ms_gen-fasta-target-decoy.{sn}",
            task_conf=main_task_conf
        ).consumes(
            species_sn=dsl.val(sn),
            #prot_fasta=dsl.file(prot_fastas_by_sn[sn]),
            COMPOMICS_HOME=dsl.val(COMPOMICS_HOME)
        ).produces(
            target_fasta_decoy=dsl.file(f"decoy-{sn}.fasta")
        ).calls(f"""
            #!/bin/bash
            set -exv        
            echo COMPOMICS_HOME=$COMPOMICS_HOME            
            {copy_compomics_home_cmd}
            ls -al $searchgui_jar_path
            
            tmp_fasta=$__scratch_dir/tmp.fasta
            cp $prot_fasta $tmp_fasta 
            
            java -Xmx1G -cp $searchgui_jar_path \\
                eu.isas.searchgui.cmd.FastaCLI \\
                -in $tmp_fasta \\
                -decoy \\
                -temp_folder $__scratch_dir \\
                -use_log_folder 0

            expected_output_file=$__scratch_dir/tmp_concatenated_target_decoy.fasta
            
            # ls will cause a failure if the decoy file was not generated:  
            ls -al $expected_output_file
            mv $expected_output_file $target_fasta_decoy            
            rm $tmp_fasta            
        """)()
    for _ in dsl.wait_for_tasks(digest_sample_sheets):
        with SqliteHelper(
            os.path.join(
                dsl.pipeline_instance.pipeline_instance_dir,
                "output/ms_digest-samplesheets.all/ms-studies-meta-data.db"
            ), row_factory=sqlite3.Row
        ) as studies_meta_data_db:
            for fasta_decoy_matcher in dsl.wait_for_matching_tasks("ms_gen-fasta-target-decoy.*"):
                for gen_decoy_task in fasta_decoy_matcher.tasks:

                    sn = gen_decoy_task.inputs.species_sn

                    batch_filter = "" if MS_BATCH is None else f" and e.batch = '{MS_BATCH}'"
                    q = f"""
                        select e.*, s.dataset_identifier 
                        from experiments e
                        join studies s on s.id = e.study_id
                        where e.species_sn = ? {batch_filter}
                    """
                    for experiment in studies_meta_data_db.execute(q, (sn,)):

                        yield ms_anaysis_task(
                            dsl,
                            experiment,
                            gen_decoy_task.out.target_fasta_decoy,
                            COMPOMICS_HOME,
                            MS_MGF_DIR
                        )

            if True:
                return

            for dataset_identifier, species_sn in studies_meta_data_db.execute(
             """select distinct s.dataset_identifier, e.species_sn 
                from studies s 
                join experiments e on s.id = e.study_id and s.dataset_identifier = 'TCGA_BRCA'
             """,
            ):
                for _ in dsl.wait_for_matching_tasks(analysis_task_key_func(dataset_identifier, "*", species_sn)):
                    yield dsl.task(
                        key=f"ms_filter-good-psms-in-study-{dataset_identifier}.{species_sn}"
                    ).consumes(
                        species_sn=dsl.val(species_sn),
                        dataset_identifier=dsl.val(dataset_identifier),
                        studies_metadata_db_file=digest_sample_sheets.out.ms_studies_db,
                        MS_MGF_DIR=dsl.val(MS_MGF_DIR),
                        pg_pipeline_instance_dir=dsl.val(pg_pipeline_instance_dir)
                    ).produces(
                        good_peptides=dsl.fileset(f"*_psms.tsv")
                    ).calls(
                        funcs.ms_extract_all_good_psms_of_study_into_tsvs_per_experiment
                    )()

            if True:
                return

            #for species_sn in pipeline_conf.all_species_sns():
           #for _ in dsl.wait_for_matching_tasks(f"ms_filter-good-psms-in-study-*.{species_sn}"):
            for _ in dsl.wait_for_matching_tasks(f"ms_filter-good-psms-in-study-*.HS"):
                yield dsl.task(
                    key=f"ms_results-db.{species_sn}"
                ).consumes(
                    species_sn=dsl.val(species_sn),
                    pg_pipeline_instance_dir=dsl.val(pg_pipeline_instance_dir)
                ).produces(
                    ms_results_db=dsl.file(f"ms-results-{species_sn}.db")
                ).calls(
                    funcs.ms_create_and_populate_ms_results_db
                )()



def dump_mgf_rsync_list(dbfile, sn, rsync_list_file):
    q = """
        select e.dataset_path 
        from experiments e        
        where e.species_sn = ?
        order by e.dataset_path
    """

    with open(rsync_list_file, "w") as f:
        with SqliteHelper(dbfile, row_factory=sqlite3.Row) as studies_meta_data_db:
            for experiment in studies_meta_data_db.execute(q, (sn,)):
                f.write(experiment["dataset_path"])
                f.write("\n")


"""
class EntrapFasta:

    def __init__(self, prot_fasta: Path):
        self.prot_fasta = prot_fasta

    def unique_identifier(self):
        return self.prot_fasta.name.split(".")[0]

    @staticmethod
    def list_of_entrap_dbs(pipeline_instance_dir: Path):
        entrap_dbs = os.environ.get("ENTRAP_DBS")
        if entrap_dbs is not None:
            for db in entrap_dbs.split(","):
                if not Path(db).exists():
                    raise Exception(f"{db} does not exist")
                yield EntrapFasta(Path(db))
        else:
            for f in pipeline_instance_dir.joinpath("entrap-dbs").glob("*.fasta"):
                yield EntrapFasta(f)
"""

def dag_v3(dsl):

    import pandas as pd
    import pyteomics.auxiliary as aux

    ms_mgf_dir = os.environ['MS_MGF_DIR']
    ms_prot_dir = os.environ['MS_PROT_DBS']

    task_env = {"PYTHONPATH": os.environ['PYTHONPATH']}

    def task_conf_func(task_key):
        if os.environ.get('MS_NO_SLURM') == "True":
            return TaskConf.default().override(extra_env=task_env)
        else:
            return TaskConf(
                executer_type="slurm",
                extra_env=task_env
            ).with_sbatch_options(
                account="def-xroucou"
            )

    pipeline_instance_dir = Path(dsl.pipeline_instance_dir())

    studies_chunk = StudiesWorkChunk.create_from_chunk_name(pipeline_instance_dir.name)

    studies_chunk.load_extra_filter_from_env_if_exists()

    experiments = studies_chunk.experiments_as_list()

    dsl.logger.info("%s experiments in %s", len(experiments), pipeline_instance_dir.name)


    node_mem_in_gb = 9

    def gen_all_tasks():
        for experiment in experiments:

            enzyme = experiment.normalized_enzyme_list

            dsl.logger.debug("experiment %s", experiment.experiment_name)

            for seed in ["s0", "s1", "s2", "s3"]:

                sn = experiment.species_sn

                entrap_db = Path(ms_prot_dir, f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta")
                entrap_db_fmi = Path(ms_prot_dir, f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi")
                spectra_file = Path(ms_mgf_dir, experiment.dataset_path)
                task_key = f"ms-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}"

                def t(k):
                    return ms_anaysis_task(
                        dsl,
                        k,
                        experiment,
                        entrap_db,
                        entrap_db_fmi,
                        spectra_file,
                        task_conf_func,
                        java_max_mem_in_gb=node_mem_in_gb - 5
                    )

                yield t(task_key)
                #if task_key == "ms-HS-TCGA_BRCA-TCGA_A2-A0SW_AO-A0JL_BH-A0BV_117C_W_BI_20131024_H-PM_f03.TnP-s1":
                #    for i in range(1, 8):
                #        yield t(f"CRASH_TEST_{i}_{task_key}")
                #else:
                #    yield t(task_key)

    all_tasks = list(gen_all_tasks())

    yield from all_tasks

    yield dsl.task(
        key="ms-array",
        task_conf=TaskConf(
            executer_type="slurm",
            extra_env=task_env,
        ).with_sbatch_options(
            account="def-xroucou",
            mem=f"20G",
            cpus_per_task="5",
            time="20:00:00"
            #extra_option_list=["--nodelist=cp41"]
        )
    ).slurm_array_parent(
        children_tasks=all_tasks
    )()

@DryPipe.python_call()
def convert_report(filtered_peptideshaker_report, converted_peptideshaker_report, searchgui_id_param, modFactory):

    import re
    import pandas as pd
    import pyteomics.auxiliary as aux

    def _cleanup_protein_ids(prot_ids):

        return [pid for pid in prot_ids.split(',')]

    def _is_decoy(value):
        return True if value==1 else False if value==0 else 'wtf'
    
    def get_uni_mod(id_params, modFactory):
        import json
        uni_mod = {}
        with open(id_params, 'r') as par:
            param = json.load(par)
            with open(modFactory, 'r') as fac:
                facto = json.load(fac)
                for mod, infos in param['searchParameters']['modificationParameters']['backUp'].items():
                    mod.replace('TMT 10-plex', 'TMT 6-plex')
                    uni_mod[infos['shortName']] = facto['modificationMap'][mod]['shortName']
        return uni_mod

    cols_tsv = ["spectrum_id","peptidoform", "score","protein_list","is_decoy", "charge", "sequence", "retention_time", "precursor_mz", "probabilistic_ptm_score"]
    cols_report = ["Spectrum Title", "Modified Sequence", "Confidence [%]", "Protein(s)", "Decoy", "Measured Charge", "Sequence", "RT", "m/z", "Probabilistic PTM score"] #@ take Confidence [%] as score according to Seb code
    cols_report_tsv = dict(zip(cols_report, cols_tsv))

    psm_attrs = pd.read_csv(filtered_peptideshaker_report, sep="\t")
    #@ select columns for tsv and rename
    df = psm_attrs[list(cols_report_tsv.keys())].rename(columns=cols_report_tsv)
    #@ correct formating and types
    df["spectrum_id"] = df["spectrum_id"].astype(str)  #apply(lambda x: re.search(r"\.(\d+)\.", x).group(1) )
    #df["spectrum_id"] = df["spectrum_id"].astype(int)
    df["score"] = df["score"].astype(float)
    df["protein_list"] = df["protein_list"].apply(_cleanup_protein_ids)
    df["is_decoy"] = df["is_decoy"].apply(_is_decoy)
    df["charge"] = df["charge"].str.strip("+").astype(int)
    df["retention_time"] = df["retention_time"].astype(float)
    df["precursor_mz"] = df["precursor_mz"].astype(float)
    #df["probabilistic_ptm_score"] = df["probabilistic_ptm_score"].astype(float)
 
    # replace breakets
    df["peptidoform"] = df["peptidoform"].str.replace(r'^NH2-', '', regex=True).str.replace(r'-COOH.*$', '', regex=True).str.replace(r'<([^<>]+)>', r'[\1]', regex=True)
    # rename n/c-term modifications

    #iTRAQ tag at N-terminus
    df["peptidoform"] = df["peptidoform"].str.replace(r'^iTRAQ-', '[iTRAQ]-', regex=True)

    #Tmp handeling of shortnames
    for osn, nsn in get_uni_mod(searchgui_id_param, modFactory).items():
        df["peptidoform"] = df["peptidoform"].str.replace(f'[{osn}]', f'[{nsn}]')
        df["peptidoform"] = df["peptidoform"].str.replace(fr'^{osn}-', f'[{nsn}]-', regex=True)
        df["peptidoform"] = df["peptidoform"].str.replace(fr'-{osn}$', f'-[{nsn}]', regex=True)
        
    # add charge
    df["peptidoform"] = df["peptidoform"] + "/" + df["charge"].astype(str)
    # calculate qval
    df = aux.target_decoy.qvalues(df,
                                key="score",
                                reverse=True,
                                is_decoy=(df.is_decoy),
                                q_label='qvalue',
                                formula=1,
                                full_output=True)
    # save
    df.to_csv(converted_peptideshaker_report, sep="\t", index = False)


if __name__ == '__main__':
    pass

