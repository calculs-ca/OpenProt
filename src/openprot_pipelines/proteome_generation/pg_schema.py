

transcript_column_types = """
    transcript_id INTEGER PRIMARY KEY,
    annotation_id INTEGER,            
    accession TEXT,                
    strand INTEGER,
    location_start INTEGER,
    location_end INTEGER,
    contig_accession TEXT,
    coord_hash TEXT,
    assembly_id INTEGER,
    gene_symbol TEXT,
    gene_id INTEGER,
    segments TEXT,
    annotation_source text,
    type text
"""

transcript_translation_column_types = """
    transcript_translation_id INTEGER PRIMARY KEY,
    transcript_id INTEGER,    
    accession TEXT,
    protein_seq_id INTEGER,
    type TEXT,
    segments TEXT,
    strand INTEGER,
    location_chr TEXT,
    contig_accession TEXT,
    location_start INTEGER,
    location_end INTEGER,
    aug_start INTEGER,
    aug_stop INTEGER,
    coord_hash TEXT,
    dna_hash TEXT,
    annotation_source text,
    as_kosak_motif INTEGER,
    high_eff_tis_motif INTEGER,
    frame integer,
    flip_instruction text,
    ref_based_location text
"""


gene_column_types = """
    gene_id INTEGER PRIMARY KEY,
    accession TEXT,
    annotation_id INTEGER,    
    symbol TEXT,
    openprot_gene_id INTEGER,
    annotation_source text
"""


protein_seq_types = """
    protein_seq_id INTEGER PRIMARY KEY,
    sequence TEXT,
    iep REAL,
    weight REAL
"""

create_uniprot_accession_mapping = """
create table uniprot_accession_mapping(
    protein_seq_id integer primary key,
    accessions text,
    genes text
) without rowid
"""


create_protein_types = """
create table protein_types(
    protein_seq_id integer,
    type text    
)
"""

create_protein_types2 = """
create table protein_types_2(
    protein_seq_id integer,
    r integer, 
    i integer, 
    c integer    
)
"""
