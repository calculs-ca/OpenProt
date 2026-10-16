from ast import literal_eval
import json
import os
import sqlite3
from itertools import groupby
import logging
import pickle
from pathlib import Path

from starlette.responses import Response, PlainTextResponse, JSONResponse, FileResponse, HTMLResponse
from fastapi import APIRouter
from starlette.staticfiles import StaticFiles

from openprot_pipelines import SPECIES_ID_BY_SN
from openprot_pipelines.databases import Databases
from openprot_pipelines.api.protein_search import ProtSearchQueryGenerator
from openprot_pipelines.utils import get_file_block, sqlite_in_list

pipelines_base_dir = os.environ["PIPELINES_BASE_DIR"]
MS_MGF_DIR = os.environ["MS_MGF_DIR"]

logger = logging.getLogger(__file__)

class PrettyJSONResponse(Response):
    media_type = "application/json"

    def render(self, content) -> bytes:
        return json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
            separators=(", ", ": "),
        ).encode("utf-8")


peak_ann_dtypes = {
    'Peak Annotation':str,
    'Type':str,
    'Subtype':str,
    'Number':lambda x: 0 if not x else int(x),
    'Neutral losses':str,
    'Name':str,
    'Fragment Charge':int,
    'Theoretic m/z':float,
    'm/z':float,
    'Intensity':float,
    'm/z Error (Da)':float
}
psm_attr_dtypes = {
    'Rank':int,
    'Protein(s)':str,
    'Sequence':str,
    'Missed Cleavages':str,
    'Modified Sequence':str,
    'Variable Modifications':str,
    'Fixed Modifications':str,
    'Spectrum File':str,
    'Spectrum Title':str,
    'Spectrum Scan Number':str,
    'RT':float,
    'm/z':float,
    'Measured Charge':lambda x: 'na' if not x else int(x[:-1]),
    'Total Spectrum Intensity':float,
    'Intensity Coverage [%]':float,
    'Maximal Spectrum Intensity':float,
    'Identification Charge':lambda x: int(x[:-1]),
    'Theoretical Mass':float,
    'Precursor m/z Error [ppm]':float,
    'Precursor m/z Error [Da]':float,
    'Algorithm Score':str,
    'Algorithm Confidence [%]':float,
    'Delta Confidence [%]':float,
    'Decoy':int,
    'Localization Confidence':str,
    'Probabilistic PTM score':str,
    'D-score':str,
    'Confidently Localized Modification Sites':str,
    '# Confidently Localized Modification Sites':str,
    'Score':float,
    'Raw score':float,
    'Confidence [%]':float,
    'Validation':str
}


def set_dtypes(df, dtypes):    
    for field in df:
        try:
            df[field] = dtypes[field](df[field])
        except ValueError as e:
            print(field, e)
    return df

def sanitize_spectrum_title(st):
    if 'scan=' in st:
        return st.split('scan=')[-1]
    return st

def parse_mgf_block(mgf_block):
    mgf_block = mgf_block.decode("utf-8").split('\n')
    spectrum = {'m/z':[], 'intensity':[]}
    for line in mgf_block:
        line = line.split('=')
        if len(line) == 2:
            spectrum.update({line[0]:line[1]})
        else:
            line = line[0].split()
            if len(line) < 2: # skip empty lines and other random non peak lines
                continue
            mz, intensity = [float(x) for x in line]
            spectrum['m/z'].append(mz)
            spectrum['intensity'].append(intensity)
    if 'TITLE' in spectrum:
        spectrum['TITLE'] = sanitize_spectrum_title(spectrum['TITLE'])
    return spectrum


def parse_report_block(report_block):
    report_block = report_block.decode("utf-8").split('\n')
    report_block = [x.split('\t') for x in report_block if x]
    psm = set_dtypes(dict(zip(psm_attr_dtypes, report_block[0][1:])), psm_attr_dtypes)
    peak_anns = []
    for line in report_block[2:]:
        line = line[1:-1]
        peak_anns.append(
            set_dtypes(dict(zip(peak_ann_dtypes, line)), peak_ann_dtypes)
        )
    psm.update({'peak_anns': peak_anns})
    psm['Spectrum Title'] = sanitize_spectrum_title(psm['Spectrum Title'])
    return psm


def init_routes(prefix, app):

    is_production = False

    app.mount("/api/2.0/files", StaticFiles(directory=f"/{pipelines_base_dir}", html=True), name="files")

    static_root = Path(__file__).parent.parent.parent.parent.joinpath("site").joinpath("_site")

    with open("/openprot-pipelines-ssd/v3.0/ms/report_paths.json", "r") as f:
        report_paths = json.load(f)

    with open("/openprot-pipelines-ssd/v3.0/ms/report_paths_dmo.json", "r") as f:
        report_paths_dmo = json.load(f)

    try:

        p1 = os.path.join(pipelines_base_dir, 'alphaomega.pkl')
        logger.info("will load pickle %s", p1)
        with open(p1, 'rb') as p:
            structure_alphaomega = pickle.load(p)

    except Exception as ex:
        logger.error("could not load pickle", ex)

    static_file_router = APIRouter()

    @static_file_router.get("/")
    @static_file_router.get("/proteins/{s:path}")
    @static_file_router.get("/downloads")
    @static_file_router.get("/downloads/{s:path}")
    @static_file_router.get("/documentation")
    @static_file_router.get("/contact")
    @static_file_router.get("/publications")
    @static_file_router.get("/legal")
    @static_file_router.get("/ms-status")
    @static_file_router.get("/ms-status/{s:path}")
    def html_index(s=""):
        return FileResponse(os.path.join(
            static_root, "index.html"
        ))

    @static_file_router.get("/jbrowse")
    def all_other_files():
        return FileResponse(os.path.join(
            static_root, "jbrowse", "index.html"
        ))

    # https://api.openprot.org/api/2.0/files/iupred_idrs/057219.csv

    @static_file_router.get("/static/{f:path}")
    def all_other_files(f):
        return FileResponse(os.path.join(
            static_root, f
        ))

    @static_file_router.get("/img/{f:path}")
    def all_other_files(f):
        return FileResponse(os.path.join(
            static_root, "img", f
        ))


    app.include_router(static_file_router)

    router = APIRouter(prefix=prefix)

    databases = Databases(pipelines_base_dir)

    json_response_class = JSONResponse if is_production else PrettyJSONResponse

    @router.get("/{species_sn}/search_proteins/{query:path}", response_class=json_response_class)
    def search_proteins(species_sn: str, query: str):
        return ProtSearchQueryGenerator.execute(databases, species_sn, query)

    @router.get("/debug/{species_sn}/search_proteins/{query:path}", response_class=PlainTextResponse)
    def search_proteins(species_sn: str, query: str):
        return ProtSearchQueryGenerator.execute(databases, species_sn, query, is_debug=True)

    @router.get("/{species_sn}/pre_search_by_accession/{query}", response_class=json_response_class)
    def pre_search_by_accession(species_sn: str, query: str):

        with databases.search_db(species_sn) as db:
            q = f"""
                select                
                    p.protein_seq_id,
                    s.searchable_accessions
                from fts_protein_search s
                join protein_search p
                    on p.transcript_translation_id = s.transcript_translation_id
                where         
                    s.searchable_accessions like ?
                order by protein_seq_id
                limit 12
            """

            query = query.upper()

            def gen():
                for row in db.execute(q, (f"%{query}%",)):
                    for a in row["searchable_accessions"].split(" "):
                        type_prefix = a[0:1]
                        accession = a[2:]
                        if query in accession.upper():
                            yield accession, type_prefix

            return [list(t) for t in set(gen())]

    def _assign_protein_accessions_to_blast_rows(db, list_of_blast_rows, species_sn, is_for):

        if len(list_of_blast_rows) == 0:
            return []

        def gen_prot_ids():
            for o in list_of_blast_rows:
                yield o["qseqid"]
                yield o["sseqid"]

        protein_seq_ids = list(set(gen_prot_ids()))

        # fetch all non uniprot accessions:

        prot_seq_ids_to_accessions = {
            row["protein_seq_id"]: row["accession"]
            for row in db.execute(
                f"""
                    select protein_seq_id, accession 
                    from am.protein_accession_map 
                    where protein_seq_id in {sqlite_in_list(protein_seq_ids)}
                """,
                tuple(protein_seq_ids)
            )
        }

        # missing accessions are assumed to be uniprot :
        missing_uniprot_protein_seq_ids = []
        uniprot_rows_by_tuple_protein_seq_id_species_id = {}

        def accession_resolver_func(o, qseqid_or_sseqid, qseq_a_or_sseq_a):

            def resolve_uniprot_accession_func(protein_seq_id, species_id):

                missing_uniprot_protein_seq_ids.append(protein_seq_id)

                def resolve_uniprot_accession():
                    accession = uniprot_rows_by_tuple_protein_seq_id_species_id[(protein_seq_id, species_id)]
                    if accession is None:
                        raise Exception(f"no accession found for prot {protein_seq_id}, species {species_id}")
                    return accession

                return resolve_uniprot_accession

            protein_seq_id = o[qseqid_or_sseqid]
            a = prot_seq_ids_to_accessions.get(protein_seq_id)
            if a is not None:
                return lambda: a
            else:
                if is_for == "paralogs":
                    species_id = SPECIES_ID_BY_SN[species_sn]
                elif is_for == "orthologs":
                    if qseqid_or_sseqid == "qseqid":
                        species_id = SPECIES_ID_BY_SN[species_sn]
                    elif qseqid_or_sseqid == "sseqid":
                        species_id = o["subject_species_id"]
                    else:
                        raise Exception(f"invalid qseqid_or_sseqid arg: {qseqid_or_sseqid}")
                else:
                    raise Exception(f"invalid is_for arg: {is_for}")

                return resolve_uniprot_accession_func(protein_seq_id, species_id)

        for o in list_of_blast_rows:
            o["qseq_a"] = accession_resolver_func(o, "qseqid", "qseq_a")
            o["sseq_a"] = accession_resolver_func(o, "sseqid", "sseq_a")

        # fetch all (missing / non resolved) uniprot accessions :
        for uniprot_row in db.execute(
            f"""
                select protein_seq_id, species_id, accessions
                from am.uniprot_protein_accession_map 
                where protein_seq_id in {sqlite_in_list(missing_uniprot_protein_seq_ids)}
            """,
            tuple(missing_uniprot_protein_seq_ids)
        ):
            uniprot_rows_by_tuple_protein_seq_id_species_id[
                (uniprot_row["protein_seq_id"], uniprot_row["species_id"])
            ] = uniprot_row["accessions"]

        # all funcs in qseq_a and sseq_a, are now resolvable, resove all:
        for o in list_of_blast_rows:
            o["qseq_a"] = o["qseq_a"]()
            o["sseq_a"] = o["sseq_a"]()

        return list_of_blast_rows

    @router.get("/proteins/{protein_seq_id}/alphaomega", response_class=PlainTextResponse)
    def alphaomega(protein_seq_id: int):
        if protein_seq_id in structure_alphaomega:
            return structure_alphaomega[protein_seq_id]
        return 'NA'
    
    @router.get("/proteins/{protein_seq_id}/subcell_location", response_class=json_response_class)
    def subcell_loc(protein_seq_id: int):
        with databases.subcell_location() as db:
            row = db.execute("select * from deeploc2 d where d.protein_seq_id = ?", (protein_seq_id,)).fetchone()
            if row is None:
                return None

            loc = dict(row)

            # DeepLoc 2.0 also predicts membrane association (soluble, peripheral,
            # transmembrane, lipid-anchored). The scores live in a companion table,
            # deeploc2_1. Fall back to the localization-only row for databases
            # produced before that table existed.
            try:
                extra = db.execute(
                    "select peripheral, transmembrane, lipid_anchor, soluble from deeploc2_1 where protein_seq_id = ?",
                    (protein_seq_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                extra = None

            if extra is not None:
                loc.update(dict(extra))

            return loc
    

    @router.get("/{species_sn}/proteins/{protein_seq_id}/orthologs", response_class=json_response_class)
    def orthologs(species_sn: str, protein_seq_id: int):

        with databases.conservation_orthologs_db(species_sn) as db:
            return _assign_protein_accessions_to_blast_rows(db, [
                dict(row)
                for row in db.execute(
                    "select o.* from orthologs o where o.qseqid = ?",
                    (protein_seq_id,)
                )
            ], species_sn, is_for='orthologs')

    @router.get("/{species_sn}/proteins/{protein_seq_id}/paralogs", response_class=json_response_class)
    def paralogs(species_sn: str, protein_seq_id: int):

        with databases.conservation_paralogs_db(species_sn) as db:
            return _assign_protein_accessions_to_blast_rows(db, [
                dict(row)
                for row in db.execute(
                    "select o.* from paralogs o where o.qseqid = ? order by o.bitscore desc",
                    (protein_seq_id,)
                )
            ], species_sn, is_for='paralogs')

    @router.get("/{species_sn}/proteins/{protein_seq_id}/orbl", response_class=json_response_class)
    def orbl(species_sn: str, protein_seq_id: int):

        orbl_dbh = databases.orbl_db(species_sn)
        if orbl_dbh is None:
            return []

        with orbl_dbh as db:
            return [
                dict(row)
                for row in db.execute(
                    "select * from orbl_scores o where o.protein_seq_id = ?",
                    (protein_seq_id,)
                )
            ]

    @router.get("/proteins/{protein_seq_id}/domains", response_class=json_response_class)
    def domains(protein_seq_id: int):

        with databases.domains_db() as db:
            row = db.execute("select * from domains d where d.protein_seq_id = ?", (protein_seq_id,)).fetchone()
            if row is None:
                return []

        block_number = row["block_number"]

        r = get_file_block(
            os.path.join(
                pipelines_base_dir,
                "dp",
                "output",
                f"dp_interpro.all-{block_number}",
                "indexable_interpro_out.json"
            ),
            row["offset_start"],
            row["offset_end"]
        )

        return Response(content=r, media_type="application/json")


    @router.get("/proteins/{protein_seq_id}/slims", response_class=json_response_class)
    def slims(protein_seq_id: int):
        with databases.slims_db() as db:
            rows = db.execute('''select
                    s.protein_seq_id,
                    s.slim_seq,
                    s.slim_start,
                    s.slim_end,
                    s.is_valid,
                    e.regular_expression,
                    e.elm_id,
                    e.FunctionalSiteName,
                    e.Description,
                    e.Probability
                    from slims s join elm_info e on s.elm_class_index=e.elm_class_index 
                    where s.protein_seq_id = ?
                    order by s.slim_start, s.slim_end
                              ''', (protein_seq_id,))
            
            if rows is None:
                return []
            return [dict(r) for r in rows]

#modifying
    @router.get("/{species_sn}/proteins/{protein_seq_id}/external_sources", response_class=json_response_class)
    def ext_sources(species_sn: str, protein_seq_id: int):
        with databases.external_sources() as db:
            row = db.execute("""
                SELECT uorfdb_id, smprot_id, sorf_id, nuorfdb_id
                FROM ext_link  
                WHERE ext_link.protein_seq_id = ? and ext_link.species_code = ?
                """, (protein_seq_id, species_sn,)).fetchone()
            if row is None:
                return {}

            return dict(row)



    @router.get("/{species_sn}/proteins/{protein_seq_id}/ms_coverage", response_class=json_response_class)
    def ms_coverage(species_sn: str, protein_seq_id: int, search: str = "closed"):
        # Closed-search coverage lives in `coverage`, DMO in `coverage_dmo`.
        # Both tables are in the main MS results DB (ms_db).
        coverage_table = "coverage_dmo" if search == "dmo" else "coverage"
        try:
            with databases.ms_db(species_sn) as db:
                row = db.execute(f"""
                    SELECT * 
                    FROM {coverage_table} c 
                    WHERE c.protein_seq_id = ?
                    """, (protein_seq_id,)).fetchone()
                if row is None:
                    return {}

                return dict(row)
        except:
            return {'n_studies':0, 'n_detected_unique_peps':0, 'theoretical_coverage':0, 'detected_coverage':0}


    @router.get("/{species_sn}/proteins/{protein_seq_id}/evidence_summary", response_class=json_response_class)
    def evidence_summary(species_sn: str, protein_seq_id: int):
        with databases._sqlite_helper(databases.ui_db(species_sn)) as db:
            row = db.execute("""
                SELECT ps.ms_score, ps.rs_score, ps.domains_detected_count
                FROM protein_search ps 
                WHERE ps.protein_seq_id = ?
                """, (protein_seq_id,)).fetchone()
            if row is None:
                return {}

            return dict(row)


    @router.get("/{species_sn}/proteins/{protein_seq_id}/prot_psms", response_class=json_response_class)
    def prot_psms(species_sn: str, protein_seq_id: int, search: str = "closed"):

        # Select the closed-search or DMO (open/mass-offset) tables.
        if search == "dmo":
            map_table, psm_table = "prot_psm_score_dmo", "peptide_spectrum_matches_dmo"
        else:
            map_table, psm_table = "prot_psm_score", "peptide_spectrum_matches"

        # Cross-search flag: compare_searches_psms pairs a closed PSM with its
        # DMO counterpart (psm_id_closed / psm_id_dmo) plus a diff code
        # (0 same, 1 different, 2 only-one-side). Join on the psm_id column for
        # the current search and null-check the other side to know whether the
        # spectrum was also identified in the other search type.
        this_psm_col = "psm_id_dmo" if search == "dmo" else "psm_id_closed"
        other_psm_col = "psm_id_closed" if search == "dmo" else "psm_id_dmo"

        with databases.ms_db(species_sn) as db:
            # compare_searches_psms is a newer table that may be absent from
            # older MS DBs; skip the join (returning constant NULLs) when it
            # isn't present so the endpoint still works.
            try:
                has_compare = db.execute(
                    "SELECT 1 FROM compare_searches_psms LIMIT 1"
                ).fetchone() is not None
            except Exception:
                has_compare = False

            if has_compare:
                compare_cols = f"""
                    , CASE WHEN css.{other_psm_col} IS NOT NULL THEN 1 ELSE 0 END AS found_in_other_search
                    , css.diff AS cross_search_diff
                """
                compare_join = f"""
                    LEFT JOIN compare_searches_psms css
                      ON css.{this_psm_col} = psm.psm_id
                """
            else:
                compare_cols = ", 0 AS found_in_other_search, NULL AS cross_search_diff"
                compare_join = ""

            # Fast path: denormalized protein->PSM map indexed by
            # (protein_seq_id, psm_score DESC) gives the top PSMs as an indexed
            # scan (no full-table scan, no big sort). Falls back to the
            # peptide_prot join when the map hasn't been built for this DB.
            has_map = False
            try:
                has_map = db.execute(
                    f"SELECT 1 FROM {map_table} LIMIT 1"
                ).fetchone() is not None
            except Exception:
                has_map = False

            if has_map:
                rows = db.execute(f"""
                       SELECT DISTINCT d.psm_id, pep.sequence, COALESCE(psm.peptidoform, pep.sequence) AS peptidoform, psm.experiment_id, psm.study_id, psm.scan_number, d.psm_score, pp.is_unique
                       {compare_cols}
                       FROM {map_table} d
                       JOIN {psm_table} psm ON psm.psm_id = d.psm_id
                       JOIN peptides pep ON pep.peptide_id = d.peptide_id
                       LEFT JOIN peptide_prot pp
                         ON pp.peptide_id = d.peptide_id AND pp.protein_seq_id = d.protein_seq_id
                       {compare_join}
                       WHERE d.protein_seq_id = ?
                       ORDER BY d.psm_score DESC
                       LIMIT 1000
                       """, (protein_seq_id,))
            else:
                rows = db.execute(f"""
                       SELECT DISTINCT psm.psm_id, pep.sequence, COALESCE(psm.peptidoform, pep.sequence) AS peptidoform, psm.experiment_id, psm.study_id, psm.scan_number, psm.psm_score, pp.is_unique
                       {compare_cols}
                       FROM {psm_table} psm
                       JOIN peptides pep ON psm.peptide_id = pep.peptide_id
                       LEFT JOIN peptide_prot pp
                         ON pp.peptide_id = psm.peptide_id AND pp.protein_seq_id = ?
                       {compare_join}
                       WHERE psm.peptide_id IN (
                           SELECT peptide_id FROM peptide_prot WHERE protein_seq_id = ?
                       )
                       ORDER BY psm.psm_score DESC
                       LIMIT 1000
                       """, (protein_seq_id, protein_seq_id))
            if rows is None:
                return []

            return list(rows)
    

    @router.get("/{species_sn}/proteins/{protein_seq_id}/prot_mods_dmo", response_class=json_response_class)
    def prot_mods_dmo(species_sn: str, protein_seq_id: int):

        with databases.ms_db(species_sn) as db:
            rows = db.execute("""
                   SELECT s.protmod_id, s.protein_seq_id, s.mod_mass_spec_id, s.mod_prot_pos,
                          s.psm_count, s.study_count, s.mod_category,
                          u.unimod_id, u.full_name, u.mass, u.mod_type, u.specificity, u.unimod_link
                   FROM protein_modification_summary_DMO s
                   LEFT JOIN unimod_db.unimod u ON u.mod_mass_spec_id = s.mod_mass_spec_id
                   WHERE s.protein_seq_id = ?
                   """, (protein_seq_id,))
            mods = [] if rows is None else list(rows)

            # Peptide-level counts (DMO): detected vs. modified, for this protein.
            detected_peptides = db.execute("""
                   SELECT COUNT(DISTINCT psm.peptide_id)
                   FROM peptide_spectrum_matches_dmo psm
                   WHERE psm.peptide_id IN (
                       SELECT peptide_id FROM peptide_prot WHERE protein_seq_id = ?
                   )
                   """, (protein_seq_id,)).fetchone()[0]

            modified_peptides = db.execute("""
                   SELECT COUNT(DISTINCT psm.peptide_id)
                   FROM psm_modifications_dmo mm
                   JOIN peptide_spectrum_matches_dmo psm ON psm.psm_id = mm.psm_id
                   WHERE psm.peptide_id IN (
                       SELECT peptide_id FROM peptide_prot WHERE protein_seq_id = ?
                   )
                   """, (protein_seq_id,)).fetchone()[0]

            return {
                "mods": mods,
                "detected_peptides": detected_peptides,
                "modified_peptides": modified_peptides,
            }


    @router.get("/{species_sn}/proteins/{protein_seq_id}/mod_heatmap_dmo", response_class=json_response_class)
    def mod_heatmap_dmo(species_sn: str, protein_seq_id: int):
        # Study/experiment x modification detection heatmap for one protein.
        #
        # Ports the logic of src/openprot_pipelines/mass_spec/dmo_src/mod_heatmaps.ipynb
        # to a live DB query: for every DMO PSM mapped to this protein, count the
        # distinct PSMs that carry each modification, grouped by study (or by
        # experiment when the protein was only seen in a single study). The
        # front-end normalizes each row (per group) and renders the matrix as a
        # heatmap under the PTM lollipop figure.

        # Minimum number of distinct studies required to group by study; below
        # this we break the single study down by experiment instead (mirrors the
        # notebook's y_threshold).
        Y_THRESHOLD = 2

        with databases.ms_db(species_sn) as db:
            # Fast path: use the denormalized protein->PSM map when present
            # (indexed lookup). Fall back to joining peptide_prot directly when
            # the map hasn't been built for this DB (mirrors prot_psms).
            has_map = False
            try:
                has_map = db.execute(
                    "SELECT 1 FROM prot_psm_score_dmo LIMIT 1"
                ).fetchone() is not None
            except Exception:
                has_map = False

            if has_map:
                rows = db.execute("""
                       SELECT psm.study_id, psm.experiment_id, mm.modification_id, mm.psm_id,
                              u.full_name, u.mass, u.specificity, u.unimod_id, u.unimod_link
                       FROM prot_psm_score_dmo d
                       JOIN psm_modifications_dmo mm ON mm.psm_id = d.psm_id
                       JOIN peptide_spectrum_matches_dmo psm ON psm.psm_id = d.psm_id
                       LEFT JOIN unimod_db.unimod u ON u.modification_id = mm.modification_id
                       WHERE d.protein_seq_id = ?
                       """, (protein_seq_id,))
            else:
                rows = db.execute("""
                       SELECT psm.study_id, psm.experiment_id, mm.modification_id, mm.psm_id,
                              u.full_name, u.mass, u.specificity, u.unimod_id, u.unimod_link
                       FROM peptide_spectrum_matches_dmo psm
                       JOIN psm_modifications_dmo mm ON mm.psm_id = psm.psm_id
                       LEFT JOIN unimod_db.unimod u ON u.modification_id = mm.modification_id
                       WHERE psm.peptide_id IN (
                           SELECT peptide_id FROM peptide_prot WHERE protein_seq_id = ?
                       )
                       """, (protein_seq_id,))
            records = [] if rows is None else [dict(r) for r in rows]

            if not records:
                return {"group_column": "study_id", "rows": [], "columns": [], "matrix": []}

            # Group by study, or by experiment if the protein was only observed
            # in a single study (so a rich per-experiment breakdown is shown).
            distinct_studies = {r["study_id"] for r in records}
            group_key = "experiment_id" if len(distinct_studies) < Y_THRESHOLD else "study_id"

            # Count distinct PSMs per (group, modification). A PSM carrying the
            # same modification at several sites is counted once per modification.
            from collections import defaultdict
            cell_psms = defaultdict(lambda: defaultdict(set))   # group -> mod_id -> {psm_id}
            mods_meta = {}                                       # mod_id -> descriptive columns
            for r in records:
                g = r[group_key]
                mid = r["modification_id"]
                cell_psms[g][mid].add(r["psm_id"])
                if mid not in mods_meta:
                    mods_meta[mid] = {
                        "modification_id": mid,
                        "full_name": r["full_name"],
                        "mass": r["mass"],
                        "specificity": r["specificity"],
                        "unimod_id": r["unimod_id"],
                        "unimod_link": r["unimod_link"],
                    }

            # Cell value = number of distinct PSMs. Row total = sum of cells
            # (a PSM contributes once per distinct modification it carries),
            # matching the notebook's per-row sum used for normalization.
            counts = {g: {mid: len(psms) for mid, psms in by_mod.items()}
                      for g, by_mod in cell_psms.items()}

            # Order columns and rows by descending total so the densest signal
            # sits top-left (the notebook clusters; here a total-based order is a
            # stable, dependency-free approximation for the web view).
            col_totals = defaultdict(int)
            for by_mod in counts.values():
                for mid, c in by_mod.items():
                    col_totals[mid] += c
            ordered_mids = sorted(col_totals, key=lambda m: col_totals[m], reverse=True)

            row_totals = {g: sum(by_mod.values()) for g, by_mod in counts.items()}
            ordered_groups = sorted(row_totals, key=lambda g: row_totals[g], reverse=True)

            # Human-readable row labels. Studies -> dataset identifier (e.g. a
            # PXD accession); experiments already store their name in the PSM row.
            labels = {}
            if group_key == "study_id":
                srows = db.execute("""
                       SELECT id, dataset_identifier FROM meta_db.studies WHERE id IN (%s)
                       """ % ",".join("?" * len(ordered_groups)), tuple(ordered_groups))
                labels = {sr["id"]: sr["dataset_identifier"] for sr in (srows or [])}

            columns = [mods_meta[mid] for mid in ordered_mids]
            out_rows = [{
                "id": g,
                "label": labels.get(g, str(g)),
                "total": row_totals[g],
            } for g in ordered_groups]
            matrix = [[counts[g].get(mid, 0) for mid in ordered_mids] for g in ordered_groups]

            return {
                "group_column": group_key,
                "rows": out_rows,
                "columns": columns,
                "matrix": matrix,
            }


    @router.get("/{species_sn}/unimod", response_class=json_response_class)
    def unimod(species_sn: str):

        # Descriptive metadata for every Unimod modification known to this
        # species' MS database, keyed by the Unimod accession (unimod_id). The
        # table lives in the attached unimod.db. Consumers (e.g. the spectrum
        # viewer's modified-peptide table) use it to show the canonical
        # modification description instead of a client-side lookup.
        #
        # The `flag` column is created by pandas to_sql (populate_unimod_db),
        # which preserves the dataframe name "flags" instead of the schema's
        # "flag", so resolve the real column at runtime and surface it as
        # `flag` for a stable API shape.
        with databases.ms_db(species_sn) as db:
            flag_col = "flag"
            try:
                db.execute("SELECT flag FROM unimod_db.unimod LIMIT 1")
            except Exception:
                flag_col = "flags"
            rows = db.execute(f"""
                   SELECT unimod_id, full_name, mass, specificity, position_scope,
                          mod_type, mod_mass_spec_id, {flag_col} AS flag
                   FROM unimod_db.unimod
                   WHERE unimod_id IS NOT NULL
                   """)
            return [] if rows is None else [dict(row) for row in rows]
    

    @router.get("/{species_sn}/psms/{psm_id}", response_class=json_response_class)
    def psm(species_sn: str, psm_id: int, search: str = "closed"):

        # Select the closed-search or DMO (open/mass-offset) PSM table.
        psm_table = "peptide_spectrum_matches_dmo" if search == "dmo" else "peptide_spectrum_matches"

        with databases.ms_db(species_sn) as db:
            row = db.execute(f"""
                   SELECT  
                       psm.study_id, psm.experiment_id, psm.psm_pep, psm.spectrum_block_start, psm.spectrum_block_end, 
                       psm.spec_annotation_block_start, psm.spec_annotation_block_end, exp.dataset_path, exp.experiment_name
                   FROM {psm_table} psm
                   JOIN meta_db.experiments exp ON psm.experiment_id = exp.experiment_name
                   WHERE psm_id = ?
                   """, (psm_id,)).fetchone()
            if row is None:
                return {'spectrum': 'psm not found'}

            spectrum = get_file_block(
                os.path.join(MS_MGF_DIR, row["dataset_path"]),
                row["spectrum_block_start"],
                row["spectrum_block_end"]
            )

            # DMO uses a separate report-paths manifest.
            if search == "dmo":
                report_path = report_paths_dmo[row['experiment_id']]
            else:
                report_path = report_paths[row['experiment_id']]

            spec_ann = get_file_block(
                report_path,
                row["spec_annotation_block_start"],
                row["spec_annotation_block_end"]
            )

            return {
                'PEP': row['psm_pep'],
                'spectrum' : parse_mgf_block(spectrum),
                'spec_ann': parse_report_block(spec_ann)
            }

    @router.get("/{species_sn}/proteins/{protein_seq_id}/transcripts", response_class=json_response_class)
    def transcripts(species_sn: str, protein_seq_id: int):

        with databases.g_t_tt_db(species_sn) as db:
            q = """
                select                     
                    t.transcript_id,
                    t.accession,
                    t.segments,
                    t.strand,
                    tt.frame,
                    t.type,
                    tt.as_kosak_motif,
                    tt.high_eff_tis_motif,
                    t.annotation_source                    
                from transcript t
                join transcript_translation tt on tt.transcript_id = t.transcript_id
                where tt.protein_seq_id = ?                
            """
            rows = [dict(row) for row in db.execute(q, (protein_seq_id,))]

        trxp_accessions = [row['accession'].split(".")[0] for row in rows]
        gtex_available = set()
        if trxp_accessions:
            with databases.gtex_db() as db:
                ph = ", ".join("?" for _ in trxp_accessions)
                gtex_available = {
                    r['transcript_acc']
                    for r in db.execute(
                        f"SELECT transcript_acc FROM gtex WHERE transcript_acc IN ({ph})",
                        tuple(trxp_accessions)
                    )
                }
        for row in rows:
            row.update({
                'gtex_available': row['accession'].split(".")[0] in gtex_available
            })

        return rows


    @router.get("/{species_sn}/proteins/{protein_seq_id}/details", response_class=json_response_class)
    def prot_details(species_sn: str, protein_seq_id: int):

        with databases.g_t_tt_protseq_db(species_sn) as db:
            q = """
                select
                    tt.accession,
                    tt.type,
                    tt.location_chr,
                    tt.location_start,
                    tt.location_end,
                    tt.strand,
                    g.symbol,
                    g.accession as gene_accession,
                    ps.sequence,
                    ps.iep,
                    ps.weight,
                    u.accessions as uniprot_accessions,
                    tt.segments
                from transcript_translation tt
                join transcript t on t.transcript_id = tt.transcript_id
                join gene g on g.gene_id = t.gene_id
                join sequences.protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
                left outer join uniprot_accession_mapping u on u.protein_seq_id = tt.protein_seq_id and u.accessions is not null
                where tt.protein_seq_id = ?
            """
            rows = [dict(row) for row in db.execute(q, (protein_seq_id,))]

            return rows
        
    @router.get("/{species_sn}/proteins/{protein_seq_id}/transcripts_proteins", response_class=json_response_class)
    def transcripts_proteins(species_sn: str, protein_seq_id: int):

        with databases._sqlite_helper(
            databases.db_file_path_g_t_tt_db(species_sn), ui_db=databases.ui_db(species_sn)
        ) as db:
        
            q = """
                SELECT DISTINCT 
                    tt.protein_seq_id as protein_seq_id, 
                    tt.accession as prot_acc,
                    tt.segments as prot_segments,
                    tt.type as prot_type,
                    ps.ms_score as ms_score, 
                    ps.rs_score as rs_score, 
                    ps.combined_evidence_score as combined_evidence_score,
                    t.accession as trans_accession,
                    t.transcript_id as transcript_id,
                    t.segments as transcript_segments,
                    tt.strand as strand,
                    t.rna_seq
                FROM transcript_translation tt
                JOIN transcript t ON tt.transcript_id = t.transcript_id 
                JOIN protein_search ps on ps.protein_seq_id = tt.protein_seq_id
                WHERE t.transcript_id in (
                    SELECT DISTINCT tt.transcript_id
                    FROM transcript_translation tt
                    WHERE tt.protein_seq_id = ?
                )
                ORDER BY ps.combined_evidence_score DESC;
            """
            rows = db.execute(q, (protein_seq_id,))
            return [dict(x) for x in rows]


    @router.get("/{species_sn}/proteins/{protein_seq_id}/ribocrypt", response_class=json_response_class)
    def ribocrypt(species_sn: str, protein_seq_id: int):

        with databases._sqlite_helper(
            databases.db_file_path_g_t_tt_db(species_sn), ui_db=databases.ui_db(species_sn), ribo_db=databases.ribocrypt_db(species_sn)
        ) as db:
        
            q = """
                SELECT DISTINCT 
                    tt.transcript_translation_id as tt_id, 
                    tt.accession as prot_acc,
                    tt.segments as prot_segments,
                    t.accession as trans_accession,
                    t.transcript_id as transcript_id,
                    t.segments as transcript_segments,
                    tt.strand as strand,
                    rc.quality_score,
                    rc.PIF,
                    rc.UNI,
                    rc.DROPOFF,
                    rc.Measured_TE,
                    rc.RiboNN_TE
                FROM transcript_translation tt
                JOIN transcript t ON tt.transcript_id = t.transcript_id 
                JOIN orfs_scores rc on rc.transcript_translation_id = tt.transcript_translation_id
                WHERE tt.protein_seq_id = ?
                ;
            """
            rows = db.execute(q, (protein_seq_id,))
            return [dict(x) for x in rows]


    @router.get("/{species_sn}/proteins/{transcript_translation_id}/ribocrypt_details", response_class=json_response_class)
    def ribocrypt_details(species_sn: str, transcript_translation_id: int):

        with databases._sqlite_helper(
            databases.db_file_path_g_t_tt_db(species_sn), ui_db=databases.ui_db(species_sn), ribo_db=databases.ribocrypt_db(species_sn)
        ) as db:
        
            q = """
                SELECT DISTINCT 
                    tt.transcript_translation_id as tt_id, 
                    tt.accession as prot_acc,
                    tt.segments as prot_segments,
                    tt.location_chr as location_chr,
                    t.accession as trans_accession,
                    t.transcript_id as transcript_id,
                    t.segments as transcript_segments,
                    t.rna_seq as rna_seq,
                    tt.strand as strand,
                    rc.quality_score,
                    rc.PIF,
                    rc.UNI,
                    rc.DROPOFF,
                    rc.Measured_TE,
                    rc.RiboNN_TE
                FROM transcript_translation tt
                JOIN transcript t ON tt.transcript_id = t.transcript_id 
                JOIN orfs_scores rc on rc.transcript_translation_id = tt.transcript_translation_id
                WHERE tt.transcript_translation_id = ?
                ;
            """

            rows = db.execute(q, (transcript_translation_id,))
            tt = [dict(x) for x in rows]
            strand = "forward" if tt[0]['strand'] == 1 else "reverse"
            bigwig = os.path.join(pipelines_base_dir, "rc", "output", f"ribocrypt_results.{species_sn}", f"ribocrypt_coverage-{strand}-{species_sn}.bigwig")
            # Per-transcript mappability scores (0..1) as a bigwig keyed by
            # genomic chromosome, at rc/data/mappability/bigwig/{sn}-mappability.bw.
            mappability_bigwig = os.path.join(pipelines_base_dir, "rc", "data", "mappability", "bigwig", f"{species_sn}-mappability.bw")

            def coverage(bigwig, exons, chr, strand):
                if bigwig is None or not os.path.exists(bigwig):
                    return None
                from pyBigWig import open as bw_open
                bw = bw_open(bigwig)
                coverage = []
                for exon in literal_eval(exons):
                    start, end = exon
                    if strand == 1:
                        coverage += list(bw.values(chr, start, end+1))
                    else:
                        coverage += list(bw.values(chr, start, end+1))[::-1]
                return coverage

            # Predicted translons (ORF predictions) in BED12 format, keyed by
            # genomic chromosome, at rc/data/pred_translons/{sn}-predicted_translons.bed12.
            # Each feature is mapped from genomic to transcript coordinates using
            # the same exon convention as coverage() (inclusive end, reverse-strand
            # flip) so the translon boxes line up with the coverage/mappability
            # arrays on the shared transcript x-axis.
            translons_bed = os.path.join(pipelines_base_dir, "rc", "data", "pred_translons", f"{species_sn}-predicted_translons.bed12")

            def translons(bed, exons_str, chr, strand):
                if bed is None or not os.path.exists(bed) or exons_str is None or chr is None:
                    return None
                exons = literal_eval(exons_str)   # [[start, end], ...] inclusive end
                if not exons:
                    return None
                # Cumulative transcript offset per exon, and a genomic->transcript
                # position mapper mirroring how coverage() concatenates exons.
                offsets = []
                acc = 0
                for start, end in exons:
                    offsets.append(acc)
                    acc += (end - start + 1)

                def g2t(g):
                    for (start, end), off in zip(exons, offsets):
                        if start <= g <= end:
                            return off + (g - start) if strand == 1 else off + (end - g)
                    return None

                ex_min = min(s for s, _ in exons)
                ex_max = max(e for _, e in exons)
                strand_char = "+" if strand == 1 else "-"

                # BED12 parsing is delegated to pybedtools, which yields Interval
                # objects (0-based start, exclusive end) and handles the BED field
                # semantics/header lines. Only the genomic->transcript projection
                # below (collapsing introns onto the shared transcript x-axis) is
                # OpenProt-specific.
                from pybedtools import BedTool

                out = []
                for feature in BedTool(bed):
                    if feature.chrom != chr:
                        continue
                    b_start = feature.start   # BED start is 0-based inclusive
                    b_end = feature.end       # BED end is exclusive
                    name = feature.name if feature.name not in (None, "", ".") else None
                    b_strand = feature.strand if feature.strand in ("+", "-") else None
                    if b_strand in ("+", "-") and b_strand != strand_char:
                        continue
                    # Skip features that don't overlap the transcript's exon span.
                    if b_end - 1 < ex_min or b_start > ex_max:
                        continue
                    # Map the exon-overlapping portion endpoints to transcript
                    # coordinates (collapses introns onto the transcript axis).
                    coords = []
                    for start, end in exons:
                        a = max(start, b_start)
                        b = min(end, b_end - 1)
                        if a <= b:
                            for g in (a, b):
                                t = g2t(g)
                                if t is not None:
                                    coords.append(t)
                    if not coords:
                        continue
                    out.append({'start': min(coords), 'end': max(coords) + 1, 'name': name})
                return out
            tt_ = tt[0] if tt else {}
            ribocrypt_coverage = {
                'coverage': coverage(bigwig, tt_.get('transcript_segments'), tt_.get('location_chr'), tt_.get('strand')) if tt else None,
                'mappability': coverage(mappability_bigwig, tt_.get('transcript_segments'), tt_.get('location_chr'), tt_.get('strand')) if tt else None,
                'translons': translons(translons_bed, tt_.get('transcript_segments'), tt_.get('location_chr'), tt_.get('strand')) if tt else None,
                'transcript_segments': tt_.get('transcript_segments'),
                'prot_segments': tt_.get('prot_segments'),
                'transcript_sequence': tt_.get('rna_seq'),
                'location_chr': tt_.get('location_chr'),
                'strand': tt_.get('strand'),
                'bigwig_file': os.path.basename(bigwig) if bigwig else None,
            }
            return ribocrypt_coverage


    @router.get("/{species_sn}/proteins/{protein_seq_id}/related_proteins", response_class=json_response_class)
    def related_proteins(species_sn: str, protein_seq_id: int):

        with databases._sqlite_helper(
            databases.db_file_path_g_t_tt_db(species_sn), ui_db=databases.ui_db(species_sn)
        ) as db:
            q = """
                SELECT DISTINCT 
                    tt.protein_seq_id, 
                    tt.accession, 
                    ps.ms_score, 
                    ps.rs_score, 
                    ps.combined_evidence_score
                FROM transcript_translation tt
                JOIN protein_search ps on ps.protein_seq_id = tt.protein_seq_id
                WHERE tt.transcript_id in (
                    SELECT DISTINCT tt.transcript_id
                    FROM transcript_translation tt
                    WHERE tt.protein_seq_id = ?
                )
                ORDER BY ps.combined_evidence_score DESC;              
            """
            rows = db.execute(q, (protein_seq_id,))
            rows_trxps = [tuple(x) for x in rows if x[0] != protein_seq_id]
        
            q = """
                SELECT DISTINCT 
                    tt.protein_seq_id, 
                    tt.accession, 
                    ps.ms_score, 
                    ps.rs_score, 
                    ps.combined_evidence_score
                FROM transcript_translation tt
                JOIN transcript t ON tt.transcript_id = t.transcript_id 
                JOIN protein_search ps on ps.protein_seq_id = tt.protein_seq_id
                WHERE t.gene_id in (
                    SELECT DISTINCT t.gene_id
                    FROM transcript_translation tt
                    JOIN transcript t ON tt.transcript_id = t.transcript_id 
                    WHERE tt.protein_seq_id = ?
                )
                ORDER BY ps.combined_evidence_score DESC;
            """
            rows = db.execute(q, (protein_seq_id,))
            rows_genes = [tuple(x) for x in rows if x[0] != protein_seq_id and x[0] not in [y[0] for y in rows_trxps]]

            logger.debug("got %s rows", len(rows_trxps))

            return {
                'related_transcripts':rows_trxps,
                'related_genes':rows_genes
            }


    @router.get("/{species_sn}/proteins/{protein_seq_id}/riboseq", response_class=json_response_class)
    def riboseq(species_sn: str, protein_seq_id: int):

        q = """
            select
                rpd.study_id,
                ptt.transcript_translation_id,
                rpd.transcript_id,
                ptt.protein_seq_id,
                ptt.annotation_source,
                rpd.price_id,
                rpd.codon,
                rpd.type,
                rpd.start_score,
                rpd.range_score,
                rpd.pvalue,
                rpd.total_value,
                ptt.r_price_data_id,                
                ptt.percent                
            from r_price_detected_tt ptt
            join r_price_data rpd on ptt.r_price_data_id = rpd.r_price_data_id
            where ptt.protein_seq_id = ? and ptt.percent >= 70
            order by rpd.study_id
        """

        with databases.riboseq_db(species_sn) as db:

            price_detected_tts = [
                dict(row)
                for row in db.execute(q, (protein_seq_id,))
            ]

            r_price_data_ids = list({o["r_price_data_id"] for o in price_detected_tts})
            transcript_ids = list({o["transcript_id"] for o in price_detected_tts})
            transcript_translation_ids = list({o["transcript_translation_id"] for o in price_detected_tts})
            study_ids = list({o["study_id"] for o in price_detected_tts})

            sample_data_by_price_data_id = {
                r_price_data_id: [
                    {
                        "accession": row["accession"],
                        "value": row["value"]
                     }
                    for row in rows
                ]
                for r_price_data_id, rows in groupby(
                    db.execute(f"""        
                        select rpsd.r_price_data_id, exp.accession, rpsd.value
                        from r_price_sample_data rpsd 
                        join sample_db.experiments exp on exp.id=rpsd.experiments_id                                    
                        where rpsd.r_price_data_id in {sqlite_in_list(r_price_data_ids)}
                        order by rpsd.r_price_data_id        
                    """, tuple(r_price_data_ids)),
                    key=lambda row: row['r_price_data_id']
                )
            }

            transcript_accessions = {
                row["transcript_id"]: row["accession"]
                for row in db.execute(f"""        
                        select t.transcript_id, t.accession
                        from pg_db.transcript t                 
                        where t.transcript_id in {sqlite_in_list(transcript_ids)}                               
                """, tuple(transcript_ids))
            }

            transcript_translation_accessions = {
                row["transcript_translation_id"]: row["accession"]
                for row in db.execute(f"""        
                        select tt.transcript_translation_id, tt.accession
                        from pg_db.transcript_translation tt                 
                        where tt.transcript_translation_id in {sqlite_in_list(transcript_translation_ids)}                               
                """, tuple(transcript_translation_ids))
            }

            studies = {
                row["id"]: dict(row)
                for row in db.execute(f"""        
                        select s.*
                        from sample_db.studies s                 
                        where id in {sqlite_in_list(study_ids)}                               
                """, tuple(study_ids))
            }

            return {
                "price_detected_tts": price_detected_tts,
                "sample_data_by_price_data_id": sample_data_by_price_data_id,
                "transcript_accessions": transcript_accessions,
                "transcript_translation_accessions": transcript_translation_accessions,
                "studies_by_id": studies
            }

    @router.get("/gtex/{transcript_acc}", response_class=json_response_class)
    def gtex(transcript_acc: str):

        # GTEx stores accessions without the version suffix (e.g. Ensembl's
        # "ENST00000411829.6" is recorded as "ENST00000411829"), so strip it
        # before querying.
        core_acc = transcript_acc.split(".")[0]

        with databases.gtex_db() as db:
            row = db.execute(
                """
                SELECT transcript_acc, gtex_data
                FROM gtex
                WHERE transcript_acc = ?
                """,
                (core_acc,)
            ).fetchone()

            if row is None:
                return {"accession": core_acc, "gtex": "[]"}

            return {
                "accession": row["transcript_acc"],
                "gtex": row["gtex_data"]
            }

    @router.get("/ms-work-summary", response_class=json_response_class)
    def ms_work_summary():
        # "Main dashboard" report (final-status-report.sql). The SQLite database
        # is built by the MS pipeline (drypipe `status-db`); default location on
        # the servers is /openprot-pipelines-ssd/v3.0/ms/ms-work-summary.db and
        # can be overridden with MS_WORK_SUMMARY_DB for local development.
        summary_db = os.environ.get(
            "MS_WORK_SUMMARY_DB",
            "/openprot-pipelines-ssd/v3.0/ms/ms-work-summary.db",
        )

        if not os.path.exists(summary_db):
            return {"error": f"work summary db not found: {summary_db}"}

        dashboard_query = """
        with cs as (
        select
            cs.chunk,
            SUM(cs.state = 'completed') AS c,
            SUM(cs.has_result = 0) AS nr,
            SUM(cs.state LIKE 'failed%') AS f,
            SUM(cs.has_result) AS r,
            SUM(cs.log_signature like 'F_%') AS fa
            from task_status cs
            where cs.ptype = 'ms'
            group by 1
        ),
        cs_f as (
        select
            cs.chunk,
            SUM(cs.state = 'completed') AS c,
            SUM(cs.state <> 'completed') AS nc,
            SUM(cs.state LIKE 'failed%') AS f,
            sum(cs.has_s0 = 1 and cs.seed_count = 2) as s2
            from task_status cs
            where cs.ptype = 'ms-filter'
            group by 1
        ),
        dmo as (
        select
            cs.chunk,
            SUM(cs.state = 'completed') AS c,
            SUM(cs.has_result = 0) AS nr,
            SUM(cs.state LIKE 'failed%') AS f,
            SUM(cs.has_result) AS r,
            SUM(cs.log_signature like 'F_%') AS fa
            from task_status cs
            where cs.ptype = 'msdmo'
            group by 1
        ),
        dmo_f as (
        select
            cs.chunk,
            SUM(cs.state = 'completed') AS c,
            SUM(cs.state <> 'completed') AS nc,
            SUM(cs.state LIKE 'failed%') AS f,
            sum(cs.has_s0 = 1 and cs.seed_count = 2) as s2
            from task_status cs
            where cs.ptype = 'msdmo-filter'
            group by 1
        )
        select
            c.chunk,
            c.expected_cs,
            coalesce(d1.c, 0) as cs_expected_completed,
            coalesce(d1.r, 0) as cs_results,
            coalesce(d1.f, 0) as cs_failed,
            coalesce(d1.nr, 0) as cs_no_result,
            coalesce(d1.fa, 0) as cs_fail_anchor,
            case when c.expected_cs > 0
                 then round(100.0 * coalesce(d1.r, 0) / c.expected_cs, 2)
                 else 0 end as cs_pct,
            c.expected_cs_filter,
            coalesce(d2.c, 0) as cs_filter_completed,
            coalesce(d2.f, 0) as cs_filter_failed,
            coalesce(d2.nc, 0) as cs_filter_non_completed,
            case when c.expected_cs_filter > 0
                 then round(100.0 * coalesce(d2.c, 0) / c.expected_cs_filter, 2)
                 else 0 end as cs_filter_pct,
            coalesce(d2.s2, 0) as cs_filter_seed2,
            c.expected_dmo,
            coalesce(d3.c, 0) as dmo_completed,
            coalesce(d3.r, 0) as dmo_results,
            coalesce(d3.f, 0) as dmo_failed,
            coalesce(d3.nr, 0) as dmo_no_result,
            coalesce(d3.fa, 0) as dmo_fail_anchor,
            case when c.expected_dmo > 0
                 then round(100.0 * coalesce(d3.r, 0) / c.expected_dmo, 2)
                 else 0 end as dmo_pct,
            c.expected_dmo_filter,
            coalesce(d4.c, 0) as dmo_filter_completed,
            coalesce(d4.f, 0) as dmo_filter_failed,
            coalesce(d4.nc, 0) as dmo_filter_non_completed,
            case when c.expected_dmo_filter > 0
                 then round(100.0 * coalesce(d4.c, 0) / c.expected_dmo_filter, 2)
                 else 0 end as dmo_filter_pct,
            coalesce(d4.s2, 0) as dmo_filter_seed2
        from chunks c
        left outer join cs d1 on c.chunk = d1.chunk
        left outer join cs_f d2 on c.chunk = d2.chunk
        left outer join dmo d3 on c.chunk = d3.chunk
        left outer join dmo_f d4 on c.chunk = d4.chunk
        order by 1
        """

        with sqlite3.connect(f"file:{summary_db}?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute(dashboard_query)]

        return {"rows": rows}

    @router.get("/{species_sn}/downloads", response_class=json_response_class)
    def get_download_infos(species_sn):

        metadata_json = os.path.join(
            pipelines_base_dir, "rf", "output", f"rf_gen-tsvs-and-fastas.{species_sn}", "metadata.json"
        )

        with open(metadata_json) as mdj:
            return Response(content=mdj.read(), media_type="application/json")

    @router.get("/{species_sn}/downloads/{file_name}")
    def download_release_file(species_sn, file_name):

        f = os.path.join(
            pipelines_base_dir, "rf", "output", f"rf_gen-tsvs-and-fastas.{species_sn}", file_name
        )

        if file_name.endswith(".html"):
            return FileResponse(f, media_type="text/html")
        else:
            return FileResponse(f)

    app.include_router(router)
