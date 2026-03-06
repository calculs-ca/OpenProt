import os

from dry_pipe import TaskConf
from openprot_pipelines.proteome_generation import funcs
from openprot_pipelines.proteome_pipeline_seed_parser import load_species_tree
from openprot_pipelines.task_confs import main_task_conf, create_local_blast_task_conf, rorqual_task_conf
from openprot_pipelines.utils import env_var

"""

To run on a laptop, with TEST db: 

ssh -J maxl@206.167.180.102 -L 7771:altprotdb02:5435 maxl@altprotdb02

export SQLALCHEMY_DATABASE_URI=postgresql://saltorf:saltorf@127.0.0.1:7771/annotations
export GENOMES_FOLDER=/home/maxou/dev/site-altorf/test_proteome_pid/genomes


export PYTHONPATH=/home/maxou/dev/site-altorf/altorf/python-lib

To run on a laptop, except with blast slurm ip32:

blast_args="container=/nfs3_ib/ip32-ib/home/maxl/containers/openprot-do-it-all.sif"

export BLAST_TASK_CONF=slurm://maxl@ip32.ccs.usherbrooke.ca:/nfs3_ib/ip32-ib/home/maxl/drypipe-tests:/home/maxou/.ssh/id_rsa?$blast_args

"""

GENOMES_FOLDER = env_var("GENOMES_FOLDER", "/shared-genomes-folder")

def check_env_vars_and_get_db_args():
    db_uri = os.environ.get("SQLALCHEMY_DATABASE_URI")

    if db_uri is None:
        raise Exception(f"env var SQLALCHEMY_DATABASE_URI must be set")

    s1 = db_uri.split("//")[1]
    db_user, db_pw_host, rest = s1.split(":")
    db_pw, db_host = db_pw_host.split("@")
    db_port, db_name = rest.split("/")

    return db_user, db_pw, db_host, db_port, db_name

is_slurm_4_blast = False

def gen_dag(dsl):

    db_user, db_pw, db_host, db_port, db_name = check_env_vars_and_get_db_args()

    species_args = load_species_tree()

    for species_spec in species_args:

        species_sn = species_spec["SPECIE_SN"]

        ossl = os.environ.get('OPENPROT_SELECTED_SPECIES_LIST')

        if ossl is not None:
            ossl = ossl.split(",")
            if species_sn not in ossl:
                continue

        assembly_path = species_spec["ASSEMBLY_PATH"]
        species_readable_name = species_spec["SPECIE_READABLE_NAME"]

        ensembl_annotation_spec = species_spec["ensembl"]
        refseq_annotation_spec = species_spec["refseq"]

        def define_prepare_annotation_task(annotation_spec, annotation_source_name):

            annotation_name = annotation_spec["ANNOTATION_NAME"]

            def annotation_dir(annotation_name):
                dir_suffix = annotation_spec.get("DIR_SUFFIX")
                if dir_suffix is None:
                    dir_suffix = ""
                else:
                    dir_suffix = f".{dir_suffix}"

                return f"{GENOMES_FOLDER}/{assembly_path}{annotation_name}{dir_suffix}"

            def annot_file(annotation_source_name):
                return "$__pipeline_code_dir/src/openprot_pipelines/annotation-files/" + \
                       f"{species_readable_name}.{annotation_source_name}.tsv"

            def pt_translation_table():
                pttt = species_spec.get("PT_TRANSLATION_TABLE")
                if pttt is None:
                    return ""
                else:
                    return int(pttt)

            return dsl.task(
                key=f"pg_insert_annot.{species_sn}-{annotation_name}",
                task_conf=main_task_conf()
            ).inputs(
                SPECIE_READABLE_NAME=species_readable_name,
                FASTA_DB_PATH=GENOMES_FOLDER,
                ANNOTATION_DIR=annotation_dir(annotation_name),
                ANNOTATION_FILE=annot_file(annotation_source_name),
                SPECIE_SN=species_sn,
                SPECIE_CN=species_spec["SPECIE_CN"],
                SPECIE_SCN=species_spec["SPECIE_SCN"],
                SPECIE_TAXON=species_spec["SPECIE_TAXON"],
                ASSEMBLY_VERSION=species_spec["ASSEMBLY_VERSION"],
                ASSEMBLY_ACCESSION=species_spec["ASSEMBLY_ACCESSION"],
                ASSEMBLY_SOURCE=species_spec["ASSEMBLY_SOURCE"],
                ASSEMBLY_PATH=assembly_path,
                ANNOTATION_NAME=annotation_spec["ANNOTATION_NAME"],
                ANNOTATION_SOURCE=annotation_spec["ANNOTATION_SOURCE"],
                TRANSLATION_TABLE=species_spec["TRANSLATION_TABLE"],
                MITO_TRANSLATION_TABLE=species_spec["MITO_TRANSLATION_TABLE"],
                PT_TRANSLATION_TABLE=pt_translation_table(),
                DB_DSN=f"dbi:Pg:dbname=annotations;host={db_host};port={db_port}",
                DB_USER=db_user,
                DB_PASS=db_pw
            ).outputs(
                SPECIES_ID=int,
                ANNOTATION_ID=int,
                ASSEMBLY_ID=int,
                exceptions=dsl.file("exceptions.txt")
            ).calls(
                funcs.extract_accession_mappings_from_genebanks
            ).calls("""
                #!/usr/bin/env bash                
                set -e                
                perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/005_load_annotation.drypipe.pl                            
            """).calls(
                funcs.insert_genes_and_transcripts
            ).calls(
                funcs.update_speedup_columns_phase_1
            ).calls(
                funcs.transeq
            ).calls(
                funcs.create_transcript_translations
            ).calls(
                funcs.update_speedup_columns_phase_2
            ).calls("""
                #!/usr/bin/env bash                
                set -e                
                annot_lower="${ANNOTATION_SOURCE,,}"
                perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/020_assign_reference_accession.$annot_lower.drypipe.pl            
            """).calls(
                funcs.update_speedup_columns_phase_2
            ).calls("""
                #!/usr/bin/env bash
                set -e
                perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/015_calculate_protseq_stats.drypipe.pl            
            """).calls(
                funcs.recalc_localizations
            ).calls(
                funcs.kozacs
            ).calls(
                funcs.prepare_annot_last_phase
            )()

        ensembl_annotation_task = define_prepare_annotation_task(ensembl_annotation_spec, "ensembl")
        refseq_annotation_task = define_prepare_annotation_task(refseq_annotation_spec, "refseq")

        yield refseq_annotation_task
        yield ensembl_annotation_task

        gen_prots_for_blast = dsl.task(
            key=f"pg_gen_prots_for_blast.{species_sn}",
            task_conf=main_task_conf()
        ).inputs(
            SPECIE_TAXON=species_spec["SPECIE_TAXON"],
            SPECIES_ID=ensembl_annotation_task.outputs.SPECIES_ID,
            ASSEMBLY_ID=ensembl_annotation_task.outputs.ASSEMBLY_ID,
            species_sn=species_sn,
            refseq_annotation_id=refseq_annotation_task.outputs.ANNOTATION_ID,
            ensembl_annotation_id=ensembl_annotation_task.outputs.ANNOTATION_ID
        ).outputs(
            all_alts=dsl.file("all_alts.fa"),
            out_ref_ensembl=dsl.file("out_ref_ensembl.fa"),
            out_ref_refseq=dsl.file("out_ref_refseq.fa"),
            out_ref_uniprot=dsl.file("out_ref_uniprot.fa"),
            prot_count_ensembl=int,
            prot_count_refseq=int,
            prot_count_uniprot=int,
            latest_uniprot_release_id=int,
            diamond_work_dir=dsl.file("diamond_work_dir"),
            all_task_outputs=dsl.file_set("**/*")
        ).calls(
            funcs.gen_cryptic_and_ref_prots_for_species
        ).calls("""
            #!/usr/bin/env bash            
            set -e            
            /diamond makedb --in $out_ref_ensembl --db $out_ref_ensembl
            /diamond makedb --in $out_ref_refseq  --db $out_ref_refseq
            /diamond makedb --in $out_ref_uniprot --db $out_ref_uniprot
                        
            if [[ $prepare_for_slurm == "True" ]]; then

                # clear previous runs if any :
                rm -Rf $diamond_work_dir
            
                par=$diamond_work_dir/par
                loc=$diamond_work_dir/loc                                            

                par_e=${par}_e
                par_r=${par}_r
                par_u=${par}_u

                loc_e=${loc}_e
                loc_r=${loc}_r
                loc_u=${loc}_u
                
                mkdir -p $loc_e 
                mkdir -p $loc_r 
                mkdir -p $loc_u  
                                
                /diamond blastp --db ${out_ref_ensembl}.dmnd --query $all_alts \\
                   --multiprocessing --mp-init --tmpdir $loc_e --parallel-tmpdir $par_e
                   
                /diamond blastp --db ${out_ref_refseq}.dmnd --query $all_alts \\
                   --multiprocessing --mp-init --tmpdir $loc_r --parallel-tmpdir $par_r
                   
                /diamond blastp --db ${out_ref_uniprot}.dmnd --query $all_alts \\
                   --multiprocessing --mp-init --tmpdir $loc_u --parallel-tmpdir $par_u
            fi                              
        """)()

        yield gen_prots_for_blast

        for m0 in dsl.query_all_or_nothing(f"pg_gen_prots_for_blast.{species_sn}"):

            resolved_pg_gen_prots_for_blast = m0.tasks[0]

            def define_blast_task(blast_db, prot_count_in_blast_db, prot_source):
                number_of_nodes = int(prot_count_in_blast_db / 7000) or 1
                if is_slurm_4_blast:
                    # 7000 est arrangé pour que ls bds levure (aprox 6k) donnent un node slurm
                    tc = rorqual_task_conf([
                        "--time=3:00:00",
                        "--mem=30G", "--ntasks-per-node=1", "--ntasks-per-core=2", "--cpus-per-task=24",
                        f"--nodes={number_of_nodes}"
                    ])
                else:
                    tc = main_task_conf()

                return dsl.task(
                    key=f"pg_blast_alts_vs_refs.{species_sn}-{prot_source}",
                    task_conf=tc
                ).inputs(
                    all_alts=gen_prots_for_blast.outputs.all_alts,
                    all_task_outputs=gen_prots_for_blast.outputs.all_task_outputs,
                    diamond_work_dir=gen_prots_for_blast.outputs.diamond_work_dir,
                    blast_db=blast_db,
                    species_sn=species_sn,
                    e_r_u=prot_source[0:1]
                ).outputs(
                    blast_out=dsl.file("blast-out.tsv")
                ).calls("""
                    #!/usr/bin/env bash
                    set -e
                    if [[ $__is_slurm == "True" ]]; then
                      # module purge
                      # module load gcc impi                      
                                                              
                      par=$diamond_work_dir/par_${e_r_u}
                      loc=$diamond_work_dir/loc_${e_r_u}                                            

                      export SLURM_HINT=multithread
                      MP_FLAGS="--multiprocessing --tmpdir $loc --parallel-tmpdir $par"
                    else
                      MP_FLAGS=""
                    fi
                
                    /diamond blastp $MP_FLAGS \\
                            --query $all_alts \\
                            --db $blast_db.dmnd \\
                            --out $blast_out \\
                            --evalue 0.0001 \\
                            --max-target-seqs 1 \\
                            --max-hsps 10 \\
                            --query-cover 50 \\
                            --no-self-hits \\
                            --outfmt 6 qseqid qlen sseqid slen qstart qend sstart send evalue bitscore score length pident nident mismatch
                """)()

            yield define_blast_task(
                gen_prots_for_blast.outputs.out_ref_ensembl,
                int(resolved_pg_gen_prots_for_blast.outputs.prot_count_ensembl),
                'ensembl'
            )

            yield define_blast_task(
                gen_prots_for_blast.outputs.out_ref_refseq,
                int(resolved_pg_gen_prots_for_blast.outputs.prot_count_refseq),
                'refseq'
            )

            yield define_blast_task(
                gen_prots_for_blast.outputs.out_ref_uniprot,
                int(resolved_pg_gen_prots_for_blast.outputs.prot_count_uniprot),
                'uniprot'
            )

            for _ in dsl.query_all_or_nothing(f"pg_blast_alts_vs_refs.{species_sn}*"):

                yield dsl.task(
                    key=f"pg_digest_blasts_and_flip.{species_sn}",
                    task_conf=main_task_conf()
                ).inputs(
                    SPECIES_ID=ensembl_annotation_task.outputs.SPECIES_ID,
                    ASSEMBLY_ID=ensembl_annotation_task.outputs.ASSEMBLY_ID,
                    SPECIES_SN=species_sn,
                    refseq_annotation_id=refseq_annotation_task.outputs.ANNOTATION_ID,
                    ensembl_annotation_id=ensembl_annotation_task.outputs.ANNOTATION_ID,
                    latest_uniprot_release_id=gen_prots_for_blast.outputs.latest_uniprot_release_id
                ).outputs(
                    report=dsl.file("report.tsv"),
                    previous_openprot_release_id=int
                ).calls(
                    funcs.digest_alt_vs_ref_blasts
                ).calls(
                    funcs.update_same_blast_cols
                ).calls(
                    funcs.flip
                )()

                for _ in dsl.query_all_or_nothing(f"pg_digest_blasts_and_flip.{species_sn}"):

                    yield dsl.task(
                        key=f"pg_gen-prot-fasta-for-species.{species_sn}",
                        task_conf=main_task_conf()
                    ).inputs(
                        species_sn=species_sn
                    ).outputs(
                        protein_fasta=dsl.file(f"proteome-{species_sn}.fasta"),
                        protein_genes_tsv=dsl.file("protein_genes.tsv"),
                        prot_count=int
                    ).calls(
                        funcs.gen_protein_fasta_for_species
                    )()

                    def define_gtf_task(species_sn, ann_id, ref_source):
                        return dsl.task(
                            key=f"pg_gen-gtf-for.{species_sn}-{ref_source}",
                            task_conf=main_task_conf()
                        ).inputs(
                            species_sn=species_sn,
                            ann_source=ref_source,
                            ann_id=ann_id,
                        ).outputs(
                            gtf_out=dsl.file(f"{species_sn}.{ref_source}.gtf")
                        ).calls(
                            funcs.to_gtf
                        )()

                    yield define_gtf_task(
                        species_sn,
                        ensembl_annotation_task.outputs.ANNOTATION_ID,
                        'ensembl'
                    )

                    yield define_gtf_task(
                        species_sn,
                        refseq_annotation_task.outputs.ANNOTATION_ID,
                        'refseq'
                    )

                    for annotation_id, annot_source in [
                        (ensembl_annotation_task.outputs.ANNOTATION_ID, 'ensembl'),
                        (refseq_annotation_task.outputs.ANNOTATION_ID, 'refseq')
                    ]:
                        t_track_file = f"transcripts-{annot_source}-{species_sn}"
                        tt_bed = f"transcript-translations-{annot_source}-{species_sn}"

                        yield dsl.task(
                            f"pg_gen_beds_t_tt-{annot_source}.{species_sn}"
                        ).inputs(
                            GENOMES_FOLDER=os.environ['GENOMES_FOLDER'],
                            assembly_path=assembly_path,
                            species_sn=species_sn,
                            annotation_id=annotation_id
                        ).outputs(
                            t_bed=dsl.file(f"{t_track_file}.bed"),
                            tt_bed=dsl.file(f"{tt_bed}.bed"),
                            t_bb=dsl.file(f"{t_track_file}.bb"),
                            tt_bb=dsl.file(f"{tt_bed}.bb"),
                        ).calls(
                            funcs.gen_t_tt_beds
                        ).calls(
                            """
                            #!/usr/bin/env bash
                            
                            set -ex
                            
                            chrom_size=$GENOMES_FOLDER/$assembly_path/complete-genome.chrom_size
                            
                            $GENOMES_FOLDER/bedToBigBed -tab $t_bed $chrom_size $t_bb
                            
                            $GENOMES_FOLDER/bedToBigBed -tab $tt_bed $chrom_size $tt_bb                             
                            """
                        )()

                    yield dsl.task(
                        key=f"pg_gen-g-t-tt-db.{species_sn}"
                    ).inputs(
                        species_sn=species_sn,
                        ensembl_annot_id=ensembl_annotation_task.outputs.ANNOTATION_ID,
                        refseq_annot_id=refseq_annotation_task.outputs.ANNOTATION_ID,
                        unified_gene_ids_tsv=dsl.file(
                            os.path.join(os.environ['GENOMES_FOLDER'], species_sn, f"unified_gene_ids.{species_sn}.tsv")
                        )
                    ).outputs(
                        g_t_tt_db=dsl.file(f"genes-transcripts-transcript-translations-{species_sn}.db")
                    ).calls(
                        funcs.gen_t_tt_gene_for_species
                    )()

                    for prev_releases_id_to_report_against, uniprot_reldate in [
                        (79, "2019-03-01")
                        #(81, "2022-06-01")
                    ]:
                        yield dsl.task(
                            key=f"pg_end-report.{species_sn}-vs-{prev_releases_id_to_report_against}",
                            task_conf=main_task_conf()
                        ).inputs(
                            DB_DSN=f"dbi:Pg:dbname=annotations;host={db_host};port={db_port}",
                            DB_USER=db_user,
                            DB_PASS=db_pw,
                            DB="annotations",
                            HOST=db_host,
                            PORT=db_port,
                            SPECIES_ID=ensembl_annotation_task.outputs.SPECIES_ID,
                            SPECIE_SN=species_spec["SPECIE_SN"].lower(),
                            SPECIE_CN=species_spec["SPECIE_CN"],
                            SPECIE_SCN=species_spec["SPECIE_SCN"],
                            SPECIE_TAXON=species_spec["SPECIE_TAXON"],
                            ASSEMBLY_ID=ensembl_annotation_task.outputs.ASSEMBLY_ID,
                            PREV_UNIPROT_RELDATE=uniprot_reldate,
                            PREV_OPENPROT_RELID=prev_releases_id_to_report_against
                        ).calls(
                            """
                            #!/usr/bin/env bash
                            set -e
                            perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/validation_report.sh
                            """
                        )()

    if os.environ.get("OPENPROT_PG_SKIP_PROT_GEN") == "True":
        pass
    else:
        yield dsl.task(
            key="pg_gen-protein-seq-db.all"
        ).outputs(
            protein_sequences_db=dsl.file("protein-sequences.db"),
            protein_count=int
        ).calls(
            funcs.gen_protein_sequences_db
        ).calls(
            funcs.gen_protein_types_db
        )()

