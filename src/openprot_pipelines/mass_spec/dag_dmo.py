import os

import logging
import sqlite3
from pathlib import Path

from dry_pipe import TaskConf, DryPipe
from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.mass_spec import funcs
##from openprot_pipelines.mass_spec.ms2_rescore_config import make_m2r_config
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
from openprot_pipelines.task_confs import main_task_conf
from openprot_pipelines.utils import SqliteHelper, get_mandatory_path_var
from openprot_pipelines.mass_spec.dmo_src.dmo_args import gen_dmo_args_from_searchgui_args
from openprot_pipelines.mass_spec.dmo_src.dmo_search_utils import get_dmo_params

logger = logging.getLogger(__name__)



def analysis_task_key_func(dataset_identifier, experiment_name, prot_fasta_short_name, sn):
    return f"ms_analysis-{dataset_identifier}-{experiment_name}-{prot_fasta_short_name}.{sn}"


def ms_anaysis_task(dsl, task_key, experiment, prot_fasta, prot_fmi, spectra_file, task_conf_func, java_max_mem_in_gb):

    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name
    MSFRAGGER_JAR = os.environ['MSFRAGGER_JAR']
    ##search_gui_java_options = "$__scratch_dir/compomics-tools/SearchGUI-4.3.15/resources/conf/JavaOptions.txt"
    #pepshake_java_options = "$__scratch_dir/compomics-tools/SearchGUI-4.3.15/resources/conf/JavaOptions.txt"

    dataset_identifier = experiment.dataset_identifier
    experiment_name = experiment.experiment_name

    try:
        searchgui_args = gen_searchgui_args_from_samplesheet_row(experiment)
    except Exception as ex:
        msg = f"bad samplesheet line in study %s, experiment %s ", experiment.dataset_identifier, experiment.experiment_name
        logger.error(msg)
        raise ex
    
    # remap params from samplesheets to dmo-compatible
    # customised DMO modifications list, save it to table


    dmo_params_src =  Path(__file__).parent.joinpath("dmo_params")
    dmo_params_mods = dmo_params_src.joinpath("mods")
    mod_excl_def = dmo_params_mods.joinpath("default_unimod_exclude.yaml")
    mod_map = dmo_params_src.joinpath("maps").joinpath("mods_sample_sheet_to_unimodfactory.yaml")
    unimod_mininfo= dmo_params_mods.joinpath("unimod_mininfo.tsv")

    # ?
    # unimod_table=dsl.file('unimod_table.tsv')
    dmo_args = gen_dmo_args_from_searchgui_args(experiment, searchgui_args, mod_map, mod_excl_def, unimod_mininfo, unimod_table, prot_fasta)

    # list of custom params requiered to generate MSFragger params
    custom_params_list=['database_name', 'num_threads', 'output_format', 'decoy_prefix', 'fixmods_list', 'variable_mods_list', 'ms_type','enzyme_msfr']
    
    return dsl.task(
        key=task_key,
        task_conf=task_conf_func,
        is_slurm_array_child=True
    ).inputs(
        fp_workflow_file = "$__pipeline_code_dir/dmo_params/msfragger/Mass-Offset-CommonPTMs_FPv23_ptm1.workflow",
        msfrg_params_file = "$__pipeline_code_dir/dmo_params/msfragger/closed_fragger_MFv42.params",
        unimod_table=dsl.file('unimod_table.tsv'),
        openprot_params_map_file='$__pipeline_code_dir/dmo_params/maps/smaplesheet_openprot_param_map.yaml',
        custom_params={k:v for k,v in dmo_args.items() if k in custom_params_list},
        MSFRAGGER_JAR=MSFRAGGER_JAR,
        in_dataset_identifier=dataset_identifier,
        dataset_name=experiment_name,
        search_db=prot_fasta,
        search_fmi=prot_fmi,
        spectra_file=spectra_file,
        #enzyme=searchgui_args['enzyme'],
        COMPOMICS_HOME=COMPOMICS_HOME,
        enzyme_list=experiment.enzyme_list,
        msgf_protocol=experiment.msgf_protocol,
        msgf_fragmentation=experiment.msgf_fragmentation,
        java_big_mem_options=f"-Xmx{java_max_mem_in_gb}G",
        modFactory='$__pipeline_code_dir/dmo_params/mods/modificationFactory-5.0.42.json',
        compomics_dir_name=compomics_dir_name,
        ##sgui_name="SearchGUI-4.3.15",
        ##search_gui_java_options=search_gui_java_options,
        #pepshake_java_options=pepshake_java_options,
        ms2pip_model_dir="/scratch/maxl/ms2pip-models",
        ms2rescore_venv="/home/maxl/openprot-v3/ms-venv"
    ).outputs(
        msfrg_dmo_params_file=dsl.file('msfragger_dmo.params'),
        unimod_mininfo_custom=dsl.file('unimod_table.tsv'),
        searchgui_id_param=dsl.file('id_params.par'),
        ##searchgui_out=dsl.file('searchgui_out.zip'),
        peptideshaker_out=dsl.file('peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt"),
        converted_peptideshaker_report=dsl.file("converted-pepshake.tsv"),
        filtered_peptideshaker_report=dsl.file("filtered-pepshake.tsv"),
        m2r_config_schema=dsl.file("config_schema.json"),
        m2r_config=dsl.file("config_default.json"),
        ##m2r_proteins=dsl.file("m2r_proteins.txt"),
        ##m2r_proteins_decoys=dsl.file("m2r_proteins_decoys.txt")
    ).calls(
        get_dmo_params # output msfrg_dmo_params_file
    ).calls(
        """
        source $__pipeline_code_dir/ms-bash-helpers.sh                             

        copyFastaAndSpectra

        # replace path of global fasta to local fasta
        sed -i "s|^database_name *= *.*|database_name = $local_search_db|" "$msfrg_dmo_params_file"

        echo "Analyzing $local_spectra with $local_search_db"

        java -Xmx100G -jar $MSFRAGGER_JAR \
            "$msfrg_dmo_params_file" "$local_spectra"
        """
    ).calls("""
        #!/bin/bash                    
        set -exu                                         
        
        source $__pipeline_code_dir/ms-bash-helpers.sh                             

        prepareCompomicsTools
        copyFastaAndSpectra
            
        # MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        # mkdir -p $MOD_FACT_FOLDER
        
        # cp $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json $MOD_FACT_FOLDER                          

        java -Duser.home=$JAVA_USER_HOME -cp $searchgui_jar_path eu.isas.searchgui.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0
            # -ptm_configuration $MOD_FACT_FOLDER

        java -Duser.home=$JAVA_USER_HOME -cp $searchgui_jar_path eu.isas.searchgui.cmd.IdentificationParametersCLI \\
            -fixed_mods {fixed_mods} \\
            -digestion 2 \\
            -enzyme {enzyme} \\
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

        # -ptm_configuration $tmp_dir/
        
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
                
        # MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        # mkdir -p $MOD_FACT_FOLDER        
        # cp $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json $MOD_FACT_FOLDER
                
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0
        
        # -ptm_configuration $MOD_FACT_FOLDER \\
        
        local_searchgui_out=$tmp_dir/searchgui_out.zip
        cp $searchgui_out $local_searchgui_out
        
        # -ptm_configuration $MOD_FACT_FOLDER \\
    
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
            -reference $dataset_name \\
            -fasta_file $local_search_db \\
            -identification_files $local_searchgui_out \\
            -spectrum_files $local_spectra \\
            -out $__task_output_dir/peptideshaker_out.psdb \\
            -use_log_folder 0 \\
            -zip $peptideshaker_out

        echo "Sanity check PeptideShakerCLI with ls on outputs:  peptideshaker_out.psdb.zip and searchgui_out.zip"
        ls $__task_output_dir/searchgui_out.zip
        ls $__task_output_dir/peptideshaker_out.psdb.zip
        
        if [ ! -f "$search_fmi" ]; then
            echo "will save FMI $search_fmi"
            cp $tmp_dir/db.fmi $search_fmi
        fi
    
        echo "peptideshaker done."
    """).calls(
        """                    
        #!/bin/bash
        set -exu
        
        source $__pipeline_code_dir/ms-bash-helpers.sh
        
        prepareCompomicsTools
        export tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir                
            
        java -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI -temp_folder $tmp_dir
                
        JAVA_USER_HOME=$__scratch_dir/compomics
                
        mkdir -p $JAVA_USER_HOME/.peptideshaker
        cp $__pipeline_code_dir/exportFactory.json $JAVA_USER_HOME/.peptideshaker
            
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.ReportCLI \\
            -in $peptideshaker_out \\
            -out_reports $__task_output_dir \\
            -use_log_folder 0 \\
            -reports "0,13"
            
        # ensure a fail if $peptideshaker_report doesn't exist
        ls $peptideshaker_report
        
        awk 'NR==1 || /^[0-9]+\\t/' $peptideshaker_report > $filtered_peptideshaker_report
            
    """).calls(
        convert_report
    ).calls(
        make_m2r_config
    ).calls("""
        #!/bin/bash
        set -xe                
        
        module load StdEnv/2023
        module load gcc/12.3
        module load python/3.11
        module load scipy-stack/2026a
        module load arrow/23.0.1
        
        source $ms2rescore_venv/bin/activate

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
        local_spectra=$tmp_dir/local_spectra.mgf            
        
        if [ ! -f "$local_spectra" ]; then
            cp $spectra_file $local_spectra
        fi     
        
        export HOME=$__scratch_dir
        
        mkdir -p $HOME/.ms2pip
        
        cp $ms2pip_model_dir/* $HOME/.ms2pip/
        
        ms2rescore -c $m2r_config \\
           -n 7 \\
           -t tsv \\
           -l info \\
           -p $converted_peptideshaker_report \\
           -s $local_spectra \\
           -o $__task_output_dir/ms2out.tsv 
                          
    """)()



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

                yield ms_anaysis_task(
                    dsl,
                    f"ms-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}",
                    experiment,
                    entrap_db,
                    entrap_db_fmi,
                    spectra_file,
                    task_conf_func,
                    java_max_mem_in_gb=node_mem_in_gb - 5
                )

    all_tasks = list(gen_all_tasks())

    yield from all_tasks

    yield dsl.task(
        key="ms-array",
        task_conf=TaskConf(
            executer_type="slurm",
            extra_env=task_env,
        ).with_sbatch_options(
            account="def-xroucou",
            mem="16G",
            cpus_per_task="8",
            time="32:00:00",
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
                    print("=============================")
                    print(f"shortName: {infos['shortName']}")
                    print(f"{mod}: {mod}")
                    print(json.dumps(facto['modificationMap'], indent=2))
                    print("=============================")
                    mod.replace('TMT 10-plex', 'TMT 6-plex')
                    uni_mod[infos['shortName']] = facto['modificationMap'][mod]['shortName']
        return uni_mod

    cols_tsv = ["spectrum_id","peptidoform", "score","protein_list","is_decoy", "charge", "sequence", "retention_time", "precursor_mz"]
    cols_report = ["Spectrum Title", "Modified Sequence", "Confidence [%]", "Protein(s)", "Decoy", "Measured Charge", "Sequence", "RT", "m/z"] #@ take Confidence [%] as score according to Seb code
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

