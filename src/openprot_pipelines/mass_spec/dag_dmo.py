import os

import logging
from pathlib import Path

from dry_pipe import TaskConf, DryPipe
from openprot_pipelines.mass_spec.ms2_rescore_config import make_m2r_config
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk

logger = logging.getLogger(__name__)


def ms_dmo_anaysis_task(dsl, task_key, experiment, prot_fasta, spectra_file, task_conf_func):
    copy_compomics_home_cmd = "cp -R $COMPOMICS_HOME $__scratch_dir"
    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name
    searchgui_jar_path = f'$__scratch_dir/{compomics_dir_name}/SearchGUI-4.3.15/SearchGUI-4.3.15.jar'
    peptideshaker_jar_path = f'$__scratch_dir/{compomics_dir_name}/PeptideShaker-3.0.11/PeptideShaker-3.0.11.jar'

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
        spectra_file=spectra_file,
        enzyme=searchgui_args['enzyme'],
        COMPOMICS_HOME=COMPOMICS_HOME,
        enzyme_list=experiment.enzyme_list,
        msgf_protocol=experiment.msgf_protocol,
        msgf_fragmentation=experiment.msgf_fragmentation
    ).outputs(
        searchgui_id_param=dsl.file('id_params.par'),
        #searchgui_out=dsl.file('searchgui_out.zip'),
        peptideshaker_out=dsl.file('peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt"),
        converted_peptideshaker_report=dsl.file("converted-pepshake.tsv"),
        filtered_peptideshaker_report=dsl.file("filtered-pepshake.tsv"),
        m2r_config_schema=dsl.file("config_schema.json"),
        m2r_config=dsl.file("m2r_config.json"),
        #m2r_proteins=dsl.file("m2r_proteins.txt"),
        #m2r_proteins_decoys=dsl.file("m2r_proteins_decoys.txt"),
        JAVA_USER_HOME=dsl.file("java_user_home")
    ).calls(
        # fix_old_ptmfactory - run once, skip here
        # unimod_to_ptmfactory - run once, skip here
        # unimod_to_ptm_table_full - run once, skip here
        # unimod_to_ptm_table
        ...
    ).calls(
        # get_dmo_params
        ...
    ).calls(
        # run_dmo_search
        ...
        # fix_pepxml
        ...
        # fix_term_ptm - check 186.11 PTM !
        ...
        # filt_massdiff_pepxml
        ...
        # filter_xs
        ...
    ).calls(
        # get_id_params
        ...
        # run_pepsh - get localisation score! fix sql fail!
        ...

    ).calls(
        # get_pepsh_report - filter out PSMs with metal PTM !
        ...
    ).calls(
        # report_to_tsv

    ).calls(
        # make_ms2r_config
        ...
    ).calls(
        # run_ms2r
        ...
    ).calls(
        # DELETE THIS
        """
        #!/bin/bash                    
        set -ex

        # sanity check: 
        ls $search_db

        mkdir -p $JAVA_USER_HOME                        

        echo "will analyze $spectra_file, with decoy $search_db"

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir
        {copy_compomics_home_cmd}

        local_spectra=$tmp_dir/local_spectra.mgf

        cp $spectra_file $local_spectra                

        module add java  

        java -Duser.home=$JAVA_USER_HOME -cp {searchgui_jar_path} eu.isas.searchgui.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0

        java -Duser.home=$JAVA_USER_HOME -cp {searchgui_jar_path} eu.isas.searchgui.cmd.IdentificationParametersCLI \\
            -fixed_mods {fixed_mods} \\
            -ptm_configuration $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json \\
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

        java -Duser.home=$JAVA_USER_HOME -Xmx27G -cp {searchgui_jar_path} eu.isas.searchgui.cmd.SearchCLI \\
            -spectrum_files $local_spectra \\
            -fasta_file $search_db \\
            -output_folder $__task_output_dir \\
            -id_params $searchgui_id_param \\
            -andromeda 0 \\
            -omssa 1 \\
            -xtandem 1 \\
            -msgf 1 \\
            -ms_amanda 0 \\
            -myrimatch 0 \\
            -comet {use_commet} \\
            -tide 0 \\
            -protein_fdr 1 \\
            -use_log_folder 0
    """.format(
        copy_compomics_home_cmd=copy_compomics_home_cmd,
        searchgui_jar_path=searchgui_jar_path,
        **searchgui_args
    )).calls(f"""
        #!/bin/bash
        set -ex

        {copy_compomics_home_cmd}

        echo "HOSTNAME: $HOSTNAME"

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
        local_spectra=$tmp_dir/local_spectra.mgf            

        if [ ! -f "$local_spectra" ]; then
            cp $spectra_file $local_spectra
        fi

        module add java

        java -Duser.home=$JAVA_USER_HOME -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0

        java -Duser.home=$JAVA_USER_HOME -Xmx27G -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
            -ptm_configuration $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json \\
            -reference $dataset_name \\
            -fasta_file $search_db \\
            -identification_files $searchgui_out \\
            -spectrum_files $local_spectra \\
            -out $__task_output_dir/peptideshaker_out.psdb \\
            -use_log_folder 0 \\
            -zip $peptideshaker_out

        echo "Sanity check PeptideShakerCLI with ls on outputs:  peptideshaker_out.psdb.zip and searchgui_out.zip"
        ls $__task_output_dir/searchgui_out.zip
        ls $__task_output_dir/peptideshaker_out.psdb.zip

        echo "peptideshaker done."
    """).calls(
        f"""                    
        #!/bin/bash
        set -ex

        module add java

        {copy_compomics_home_cmd}

        echo "HOSTNAME: $HOSTNAME"                        

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        

        java -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PathSettingsCLI -temp_folder $tmp_dir

        JAVA_USER_HOME=$__scratch_dir/compomics

        mkdir -p $JAVA_USER_HOME/.peptideshaker
        cp $__pipeline_code_dir/exportFactory.json $JAVA_USER_HOME/.peptideshaker

        java -Duser.home=$JAVA_USER_HOME -Xmx12G -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.ReportCLI \\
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

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
        local_spectra=$tmp_dir/local_spectra.mgf            

        if [ ! -f "$local_spectra" ]; then
            cp $spectra_file $local_spectra
        fi        

        ms2rescore -c $m2r_config \\
           -n 7 \\
           -t $__scratch_dir \\
           -l info \\
           -p $converted_peptideshaker_report \\
           -s $spectra_file \\
           -o $__task_output_dir/ms2out.tsv                                   
    """)()


def dag(dsl):
    import pandas as pd
    import pyteomics.auxiliary as aux

    ms_mgf_dir = os.environ['MS_MGF_DIR']
    ms_prot_dir = os.environ['MS_PROT_DBS']

    def task_conf_func(task_key):
        if os.environ.get('MS_NO_SLURM') == "True":
            return TaskConf.default()
        else:
            return TaskConf(
                executer_type="slurm",
            ).with_sbatch_options(
                account="def-xroucou"
            )

    pipeline_instance_dir = Path(dsl.pipeline_instance_dir())

    studies_chunk = StudiesWorkChunk.create_from_chunk_name(pipeline_instance_dir.name)

    studies_chunk.load_extra_filter_from_env_if_exists()

    experiments = studies_chunk.experiments_as_list()

    dsl.logger.info("%s experiments in %s", len(experiments), pipeline_instance_dir.name)

    def gen_all_tasks():
        for experiment in experiments:

            enzyme = experiment.normalized_enzyme_list

            dsl.logger.debug("experiment %s", experiment.experiment_name)

            for seed in ["s0", "s1", "s2", "s3"]:
                sn = experiment.species_sn

                entrap_db = Path(ms_prot_dir, f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta")
                spectra_file = Path(ms_mgf_dir, experiment.dataset_path)

                yield ms_dmo_anaysis_task(
                    dsl,
                    f"ms_dmo-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}",
                    experiment,
                    entrap_db,
                    spectra_file,
                    task_conf_func
                )

    all_tasks = list(gen_all_tasks())

    yield from all_tasks

    yield dsl.task(
        key="ms-dmo-array",
        task_conf=TaskConf(
            executer_type="slurm"
        ).with_sbatch_options(
            account="def-xroucou",
            mem="16G",
            cpu_per_task="8",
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
        return True if value == 1 else False if value == 0 else 'wtf'

    cols_tsv = ["spectrum_id", "peptidoform", "score", "protein_list", "is_decoy", "charge", "sequence",
                "retention_time", "precursor_mz"]
    cols_report = ["Spectrum Title", "Modified Sequence", "Confidence [%]", "Protein(s)", "Decoy", "Measured Charge",
                   "Sequence", "RT", "m/z"]  # @ take Confidence [%] as score according to Seb code
    cols_report_tsv = dict(zip(cols_report, cols_tsv))

    psm_attrs = pd.read_csv(filtered_peptideshaker_report, sep="\t")
    # @ select columns for tsv and rename
    df = psm_attrs[list(cols_report_tsv.keys())].rename(columns=cols_report_tsv)
    # @ correct formating and types
    df["spectrum_id"] = df["spectrum_id"].apply(lambda x: re.search(r"\.(\d+)\.", x).group(1))
    df["spectrum_id"] = df["spectrum_id"].astype(int)
    df["score"] = df["score"].astype(float)
    df["protein_list"] = df["protein_list"].apply(_cleanup_protein_ids)
    df["is_decoy"] = df["is_decoy"].apply(_is_decoy)
    df["charge"] = df["charge"].str.strip("+").astype(int)
    df["retention_time"] = df["retention_time"].astype(float)
    df["precursor_mz"] = df["precursor_mz"].astype(float)

    # replace breakets
    df["peptidoform"] = df["peptidoform"].str.replace(r'^NH2-', '', regex=True).str.replace(r'-COOH.*$', '',
                                                                                            regex=True).str.replace(
        r'<([^<>]+)>', r'[\1]', regex=True)
    # rename n/c-term modifications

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
    df.to_csv(converted_peptideshaker_report, sep="\t", index=False)


if __name__ == '__main__':
    pass

