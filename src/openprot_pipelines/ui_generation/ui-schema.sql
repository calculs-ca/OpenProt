
create table protein_search (
    protein_seq_id integer primary key,
    tt_type integer not null,
    evidence_category integer not null,
    combined_evidence_score integer not null,
    annotation_sources text not null,
    ms_score integer not null,
    rs_score integer  not null,
    domains_detected_count integer not null,
    protein_length integer not null
) without rowid;

create virtual table fts_protein_search using fts5(
    protein_seq_id unindexed,
    searchable_accessions,
    detail=none,
    tokenize="trigram"
);


create table studies_search (
    studies_id integer,
    accession integer
);
