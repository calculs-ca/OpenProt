import os

from dry_pipe import TaskConf

from openprot_pipelines.domain_prediction import funcs
from openprot_pipelines.task_confs import create_interpro_slurm_task_conf


def dag_gen(dsl):

    external_pipeline_instance_dir = os.environ["pg_pipeline_instance_dir"]

    merge_fastas = dsl.task(
        key="dp_merge-all-prots-and-split.all"
        #task_conf=main_task_conf
    ).inputs(
        all_prot_fastas=f"{external_pipeline_instance_dir}/output/pg_gen-prot-fasta-for-species.*/proteome-*.fasta",
        protein_count_per_chunk=25000
    ).outputs(
        all_species_proteome=dsl.file("all-species-proteome.fasta"),
        all_species_proteome_split_tsv=dsl.file("all-species-proteome-split.tsv")
    ).calls(
        funcs.merge_fastas_and_split
    )()

    yield merge_fastas

    for match_0 in dsl.query_all_or_nothing("dp_merge-all-prots-and-split.all"):

        conf_interpro = create_interpro_slurm_task_conf(hours=20, cpu=24, mem=31)

        merge_fastas = match_0.tasks[0]

        block_number = 0

        with open(merge_fastas.outputs.all_species_proteome_split_tsv) as split_tsv:
            for line in split_tsv.readlines():
                block_number += 1
                #if not pipeline_conf.include_chunk(block_number, "dp"):
                #    continue
                block_start, block_end = line.strip().split("\t")
                tc = TaskConf.default()
                tc.extra_env = conf_interpro.extra_env
                interpro = dsl.task(
                    key=f"dp_interpro.all-{block_number}",
                    task_conf=tc,
                    is_slurm_array_child=True
                ).inputs(
                    merge_fastas.outputs.all_species_proteome,
                    block_start=int(block_start),
                    block_end=int(block_end),
                    INTERPRO_HOME=os.environ["INTERPRO_HOME"]
                ).outputs(
                    interpro_out_json=dsl.file("interpro_out.json"),
                    indexable_interpro_out_json=dsl.file("indexable_interpro_out.json"),
                    protein_to_offsets_tsv=dsl.file("protein_to_offsets.tsv")
                ).calls("""
                #!/usr/bin/env bash                
                set -ex
                
                module load StdEnv/2023
                module add java
                
                interpro="$INTERPRO_HOME/interproscan.sh"                
                fasta_chunk=$__scratch_dir/fasta_chunk
                interpro_out=$__task_output_dir/interpro_out
                echo "fasta_chunk: $fasta_chunk"
                
                sed -n ${block_start},${block_end}p $all_species_proteome > $fasta_chunk                                
                                
                # head -1999 $all_species_proteome > $fasta_chunk
                                
                $interpro \\
                    --disable-precalc \\
                    -cpu 23 \\
                    -b $interpro_out \\
                    -pa \\
                    -T $__scratch_dir \\
                    -iprlookup -goterms \\
                    --input $fasta_chunk \\
                    --formats json
                """).calls(
                    funcs.reformat_json_and_create_offsets_table,
                    container=None
                )()

                yield interpro

        for match_result in dsl.query_all_or_nothing("dp_interpro.all-*", state="ready"):
            yield dsl.task(
                key="dp_interpro-array",
                task_conf=conf_interpro
            ).slurm_array_parent(
                children_tasks=match_result.tasks
            )()

        for match in dsl.query_all_or_nothing("dp_interpro.all-*", state="completed"):
            yield dsl.task(
                key="dp_digest.all",
                task_conf=TaskConf()
            ).inputs(
                all_protein_to_offsets_tsv="dp_interpro.all-*/protein_to_offsets.tsv"
            ).outputs(
                domains_db=dsl.file("domains.db")
            ).calls(
                funcs.migrate_results_to_sqlite_db
            )()
