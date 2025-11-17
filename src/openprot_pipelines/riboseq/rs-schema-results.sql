create table r_price_data
(
    r_price_data_id integer primary key,
    study_id integer not null,
    annotation_source text not null,
    price_gene integer not null,
    price_id text not null,
    location text not null,
    candidat_location text not null,
    location_chr text not null,
    location_strand integer not null,
    segments text not null,
    codon text not null,
    type text not null,
    start_score float not null,
    range_score float not null,
    pvalue float not null,
    total_value float not null,
    coord_hash text not null,
    transcript_id integer not null
) without rowid;

create table r_price_sample_data
(
    r_price_data_id integer not null,
    experiments_id integer not null,
    value float not null,
    FOREIGN KEY(r_price_data_id) REFERENCES r_price_data(r_price_data_id),
    UNIQUE (r_price_data_id, experiments_id)
);

create table r_price_detected_tt
(
    r_price_data_id integer not null,
    transcript_translation_id integer not null,
    annotation_source text,
    protein_seq_id integer not null,
    percent float not null,
    FOREIGN KEY(r_price_data_id) REFERENCES r_price_data(r_price_data_id),
    UNIQUE (r_price_data_id, transcript_translation_id)
);


-- tt_ids integer[],
-- sample_value json not null,
-- tt_ids_partial json,
-- protein_seq_ids integer[],
-- tt_high_coverage_partials  integer[]

-- create table studies (
--   id integer primary key,
--   study_name text,
--   url text,
--   citation text,
--   specie text,
--   UNIQUE(study_name,specie)
-- ) without rowid;
--
-- create table experiments (
--   id integer primary key,
--   study_id integer,
--   accession text unique,
--   sample_type text,
--   drug  text,
--   specie text,
--   FOREIGN KEY(study_id) REFERENCES studies(id)
-- ) without rowid;

