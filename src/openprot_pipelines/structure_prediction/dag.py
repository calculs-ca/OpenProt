import os
from pathlib import Path

from dry_pipe import TaskConf, DryPipe

from openprot_pipelines.structure_prediction import funcs
from openprot_pipelines.utils import mandatory_env_var


def create_slurm_task_conf(hours, cpu, mem):
    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G",
            f"--cpus-per-task={cpu}"
        ],
        python_bin=f"/project/def-xroucou/openprot-v3/code/sp-venv/bin/python",
        extra_env={
            "APPTAINER_BIND": "/project/def-xroucou/openprot-v3",
            "PYTHONPATH": "/project/def-xroucou/openprot-v3/code/OpenProt/src",
            "DRYPIPE_TASK_DEBUG": "True"
        }
    )



def dag_gen(dsl):

    protein_sequences_db = mandatory_env_var("ALL_PROTEINS_DB")

    existing_structures_db = mandatory_env_var("EXISTING_STRUCTURES_DB")

    proteins_per_batch = int(mandatory_env_var("PROTEINS_PER_BATCH"))

    prepare_batches = dsl.task(
        key="sp_prepare-protein-batches"
    ).inputs(
        protein_sequences_db=protein_sequences_db,
        proteins_per_batch=proteins_per_batch,
        existing_structures_db=existing_structures_db,
        group_lengths="100,1000,3000,5000"
    ).calls(
        funcs.prepare_protein_batches
    )()

    yield prepare_batches

    for _ in dsl.query_all_or_nothing("sp_prepare-protein-batches"):

        array_conf = create_slurm_task_conf(hours=20, cpu=24, mem=31)

        for batch_0_i in Path(dsl.pipeline_instance_dir(), "output", "sp_prepare-protein-batches").glob("batch_*.fasta"):

            # ex: bash_0_3
            batch_base_name = batch_0_i.name.split(".")[0]
            group, chunk = batch_base_name[6:].split("-")

            sp_prepare_batch = dsl.task(
                key=f"sp_prepare_{group}_{chunk}",
                task_conf=TaskConf.default(array_conf.extra_env),
                is_slurm_array_child=True
            ).inputs(
                group=int(group),
                chunk=int(chunk)
            ).outputs(
                a_file=dsl.file("a_file")
            ).calls("""
            #!/usr/bin/env bash                
            set -ex                
            
            module load StdEnv/2023 hmmer/3.4 rdkit/2024.03.5 python/3.12
            
            virtualenv --no-download $SLURM_TMPDIR/env
            source $SLURM_TMPDIR/env/bin/activate
            pip install --no-index --upgrade pip
            pip install --no-index --requirement {input.requirements}
            build_data
            
            export XLA_FLAGS="--xla_gpu_enable_triton_gemm=false"
            mkdir -p $SLURM_TMPDIR/af_data
            
            python run_alphafold.py \
            --db_dir={params.db_dir} \
            --json_path={input.json_input} \
            --output_dir=$SLURM_TMPDIR/af_data \
            --jax_compilation_cache_dir={params.cache_dir} \
            --nhmmer_n_cpu={resources.cpus_per_task} \
            --jackhmmer_n_cpu={resources.cpus_per_task} \
            --norun_inference
            
            mkdir -p {output.data_dir}
            cp -v $SLURM_TMPDIR/af_data/*.json {output.msa_json}
            cp -vr $SLURM_TMPDIR/af_data/* {output.data_dir}/
            """)()

            yield sp_prepare_batch

        for match in dsl.query_all_or_nothing("sp_prepare_0_*", state="ready"):
            yield dsl.task(
                key="sp_predict_array_0",
                task_conf=array_conf
            ).slurm_array_parent(
                children_tasks=match.tasks
            )()


def pipeline():
    return DryPipe.create_pipeline(dag_gen)