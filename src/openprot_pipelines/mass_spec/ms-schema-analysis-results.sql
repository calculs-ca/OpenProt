create table peptides (
  id integer primary key,
  sequence text
);

create table detection_summary (
  protein_seq_id integer,
  study_id integer,
  detection_count integer
);

CREATE INDEX idx_detection_summary_protein_seq_id ON detection_summary (protein_seq_id);

create table detection_per_prot (
  prot_psm_id integer primary key,
  protein_seq_id integer,
  psm_id integer
) without rowid;

CREATE INDEX idx_detection_per_prot_protein_seq_id ON detection_per_prot (protein_seq_id);


create table peptide_spectrum_matches (
    psm_id integer primary key,
    peptide_seq text,
    experiment_id integer,
    study_id integer,
    scan_number text,
    psm_score float,
    psm_pep float,
    spectrum_block_start integer,
    spectrum_block_end integer,
    spec_annotation_block_start integer,
    spec_annotation_block_end integer,
    semi_enz integer,
    full_enz_unique integer,
    semi_enz_unique integer,
    rescued_ct_term_nt integer,
    peptidoform​ text,
    diff_match_other_search​ text,
    modifications_ids​ text,
    modifications_loc_scores​ text
) without rowid;

-- can this columns be part of already existing table?
create table peptide_positions (
  id integer primary key,
  peptide_id integer,
  protein_seq_id integer,
  protein_pos_start integer,
  protein_pos_end integer
) without rowid;

create table protein_modification_summary (
  id integer primary key,
  protein_seq_id​ integer,
  modification_id​ integer,
  study_id​ integer,
  experiment_id​ integer,
  mod_prot_pos​ integer,
  psm_count​ integer,
  modification_category integer
) without rowid;

CREATE INDEX idx_protein_mod_sum_protein_seq_id ON protein_modification_summary (protein_seq_id);