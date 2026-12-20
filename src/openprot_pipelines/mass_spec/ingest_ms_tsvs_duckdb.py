"""
DuckDB-based ingestion of mass-spec result TSVs into the SQLite MS results DB.

This is a drop-in replacement for the sqlite3/csv logic in ``ingest_ms_tsvs.py``.
It produces the *exact same* SQLite database that the website already reads
(``databases.ms_db`` -> ``ms_results-{sn}.db``), so nothing on the API/read side
has to change. DuckDB is used purely as a fast, parallel ETL engine.

Why this is faster than the old approach
----------------------------------------
* The giant (3-4 GB) TSVs are parsed by DuckDB's multi-threaded CSV reader
  instead of a single-threaded Python ``csv.reader`` loop.
* Sequence cleaning (stripping ``[UNIMOD:*]`` tags and the trailing charge) is
  done with vectorized ``regexp_replace`` during the scan, so we no longer have
  to rewrite the whole ~4 GB file in place first (the old ``.back`` copy +
  line-by-line rewrite step is eliminated entirely).
* De-duplication of peptides and the peptide_id join are done as set-based SQL
  instead of Python ``executemany`` batches.
* The final writes go straight into the SQLite file through DuckDB's ``sqlite``
  extension, and indexes are (re)built once at the end rather than being
  maintained row-by-row during the load.

Each chunk is a *batch*; batches are appended incrementally to a growing DB.
The peptide de-dup and all inserts are idempotent (safe to re-run a batch).

Tables written (matching what ``ingest_ms_tsvs.py`` + the API expect):
    peptides(peptide_id INTEGER PK, sequence TEXT UNIQUE)
    peptide_spectrum_matches(psm_id PK, peptide_id, experiment_id, study_id,
        scan_number, psm_score, psm_pep, spectrum_block_start, spectrum_block_end,
        spec_annotation_block_start, spec_annotation_block_end, qvalue,
        rescued_ct_term_nt)
    psm_modifications(psm_id, psm_mod_id PK, mod_pep_pos, modification_id,
        mod_bestpos_score)

The closed search is sourced from ``{chunk}_cs.psm.tsv`` / ``{chunk}_cs.psm.mod.tsv``.
The DMO (open/mass-offset) search is sourced from ``{chunk}_dmo.psm.tsv`` /
``{chunk}_dmo.psm.mod.tsv`` and written to ``peptide_spectrum_matches_dmo`` and
``psm_modifications_dmo``. Both searches feed peptides into the *same* shared
``peptides`` table.

NOTE (behaviour difference / bug fix): the old script called ``next(reader)`` on
``{chunk}_cs.psm.tsv`` and ``{chunk}_cs.psm.mod.tsv`` to "skip the header", but
those files are headerless -- so the old code silently dropped the first real
PSM row of every chunk. This module reads all rows (``header=False``).
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from dataclasses import dataclass, field

import duckdb


# --- sequence cleaning, expressed as vectorized DuckDB SQL --------------------
# Equivalent to the three regexes in the original script:
#   ^\[UNIMOD:\d+\]-      (N-terminal mod)
#   \[UNIMOD:\d+\]        (any remaining mod tag)
#   /\d+$                 (trailing charge)
#   -+$                   (trailing dashes)
# Cleaning is idempotent, so it is safe to run against an already-cleaned file.
_SEQUENCE_CLEAN_SQL = r"""
regexp_replace(
    regexp_replace(
        regexp_replace(
            regexp_replace(col12, '^\[UNIMOD:\d+\]-', ''),
            '\[UNIMOD:\d+\]', '', 'g'
        ),
        '/\d*$', ''
    ),
    '-+$', ''
)
"""

# Column layout of {chunk}_cs.psm.tsv (headerless, 13 cols). experiment_id and
# study_id hold *text names* despite the INTEGER column names in the schema
# (the API joins psm.experiment_id = experiments.experiment_name), so they are
# read as VARCHAR here -- DuckDB is strictly typed and would otherwise choke.
_PSM_COLUMNS = {
    "col00": "BIGINT",   # psm_id
    "col01": "VARCHAR",  # experiment_id (experiment name)
    "col02": "VARCHAR",  # study_id (study/dataset name)
    "col03": "VARCHAR",  # scan_number
    "col04": "DOUBLE",   # psm_score
    "col05": "DOUBLE",   # psm_pep
    "col06": "BIGINT",   # spectrum_block_start
    "col07": "BIGINT",   # spectrum_block_end
    "col08": "BIGINT",   # spec_annotation_block_start
    "col09": "BIGINT",   # spec_annotation_block_end
    "col10": "DOUBLE",   # qvalue
    "col11": "INTEGER",  # rescued_ct_term_nt
    "col12": "VARCHAR",  # sequence (peptidoform, gets cleaned)
}

# {chunk}_cs.psm.mod.tsv (headerless, 5 cols)
_MOD_COLUMNS = {
    "col00": "BIGINT",   # psm_id
    "col01": "BIGINT",   # psm_mod_id
    "col02": "INTEGER",  # mod_pep_pos
    "col03": "INTEGER",  # modification_id
    "col04": "DOUBLE",   # mod_bestpos_score (empty -> NULL)
}


@dataclass
class IngestConfig:
    chunk: str
    tsv_dir: str
    db_path: str
    threads: int | None = None
    memory_limit: str | None = None          # e.g. "16GB"
    duckdb_extension_dir: str | None = None   # for offline clusters
    temp_dir: str | None = None               # DuckDB spill dir for big joins

    # Derived file paths (filled in __post_init__)
    psm_tsv: str = field(init=False)
    psm_mod_tsv: str = field(init=False)
    psm_dmo_tsv: str = field(init=False)
    psm_mod_dmo_tsv: str = field(init=False)

    def __post_init__(self):
        base = os.path.join(self.tsv_dir, self.chunk)
        # Prefer the cleaned .tsv; fall back to the original .back if that's all
        # that's present. Cleaning is idempotent so either is fine.
        psm = f"{base}_cs.psm.tsv"
        if not os.path.exists(psm) and os.path.exists(psm + ".back"):
            psm = psm + ".back"
        self.psm_tsv = psm
        self.psm_mod_tsv = f"{base}_cs.psm.mod.tsv"
        self.psm_dmo_tsv = f"{base}_dmo.psm.tsv"
        self.psm_mod_dmo_tsv = f"{base}_dmo.psm.mod.tsv"


# --- schema -------------------------------------------------------------------
# Created only if missing. peptides / peptide_spectrum_matches / psm_modifications
# match ms-schema-analysis-results.sql.
_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS peptides (
    peptide_id INTEGER PRIMARY KEY,
    sequence TEXT,
    UNIQUE(sequence)
);

CREATE TABLE IF NOT EXISTS peptide_spectrum_matches (
    psm_id INTEGER PRIMARY KEY,
    peptide_id INTEGER,
    -- NB: experiment_id / study_id hold the experiment and study *names* (text),
    -- not numeric ids. The schema historically declared these INTEGER and relied
    -- on SQLite's loose typing; DuckDB's writer is strict, so they are TEXT here.
    -- The API joins on the text value (routes.py: psm.experiment_id = exp.experiment_name).
    experiment_id TEXT,
    study_id TEXT,
    scan_number TEXT,
    psm_score FLOAT,
    psm_pep FLOAT,
    spectrum_block_start INTEGER,
    spectrum_block_end INTEGER,
    spec_annotation_block_start INTEGER,
    spec_annotation_block_end INTEGER,
    qvalue FLOAT,
    rescued_ct_term_nt INTEGER
);

CREATE TABLE IF NOT EXISTS psm_modifications (
    psm_id INTEGER,
    psm_mod_id INTEGER PRIMARY KEY,
    mod_pep_pos INTEGER,
    modification_id INTEGER,
    mod_bestpos_score FLOAT
);

CREATE TABLE IF NOT EXISTS peptide_spectrum_matches_dmo (
    psm_id INTEGER PRIMARY KEY,
    peptide_id INTEGER,
    -- experiment_id / study_id hold text names, same as the closed-search table.
    experiment_id TEXT,
    study_id TEXT,
    scan_number TEXT,
    psm_score FLOAT,
    psm_pep FLOAT,
    spectrum_block_start INTEGER,
    spectrum_block_end INTEGER,
    spec_annotation_block_start INTEGER,
    spec_annotation_block_end INTEGER,
    qvalue FLOAT,
    rescued_ct_term_nt INTEGER
);

CREATE TABLE IF NOT EXISTS psm_modifications_dmo (
    psm_id INTEGER,
    psm_mod_id INTEGER PRIMARY KEY,
    mod_pep_pos INTEGER,
    modification_id INTEGER,
    mod_bestpos_score FLOAT
);

-- Denormalized protein -> PSM score maps (see build_prot_psm_score_maps()).
CREATE TABLE IF NOT EXISTS prot_psm_score (
    protein_seq_id INTEGER,
    psm_id INTEGER,
    peptide_id INTEGER,
    psm_score FLOAT,
    PRIMARY KEY (protein_seq_id, psm_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS prot_psm_score_dmo (
    protein_seq_id INTEGER,
    psm_id INTEGER,
    peptide_id INTEGER,
    psm_score FLOAT,
    PRIMARY KEY (protein_seq_id, psm_id)
) WITHOUT ROWID;
"""

# Indexes rebuilt after the bulk load (dropped first so inserts stay cheap).
_READ_INDEXES = [
    ("idx_psm_peptide_id",
     "CREATE INDEX IF NOT EXISTS idx_psm_peptide_id "
     "ON peptide_spectrum_matches (peptide_id)"),
    ("idx_psm_dmo_peptide_id",
     "CREATE INDEX IF NOT EXISTS idx_psm_dmo_peptide_id "
     "ON peptide_spectrum_matches_dmo (peptide_id)"),
    ("idx_psm_mod_psmid",
     "CREATE INDEX IF NOT EXISTS idx_psm_mod_psmid "
     "ON psm_modifications (psm_id)"),
    ("idx_psm_mod_dmo_psmid",
     "CREATE INDEX IF NOT EXISTS idx_psm_mod_dmo_psmid "
     "ON psm_modifications_dmo (psm_id)"),
]


def ensure_schema(db_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(_SCHEMA_SQL)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.commit()
    finally:
        conn.close()


def _drop_read_indexes(db_path: str) -> None:
    """Drop secondary indexes so the bulk insert isn't slowed maintaining them."""
    conn = sqlite3.connect(db_path)
    try:
        for name, _ in _READ_INDEXES:
            conn.execute(f"DROP INDEX IF EXISTS {name}")
        conn.commit()
    finally:
        conn.close()


def _rebuild_read_indexes(db_path: str) -> None:
    conn = sqlite3.connect(db_path, timeout=120.0)
    try:
        conn.execute("PRAGMA busy_timeout = 120000")
        for _, sql in _READ_INDEXES:
            conn.execute(sql)
        conn.execute("ANALYZE")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
    finally:
        conn.close()


# Score maps rebuilt in one shot from peptide_prot + the PSM tables.
_SCORE_MAPS = [
    ("prot_psm_score",     "peptide_spectrum_matches",     "idx_prot_psm_score"),
    ("prot_psm_score_dmo", "peptide_spectrum_matches_dmo", "idx_prot_psm_score_dmo"),
]


def build_prot_psm_score_maps(db_path: str) -> dict:
    """(Re)build the denormalized protein->PSM score maps used by the prot_psms
    endpoint for fast top-N-by-psm_score lookups.

    Must be run *after* ``peptide_prot`` and the ``peptide_spectrum_matches*``
    tables are fully populated (peptide_prot is loaded by a separate pipeline
    step, not by duck_ingest). Safe to re-run: each map is truncated and rebuilt.
    """
    conn = sqlite3.connect(db_path, timeout=600.0)
    counts: dict = {}
    try:
        conn.execute("PRAGMA busy_timeout = 600000")
        conn.executescript(_SCHEMA_SQL)  # ensure the map tables exist
        for map_table, psm_table, idx in _SCORE_MAPS:
            conn.execute(f"DROP INDEX IF EXISTS {idx}")
            conn.execute(f"DELETE FROM {map_table}")
            conn.execute(f"""
                INSERT OR IGNORE INTO {map_table}
                    (protein_seq_id, psm_id, peptide_id, psm_score)
                SELECT pp.protein_seq_id, psm.psm_id, psm.peptide_id, psm.psm_score
                FROM peptide_prot pp
                JOIN {psm_table} psm ON psm.peptide_id = pp.peptide_id
            """)
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS {idx} "
                f"ON {map_table} (protein_seq_id, psm_score DESC)"
            )
            counts[map_table] = conn.execute(
                f"SELECT count(*) FROM {map_table}"
            ).fetchone()[0]
        conn.execute("ANALYZE")
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    return counts


def _connect_duckdb(cfg: IngestConfig) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    if cfg.threads:
        con.execute(f"SET threads = {int(cfg.threads)}")
    if cfg.memory_limit:
        con.execute(f"SET memory_limit = '{cfg.memory_limit}'")
    if cfg.temp_dir:
        os.makedirs(cfg.temp_dir, exist_ok=True)
        con.execute(f"SET temp_directory = '{cfg.temp_dir}'")
    if cfg.duckdb_extension_dir:
        con.execute(f"SET extension_directory = '{cfg.duckdb_extension_dir}'")
    # The sqlite extension lets DuckDB write directly into the SQLite file.
    con.execute("INSTALL sqlite")
    con.execute("LOAD sqlite")
    return con


def _ingest_search(con, log, *, psm_tsv, mod_tsv, psm_table, mod_table, stage) -> dict:
    """Ingest one search mode (closed or DMO).

    Stages the PSM TSV, adds any brand-new sequences to the *shared* peptides
    table, then fills ``psm_table`` and ``mod_table``. Safe to call repeatedly
    within one transaction; every insert is guarded so re-runs are no-ops.
    """
    log(f"[duckdb] scanning {psm_tsv}")
    con.execute(f"""
        CREATE TEMP TABLE {stage} AS
        SELECT
            col00 AS psm_id,
            col01 AS experiment_id,
            col02 AS study_id,
            col03 AS scan_number,
            col04 AS psm_score,
            col05 AS psm_pep,
            col06 AS spectrum_block_start,
            col07 AS spectrum_block_end,
            col08 AS spec_annotation_block_start,
            col09 AS spec_annotation_block_end,
            col10 AS qvalue,
            col11 AS rescued_ct_term_nt,
            {_SEQUENCE_CLEAN_SQL} AS sequence
        FROM read_csv(?, delim='\t', header=false, columns={_PSM_COLUMNS!r})
    """, [psm_tsv])
    psm_rows = con.execute(f"SELECT count(*) FROM {stage}").fetchone()[0]

    # Add brand-new peptide sequences to the shared peptides table with
    # deterministic ids (max existing id + dense rank), preserving the
    # UNIQUE(sequence) semantics of the original INSERT OR IGNORE. next_id is
    # recomputed each call, so DMO picks up right after the closed search.
    next_id = con.execute(
        "SELECT COALESCE(MAX(peptide_id), -1) + 1 FROM sq.peptides"
    ).fetchone()[0]
    con.execute(f"""
        INSERT INTO sq.peptides (peptide_id, sequence)
        SELECT
            {next_id} + row_number() OVER (ORDER BY s.sequence) - 1,
            s.sequence
        FROM (SELECT DISTINCT sequence FROM {stage} WHERE sequence IS NOT NULL) s
        LEFT JOIN sq.peptides p ON p.sequence = s.sequence
        WHERE p.peptide_id IS NULL
    """)

    log(f"[duckdb] inserting {psm_table}")
    con.execute(f"""
        INSERT INTO sq.{psm_table} (
            psm_id, peptide_id, experiment_id, study_id, scan_number,
            psm_score, psm_pep, spectrum_block_start, spectrum_block_end,
            spec_annotation_block_start, spec_annotation_block_end,
            qvalue, rescued_ct_term_nt
        )
        SELECT
            s.psm_id, p.peptide_id, s.experiment_id, s.study_id, s.scan_number,
            s.psm_score, s.psm_pep, s.spectrum_block_start, s.spectrum_block_end,
            s.spec_annotation_block_start, s.spec_annotation_block_end,
            s.qvalue, s.rescued_ct_term_nt
        FROM {stage} s
        JOIN sq.peptides p ON p.sequence = s.sequence
        WHERE NOT EXISTS (
            SELECT 1 FROM sq.{psm_table} m WHERE m.psm_id = s.psm_id
        )
    """)

    log(f"[duckdb] inserting {mod_table} from {mod_tsv}")
    con.execute(f"""
        INSERT INTO sq.{mod_table} (
            psm_id, psm_mod_id, mod_pep_pos, modification_id, mod_bestpos_score
        )
        SELECT col00, col01, col02, col03, col04
        FROM read_csv(?, delim='\t', header=false, columns={_MOD_COLUMNS!r}) t
        WHERE NOT EXISTS (
            SELECT 1 FROM sq.{mod_table} m WHERE m.psm_mod_id = t.col01
        )
    """, [mod_tsv])

    return {f"{stage}_psm_rows": psm_rows}


def duck_ingest(cfg: IngestConfig, verbose: bool = True) -> dict:
    """Run the full ETL for one chunk. Returns a dict of row counts inserted."""

    for path in (cfg.psm_tsv, cfg.psm_mod_tsv,
                 cfg.psm_dmo_tsv, cfg.psm_mod_dmo_tsv):
        if not os.path.exists(path):
            raise FileNotFoundError(path)

    ensure_schema(cfg.db_path)
    _drop_read_indexes(cfg.db_path)

    con = _connect_duckdb(cfg)
    stats: dict = {}

    def log(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    try:
        con.execute(f"ATTACH '{cfg.db_path}' AS sq (TYPE sqlite)")
        con.execute("BEGIN TRANSACTION")

        # Closed search -> peptide_spectrum_matches / psm_modifications
        stats.update(_ingest_search(
            con, log,
            psm_tsv=cfg.psm_tsv, mod_tsv=cfg.psm_mod_tsv,
            psm_table="peptide_spectrum_matches",
            mod_table="psm_modifications",
            stage="psm_stage_cs",
        ))

        # DMO search -> peptide_spectrum_matches_dmo / psm_modifications_dmo
        # (feeds new peptides into the same shared peptides table).
        stats.update(_ingest_search(
            con, log,
            psm_tsv=cfg.psm_dmo_tsv, mod_tsv=cfg.psm_mod_dmo_tsv,
            psm_table="peptide_spectrum_matches_dmo",
            mod_table="psm_modifications_dmo",
            stage="psm_stage_dmo",
        ))

        stats["peptides_total"] = con.execute(
            "SELECT count(*) FROM sq.peptides"
        ).fetchone()[0]

        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()

    log("[sqlite] rebuilding indexes + ANALYZE + checkpoint")
    _rebuild_read_indexes(cfg.db_path)

    log(f"[done] {cfg.chunk}: {stats}")
    return stats


def _default_db_path(tsv_dir: str, chunk: str) -> str:
    # ms_results-{sn}.db, where sn is the leading species token of the chunk
    # (e.g. HS-1-TCGA_BRCA -> HS). Overridable via --db.
    sn = chunk.split("-")[0]
    return os.path.join(tsv_dir, f"ms_results-{sn}.db")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chunk", required=True,
                   help="chunk/batch name, e.g. HS-1-TCGA_BRCA")
    p.add_argument("--tsv-dir", required=True,
                   help="directory containing the {chunk}_cs.psm.tsv etc.")
    p.add_argument("--db", default=None,
                   help="output SQLite db path (default: {tsv-dir}/ms_results-{SN}.db)")
    p.add_argument("--build-score-maps", action="store_true",
                   help="Skip ingest; (re)build the prot_psm_score maps only. "
                        "Run after peptide_prot and the PSM tables are populated.")
    p.add_argument("--threads", type=int, default=None)
    p.add_argument("--memory-limit", default=None, help="e.g. 16GB")
    p.add_argument("--temp-dir", default=None,
                   help="DuckDB spill directory for large joins")
    p.add_argument("--extension-dir", default=None,
                   help="DuckDB extension directory (offline clusters)")
    args = p.parse_args(argv)

    db_path = args.db or _default_db_path(args.tsv_dir, args.chunk)

    if args.build_score_maps:
        counts = build_prot_psm_score_maps(db_path)
        print(f"[score-maps] {db_path}: {counts}", flush=True)
        return 0

    cfg = IngestConfig(
        chunk=args.chunk,
        tsv_dir=args.tsv_dir,
        db_path=db_path,
        threads=args.threads,
        memory_limit=args.memory_limit,
        duckdb_extension_dir=args.extension_dir,
        temp_dir=args.temp_dir,
    )
    duck_ingest(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
