
create table protein_accession_map (
    transcript_translation_id integer primary key,
    protein_seq_id integer,
    accession text
) without rowid;

CREATE INDEX idx_protein_accession_map on protein_accession_map (protein_seq_id);

create table uniprot_protein_accession_map (
    protein_seq_id integer,
    species_id integer,
    accessions text,
    genes text,
    PRIMARY KEY (protein_seq_id, species_id)
) without rowid;
