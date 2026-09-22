import glob
import os
from pathlib import Path

from dry_pipe import DryPipe

from openprot_pipelines import SPECIES_ID_BY_SN
from openprot_pipelines.utils import SqliteHelper, TimeLogger

@DryPipe.python_call()
def gen_search_db(g_t_tt_db, ms_results_db, rs_results_db, domains_db, search_db, all_prots_db, __task_output_dir):

    p = Path(__file__).parent.parent

    def gen_databases_with_schema_files():
        yield ms_results_db, Path(p, "mass_spec", "ms-schema-analysis-results.sql")
        yield rs_results_db, Path(p,"riboseq", "rs-schema-results.sql")
        yield domains_db, Path(p,"domain_prediction", "dp-schema.sql")


    def empty_or_not_dbs():
        for maybe_missing_db, schema_creation_file in gen_databases_with_schema_files():

            print(f"will check {maybe_missing_db} exitence")

            if Path(maybe_missing_db).exists():
                yield maybe_missing_db
            else:                
                print(f"doesn't exist, will create search with 'empty' results")
                empty_db_file_name = schema_creation_file.split(".")[0]
                empty_db_file = Path(__task_output_dir, f"empty-{empty_db_file_name}.db")
                with SqliteHelper(empty_db_file, delete_if_exists=True) as empty_db:
                    empty_db.invoke_script(schema_creation_file)
                yield empty_db_file

    # replace missing dbs with empty dbs
    ms_results_db, rs_results_db, domains_db = list(empty_or_not_dbs())

    # however, the following dbs are not optional

    if not Path(g_t_tt_db).exists():
        raise Exception(f"database {g_t_tt_db} must exist")

    if not Path(all_prots_db).exists():
        raise Exception(f"database {all_prots_db} must exist")

    # with TMPDIR unset, SQLite writes temp files to /var/tmp, which is the
    # quota'd container root rather than a large filesystem
    os.environ["SQLITE_TMPDIR"] = __task_output_dir

    with SqliteHelper(search_db, delete_if_exists=True) as db:

        db.invoke_script(
            os.path.join(os.path.dirname(__file__), "ui-schema.sql")
        )

        db.attach(
            gttt=g_t_tt_db,
            ms=ms_results_db,
            rs=rs_results_db,
            dp=domains_db,
            all_prots=all_prots_db
        )

        print(db.debug_info())

        with TimeLogger("populate fts_prot_search") as _:
            db.invoke_script(
                os.path.join(os.path.dirname(__file__), "ui-schema-populate.sql")
            )

        db.commit()

        with TimeLogger("VacuaPalooza") as _:
            db.vacuum()

@DryPipe.python_call()
def gen_search_all_db(search_all_db):

    pg_pipeline_dir = os.environ["pg_pipeline_instance_dir"]

    with SqliteHelper(search_all_db, delete_if_exists=True) as db:

        db.invoke_script(
            os.path.join(os.path.dirname(__file__), "ui-schema-all.sql")
        )

        all_dbs_glob = os.path.join(
            pg_pipeline_dir, "output", "pg_gen-g-t-tt-db.*",
            "genes-transcripts-transcript-translations-*.db"
        )
        print(f"will aggregate prots from dbs {all_dbs_glob}")

        for sn_db_file in glob.glob(all_dbs_glob):

            print(f"will ingest: {sn_db_file}")

            # genes-transcripts-transcript-translations-PT.db
            sn = os.path.basename(sn_db_file).split(".")[0].split("-")[-1]
            species_id = SPECIES_ID_BY_SN[sn]

            db.attach(sn_db=sn_db_file)

            db.execute("""
                insert into uniprot_protein_accession_map 
                    (protein_seq_id, species_id, accessions, genes)            
                select
                    u.protein_seq_id, ?, u.accessions, u.genes
                from sn_db.uniprot_accession_mapping u
            """, (species_id,))

            db.execute("""
                insert into protein_accession_map 
                    (transcript_translation_id, protein_seq_id, accession)
                select 
                    tt.transcript_translation_id,
                    tt.protein_seq_id, 
                    tt.accession 
                from sn_db.transcript_translation tt
            """)

            db.reopen()



if __file__ == "__main__":


    gen_search_db.func(g_t_tt_db, ms_results_db, rs_results_db, domains_db, search_db, all_prots_db, mc_db)