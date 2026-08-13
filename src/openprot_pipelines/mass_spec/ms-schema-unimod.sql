create table unimod (
  modification_id integer primary key,
  full_name text,
  specificity text,
  position_scope text,
  mass float,
  mod_mass_spec_id integer,
  mod_type text,
  modfactory_name text,
  unimod_id integer,
  unimod_link text,
  flag text
) without rowid;

CREATE INDEX idx_unimod_mod_id ON unimod (modification_id);