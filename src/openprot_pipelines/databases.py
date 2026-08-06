import os
import sqlite3

from openprot_pipelines.utils import SqliteHelper


class Databases:

    def __init__(self, pipelines_base_dir):

        if pipelines_base_dir is None:
            raise Exception(f"pipelines_base_dir can't be None")

        self.pipelines_base_dir = pipelines_base_dir
        self.pg_output_dir = os.path.join(pipelines_base_dir, "pg", "output")
        self.co_output_dir = os.path.join(pipelines_base_dir, "co", "output")
        self.dp_output_dir = os.path.join(pipelines_base_dir, "dp", "output")
        self.ui_output_dir = os.path.join(pipelines_base_dir, "ui", "output")
        self.rs_output_dir = os.path.join(pipelines_base_dir, "rs", "output")
        self.ms_output_dir = os.path.join(pipelines_base_dir, "ms", "output")
        self.gtex_dir = os.path.join(pipelines_base_dir, "gtex")

    def _db_file_path_conservation_paralogs(self, sn):
        return os.path.join(self.co_output_dir, f"co_find-paralogs.{sn}", f"paralogs-{sn}.db")

    def _db_file_path__search_all(self):
        return os.path.join(self.ui_output_dir, "ui_search.all", f"search-all.db")

    def db_file_path_g_t_tt_db(self, sn):
        return os.path.join(
            self.pg_output_dir, f"pg_gen-g-t-tt-db.{sn}", f"genes-transcripts-transcript-translations-{sn}.db"
        )

    def _sqlite_helper(self, file, **attach):
        db = SqliteHelper(file, row_factory=sqlite3.Row)
        db.__enter__()
        db.execute("pragma query_only = on")
        if len(attach) > 0:
            db.attach(**attach)
        return db

    def get_task_outputs(self, pipeline, query):
        return pipeline.query(query).single().outputs

    def ui_db(self, species_sn):
        return os.path.join(self.ui_output_dir, f"ui_gen-search-db.{species_sn}", f"search-{species_sn}.db")
        #return os.path.join(self.ui_output_dir, f"ui_gen-search-db.{species_sn}", "ms-test.db")

    def search_db(self, sn):
        def open_search_db():
            db = SqliteHelper(":memory:", row_factory=sqlite3.Row)
            db.__enter__()
            db.execute("pragma query_only = on")
            db.attach(search=self.ui_db(sn))
            return db

        return open_search_db()

    def conservation_orthologs_db(self, sn):
        return self._sqlite_helper(
            os.path.join(self.co_output_dir, f"co_find-orthologs.{sn}", f"orthologs-{sn}.db"),
            am=self._db_file_path__search_all()
        )

    def conservation_paralogs_db(self, sn):
        return self._sqlite_helper(
            os.path.join(self.co_output_dir, f"co_find-paralogs.{sn}", f"paralogs.db"),
            am=self._db_file_path__search_all()
        )

    def domains_db(self):
        return self._sqlite_helper(os.path.join(self.dp_output_dir, f"dp_digest.all", "domains.db"))
    
    def slims_db(self):
        return self._sqlite_helper(os.path.join(self.pipelines_base_dir, f"slim_prediction", "slim_prod.sql"))
    
    def subcell_location(self):
        return self._sqlite_helper(os.path.join(self.pipelines_base_dir, f"localisation_prediction", "deeploc2.sql"))
    
    def external_sources(self):
        return self._sqlite_helper(os.path.join(self.pipelines_base_dir, f"external_sources", "ext_db_link.sql"))
    
    def riboseq_db(self, sn):
        return self._sqlite_helper(
            os.path.join(self.rs_output_dir, f"rs_price_results.{sn}", "rs-results.sqlite"),
            sample_db=os.path.join(self.rs_output_dir, "rs_digest-samplesheets", "rs-samples-metadata.sqlite"),
            pg_db=self.db_file_path_g_t_tt_db(sn)
        )

    def ribocrypt_db(self, sn):
        # Path to the sqlite holding the ribocrypt `orfs_scores` table.
        # Mirrors the layout used by the other rs-pipeline outputs; adjust if
        # the ribocrypt task publishes the sqlite under a different name.
        return os.path.join(
            self.rs_output_dir, f"rc_orfs_scores.{sn}", f"rc-results-{sn}.db"
        )

    def g_t_tt_db(self, sn):
        return self._sqlite_helper(self.db_file_path_g_t_tt_db(sn))

    def all_prots_db(self):
        return os.path.join(self.pg_output_dir, "pg_gen-protein-seq-db.all", "protein-sequences.db")

    def g_t_tt_protseq_db(self, sn):
        return self._sqlite_helper(
            self.db_file_path_g_t_tt_db(sn),
            sequences=self.all_prots_db()
        )

    def ms_db(self, sn):
        return self._sqlite_helper(
            os.path.join(self.ms_output_dir, f"ms_results-db.{sn}", f"ms-results-{sn}.db"),
            meta_db=os.path.join(self.ms_output_dir, "ms_digest-samplesheets.all", f"ms-studies-meta-data.db")
        )
    
    def ms_db_protseqs(self, sn):
        return self._sqlite_helper(
            os.path.join(self.ms_output_dir, f"ms_results-db.{sn}", f"ms-results-{sn}.db"),
            meta_db=os.path.join(self.ms_output_dir, "ms_digest-samplesheets.all", f"ms-studies-meta-data.db"),
            seqs=self.all_prots_db()
        )
    
    def ms_db_coverage(self, sn):
        return self._sqlite_helper(
            os.path.join(self.ms_output_dir, f"ms_coverage-db.{sn}", f"ms-coverage-{sn}.db"),
        )
    
    def gtex_db(self):
        return self._sqlite_helper(
            os.path.join(self.gtex_dir, f"transcript_expression.db"),
        )
