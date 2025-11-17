from os.path import join as opj

from openprot_pipelines.utils import SqliteHelper

release_label = "0.0"


def get_db_path(release_label, species_sn, alias):

    releases_base_dir = opj(f"/openprot-pipelines", release_label)

    if alias == "search":
        return opj(releases_base_dir, "ui", "output", f"pg_gen-g-t-tt-db.{species_sn}", f"search-{species_sn}")
    if alias == "proteins":
        return opj(releases_base_dir, "pg", "output", "pg_gen-protein-seq-db.all", "protein-sequences.db")


class DatabasesRepo:

    def __init__(self):
        releases_base_dir = opj(f"/openprot-pipelines", release_label)
        co = DryPipe.load_pipeline(opj(releases_base_dir, "do"))

        all_sns = []

        self.co_db_by_sn = {
            task.input.species_sn: task.out.conservation_db
            for task in self.co.query("co_gen-paralogs-db.{}")
        }


def open_search_db(species_sn):
    db = SqliteHelper(":memory:")
    db.execute("pragma query_only = on")
    db.attach(
        search=get_db_path(release_label, species_sn, "search"),
        proteins=get_db_path(release_label, species_sn, "proteins")
    )
    return db


def search(
    species_sn,
    free_text,
    prot_seq_ids=[],
    only_refseq=False, only_enembl=False, only_tt_type=None, only_evidence=None
):
    with open_search_db(species_sn) as db:
        if free_text is not None:
            q = f"""
                select
                    s.searchable_accessions,
                    p.*
                from search.fts_protein_search s
                join protein_search p
                    on p.transcript_translation_id = s.transcript_translation_id
                where         
                    s.searchable_accessions like ?
                limit 20
            """
            db.execute(q, (f"%{free_text}%",))

        elif len(prot_seq_ids) > 0:
            q = f"""
                select                
                    p.*
                from search.protein_search p                
                where         
                    p.protein_seq_id in ?                
            """

            db.execute(q, tuple(prot_seq_ids))
