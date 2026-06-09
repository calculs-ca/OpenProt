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
from openprot_pipelines.mass_spec.dmo_src.dmo_utils import get_max_abs_offset , filter_deeplc_unsupported_mods
from openprot_pipelines.mass_spec.dmo_src.make_ms2r_config import make_ms2r_config

logger = logging.getLogger(__name__)



def analysis_task_key_func(dataset_identifier, experiment_name, prot_fasta_short_name, sn):
    return f"ms_analysis-{dataset_identifier}-{experiment_name}-{prot_fasta_short_name}.{sn}"


def ms_anaysis_task(dsl, task_key, experiment, prot_fasta, prot_fmi, spectra_file, task_conf_func, java_max_mem_in_gb):

    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name
    #MSFRAGGER_JAR = os.environ['MSFRAGGER_JAR']
    MSFRAGGER_HOME = os.environ['MSFRAGGER_HOME']
    msfragger_dir_name = Path(MSFRAGGER_HOME).name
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

    dmo_args = gen_dmo_args_from_searchgui_args(experiment, searchgui_args, mod_map, mod_excl_def, unimod_mininfo, prot_fasta)

    max_abs_offset=get_max_abs_offset(unimod_mininfo)

    # Omit files that requier splits!
    # decide on number of splits
    #if len(dmo_args['fixmods_list'])<=1 and len(dmo_args['variable_mods_list'])<=2:
    #    split_n = 1
    #else:
    #    split_n = 2    

    MSFRAGGER_MEM='85'

    return dsl.task(
        key=task_key,
        task_conf=task_conf_func,
        is_slurm_array_child=True
    ).inputs(
        #split_n = split_n,
        unimod_mininfo = unimod_mininfo,
        dmo_args_var_dmo = dmo_args['var_dmo'],
        fp_workflow_file = "$__pipeline_code_dir/dmo_params/msfragger/Mass-Offset-CommonPTMs_FPv23_ptm1.workflow",
        msfrg_params_file = "$__pipeline_code_dir/dmo_params/msfragger/closed_fragger_MFv42.params",
        openprot_params_map_file='$__pipeline_code_dir/dmo_params/maps/smaplesheet_openprot_param_map.yaml',
        database_name = dmo_args['database_name'],
        num_threads = dmo_args['num_threads'],
        output_format = dmo_args['output_format'],
        decoy_prefix = dmo_args['decoy_prefix'],
        fixmods_list = ', '.join(dmo_args['fixmods_list']),
        variable_mods_list = ', '.join(dmo_args['variable_mods_list']),
        ms_type = dmo_args['ms_type'],
        enzyme_msfr = dmo_args['enzyme_msfr'],
        MSFRAGGER_HOME = MSFRAGGER_HOME,
        msfragger_dir_name = msfragger_dir_name,
        MSFRAGGER_MEM = MSFRAGGER_MEM,
        max_abs_offset=max_abs_offset,
        in_dataset_identifier=dataset_identifier,
        dataset_name=experiment_name,
        search_db=prot_fasta,
        search_fmi=prot_fmi,
        spectra_file=spectra_file,
        COMPOMICS_HOME=COMPOMICS_HOME,
        config_schema_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_schema.json',
        config_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_default.json',
        enzyme_list=experiment.enzyme_list,
        msgf_protocol=experiment.msgf_protocol,
        msgf_fragmentation=experiment.msgf_fragmentation,
        modFactory='$__pipeline_code_dir/dmo_params/mods/modificationFactory-5.0.42.json',
        compomics_dir_name=compomics_dir_name,
        ms2pip_model_dir="/scratch/maxl/ms2pip-models",
        ms2rescore_venv=os.environ['MS2_VENV'],
        LOCAL_UNIMOD_TABLE=os.environ['LOCAL_UNIMOD_TABLE']
    ).outputs(
        unimod_table=dsl.file('unimod_table.tsv'),
        msfrg_dmo_params_file=dsl.file('msfragger_dmo.params'),
        pepxml=dsl.file('local_spectra.pepXML'),
        pepxml_fixed=dsl.file('local_spectra_fixed.pep.xml'),
        pepxml_fixed_ptm=dsl.file('local_spectra_fixed_ptm.pep.xml'),
        filtered_pepxml=dsl.file('local_spectra_fixed_fmd.pep.xml'),
        final_pepxml=dsl.file('local_spectra_fixed_filtx.pep.xml'),
        peptideshaker_id_param=dsl.file('id_params.par'),
        lean_peptideshaker_out=dsl.file('lean_peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt"),
        converted_peptideshaker_report=dsl.file("converted-pepshake.tsv"),
        filtered_peptideshaker_report=dsl.file("filtered-pepshake.tsv"),
        m2r_config_schema=dsl.file("config_schema.json"),
        m2r_config=dsl.file("config_default.json")
    ).calls(
        get_dmo_params # output msfrg_dmo_params_file
    ).calls(
        """
        #!/bin/bash                    
        set -exu

        echo "Init DMO search variables"
        date

        echo "$USER"
        ls -al $__pipeline_code_dir/ms-bash-helpers.sh
        id 
        source $__pipeline_code_dir/ms-bash-helpers.sh                             

        copyFastaAndSpectra
        prepareMsfraggerTools

        echo "Replace path of global fasta to local fasta"
        date
        sed -i "s|^database_name *= *.*|database_name = $local_search_db|" "$msfrg_dmo_params_file"

        echo "Analyzing $local_spectra with $local_search_db"
        date


        java -Xmx${MSFRAGGER_MEM}G -jar $msfragger_jar_path "$msfrg_dmo_params_file" "$local_spectra"

        # src/openprot_pipelines/mass_spec/msfragger_split is copied from FragPipe-23.0/tools
        # I am not sure if msfragger params will work. fragpipe params may be needed
        

        #python $__pipeline_code_dir/msfragger_split/msfragger_pep_split.py $split_n "java -jar -Dfile.encoding=UTF-8 -Xmx${MSFRAGGER_MEM}G" $MSFRAGGER_JAR $msfrg_dmo_params_file $local_spectra
        #python $msfragger_py_path $split_n "java -jar -Dfile.encoding=UTF-8 -Xmx${MSFRAGGER_MEM}G" $msfragger_jar_path $msfrg_dmo_params_file $local_spectra

        local_pepxml=$__scratch_dir/tmp/local_spectra.pepXML

        echo "Copy pepXML to destination dir"
        date
        cp $local_pepxml $pepxml

        echo "Sanity check for MSFragger step"
        date
        ls $pepxml

        echo "Copy essential files to the __task_output_dir: parameters, pepxml"
        date

        #cp $msfrg_dmo_params_file $__task_output_dir/
        #cp $pepxml $__task_output_dir/

        """
    ).calls(
        """
        #!/bin/bash                    
        set -exu

        source $__pipeline_code_dir/ms-bash-helpers.sh

        copyOriginalPepXML

        echo "Remove spectrumNativeID from pepXML and rename into .pep.xml"
        date

        cp $local_pepxml $pepxml_fixed
        sed -E -i 's/[[:space:]]*spectrumNativeID="[^"]*"//g' $pepxml_fixed

        echo "Correct .pep.xml for terminal PTMs notation, non-dmo massdiff and X-containing peptides"
        date

        #module load scipy-stack/2026a
        # tmp, delte this!
        # ad missing packages
        #python3 -m venv venv
        #. ./venv/bin/activate
        #pip install pyteomics lxml pandas

        python $__pipeline_code_dir/dmo_src/correct_pepxml_pipeline.py \\
            --pepxml-fixed $pepxml_fixed \\
            --pepxml-fixed-ptm $pepxml_fixed_ptm \\
            --filtered-pepxml $filtered_pepxml \\
            --final-pepxml $final_pepxml \\
            --unimod-table $unimod_mininfo

        echo "Sanity check for pepXML correction step"
        date
        ls $pepxml_fixed_ptm
        ls $filtered_pepxml
        ls $final_pepxml

        #echo "Stop dag"
        #ls psm.tsv

        #echo "Copy essential files to the __task_output_dir: final pepxml"
        #date

        #cp $final_pepxml $__task_output_dir/
        """
    ).calls("""
        #!/bin/bash                    
        set -exu         

        echo "Configure PeptideShaker run workspace"  
        date                              
        
        source $__pipeline_code_dir/ms-bash-helpers.sh                             

        prepareCompomicsToolsDMO
        copyFastaAndSpectra
        copyFixedPepXML
            
        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER
        cp $modFactory $MOD_FACT_FOLDER                          

        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0 \\
            -ptm_configuration $MOD_FACT_FOLDER

        echo "Create id_params.par"
        date

        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.IdentificationParametersCLI \\
            -fixed_mods '{fixed_mods_maped}' \\
            -max_charge {max_charge} \\
            -variable_mods '{var_dmo}' \\
            -enzyme '{enzyme}' \\
            -enzyme '{enzyme}' \\
            -frag_tol {frag_tol} \\
            -frag_ppm {frag_ppm} \\
            -prec_tol {prec_tol} \\
            -prec_ppm {prec_ppm} \\
            -out $peptideshaker_id_param \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -use_log_folder 0 \\
            -fasta_decoy_tag "_REVERSED" \\
            -import_precursor_mz $max_abs_offset \\
            -import_precursor_mz_ppm 0 \\
            -useGeneMapping 0 \\
            -updateGeneMapping 0 
        
        echo "Run PeptideShakerCLI"
        date

        java -Duser.home="$JAVA_USER_HOME" -Xss1G -Xms16G -Xmx32G -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
            -project_type 0 \\
            -id_params $peptideshaker_id_param \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -reference $dataset_name \\
            -fasta_file $local_search_db \\
            -identification_files "$local_pepxml" \\
            -spectrum_files "$local_spectra" \\
            -out $__task_output_dir/peptideshaker_out.psdb \\
            -use_log_folder 0 \\
            -zip local_peptideshaker_out \\
            -useGeneMapping 0         

        date

        echo "sanity check: " 
        ls $local_peptideshaker_out

        # will create $lean_peptideshaker_out, by removing db.fasta and db.fmi from $local_peptideshaker_out
        trimPepShakeZip

        echo "created trimmed pepshake output: $lean_peptideshaker_out"
        ls $lean_peptideshaker_out

    
        echo "peptideshaker done."
        date

    """.format(
        **dmo_args
        )
    ).calls(
        """                    
        #!/bin/bash
        set -exu
        
        source $__pipeline_code_dir/ms-bash-helpers.sh
        
        prepareCompomicsToolsDMO
        export tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir                

        # will recreate $local_peptideshaker_out, by adding db.fasta and fmi.fasta to lean_peptideshaker_out :
        # unless $local_peptideshaker_out already exists (the normal case, when no crash between this and the previous step)
        fixPepShakeZip

            
        java -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI -temp_folder $tmp_dir
                
        JAVA_USER_HOME=$__scratch_dir/compomics
                
        mkdir -p $JAVA_USER_HOME/.peptideshaker
        cp $__pipeline_code_dir/exportFactory.json $JAVA_USER_HOME/.peptideshaker

        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER
        cp $modFactory $MOD_FACT_FOLDER  
            
        java -Duser.home=$JAVA_USER_HOME  -Xss1G -Xms16G -Xmx32G -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.ReportCLI \\
            -in $local_peptideshaker_out \\
            -out_reports $__task_output_dir \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -use_log_folder 0 \\
            -reports "0,13"
            
        echo "ensure a fail if $peptideshaker_report doesn't exist"
        date
        ls $peptideshaker_report
        
        echo "Extract PSM rows from PeptideShaker report"
        date
        awk 'NR==1 || /^[0-9]+\\t/' $peptideshaker_report > $filtered_peptideshaker_report
            
    """).calls(
        convert_report
    ).calls(
        remove_metal_mods_ids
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
        
        if [ -r "$ms2pip_model_dir" ] && [ -w "$HOME/.ms2pip" ]; then
            cp "$ms2pip_model_dir"/* "$HOME/.ms2pip/"
        fi
            
        echo "Run MS2Rescore"
        date
        
        ms2rescore \\
            -c $m2r_config \\
            -n 7 \\
            -t tsv \\
            -l debug \\
            --disable-update-check \\
            -p $converted_peptideshaker_report \\
            -s $local_spectra \\
            -o $__task_output_dir/ms2out 

        echo "Sanity check of MS2Rescore and Percolator"
        date
        ls $__task_output_dir/ms2out.psms.tsv
        ls $__task_output_dir/*percolator*
                          
    """)()

def has_too_many_mods(experiment):
    return (len(experiment.fixmods_list.split(", "))>1 and len(experiment.variable_mods_list.split(", "))>2)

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
            # skip samples with too many modifications to avoid MSFragger crush
            if True:
                if has_too_many_mods(experiment):
                    dsl.logger.debug(f'Skip {experiment.dataset_identifier} due to many modifications.')
                    continue
        for experiment in experiments:            
            if has_too_many_mods(experiment):
                dsl.logger.debug(f'Skip {experiment.dataset_identifier} due to many modifications.')
                continue

            enzyme = experiment.normalized_enzyme_list

            dsl.logger.debug("experiment %s", experiment.experiment_name)

            for seed in ["s0", "s1", "s2", "s3"]:

                sn = experiment.species_sn

                entrap_db = Path(ms_prot_dir, f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta")
                entrap_db_fmi = Path(ms_prot_dir, f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi")
                spectra_file = Path(ms_mgf_dir, experiment.dataset_path)

                yield ms_anaysis_task(
                    dsl,
                    f"msdmo-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}",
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
        key="msdmo-array",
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
def convert_report(filtered_peptideshaker_report, converted_peptideshaker_report):

    import re
    import pandas as pd
    import pyteomics.auxiliary as aux

    def _cleanup_protein_ids(prot_ids):

        return [pid for pid in prot_ids.split(',')]

    def _is_decoy(value):
        return True if value==1 else False if value==0 else 'wtf'
    
    def _replace_term(mod_seq):
        parts = mod_seq.split('-')

        nterm = None
        cterm = None

        # detect N-term
        if len(parts) > 1 and parts[0].startswith("U"):
            nterm = parts.pop(0)

        # detect C-term
        if len(parts) > 1 and parts[-1].startswith("U"):
            cterm = parts.pop(-1)

        core = "-".join(parts)

        result = []

        if nterm:
            result.append(f"[{nterm}]-")

        result.append(core)

        if cterm:
            result.append(f"-[{cterm}]")

        return "".join(result)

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
    # select most likely match header
    #df["protein_list"] = df.apply(lambda x: _get_true_header(x['protein_list'], x['sequence']), axis=1)
    df["is_decoy"] = df["is_decoy"].apply(_is_decoy)
    df["charge"] = df["charge"].str.strip("+").astype(int)
    df["retention_time"] = df["retention_time"].astype(float)
    df["precursor_mz"] = df["precursor_mz"].astype(float)
    #df["probabilistic_ptm_score"] = df["probabilistic_ptm_score"].astype(float)
 
    # replace breakets
    df["peptidoform"] = df["peptidoform"].str.replace(r'^NH2-', '', regex=True).str.replace(r'-COOH.*$', '', regex=True).str.replace(r'<([^<>]+)>', r'[\1]', regex=True)
    # rename n/c-term modifications
    df["peptidoform"] = df["peptidoform"].apply(lambda x: _replace_term(x) if "-" in x else x)
        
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

@DryPipe.python_call()
def remove_metal_mods_ids(converted_peptideshaker_report, modFactory):
    import pandas as pd

    unsupported_mods=filter_deeplc_unsupported_mods(modFactory)

    df = pd.read_csv(converted_peptideshaker_report, sep="\t")

    df["ptm_unsupported_deeplc"] = df["peptidoform"].apply(
        lambda x: any(f'[{s}]' in x for s in unsupported_mods.values())
    )
    # WHRE CAN I SAVE THIS INFO
    stats = round(((df["ptm_unsupported_deeplc"].value_counts()[True] / len(df)) * 100), 2)
    print(f'{stats} % PSMs filtered out due to unsupported atoms by DeepLC in modifications from {converted_peptideshaker_report}.')
    # Count psms per each ptm?

    df[~df["ptm_unsupported_deeplc"]].to_csv(converted_peptideshaker_report, sep="\t", index=False)

if __name__ == '__main__':
    pass


