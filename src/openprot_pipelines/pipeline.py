import os
from itertools import groupby

from dry_pipe import DryPipe
from openprot_pipelines.download_inputs.transcriptomes import download_refseq_and_ensembl_inputs
from openprot_pipelines.download_inputs.uniprot import uniprot_download_dag

from openprot_pipelines.proteome_generation.dag import gen_dag as proteome_generation_dag
from openprot_pipelines.conservation.dag import dag_gen as conservation_dag
from openprot_pipelines.riboseq.dag import dag_gen as riboseq_dag
from openprot_pipelines.domain_prediction.dag import dag_gen as domain_prediction_dag
from openprot_pipelines.mass_spec.dag import dag_gen as mass_spec_dag
from openprot_pipelines.release_files_generation.dag import dag_gen as rf_dag
from openprot_pipelines.task_confs import main_task_conf, create_riboseq_slurm_task_conf, \
    riboseq_local_task_conf, validate_container_binds
from openprot_pipelines.ui_generation.dag import gen_dag as ui_dag


def load_pg_pipeline_instance():
    return DryPipe.load_pipeline(os.environ["pg_pipeline_instance_dir"])


def species_grouper(task_key):
    parts = task_key.split(".")
    return parts[1][:2]


def _create_pipeline(gen_func, remote_task_confs=None, task_groupers=None):

    if task_groupers is None:
        task_groupers = {
            "by_species": species_grouper
        }

    print(f"task_grouper: {task_groupers.keys()}")

    return DryPipe.create_pipeline(
        gen_func,
        pipeline_code_dir=os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
        task_groupers=task_groupers,
        #containers_dir=os.environ["CONTAINERS_DIR"],
        remote_task_confs=remote_task_confs
    )


def pg():
    return _create_pipeline(proteome_generation_dag)


def di():
    return _create_pipeline(uniprot_download_dag)

def di2():
    return _create_pipeline(download_refseq_and_ensembl_inputs)

def co():

    #validate_container_binds(main_task_conf)

    return _create_pipeline(conservation_dag)


def dp():

    #validate_container_binds(main_task_conf)
    #validate_container_binds(create_interpro_slurm_task_conf(0, 0, 0))

    return _create_pipeline(domain_prediction_dag)

def ms():

    # NOUVEAU MS2 Rescore:
    # ms/.drypipe/ms_analysis-BioPlex_2-b11232.HS/state.failed.4
    # tail -2 ms/.drypipe/ms_analysis-BioPlex_2-b11232.HS/err.log
    # ++ echo 'not yet implemented' '!'
    # ++ exit 1

    from openprot_pipelines.mass_spec.dag import logger

    #pg_pipeline_instance = load_pg_pipeline_instance()

    pipeline_instance_dir = os.environ["DRYPIPE_INSTANCE_DIR"]

    #phase = int(os.environ['MS_PHASE'])

    #validate_container_binds(create_slurm_ms_beluga_task_conf(hours=0, cpu=0, mem=0))

    # exemple lorsque $DRYPIPE_INSTANCE_DIR=/scratch/maxl/ms :
    # ls -1Sh /scratch/maxl/mgfs/BioPlex_2/mgf/*.mgf | tail -1016 | xargs -Ix basename x .mgf > /scratch/maxl/ms/list-of-experiments-to-run.txt

    #experiments_to_run = os.path.join(pipeline_instance_dir, "list-of-experiments-to-run.txt")

    #if os.path.exists(experiments_to_run):
    #    with open(experiments_to_run) as _f:
    #        set_of_experiment_to_run = {e.strip() for e in _f.readlines()}

    #    logger.info("%s experiments found in %s", len(set_of_experiment_to_run), experiments_to_run)
    #else:
    #    set_of_experiment_to_run = {}
    #    logger.warning("%s not found, will not run any experiments", experiments_to_run)

    #dont_run_task_keys = set()

    #with open(os.path.join(os.environ["DRYPIPE_INSTANCE_DIR"], "ms-phase-1-keys")) as drtk:
    #    for line in drtk:
    #        line = line.strip()
    #        if line != "":
    #            dont_run_task_keys.add(line)

    #prot_fastas_by_sn = {
    #    t.inputs.species_sn: str(t.outputs.protein_fasta)
    #    for t in pg_pipeline_instance.query("pg_gen-prot-fasta-for-species.*").tasks
    #}
    prot_fastas_by_sn = {}

    def by_studies_grouper(task_key):

        # ex: 'ms_analysis-BioPlex_2-b8654'
        #      ms_analysis-BioPlex_2-b10010
        # --> 'BioPlex_2'
        if task_key.startswith("ms_analysis"):
            return task_key.split("-")[1]
        else:
            return task_key.split(".")[-1]

    return _create_pipeline(
        lambda dsl: mass_spec_dag(
            dsl,
            prot_fastas_by_sn
        ),
        task_groupers={
            "by_studies": by_studies_grouper
        }
    )


def ui():

    pg_pipeline_instance = load_pg_pipeline_instance()

    g_t_tt_db_by_sn = {
        t.inputs.species_sn: os.fspath(t.outputs.g_t_tt_db)
        for t in pg_pipeline_instance.query("pg_gen-g-t-tt-db.*").tasks
    }

    return _create_pipeline(
        lambda dsl: ui_dag(
            dsl,
            g_t_tt_db_by_sn
        )
    )

def rf():
    return _create_pipeline(rf_dag)


def rs():
    print("## testing bing path for rs slurm task ##")
    t = create_riboseq_slurm_task_conf(0,0,0)
    validate_container_binds(t)

    print("## testing bing path for rs local task ##")
    t = riboseq_local_task_conf()
    validate_container_binds(t)

    return _create_pipeline(riboseq_dag)


#if __name__ == '__main__':
#    rf()
