import os.path
import sqlite3
from itertools import groupby

from openprot_pipelines.utils import SqliteHelper, TimeLogger

_il_translate_table = str.maketrans({"I": "1", "L": "1"})

def _il_replace_for_match(peptide_seq):
    return peptide_seq.translate(_il_translate_table)


def query_specificity(db, peptide_sequence, quiet=False):

    def fetch_prots(peptide_seq):
        with TimeLogger("fetch prots", quiet=quiet):
            return [
                o for o in db.execute(
                 """SELECT ps.protein_seq_id, ps.sequence
                    FROM fts_protein_seq_i_l il
                    join protein_seq ps on il.ROWID = ps.protein_seq_id
                    WHERE il.sequence_i_l like ?""",
                    (f'%{_il_replace_for_match(peptide_seq)}%',)
                ).fetchall()
            ]

    def _fetch_uniprots(prot_seq_ids):
        with TimeLogger("fetch UNI-prots", quiet=quiet):
            def gen():
                for p in prot_seq_ids:
                    for o in db.execute(
                        """select m.protein_seq_id
                           from g_t_tt.uniprot_accession_mapping m
                           where protein_seq_id = ?
                           """, (p,)
                    ):
                        yield o["protein_seq_id"]

            return set(gen())

    def fetch_originating_genes(prot_seq_ids):
        with TimeLogger("fetch origin", quiet=quiet):
            q = """
                 select
                    g.openprot_gene_id, tt.type, 
                    t.location_start, t.location_end, tt.protein_seq_id, tt.strand
                 from g_t_tt.transcript_translation tt
                 join g_t_tt.transcript t ON t.transcript_id=tt.transcript_id             
                 join g_t_tt.gene g on g.gene_id = t.gene_id
                 where
                   tt.protein_seq_id = ?                                          
            """

            def gen():
                for p in prot_seq_ids:
                    for o in db.execute(q, (p,)):
                        yield dict(o)

            return list(gen())

    def tt_types(tt_res):
        return {
            o["type"] for o in tt_res
        }

    def is_cryptic(types):
        return (
            ('cryptic' in types or 'isoform' in types) and
            ('reference' not in types)
        )

    def is_mixed_match(types):
        return (
            ('cryptic' in types or 'isoform' in types) and
            ('reference' in types)
        )

    no_hit_result = {
        "is_gene_specific": False,
        "is_mixed_match": False,
        "is_cryptic": False,
        "genes": None,
        "protein_seq_ids": None,
        "non_i_l_unamimous_segments": None,
        "log_msg": None
    }

    def no_hit_plus_log_msg(msg):
        return {
            ** no_hit_result,
            ** {"log_msg": msg}
        }

    prot_seq_rows = fetch_prots(peptide_sequence)

    if len(prot_seq_rows) == 0:
        return no_hit_plus_log_msg("no match")

    prot_seq_by_prot_id = {
        r["protein_seq_id"]: r["sequence"] for r in prot_seq_rows
    }

    prot_ids: set[int] = prot_seq_by_prot_id.keys()

    tt_res = fetch_originating_genes(list(prot_ids))

    tt_res_prot_seq_ids = {r["protein_seq_id"] for r in tt_res}

    types = tt_types(tt_res)
    is_mm = is_mixed_match(types)
    is_cry = is_cryptic(types)

    if is_mm:
        tt_res_without_cryptic_if_mixed_match = [
            r for r in tt_res
            if r["type"] == "reference"
        ]
    else:
        tt_res_without_cryptic_if_mixed_match = tt_res

    def non_unanimous_segments():
        """ Check peptides matching multiple proteins, considering I & L isobaric substitutions
        """
        # no point checking if there is only one other match, we still want to see if peptide matches 
        #if len(tt_res_without_cryptic_if_mixed_match) == 1:
        #    return True

        loose_peptide_seq = _il_replace_for_match(peptide_sequence)

        def gen():
            for tt in tt_res_without_cryptic_if_mixed_match:
                if tt["protein_seq_id"] in tt_res_prot_seq_ids: # there are no condition under which this is false
                    protein_seq = prot_seq_by_prot_id[tt["protein_seq_id"]]
                    idx_of_match = _il_replace_for_match(protein_seq).find(loose_peptide_seq)
                    if idx_of_match == -1:
                        raise Exception(f"Should have matched, problem with peptide ${peptide_sequence}")
                    pep_seq = protein_seq[idx_of_match:idx_of_match+len(peptide_sequence)+1]
                    if pep_seq:
                        yield pep_seq
                    else: # debug...
                        yield peptide_sequence, tt["protein_seq_id"], idx_of_match, len(protein_seq)

        return set(gen())

    def fetch_uniprots():

        excl_uniprot_ids = prot_ids - tt_res_prot_seq_ids

        if len(excl_uniprot_ids) == 0:
            return []

        return _fetch_uniprots(excl_uniprot_ids)

    if len(tt_res) == 0:
        up_res = fetch_uniprots()
        if len(up_res) > 1:
            return no_hit_plus_log_msg("uniprot multiple hits")
        if len(up_res) == 0:
            return no_hit_plus_log_msg("no match")

        return {
             "is_gene_specific": True,
             "is_mixed_match": False,
             "is_cryptic": False,
             "genes": None,
             "protein_seq_ids": up_res,
             "non_i_l_unamimous_segments": None,
             "log_msg": "uniprot excl"
        }

    if len(prot_ids) > 1:

        def gen_gene_set_per_prot():

            def prot_seq_id_accessor(o):
                return o["protein_seq_id"]

            for _, tts_rows_for_prot in groupby(
                sorted(
                    tt_res_without_cryptic_if_mixed_match,
                    key=prot_seq_id_accessor
                ),
                prot_seq_id_accessor
            ):
                yield {
                    row["openprot_gene_id"] for row in tts_rows_for_prot
                }

        gene_set_per_prot = list(gen_gene_set_per_prot())

        if len(gene_set_per_prot) == 0:
            common_genes_for_every_prot = []
        elif len(gene_set_per_prot) == 1:
            common_genes_for_every_prot = gene_set_per_prot[0]
        else:
            common_genes_for_every_prot = set.intersection(* gene_set_per_prot)

        if len(common_genes_for_every_prot) == 0:
            return no_hit_plus_log_msg("empty intersect")
        else:
            nus = non_unanimous_segments()

            if nus:
                return {
                    "is_gene_specific": True,
                    "is_mixed_match": is_mm,
                    "is_cryptic": is_cry,
                    "genes": common_genes_for_every_prot,
                    "protein_seq_ids": tt_res_prot_seq_ids,
                    "non_i_l_unamimous_segments": nus,
                    "log_msg": "non unanimous"
                }

    if is_cry:
        up_res = fetch_uniprots()

        if len(up_res) > 0:
            return {
              "is_gene_specific": True,
              "is_mixed_match": False,
              "is_cryptic": False,
              "genes": None,
              "protein_seq_ids": up_res,
              "non_i_l_unamimous_segments": None,
              "log_msg": "alt canceled by uniprot"
            }


    return {
       "is_gene_specific": True,
       "is_mixed_match": is_mm,
       "is_cryptic": is_cry,
       "genes": None,
       "non_i_l_unamimous_segments": None,
       "protein_seq_ids": tt_res_prot_seq_ids if is_mm else {
            tt["protein_seq_id"]
            for tt in tt_res
            if tt["type"] == "reference"
        },
        'log_msg': None
    }

# "/home/sleblanc/ms2rescore_bioplex/"

def test_with_test_peptides(limit=1000):

    # sur ip02:
    pipeline_homes = "/openprot-pipelines"

    #pipeline_home = "/home/maxou/dev/site-altorf/altorf"

    # relative paths in pipeline:
    g_t_tt = "pg_gen-g-t-tt-db.HS/genes-transcripts-transcript-translations-HS.db"
    test_peptides = "ms_create-peptide-test-set.all/test_peptides.db"
    all_prots = "pg_gen-protein-seq-db.all/protein-sequences.db"

    def db_in_pipeline(pipeline_instance_name, relative_path):
        p = os.path.join(pipeline_homes, pipeline_instance_name, "output", relative_path)
        print(p)
        return p

    with SqliteHelper(row_factory=sqlite3.Row) as db:

        db.attach(test_peptides=db_in_pipeline("ms", test_peptides))
        db.attach(g_t_tt=db_in_pipeline("pg", g_t_tt))
        db.attach(all_prots=db_in_pipeline("pg", all_prots))

        for row in db.execute(
            f"""select sequence 
                from test_peptides.test_peptides 
                where is_crap = 0 and (not sequence like '%L%') and (not sequence like '%I%')
                limit {limit}                
            """
        ):
            sequence = row["sequence"]
            with TimeLogger(f"query specificity of {sequence}"):
                query_specificity(db, sequence, quiet=True)

if __name__ == '__main__':
    test_with_test_peptides()
