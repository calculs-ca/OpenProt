
create table studies (
  id integer primary key,
  dataset_identifier text unique,
  download text,
  citation text
) without rowid;

create table experiments (
  id integer primary key,
  study_id integer,
  species_sn text,
  experiment_name text unique,
  dataset_path text,
  enzyme_list  text,
  variable_mods_list text,
  fixmods_list text,
  ms_type text,
  replicate text,
  note text,
  msgf_protocol integer,
  msgf_fragmentation integer,
  last_state text,
  batch text,
  flag text,
  work_chunk_name text,
  has_extended_report int,  -- (null | 0 | 1) respectively non existent file, empty file, non empty file
  has_pout_report int, -- (null | 0 | 1) same as above
  has_good_psms int, -- (null | 0 | 1) same as above
  FOREIGN KEY(study_id) REFERENCES studies(id)
) without rowid;