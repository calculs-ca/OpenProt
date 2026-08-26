create table unimod (
  modification_id integer primary key,
  full_name text,
  specificity text,
  position_scope text,
  mass float,
  mod_type text,
  modfactory_name text,
  unimod_id integer,
  unimod_link text,
  flag text,
  mod_mass_spec_id integer
) without rowid;

CREATE INDEX idx_unimod_mod_id ON unimod (modification_id);