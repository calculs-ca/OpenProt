create table if not exists coverage (
  protein_seq_id integer primary key,
  n_detected_unique_peps integer,
  detected_coverage float,
  n_studies integer
) without rowid;

create table if not exists coverage_dmo (
  protein_seq_id integer primary key,
  n_detected_unique_peps integer,
  detected_coverage float,
  n_studies integer
) without rowid;