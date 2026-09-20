
--attach database '/nfs3_ib/ip32-ib/openprot-pipelines/pg/output/pg_gen-g-t-tt-db.HS/genes-transcripts-transcript-translations-HS.db' as gttt;
--attach database '/nfs3_ib/ip32-ib/openprot-pipelines/ms-1/output/ms_results-db.HS/ms_results-HS.db' as ms;
--attach database '/nfs3_ib/ip32-ib/openprot-pipelines/dp/output/dp_digest.all/domains.db' as dp;
--attach database '/nfs3_ib/ip32-ib/openprot-pipelines/rc/output/ribocrypt_results.HS/ribocrypt-HS.sql' as rs;
--attach database '/nfs3_ib/ip32-ib/openprot-pipelines/pg/output/pg_gen-protein-seq-db.all/protein-sequences.db' as pr;

/*
attach database '/home/maxl/dbwork/genes-transcripts-transcript-translations-HS.db' as gttt;
attach database '/home/maxl/dbwork/ms-results-HS.db' as ms;
attach database '/home/maxl/dbwork/domains.db' as dp;
attach database '/home/maxl/dbwork/rs-results.sqlite' as rs;
attach database '/home/maxl/dbwork/protein-sequences.db' as all_prots_db;
 */

PRAGMA cache_size = 7000000;

insert into fts_protein_search
    (protein_seq_id, searchable_accessions)
select
    tt.protein_seq_id,
    'pt' || ':' || coalesce(group_concat(distinct tt.accession), '')
         || ';' ||
    'tr' || ':' || coalesce(group_concat(distinct t.accession || iff(t.coded_prot_count, '*', '')), '')
         || ';' ||
    'gs' || ':' || coalesce(group_concat(distinct g.symbol || iff(g.coded_prot_count, '*', '')), '')
         || ';' ||
    'ga' || ':' || coalesce(group_concat(distinct g.accession || iff(g.coded_prot_count, '*', '')), '')
         || ';' ||
    'ua' || ':' || coalesce(group_concat(distinct u.accessions), '')
from gttt.transcript_translation tt
join gttt.transcript t on tt.transcript_id = t.transcript_id
join gttt.gene g on g.gene_id = t.gene_id
left outer join gttt.uniprot_accession_mapping u on u.protein_seq_id = tt.protein_seq_id and u.accessions is not null
group by 1
;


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
    case
        when coalesce(ms_q.score, 0) > 0 and coalesce(rs_q.score, 0) > 0 then 3
        when coalesce(ms_q.score, 0) > 0 then 2
        when coalesce(rs_q.score, 0) > 0 then 1
        else 0
    end as evidence_category,
    coalesce(ms_q.score, 0) + coalesce(rs_q.score, 0) as combined_evidence_score,
    tt0.annotation_sources,
    coalesce(ms_q.score, 0) as ms_score,
    coalesce(rs_q.score, 0) || '/' || 3 as rs_score, -- e.g. 1/3
    coalesce(d.match_count, 0) as domains_detected_count,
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
left outer join dp.domains d on d.protein_seq_id = p.protein_seq_id
left outer join (
    -- select
    --     rs_q0.protein_seq_id, max(rs_q0.score) as score
    -- from (
    --     select
    --         ptt.protein_seq_id, ptt.transcript_translation_id, count(distinct pd.study_id) as score
    --     from rs.r_price_detected_tt ptt
    --     join rs.r_price_data pd on pd.r_price_data_id = ptt.r_price_data_id
    --     where ptt.percent >= 70
    --     group by 1, 2
    -- ) rs_q0
    -- group by 1
    select 
        tt.protein_seq_id, 
        max(cast(substr(rss.quality_score, 1, instr(rss.quality_score, '/') - 1) as integer)) as score -- extract numerators
    from rs.orf_scores rss
    join gttt.transcript_translation tt on tt.transcript_translation_id = rss.transcript_translation_id
    group by tt.protein_seq_id
) rs_q on rs_q.protein_seq_id = p.protein_seq_id
left outer join (
    -- select dpp.protein_seq_id, count(distinct psm.peptide_seq) as score
    -- from ms.detection_per_prot dpp
    -- join ms.peptide_spectrum_matches psm on psm.psm_id = dpp.psm_id
    -- group by 1
    select pp.protein_seq_id, 
           count(distinct combined.peptide_id || '|' || combined.study_id) as score
    from ms.peptide_prot pp
    join (
        select psm.peptide_id, psm.study_id
        from ms.peptide_spectrum_matches psm
        union all
        select psm_dmo.peptide_id, psm_dmo.study_id
        from ms.peptide_spectrum_matches_dmo psm_dmo
    ) combined on combined.peptide_id = pp.peptide_id
    where pp.is_unique in (1, 3) -- unique canon/non-canon peptides
    group by pp.protein_seq_id
) ms_q on ms_q.protein_seq_id = p.protein_seq_id
;
