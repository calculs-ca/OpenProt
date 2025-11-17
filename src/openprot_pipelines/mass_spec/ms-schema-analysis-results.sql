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
    spec_annotation_block_end integer
) without rowid;