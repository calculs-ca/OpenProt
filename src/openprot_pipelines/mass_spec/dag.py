import os

import logging
from pathlib import Path

from dry_pipe import TaskConf, DryPipe
from openprot_pipelines.mass_spec.convert_ms_report import convert_report
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
from openprot_pipelines.mass_spec.dmo_src.make_ms2r_config import make_ms2r_config

logger = logging.getLogger(__name__)

LOCAL_PROT_DBS = "/scratch/maxl/openprot-v3/prot-dbs"


def ms_anaysis_task(dsl, task_key, experiment, prot_fasta, prot_fmi, spectra_file, task_conf_func, java_max_mem_in_gb):

    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name        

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
        search_db=dsl.file(
            prot_fasta
        ).rsync(
            "ip40:/project/def-xroucou/openprot-v3/ms/entrap/", into=LOCAL_PROT_DBS
        ),
        search_fmi=dsl.file(
            prot_fmi
        ).rsync(
            "ip40:/project/def-xroucou/openprot-v3/ms/entrap/", into=LOCAL_PROT_DBS            
        ),
        spectra_file=dsl.file(
            spectra_file
        ).rsync("ip40:/home-vhost32/xroucou_group/no_backup/public_data/", into="mgfs"),
        enzyme=searchgui_args['enzyme'],
        COMPOMICS_HOME=COMPOMICS_HOME,
        enzyme_list=experiment.enzyme_list,
        msgf_protocol=experiment.msgf_protocol,
        msgf_fragmentation=experiment.msgf_fragmentation,        
        modFactory='$__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json',
        compomics_dir_name=compomics_dir_name,        
        config_schema_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_schema.json',
        config_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_default.json',
        LOCAL_UNIMOD_TABLE=os.environ['LOCAL_UNIMOD_TABLE'],
        IS_DMO="False",
        PEPSHAKER_THREADS=1
    ).outputs(
        searchgui_id_param=dsl.file('id_params.par'),
        searchgui_out=dsl.file('searchgui_out.zip'),        
        lean_peptideshaker_out=dsl.file('lean_peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt", tags=['keep']),
        certificate_of_analysis=dsl.file(f'{experiment_name}_Certificate_of_Analysis.txt', tags=['keep']),
        ms2_psms_out_tsv=dsl.file('ms2out.psms.tsv', tags=['keep', 'filtration-input']),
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
            -comet_batch_size 50000 \\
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

        echo "failure check, $searchgui_out should exist: "
        ls $searchgui_out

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
            -threads $PEPSHAKER_THREADS \\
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

        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER
        cp $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json $MOD_FACT_FOLDER

        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.ReportCLI \\
            -in $local_peptideshaker_out \\
            -out_reports $__task_output_dir \\
            -ptm_configuration $MOD_FACT_FOLDER \\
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
        
        # module load StdEnv/2023
        # module load gcc/12.3
        # module load python/3.11
        # module load scipy-stack/2026a
        # module load arrow/23.0.1        
        # module load percolator/3.8
        
        source $MS2_VENV/bin/activate

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
        local_spectra=$tmp_dir/local_spectra.mgf            
        
        if [ ! -f "$local_spectra" ]; then
            cp $spectra_file $local_spectra
        fi                     
        
        # mkdir -p $HOME/.ms2pip        
        # cp $ms2pip_model_dir/* $HOME/.ms2pip/
        # if [ -r "$ms2pip_model_dir" ] && [ -w "$HOME/.ms2pip" ]; then
        #    cp "$ms2pip_model_dir"/* "$HOME/.ms2pip/"
        # fi
        
        export HOME=/ms2-data
        export MPLCONFIGDIR=$__scratch_dir/mplconfdir
        export XDG_CACHE_HOME=$__scratch_dir/xdg_cache
            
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
                          
            
        echo "__scratch_dir usage:"
        du -sh $__scratch_dir

    """)()



def exclude_studies(exluded_studies_str):

    studies = {s.strip() for s in exluded_studies_str.split(",")}

    def f(key, state, step):
        #task_key = f"ms-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}"

        key_parts = key.split("-")
        if len(key_parts) < 3:
            return False
        
        study = key_parts[2]

        if study in studies:
            return False
        
        return True        
    
    return f



def dag_v3(dsl):
    
    ignored_keys = os.environ.get("MS_IGNORED_TASKS")

    if ignored_keys:
        with open(ignored_keys) as ita:
            ignored_keys = set([
                k.strip() 
                for k in ita.readlines()
            ])
    else:
        ignored_keys = set([])


    task_env = {
        "PYTHONPATH": os.environ['PYTHONPATH'],
        "OP_JAVA_TOOL_OPTIONS": os.environ["OP_JAVA_TOOL_OPTIONS"],
        "MS2_VENV": "/ms2-venv",
        "APPTAINER_BIND": os.environ["APPTAINER_BIND"]
    }

    sbatch_options=os.environ["SBATCH_OPTIONS"].split(" ")

    def task_conf_func(task_key):
        if os.environ.get('MS_NO_SLURM') == "True":
            return TaskConf.default().override(extra_env=task_env)
        else:
            return TaskConf(
                executer_type="slurm",                
                extra_env=task_env,
                python_bin="/ms2-venv/bin/python3",
                container=os.environ.get("MS_CONTAINER"),
                command_before_task="module add apptainer",                
                sbatch_options=sbatch_options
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

                entrap_db = f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta"
                entrap_db_fmi = f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi"
                spectra_file = experiment.dataset_path
                task_key = f"ms-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}"


                if task_key in ignored_keys:
                    continue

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
            sbatch_options=sbatch_options
        )
    ).slurm_array_parent(
        children_tasks=all_tasks
    )()


if __name__ == '__main__':
    pass

