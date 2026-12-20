create table if not exists peptides (
  peptide_id integer primary key,
  sequence text ,
  unique(sequence)
);
CREATE INDEX IF NOT EXISTS idx_peptides_id ON peptides (peptide_id);

create table if not exists detection_summary (
  protein_seq_id integer,
  study_id integer,
  detection_count integer
);

CREATE INDEX IF NOT EXISTS idx_detection_summary_protein_seq_id ON detection_summary (protein_seq_id);

create table if not exists detection_per_prot (
  prot_psm_id integer primary key,
  protein_seq_id integer,
  psm_id integer
) without rowid;

CREATE INDEX IF NOT EXISTS idx_detection_per_prot_protein_seq_id ON detection_per_prot (protein_seq_id);

create table if not exists detection_per_prot_DMO (
  prot_psm_id integer primary key,
  protein_seq_id integer,
  psm_id integer
) without rowid;

CREATE INDEX IF NOT EXISTS idx_detection_per_prot_DMO_protein_seq_id ON detection_per_prot_DMO (protein_seq_id);


create table if not exists peptide_spectrum_matches (
    psm_id integer primary key,
    peptide_id integer,
    experiment_id integer,
    study_id integer,
    scan_number text,
    psm_score float,
    psm_pep float,
    spectrum_block_start integer,
    spectrum_block_end integer,
    spec_annotation_block_start integer,
    spec_annotation_block_end integer,
    qvalue float,
    rescued_ct_term_nt integer -- ignore this values, check better pep_prot table, column rescued_nc
) without rowid;

CREATE INDEX IF NOT EXISTS idx_psm_peptide_id ON peptide_spectrum_matches (peptide_id);

create table if not exists peptide_spectrum_matches_DMO (
    psm_id integer primary key,
    peptide_id integer, -- NULL default
    experiment_id integer,
    study_id integer,
    scan_number text,
    psm_score float,
    psm_pep float,
    spectrum_block_start integer,
    spectrum_block_end integer,
    spec_annotation_block_start integer,
    spec_annotation_block_end integer,
    qvalue float,
    rescued_ct_term_nt integer
) without rowid;

CREATE INDEX IF NOT EXISTS idx_psm_DMO_peptide_id ON peptide_spectrum_matches_DMO (peptide_id);

create table if not exists protein_modification_summary_DMO (
    protmod_id integer PRIMARY KEY,
    protein_seq_id integer,
    mod_mass_spec_id integer,
    mod_prot_pos integer,
    psm_count integer,
    study_count integer,
    mod_category integer
);

CREATE INDEX IF NOT EXISTS idx_protein_mod_sum_protein_seq_id ON protein_modification_summary_DMO(protein_seq_id);

create table if not exists protein_modification_summary (
    protmod_id integer PRIMARY KEY,
    protein_seq_id integer,
    mod_mass_spec_id integer,
    mod_prot_pos integer,
    psm_count integer,
    study_count integer,
    mod_category integer
);

CREATE INDEX IF NOT EXISTS idx_protein_mod_sum_cs_protein_seq_id ON protein_modification_summary(protein_seq_id);

create table if not exists psm_modifications (
  psm_id integer references peptide_spectrum_matches(psm_id),
  psm_mod_id integer primary key,
  mod_pep_pos integer,
  modification_id integer references unimod(modification_id),
  mod_bestpos_score float
) without rowid;

CREATE INDEX IF NOT EXISTS idx_psm_mod_psmid ON psm_modifications (psm_id);
CREATE INDEX IF NOT EXISTS idx_psm_mod_modid ON psm_modifications (modification_id);

create table if not exists psm_modifications_DMO (
  psm_id integer references peptide_spectrum_matches_DMO(psm_id),
  psm_mod_id integer primary key,
  mod_pep_pos integer,
  modification_id integer references unimod(modification_id),
  mod_bestpos_score float
) without rowid;

CREATE INDEX IF NOT EXISTS idx_psm_mod_DMO_psmid ON psm_modifications_DMO (psm_id);
CREATE INDEX IF NOT EXISTS idx_psm_mod_DMO_modid ON psm_modifications_DMO (modification_id);

-- psm_id_closed or psm_id_dmo can be NULL if one or the other was not in results
create table if not exists compare_searches_psms (
  psm_id_closed integer references peptide_spectrum_matches(psm_id),
  psm_id_dmo integer references peptide_spectrum_matches_DMO(psm_id),
  diff integer -- 0 (false) when psm_id_closed == psm_id_dmo | 1 (true) when psm_id_closed != psm_id_dmo | 2 (na) when either is not in peptide_spectrum_matches* tables (either is NULL in psm_id*)
);

CREATE INDEX IF NOT EXISTS idx_compsearch_closed ON compare_searches_psms (psm_id_closed);
CREATE INDEX IF NOT EXISTS idx_compsearch_dmo ON compare_searches_psms (psm_id_dmo);

-- make sure that psm tsv is inserted for each chunk
create table if not exists peptide_prot (
  pep_prot_id integer primary key,
  peptide_id integer, -- how we set a peptide_id for semi-enz? if from data, need to wait for all data? or insert chunks in-full sequentialy
  protein_seq_id integer, -- same pep - diff prot
  rescued_nc integer, -- 0 - 'all', 1 - 'n_term', 2 - 'c_term'
  is_unique integer, --0 - common between caonical; 1- unique canonical; 2 - common between non-canonical; 3 - unique non-canonical | but real uniqness is also dependent on full/semi notion
  pep_start integer, -- multiple? (unless with protein terminal mod)
  unique(peptide_id, protein_seq_id, rescued_nc, pep_start)
);

CREATE INDEX IF NOT EXISTS idx_peptide_prot_protein_seq_id ON peptide_prot (protein_seq_id);

-- Denormalized protein -> PSM map carrying psm_score, for fast top-N-by-score
-- lookups in the prot_psms endpoint. Without it, top-N requires joining
-- peptide_prot -> psm and sorting the full match set per request (slow for
-- highly-detected proteins) or a full PSM-table scan for sparsely-detected ones.
-- (Re)built from peptide_prot + peptide_spectrum_matches after both are
-- populated -- see build_prot_psm_score_maps() in ingest_ms_tsvs_duckdb.py.
create table if not exists prot_psm_score (
  protein_seq_id integer,
  psm_id integer,
  peptide_id integer,
  psm_score float,
  primary key (protein_seq_id, psm_id)
) without rowid;

CREATE INDEX IF NOT EXISTS idx_prot_psm_score ON prot_psm_score (protein_seq_id, psm_score DESC);

create table if not exists prot_psm_score_dmo (
  protein_seq_id integer,
  psm_id integer,
  peptide_id integer,
  psm_score float,
  primary key (protein_seq_id, psm_id)
) without rowid;

CREATE INDEX IF NOT EXISTS idx_prot_psm_score_dmo ON prot_psm_score_dmo (protein_seq_id, psm_score DESC);

