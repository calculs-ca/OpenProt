create table if not exists prot_pep (
  pep_seq text,
  prot_id int ,
  Fully bool,
  Semi bool,
  n_term bool,
  c_term bool,
  canonical bool,
  prot_pep_id integer primary key
);
CREATE INDEX IF NOT EXISTS idx_pep_seq ON prot_pep (pep_seq);