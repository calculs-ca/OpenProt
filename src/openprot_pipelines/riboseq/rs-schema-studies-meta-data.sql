
create table studies (
  id integer primary key,
  study_name text,
  url text,
  citation text,
  specie text,
  UNIQUE(study_name,specie)
) without rowid;

create table experiments (
  id integer primary key,
  study_id integer,
  accession text unique,
  sample_type text,
  treatment_type text,
  drug  text,
  specie text,

  FOREIGN KEY(study_id) REFERENCES studies(id)
) without rowid;

