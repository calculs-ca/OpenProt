import os

from dry_pipe import TaskConf

from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.conservation import funcs
from openprot_pipelines.conservation.funcs import gen_fasta_split_tsv
from openprot_pipelines.task_confs import create_local_blast_task_conf, main_task_conf, create_conservation_sqlite_intensive_task_conf


def dag_gen(dsl):

    pipeline_conf = OpenProtPipelineConf(dsl.pipeline_instance.pipeline_instance_dir)

    for prot_fasta_tasks_matcher in dsl.query(
        f"pg_gen-prot-fasta-for-species.*",
        external_pipeline_instance_dir=os.environ["pg_pipeline_instance_dir"]
    ):

        prot_fastas_by_sn = {
            str(t.inputs.species_sn): str(t.outputs.protein_fasta)
            for t in prot_fasta_tasks_matcher.tasks
        }

        protein_genes_tsv_by_sn = {
            str(t.inputs.species_sn): str(t.outputs.protein_genes_tsv)
            for t in prot_fasta_tasks_matcher.tasks
        }

        all_species_sns = pipeline_conf.all_species_sns()

        for sn in all_species_sns:
            yield dsl.task(
                key=f"co_prepare-fasta-for-blast.{sn}",
                task_conf=main_task_conf
            ).consumes(
                species_sn=dsl.val(sn),
                prot_fasta=dsl.file(prot_fastas_by_sn[sn]),
                protein_count_per_chunk=dsl.val(25000)
            ).produces(
                fasta_as_diamond_db=dsl.file("db.fasta.dmnd"),
                fasta_split_tsv=dsl.file("fasta-split.tsv")
            ).calls("""
                #!/usr/bin/env bash
                set -ex            
                /diamond makedb --in $prot_fasta --db $fasta_as_diamond_db            
            """).calls(
                gen_fasta_split_tsv
            )()

        def blast_tasks(sn1, key_prefix, fasta_prep_sn1, fasta_prep_sn2):

            if not os.path.exists(fasta_prep_sn1.out.fasta_split_tsv):
                return

            with open(fasta_prep_sn1.out.fasta_split_tsv) as split_tsv:
                block_number = 0
                for line in split_tsv.readlines():
                    block_number += 1
                    if not pipeline_conf.include_chunk(block_number, "co"):
                        continue
                    block_start, block_end = line.strip().split("\t")
                    yield dsl.task(
                        key=f"{key_prefix}-{block_number}",
                        task_conf=create_local_blast_task_conf(1, 14)
                    ).consumes(
                        block_start=dsl.val(block_start),
                        block_end=dsl.val(block_end),
                        blast_query_fasta=dsl.file(prot_fastas_by_sn[sn1]),
                        blast_db=fasta_prep_sn2.out.fasta_as_diamond_db
                    ).produces(
                        blast_out=dsl.file("blast-out.tsv")
                    ).calls("""
                        #!/usr/bin/env bash
                        set -ex
                        
                        # preserve NFS:
                        sleep $[ ( $RANDOM % 30 )  + 1 ]s
                        
                        fasta_chunk=$__scratch_dir/chunk.fasta      
                        local_blast_db=$__scratch_dir/blast_db.dmnd
                        local_out=$__scratch_dir/blast_out.tsv
                        
                        cp $blast_db $local_blast_db              
                        
                        sed -n ${block_start},${block_end}p $blast_query_fasta > $fasta_chunk 
                                            
                        export SLURM_HINT=multithread
                        
                        /diamond blastp \\
                                --tmpdir $__scratch_dir \\
                                --query $fasta_chunk \\
                                --db $local_blast_db \\
                                --out $local_out \\
                                --evalue 10e-4 \\
                                --no-self-hits \\
                                --ultra-sensitive \\
                                --max-target-seqs 0 \\
                                --outfmt 6 qseqid sseqid pident length mismatch gapopen qstart qend sstart send evalue bitscore qcovhsp qlen slen
                                
                        echo blast completed, will sort output
                                                                                                                                                                                  
                        sort --temporary-directory=$__scratch_dir -t$'\\t' -k 1,2  $local_out > $blast_out                                       
                    """)()

        for matcher in dsl.wait_for_matching_tasks(f"co_prepare-fasta-for-blast.*"):

            for sn1 in all_species_sns:

                fasta_prep_sn1 = matcher.tasks_by_key[f"co_prepare-fasta-for-blast.{sn1}"]

                for sn2 in all_species_sns:

                    fasta_prep_sn2 = matcher.tasks_by_key[f"co_prepare-fasta-for-blast.{sn2}"]

                    if sn1 == sn2:
                        yield from blast_tasks(
                            sn1,
                            f"co_blast-paralogs.{sn1}",
                            fasta_prep_sn1,
                            fasta_prep_sn1
                        )
                    else:
                        yield from blast_tasks(
                            sn1,
                            f"co_blast-orthologs.{sn1}-{sn2}",
                            fasta_prep_sn1,
                            fasta_prep_sn2
                        )

            for _ in dsl.wait_for_matching_tasks(f"co_blast-paralogs.*"):
                for sn in all_species_sns:
                    for m in dsl.wait_for_matching_tasks(f"co_blast-paralogs.{sn}-*"):
                        yield dsl.task(
                            key=f"co_find-paralogs.{sn}",
                            task_conf=create_conservation_sqlite_intensive_task_conf(10, 251)
                        ).consumes(
                            sn=dsl.val(sn),
                            protein_genes_tsv=dsl.file(protein_genes_tsv_by_sn[sn]),
                            all_blast_outs=dsl.val(f"co_blast-paralogs.{sn}-*/blast-out.tsv"),
                            sqlite_page_size=dsl.val(65536),
                            sqlite_cache_num_pages=dsl.val(400000)# 24.4 GB
                        ).produces(
                            all_blasts_db=dsl.file("all_blasts.db"),
                            paralogs_tsv=dsl.file("paralogs.tsv"),
                            paralogs_db=dsl.file("paralogs.db")
                        ).calls(
                            funcs.find_paralogs_from_blast_step0
                        ).calls(
                            funcs.find_paralogs_from_blast_step1
                        ).calls(
                            funcs.find_paralogs_from_blast_step2
                        ).calls(
                            funcs.validate_paralogs
                        )()

            for _ in dsl.wait_for_matching_tasks(f"co_blast-orthologs.*"):
                for sn in all_species_sns:
                    q = f"co_blast-orthologs.{sn}-*-*"
                    for _ in dsl.wait_for_matching_tasks(q):
                        yield dsl.task(
                            key=f"co_pre-digest-ortholog-candidates.{sn}",
                            task_conf=create_conservation_sqlite_intensive_task_conf(16, 8)
                        ).consumes(
                            sn=dsl.val(sn),
                            blast_out_against_others=dsl.val(f"{q}/blast-out.tsv")
                        ).produces(
                            ortholog_candidates=dsl.file("ortholog-candidates.db")
                        ).calls(
                            funcs.pre_digest_ortholog_candidates
                        )()

                for _ in dsl.wait_for_matching_tasks(f"co_pre-digest-ortholog-candidates.*"):
                    for sn in all_species_sns:
                        yield dsl.task(
                            key=f"co_find-orthologs.{sn}",
                            task_conf=create_conservation_sqlite_intensive_task_conf(8, 31)
                        ).consumes(
                            sn=dsl.val(sn),
                            pre_digest_glob=dsl.val(f"co_pre-digest-ortholog-candidates")
                        ).produces(
                            orthologs_db=dsl.file(f"orthologs-{sn}.db")
                        ).calls(
                            funcs.filter_orthologs
                        ).calls(
                            funcs.validate_orthologs
                        )()

                    for m_sc, m_ce in dsl.wait_for_tasks(f"co_find-orthologs.SC", f"co_find-orthologs.CE"):
                        for gen_g_t_tt_matcher in dsl.query(
                            f"pg_gen-g-t-tt-db.*",
                            external_pipeline_instance_dir=os.environ["pg_pipeline_instance_dir"]
                        ):
                            yield dsl.task(
                                key=f"co_validate-orthologs.SC-CE",
                                task_conf=TaskConf.default()
                            ).consumes(
                                ortho_sc=m_sc.out.orthologs_db,
                                ortho_ce=m_ce.out.orthologs_db,
                                sc_g_t_tt_db=dsl.file(str(gen_g_t_tt_matcher.tasks_by_key["pg_gen-g-t-tt-db.SC"].outputs.g_t_tt_db)),
                                ce_g_t_tt_db=dsl.file(str(gen_g_t_tt_matcher.tasks_by_key["pg_gen-g-t-tt-db.CE"].outputs.g_t_tt_db))
                            ).produces(
                                validation_db=dsl.file(f"ortholog-validation-SC-CE.db"),
                                report_md=dsl.file("conservation-validation-report-SC-CE.md")
                            ).calls(
                                funcs.validate_orthologs_ce_sc
                            )()

                    if False:
                        for para_hs in dsl.wait_for_tasks(f"co_find-paralogs.HS"):
                            for gen_g_t_tt_matcher in dsl.query(
                                f"pg_gen-g-t-tt-db.HS",
                                external_pipeline_instance_dir=os.environ["pg_pipeline_instance_dir"]
                            ):
                                yield dsl.task(
                                    key=f"co_validate-paralogs.HS",
                                    task_conf=TaskConf.default()
                                ).consumes(
                                    para_hs_db=para_hs.out.paralogs_db,
                                    hs_g_t_tt_db=dsl.file(str(
                                        gen_g_t_tt_matcher.tasks_by_key["pg_gen-g-t-tt-db.HS"].outputs.g_t_tt_db
                                    ))
                                ).produces(
                                    validation_db=dsl.file(f"paralog-validation-HS.db"),
                                    report_md=dsl.file("paralog-validation-report-HS.md")
                                ).calls(
                                    funcs.validate_paralogs_hs
                                )()

def test_dag_gen(dsl, main_task_conf, create_conservation_blast_task_conf):

    prot_fastas_by_sn = {
        "HS": dsl.file('hs.fasta'),
        "SC": dsl.file('sc.fasta')
    }
    # TODO
    yield from dag_gen(dsl, prot_fastas_by_sn)
