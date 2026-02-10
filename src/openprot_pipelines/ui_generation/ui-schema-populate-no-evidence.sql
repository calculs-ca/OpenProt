
attach database '/home/maxl/dev/OpenProt/tmp/zaz/pg/output/pg_gen-g-t-tt-db.HS/genes-transcripts-transcript-translations-HS.db' as gttt;
attach database '/home/maxl/dev/OpenProt/tmp/zaz/pg/output/pg_gen-protein-seq-db.all/protein-sequences.db' as all_prots;

/*
attach database '/home/maxl/dbwork/genes-transcripts-transcript-translations-HS.db' as gttt;
attach database '/home/maxl/dbwork/ms-results-HS.db' as ms;
attach database '/home/maxl/dbwork/domains.db' as dp;
attach database '/home/maxl/dbwork/rs-results.sqlite' as rs;
attach database '/home/maxl/dbwork/protein-sequences.db' as all_prots_db;
 */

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



delete from protein_search;

insert into protein_search
    (protein_seq_id, tt_type, evidence_category, combined_evidence_score, annotation_sources, ms_score, rs_score, domains_detected_count, protein_length)
select
    p.protein_seq_id,
    case tt0.type
        when 'reference' then 0
        when 'isoform'   then 1
        when 'cryptic'   then 2
        else null
    end as tt_type,
    0 as evidence_category,
    0 as combined_evidence_score,
    tt0.annotation_sources,
    0 as ms_score,
    0 as rs_score,
    0 as domains_detected_count,
    length(p.sequence) as protein_length
from all_prots.protein_seq p
join (
    select
        tt.protein_seq_id,
        min(tt.type) as type,
        case min(tt.annotation_source) || max(tt.annotation_source)
            when 'ee' then 'e'
            when 'rr' then 'r'
            else 'a'
        end as annotation_sources
     from gttt.transcript_translation tt
     group by 1
    union
    select
        u.protein_seq_id,
        'reference' as type,
        'u' as annotation_sources
    from gttt.uniprot_accession_mapping u
    where u.protein_seq_id not in (select tt.protein_seq_id from gttt.transcript_translation tt )
) tt0 on tt0.protein_seq_id = p.protein_seq_id
;
