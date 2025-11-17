
PEPTIDE_TABLE = """
create table peptides (
  id integer primary key,
  sequence text
)
"""

DETECTED_PEPTIDE = """
create table detected_peptides (
  protein_seq_id integer,  
  study_id integer,
  detection_count integer
)
"""

DETECTED_PEPTIDE_PER_STUDIES = """
create table detected_peptides (    
  study_id integer,
  mgf_id integer,
  peptide_id integer
)
"""