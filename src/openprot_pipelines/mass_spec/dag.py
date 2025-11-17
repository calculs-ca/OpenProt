import os

import logging
import sqlite3
from os.path import join as opj

from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.mass_spec import funcs
from openprot_pipelines.mass_spec.ms2_rescore_config import make_m2r_config
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.task_confs import main_task_conf, create_slurm_ms_beluga_task_conf, create_slurm_ms_task_conf, \
    create_slurm_ms_task_conf_ip34, create_slurm_ms_task_conf_ip29, create_slurm_ms_task_conf_beluga, \
    create_slurm_ms_task_conf_mp2
from openprot_pipelines.utils import SqliteHelper, get_mandatory_path_var

logger = logging.getLogger(__name__)


copy_compomics_home_cmd = "cp -R $COMPOMICS_HOME $__scratch_dir"
searchgui_jar_path = '$__scratch_dir/compomics/SearchGUI-4.2.8/SearchGUI-4.2.8.jar'
peptideshaker_jar_path = '$__scratch_dir/compomics/PeptideShaker-2.2.23/PeptideShaker-2.2.23.jar'


def analysis_task_key_func(dataset_identifier, experiment_name, sn):
    return f"ms_analysis-{dataset_identifier}-{experiment_name}.{sn}"


def ms_anaysis_task(dsl, o, prot_fasta, COMPOMICS_HOME, MS_MGF_DIR):

    dataset_identifier = o["dataset_identifier"]
    species_sn = o["species_sn"]
    experiment_name = o["experiment_name"]

    task_key = analysis_task_key_func(dataset_identifier, experiment_name, species_sn)

    try:
        searchgui_args = gen_searchgui_args_from_samplesheet_row(dict(o))
    except Exception as ex:
        msg = f"bad samplesheet line in study %s, experiment %s ", o["dataset_identifier"], o["experiment_name"]
        logger.error(msg)
        raise ex

    spectra_file = opj(MS_MGF_DIR, o["dataset_path"])
    """
export MS_HOURS=16
export MS_CPUS=8
export MS_MEM=15        
    
    """
    task_conf = create_slurm_ms_task_conf_beluga(hours="$MS_HOURS", cpu="$MS_CPUS", mem="${MS_MEM}")

    return dsl.task(
        key=task_key,
        task_conf=task_conf
    ).consumes(
        in_dataset_identifier=dsl.val(dataset_identifier),
        dataset_name=dsl.val(experiment_name),
        search_db=prot_fasta,
        spectra_file=dsl.val(spectra_file),
        enzyme=dsl.val(searchgui_args['enzyme']),
        COMPOMICS_HOME=dsl.val(COMPOMICS_HOME),
        enzyme_list=dsl.val(o['enzyme_list']),
        msgf_protocol=dsl.val(o['msgf_protocol']),
        msgf_fragmentation=dsl.val(o['msgf_fragmentation'])
    ).produces(
        searchgui_id_param=dsl.file('id_params.par'),
        searchgui_out=dsl.file('searchgui_out.zip'),
        peptideshaker_out=dsl.file('peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt"),
        m2r_config_schema=dsl.file("config_schema.json"),
        m2r_config=dsl.file("m2r_config.json"),
        m2r_proteins=dsl.file("m2r_proteins.txt"),
        m2r_proteins_decoys=dsl.file("m2r_proteins_decoys.txt"),
        JAVA_USER_HOME=dsl.file("java_user_home")
    ).calls("""
        #!/bin/bash                    
        set -exv
        
        mkdir -p $JAVA_USER_HOME

        {copy_compomics_home_cmd}
        
        echo "HOSTNAME: $HOSTNAME"

        echo "will analyze $spectra_file, with decoy $search_db"

        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir    
        
        local_spectra=$tmp_dir/local_spectra.mgf
        cp $spectra_file $local_spectra  

        java -Duser.home=$JAVA_USER_HOME -cp {searchgui_jar_path} eu.isas.searchgui.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0

        java -Duser.home=$JAVA_USER_HOME -cp {searchgui_jar_path} eu.isas.searchgui.cmd.IdentificationParametersCLI \\
            -fixed_mods {fixed_mods} \\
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
        set -exv
    
        {copy_compomics_home_cmd}
        
        echo "HOSTNAME: $HOSTNAME"
    
        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir
        
        local_spectra=$tmp_dir/local_spectra.mgf
        cp $spectra_file $local_spectra    
        
        java -Duser.home=$JAVA_USER_HOME -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0
    
        java -Duser.home=$JAVA_USER_HOME -Xmx27G -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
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
                
        {copy_compomics_home_cmd}
        
        echo "HOSTNAME: $HOSTNAME"                        
                
        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
            
        java -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PathSettingsCLI -temp_folder $tmp_dir
                
        JAVA_USER_HOME=$__scratch_dir/compomics
                
        mkdir -p $JAVA_USER_HOME/.peptideshaker
        cp $__pipeline_code_dir/python-lib/openprot_pipeline/mass_spec/exportFactory.json $JAVA_USER_HOME/.peptideshaker
            
        java -Duser.home=$JAVA_USER_HOME -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.ReportCLI \\
            -in $peptideshaker_out \\
            -out_reports $__task_output_dir \\
            -use_log_folder 0 \\
            -reports "0,13"
            
        # ensure a fail if $peptideshaker_report doesn't exist
        ls $peptideshaker_report
            
    """).calls(
        make_m2r_config
    ).calls("""
        #!/bin/bash
        set -xe        
            ms2rescore \\
           -c $m2r_config \\
           -n 7 \\
           -t $__scratch_dir \\
           -l info \\
           $peptideshaker_report
    """)()



def dag_gen(dsl, prot_fastas_by_sn):

    #n_experiment_to_run = len(set_of_experiment_to_run)

    #logger.debug("%s experiments to run", n_experiment_to_run)

    #if n_experiment_to_run == 0:
    #    logger.warning("warning, no experiments to run")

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
            ls -al {searchgui_jar_path}
            
            tmp_fasta=$__scratch_dir/tmp.fasta
            cp $prot_fasta $tmp_fasta 
            
            java -Xmx1G -cp {searchgui_jar_path} \\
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


def dump_pg_and_ms_tasks(file_list):

    pg_dir = os.environ["pg_pipeline_instance_dir"]

    with open(file_list, "w") as f:

        def dump(g):
            def dump2(p):
                for o in glob.glob(p):
                    f.write(f"{os.path.relpath(o, '/openprot-pipelines')}\n")

            dump2(os.path.join(pg_dir, ".drypipe", g))
            dump2(os.path.join(pg_dir, "output", g))

        dump(os.path.join("pg_gen-prot-fasta-for-species.*", "output_vars"))
        dump(os.path.join("pg_gen-prot-fasta-for-species.*", "state.*"))
        dump(os.path.join("pg_gen-prot-fasta-for-species.*", "task-conf.json"))
        dump(os.path.join("pg_gen-prot-fasta-for-species.*", "*.fasta"))
        #dump(os.path.join("pg_gen-protein-seq-db.all", "*.db"))


def prepare_rsync_list_for_remote_site():
    db = "/openprot-pipelines/ms/output/ms_digest-samplesheets.all/ms-studies-meta-data.db"
    sn = "HS"
    file_list = "/openprot-pipelines/ms/mgfs-to-upload.txt"
    remote_path = "/scratch/maxl/mgfs"

    dump_mgf_rsync_list(db, sn, file_list)

    rsync_cmd = f"rsync --progress -az --partial --files-from={file_list} " + \
                f"$MS_MGF_DIR/ maxl@cedar.computecanada.ca:{remote_path}"

    print(rsync_cmd)

def prepare_rsync_fastas():

    file_list = "/openprot-pipelines/ms/fastas-to-upload.txt"
    dump_pg_and_ms_tasks(file_list)

    rsync_cmd = f"rsync --progress -az --partial --files-from={file_list} " + \
                f"/openprot-pipelines/ maxl@cedar.computecanada.ca:/scratch/maxl"

    print(rsync_cmd)


def go():

    p = "/nfs3_ib/ip32-ib/home/xroucou_group/no_backup/public_data/PXD004352/mgf"

    for f in glob.glob(f"{p}/*.mgf"):
        f2 = f.replace(")", "").replace("(", "")
        os.rename(f, f2)


if __name__ == '__main__':
    prepare_rsync_list_for_remote_site()

    import glob
    #prepare_rsync_fastas()

