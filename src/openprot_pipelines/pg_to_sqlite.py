import json
import os
import sqlite3
from sqlalchemy.sql import text
from openprot_pipelines.pg_utils import AltorfDbSession
from openprot_pipelines.proteome_generation.funcs import fetch_species_id_and_active_annotation_ids, latest_uniprot_release_id
from openprot_pipelines.proteome_generation.pg_schema import transcript_column_types, \
    transcript_translation_column_types, gene_column_types, protein_seq_types, create_uniprot_accession_mapping
from openprot_pipelines.utils import batch_iterator, Counter, TimeLogger, SqliteHelper


def _create_statement(table_name, col_decl):
    create_statement = f"create table {table_name} ({col_decl}) without rowid"

    cols = [
        c.split()[0]
        for c in col_decl.strip().split(",")
    ]

    ins = ','.join(['?' for _ in cols])
    col_list = ','.join(cols)

    insert_statement = f"insert into {table_name} ({col_list}) values({ins})"

    return create_statement, insert_statement, cols


def transfer_into_sqlite(con, create_statement, rows, insert_statement, time_logger):
    con.execute(create_statement)
    for b in batch_iterator(rows, 10000):
        time_logger.log_once_every("batches digested", 100)
        con.executemany(insert_statement, list(b))


def populate_t_tt_gene_for_species(species_sn, ensembl_annot_id, refseq_annot_id, unified_gene_ids_tsv, db_file):

    create_transcript_table, insert_into_transcript, transcript_cols = \
        _create_statement("transcript", transcript_column_types)

    create_transcript_translation_table, insert_into_transcript_translation, transcript_translation_cols = \
        _create_statement("transcript_translation", transcript_translation_column_types)

    create_gene_table, insert_into_gene, gene_cols = \
        _create_statement("gene", gene_column_types)

    with AltorfDbSession(plv8_enabled=True) as session:
        species_id, _ = fetch_species_id_and_active_annotation_ids(session, species_sn)

        annotation_ids = [ensembl_annot_id, refseq_annot_id]

        annotation_source_code = {}
        annotation_source_code[ensembl_annot_id] = "e"
        annotation_source_code[refseq_annot_id] = "r"

        _latest_uniprot_release_id = latest_uniprot_release_id(session, species_id)

        def convert_annotation_source(annotation_source_as_int):
            return annotation_source_code[annotation_source_as_int]

        def transcript_rows():
            for o in session.execute(
                text(f"""
                select
                    transcript_id,
                    annotation_id,            
                    accession,            
                    strand,
                    location_start,
                    location_end,
                    contig_accession,
                    coord_hash,
                    assembly_id,
                    gene_symbol,
                    gene_id,
                    segments,
                    type,
                    altorf_getDNASequenceForTranscriptId(transcript_id) as rna_seq                    
                 from transcript t         
                 where (not t.dupl_tt_ref_acc) and t.annotation_id in :annotation_ids
                """),
                {"annotation_ids": tuple(annotation_ids)}
            ).fetchall():
                yield \
                    o.transcript_id, \
                    o.annotation_id,\
                    o.accession,\
                    o.strand,\
                    o.location_start,\
                    o.location_end,\
                    o.contig_accession,\
                    o.coord_hash[2:],\
                    o.assembly_id,\
                    o.gene_symbol,\
                    o.gene_id,\
                    json.dumps(o.segments, indent=None),\
                    convert_annotation_source(o.annotation_id),\
                    o.type,\
                    o.rna_seq, 1

        def transcript_translation_rows():
            for o in session.execute(
                text(f"""
                    SELECT
                        tt.transcript_translation_id,
                        tt.transcript_id,    
                        tt.accession,
                        tt.protein_seq_id,
                        tt.type,
                        tt.segments,
                        tt.strand,
                        tt.location_chr,
                        tt.contig_accession,
                        tt.location_start,
                        tt.location_end,
                        tt.aug_start,
                        tt.aug_stop,
                        tt.coord_hash,
                        tt.dna_hash,
                        tt.annotation_id,
                        tt.as_kosak_motif::int,
                        tt.high_eff_tis_motif::int,
                        tt.frame,
                        tt.flip_instruction::text,
                        tt.ref_based_location                        
                    FROM transcript_translation tt                    
                    JOIN transcript t 
                        ON t.transcript_id = tt.transcript_id and 
                        (t.dupl_tt_ref_acc is not null and not t.dupl_tt_ref_acc)
                    where tt.annotation_id in :annotation_ids                 
                """),
                {"annotation_ids": tuple(annotation_ids)}
            ).fetchall():
                t = list(o)
                t[5] = json.dumps(t[5], indent=None)
                # remove "\x" from hash codes
                t[13] = t[13][2:]
                t[14] = t[14][2:]
                t[15] = convert_annotation_source(o.annotation_id)
                yield tuple(t)

        def gene_rows():

            gene_id_to_openprot_gene_id = {}

            if os.path.exists(unified_gene_ids_tsv):
                with open(unified_gene_ids_tsv) as f_unified_gene_ids_tsv:
                    next(f_unified_gene_ids_tsv)
                    for line in f_unified_gene_ids_tsv:
                        line = line.strip()
                        if line == "":
                            continue
                        gene_id, op_gene_id = line.split()
                        gene_id = int(gene_id)
                        op_gene_id = int(op_gene_id)
                        gene_id_to_openprot_gene_id[gene_id] = op_gene_id

            for o in session.execute(
                text(f"""
                select
                    gene_id, accession, annotation_id, symbol
                 from gene g         
                 where g.annotation_id in :annotation_ids
                """),
                {"annotation_ids": tuple(annotation_ids)}
            ):
                openprot_gene_id = gene_id_to_openprot_gene_id.get(o.gene_id)
                a_s = convert_annotation_source(o.annotation_id)
                yield o.gene_id, o.accession, o.annotation_id, o.symbol, openprot_gene_id, a_s, 1

        def uniprot_rows():
            for o in session.execute(
                text("""
                    select
                        u.protein_seq_id,
                        string_agg(u."UniProtKB-AC", ',') as uniprot_accessions,
                        string_agg(u.uniprot_gene, ',') as uniprot_genes 
                    from uniprot_accession_mapping u
                    where u.uniprot_release_id = :uniprot_release_id and u.species_id = :species_id
                    group by 1
                """),
                {"species_id": species_id, "uniprot_release_id": _latest_uniprot_release_id}
            ).fetchall():
                yield tuple(list(o))

        with SqliteHelper(db_file, delete_if_exists=True) as db:

            with TimeLogger(f"will populate uniprot_accession_mapping {db_file}") as tl1:
                transfer_into_sqlite(
                    db, create_uniprot_accession_mapping, uniprot_rows(),
                    "insert into uniprot_accession_mapping(protein_seq_id, accessions, genes) values (?, ?, ?)",
                    tl1
                )

            with TimeLogger(f"will populate genes into {db_file}") as tl1:
                transfer_into_sqlite(
                    db, create_gene_table, gene_rows(), insert_into_gene, tl1
                )

            with TimeLogger(f"will populate transcript into {db_file}") as tl1:
                transfer_into_sqlite(
                    db, create_transcript_table, transcript_rows(), insert_into_transcript, tl1
                )

            with TimeLogger(f"will populate transcript_translation into {db_file}") as tl1:
                transfer_into_sqlite(
                    db, create_transcript_translation_table,
                    transcript_translation_rows(), insert_into_transcript_translation, tl1
                )

            with TimeLogger(f"update coded_prot_count cols {db_file}"):
                db.execute("""
                    update transcript
                    set  coded_prot_count = mc.cnt
                    from (
                        select t.transcript_id, count() as cnt
                        from transcript_translation t
                        group by 1
                        having count() > 1
                    ) mc
                    where mc.transcript_id = transcript.transcript_id                
                """)

                db.execute("""
                    update gene
                    set coded_prot_count = mc.cnt
                    from (
                        select g.gene_id, count() as cnt
                        from transcript_translation tt
                        join transcript t on t.transcript_id = tt.transcript_id
                        join gene g on t.gene_id = g.gene_id
                        group by 1
                        having count() > 1
                    ) mc
                    where mc.gene_id = gene.gene_id                
                """)

            with TimeLogger(f"create indexes {db_file}"):
                db.execute("create index idx_t_1 on transcript(gene_id)")
                db.execute("create index idx_tt_1 on transcript_translation(transcript_id)")
                db.execute("create index idx_tt_2 on transcript_translation(protein_seq_id)")

            db.commit()

            with TimeLogger(f"vacuum time") as _:
                db.execute("vacuum")



def populate_protein_seq(db_file, limit=None):

    with TimeLogger("building all prots db") as tl:

        if os.path.exists(db_file):
            os.remove(db_file)

        create_protein_seq_table, insert_into_protein_seq, protein_seq_cols = \
            _create_statement("protein_seq", protein_seq_types)

        counter = Counter()

        with AltorfDbSession(plv8_enabled=False) as session:

            limit = "" if limit is None else f"limit {limit}"

            def protein_rows():
                q = text(f"""
                    select {','.join(protein_seq_cols)} 
                    from protein_seq p
                    order by protein_seq_id
                    {limit}
                """)
                for o in session.execute(q).fetchall():
                    counter.next()
                    yield tuple(list(o))

            with sqlite3.connect(db_file) as con:

                with TimeLogger(f"will populate prots into {db_file}") as tl1:
                    transfer_into_sqlite(
                        con, create_protein_seq_table, protein_rows(), insert_into_protein_seq, tl1
                    )

                con.commit()

                con.execute("""
                    CREATE VIRTUAL TABLE fts_protein_seq
                    USING fts5(sequence, detail=none, tokenize="trigram", content=protein_seq, content_rowid=protein_seq_id)                        
                """)

                with TimeLogger("create fts5 index for protein sequence") as _:
                    con.execute("""
                        insert into fts_protein_seq (rowid, sequence)
                        select 
                            protein_seq_id, 
                            sequence 
                        from protein_seq    
                    """)

                con.execute("alter table protein_seq add column sequence_i_l text")

                con.execute("update protein_seq set sequence_i_l = replace(replace(sequence, 'I', '1'), 'L', '1')")

                con.execute("""
                    CREATE VIRTUAL TABLE fts_protein_seq_i_l
                    USING fts5(sequence_i_l, detail=none, tokenize="trigram", content=protein_seq, content_rowid=protein_seq_id)
                """)

                with TimeLogger("create fts5 index for IL transformed protein sequence") as _:
                    con.execute("""
                        insert into fts_protein_seq_i_l (rowid, sequence_i_l)
                        select protein_seq_id, sequence_i_l
                        from protein_seq    
                    """)

                con.commit()

                with TimeLogger("vacuum") as _:
                    con.execute("vacuum")

        return counter.c

if __name__ == '__main__':

    #populate_t_tt_for_species("HS", "/home/maxou/dev/site-altorf/tmp/sqlite3/hs.db")
    #populate_protein_seq(
    #    "/home/maxou/dev/site-altorf/tmp/prot.db"
    #)
    create_transcript_translation_table, insert_into_transcript_translation, transcript_translation_cols = \
        _create_statement("transcript_translation", transcript_translation_column_types)

    with AltorfDbSession(plv8_enabled=False) as session:
        tt_cols = ','.join([f'tt.{c}' for c in transcript_translation_cols])
        for o in session.execute(
                text(f"""
                SELECT
                    {tt_cols}
                FROM transcript_translation tt                    
                JOIN transcript t 
                    ON t.transcript_id = tt.transcript_id and 
                    (t.dupl_tt_ref_acc is not null and not t.dupl_tt_ref_acc)
                where tt.transcript_translation_id  = 82010728                 
            """)).fetchall():
            ca = o.coord_hash

            print(ca)
            print(ca[2:])