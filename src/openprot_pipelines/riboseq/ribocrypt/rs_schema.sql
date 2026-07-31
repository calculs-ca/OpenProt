create table if not exists orfs_scores (
  transcript_translation_id integer primary key,
  quality_score text,
  PIF float,
  UNI float,
  DROPOFF float,
  Measured_TE float,
  RiboNN_TE float
);

create table if not exists infos_thresholds (
  PIF float,
  UNI float,
  DROPOFF float,
  RiboNN_path text
);
