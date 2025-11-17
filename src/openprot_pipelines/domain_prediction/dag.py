import os

from dry_pipe import TaskConf

from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.domain_prediction import funcs
from openprot_pipelines.task_confs import create_main_slurm_task_conf, create_interpro_slurm_task_conf, main_task_conf


def dag_gen(dsl):

    pipeline_conf = OpenProtPipelineConf(dsl.pipeline_instance.pipeline_instance_dir)

    external_pipeline_instance_dir = os.environ["pg_pipeline_instance_dir"]

    merge_fastas = dsl.task(
        key="dp_merge-all-prots-and-split.all"
        #task_conf=main_task_conf
    ).consumes(
        all_prot_fastas=dsl.val(
            f"{external_pipeline_instance_dir}/output/pg_gen-prot-fasta-for-species.*/proteome-*.fasta"
        ),
        protein_count_per_chunk=dsl.val(25000)
    ).produces(
        all_species_proteome=dsl.file("all-species-proteome.fasta"),
        all_species_proteome_split_tsv=dsl.file("all-species-proteome-split.tsv")
    ).calls(
        funcs.merge_fastas_and_split
    )()

    yield merge_fastas

    for _ in dsl.wait_for_tasks(merge_fastas):
        block_number = 0
        with open(merge_fastas.out.all_species_proteome_split_tsv) as split_tsv:
            for line in split_tsv.readlines():
                block_number += 1
                if not pipeline_conf.include_chunk(block_number, "dp"):
                    continue
                block_start, block_end = line.strip().split("\t")
                interpro = dsl.task(
                    key=f"dp_interpro.all-{block_number}",
                    task_conf=create_interpro_slurm_task_conf(hours=20, cpu=24, mem=31)
                ).consumes(
                    merge_fastas.out.all_species_proteome,
                    block_start=dsl.val(int(block_start)),
                    block_end=dsl.val(int(block_end))
                ).produces(
                    interpro_out_json=dsl.file("interpro_out.json"),
                    indexable_interpro_out_json=dsl.file("indexable_interpro_out.json"),
                    protein_to_offsets_tsv=dsl.file("protein_to_offsets.tsv")
                ).calls("""
                #!/usr/bin/env bash                
                set -ex
                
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

        for match in dsl.wait_for_matching_tasks("dp_interpro.all-*"):
            yield dsl.task(
                key="dp_digest.all",
                task_conf=TaskConf()
            ).consumes(
                all_protein_to_offsets_tsv=dsl.val("dp_interpro.all-*/protein_to_offsets.tsv")
            ).produces(
                domains_db=dsl.file("domains.db")
            ).calls(
                funcs.migrate_results_to_sqlite_db
            )()
