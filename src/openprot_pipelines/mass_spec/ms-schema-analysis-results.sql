create table if not exists peptides (
  peptide_id integer primary key,
  enzyme_code integer,
  sequence text ,
  pep_type integer,
  is_unique integer,
  unique(enzyme_code, sequence)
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
    rescued_ct_term_nt integer
) without rowid;

create table if not exists peptide_spectrum_matches_DMO (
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
    rescued_ct_term_nt integer
) without rowid;

create table if not exists protein_modification_summary_DMO (
    protmod_id integer PRIMARY KEY,
    protein_seq_id integer,
    modification_id integer,
    mod_prot_pos integer,
    psm_count integer,
    mod_category integer
) without rowid;

CREATE INDEX IF NOT EXISTS idx_protein_mod_sum_protein_seq_id ON protein_modification_summary_DMO(protein_seq_id);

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