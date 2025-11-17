drop table fts_protein_search;

create virtual table fts_protein_search using fts5(
    protein_seq_id unindexed,
    searchable_accessions,
    detail=none,
    tokenize="trigram"
);

insert into fts_protein_search
    (protein_seq_id, searchable_accessions)
select
    tt.protein_seq_id,
    'pt' || ':' || group_concat(distinct tt.accession)
         || ';' ||
    'tr' || ':' || group_concat(distinct t.accession || tm.is_multicoding)
         || ';' ||
    'gs' || ':' || group_concat(distinct g.symbol || gm.is_multicoding)
         || ';' ||
    'ga' || ':' || group_concat(distinct g.accession || gm.is_multicoding)
         || ';' ||
    'ua' || ':' || coalesce(group_concat(distinct u.accessions), '')
from gttt.transcript_translation tt
join gttt.transcript t on tt.transcript_id = t.transcript_id
join gttt.gene g on g.gene_id = t.gene_id
left outer join gttt.uniprot_accession_mapping u on u.protein_seq_id = tt.protein_seq_id and u.accessions is not null
left join mc.transcripts_multi tm on tm.transcript_id = tt.transcript_id
left join mc.genes_multi gm on gm.gene_id = g.gene_id
group by 1
;
