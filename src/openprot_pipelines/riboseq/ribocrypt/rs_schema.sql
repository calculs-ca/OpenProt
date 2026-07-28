create table if not exists orfs_scores (
  transcript_translation_id integer primary key,
  quality_score text,
  PIF float,
  UNI float,
  DROP float,
  Measured_TE float,
  RiboNN_path text,
  Coverage list,
  
);
