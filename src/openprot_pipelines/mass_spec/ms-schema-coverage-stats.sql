create table coverage (
  protein_seq_id integer primary key,
  n_detected_unique_peps integer,
  detected_coverage float,
  n_studies integer
) without rowid;