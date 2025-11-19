#!/bin/bash

set -e

if [ -z "$PREV_OPENPROT_RELID" ]; then
    echo "Edit script to set PREV_OPENPROT_RELID variable"
    exit 1
fi


echo "generate validation tmp table specific to new release"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
select
    r0.protein_seq_id r0_protseq,
    r0.type r0_type,
    r0.species_id r0_sp,
    array_agg(distinct r0.annotation_id) r0_ann
from transcript_translation r0
join annotation r0_ann on r0_ann.annotation_id=r0.annotation_id
where
    r0.assembly_id=${ASSEMBLY_ID}
    and r0_ann.is_valid is TRUE
group by 1,2,3
ORDER BY r0.protein_seq_id
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
" > $__task_output_dir/prot_r0_release.tsv


# fetch same length assembly vs teanscript seq clash
echo "fetch same length assembly vs teanscript seq clash"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
with q0 as (
select
tt.transcript_translation_id,
tt.accession,
tt.transcript_id,
ps.sequence seq
from transcript_translation tt
join annotation ann on ann.annotation_id=tt.annotation_id
join protein_seq ps on tt.protein_seq_id = ps.protein_seq_id
where tt.frame = 0 and ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE and tt.type='reference'
),
q1 as (
select
tt.transcript_translation_id,
tt.accession,
tt.transcript_id,
ps.sequence seq
from transcript_translation tt
join annotation ann on ann.annotation_id=tt.annotation_id
join protein_seq ps on tt.protein_seq_id = ps.protein_seq_id
where ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE and tt.type='isoform'
)
select
q0.transcript_id tid,
q0.accession ref_acc,
length(q0.seq) ref_seq_length,
q1.accession ii_acc,
length(q1.seq) ii_seq_length,
q0.seq ref_seq,
q1.seq ii_seq
from q0
join q1 on q1.transcript_id=q0.transcript_id and length(q0.seq)=length(q1.seq)
ORDER BY q0.accession, q1.accession
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_assembly_vs_transcript_seq_clash_validation.tsv


#mRNA IP no location
echo "mRNA IP with no location"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
select
tt.*
from transcript_translation tt
join transcript t on tt.transcript_id = t.transcript_id
join annotation ann on ann.annotation_id=tt.annotation_id
where
ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE
and tt.ref_based_location is null
and tt.type='cryptic'
and t.type ='mRNA'
ORDER BY tt.accession, tt.gene_symbol
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_mRNA_IP_no_location.tsv


echo "duplicate accession other rna"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
select
    tt.accession,
    tt.type,
    tt.gene_symbol
from transcript tt
join annotation ann on ann.annotation_id=tt.annotation_id
where
    ann.assembly_id = "$ASSEMBLY_ID"
    and ann.is_valid = TRUE
    and tt.dupl_tt_ref_acc is FALSE
group by tt.accession,tt.type,tt.gene_symbol
having count(tt.*) > 1
ORDER BY tt.accession, tt.gene_symbol
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_dupl_acc_ncrna.tsv

#flip same start
echo "flip same start"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
select distinct
    array_agg(tt.transcript_translation_id) as tt_ids,
    tt.accession as tt_acc,
    tt.gene_symbol as tt_gene,
    tt.same_start as tt_same_start,
    tt.same_end as tt_same_end,
    tt.strand as tt_strand,
    ps.sequence as tt_seq,
    char_length(ps.sequence) as tt_seq_len,
    array_agg(ref.transcript_translation_id) as ref_ttid,
    array_agg(distinct ref.accession) as ref_acc,
    array_agg(distinct ref.gene_symbol) as ref_gene,
    array_agg(distinct ref.strand) as ref_strand,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'length' as length,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'score' as score,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'alignedQuery' query,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'alignedTarget' target
from transcript_translation tt
join annotation ann on ann.annotation_id=tt.annotation_id
join protein_seq ps on ps.protein_seq_id=tt.protein_seq_id
join transcript_translation ref on ref.transcript_translation_id = any(tt.same_start)
join protein_seq ref_seq on ref.protein_seq_id=ref_seq.protein_seq_id
where
    tt.flip_instruction->>'flipType' = 'BecomeIsoformStartEnd'
    and (tt.flip_instruction->>'doFlip')::boolean is TRUE
    and tt.same_end is null
    and tt.same_start is not null
    and ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE
group by 2,3,4,5,6,7,8,13,14,15,16
ORDER BY tt.accession, tt.gene_symbol
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_flip_same_start.tsv

#noflip same start
echo "noflip same start"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
with q0 as (
select
    tt.accession as tt_acc,
    tt.gene_symbol as tt_gene,
    tt.same_start as tt_same_start,
    tt.same_end as tt_same_end,
    tt.strand as tt_strand,
    ps.sequence as tt_seq,
    char_length(ps.sequence) as tt_seq_len,
    json_array_elements(tt.flip_instruction -> 'candidates') as candidate
from transcript_translation tt
    join annotation ann on ann.annotation_id = tt.annotation_id
    join protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
where
    tt.flip_instruction ->> 'flipType' = 'BecomeIsoformStartEnd'
    and (tt.flip_instruction ->> 'doFlip')::boolean is FALSE
    and tt.same_end is null
    and tt.same_start is not null
    and ann.assembly_id = "$ASSEMBLY_ID"
    and ann.is_valid = TRUE
),
q1 as (
select
    q.*,
    q.candidate->'embossResults'->>'length' as embos_length,
    q.candidate->'embossResults'->>'score' as emboss_score,
    q.candidate->'embossResults'->>'alignedQuery' as al_q,
    q.candidate->'embossResults'->>'alignedTarget' as al_t,
    (q.candidate->>'reference_transcript_translation_id')::int as ref_tt_id
from q0 q
),
q2 as (
select
    q.*,
    ref.transcript_translation_id as candidate_tt_id,
    ref.accession as candidate_accession,
    ref.gene_symbol candidate_gene_symbol
from q1 q
join transcript_translation ref on ref.transcript_translation_id = q.ref_tt_id
)
select
    q.tt_acc tt_accession,
    q.tt_gene gene,
    q.tt_same_start tt_start,
    q.tt_same_end tt_end,
    q.tt_strand tt_strand,
    q.tt_seq tt_seq,
    q.tt_seq_len tt_len,
    array_agg(ARRAY [
        q.candidate_tt_id::text,
        q.candidate_accession,
        q.candidate_gene_symbol,
        q.embos_length,
        q.emboss_score,
        q.al_q,
        q.al_t
      ]) candidates
    from q2 q
group by 1,2,3,4,5,6,7
order by q.tt_acc,q.tt_gene
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_noflip_same_start.tsv

#flip same end
echo "flip same end"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
select distinct
    array_agg(tt.transcript_translation_id) as tt_ids,
    tt.accession as tt_acc,
    tt.gene_symbol as tt_gene,
    tt.same_start as tt_same_start,
    tt.same_end as tt_same_end,
    tt.strand as tt_strand,
    ps.sequence as tt_seq,
    char_length(ps.sequence) as tt_seq_len,
    array_agg(ref.transcript_translation_id) as ref_ttid,
    array_agg(distinct ref.accession) as ref_acc,
    array_agg(distinct ref.gene_symbol) as ref_gene,
    array_agg(distinct ref.strand) as ref_strand,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'length' as length,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'score' as score,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'alignedQuery' query,
    tt.flip_instruction->'chosenRef'->'embossResults'->>'alignedTarget' target
from transcript_translation tt
join annotation ann on ann.annotation_id=tt.annotation_id
join protein_seq ps on ps.protein_seq_id=tt.protein_seq_id
join transcript_translation ref on ref.transcript_translation_id = any(tt.same_end)
join protein_seq ref_seq on ref.protein_seq_id=ref_seq.protein_seq_id
where
    tt.flip_instruction->>'flipType' = 'BecomeIsoformStartEnd'
    and (tt.flip_instruction->>'doFlip')::boolean is TRUE
    and tt.same_end is not null
    and tt.same_start is null
    and ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE
group by 2,3,4,5,6,7,8,13,14,15,16
ORDER BY tt.accession, tt.gene_symbol
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_flip_same_end.tsv

#noflip same end
echo "noflip same end"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
with q0 as (
select
    tt.accession as tt_acc,
    tt.gene_symbol as tt_gene,
    tt.same_start as tt_same_start,
    tt.same_end as tt_same_end,
    tt.strand as tt_strand,
    ps.sequence as tt_seq,
    char_length(ps.sequence) as tt_seq_len,
    json_array_elements(tt.flip_instruction -> 'candidates') as candidate
from transcript_translation tt
    join annotation ann on ann.annotation_id = tt.annotation_id
    join protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
where
    tt.flip_instruction ->> 'flipType' = 'BecomeIsoformStartEnd'
    and (tt.flip_instruction ->> 'doFlip')::boolean is FALSE
    and tt.same_end is not null
    and tt.same_start is null
    and ann.assembly_id = "$ASSEMBLY_ID"
    and ann.is_valid = TRUE
),
q1 as (
select
    q.*,
    q.candidate->'embossResults'->>'length' as embos_length,
    q.candidate->'embossResults'->>'score' as emboss_score,
    q.candidate->'embossResults'->>'alignedQuery' as al_q,
    q.candidate->'embossResults'->>'alignedTarget' as al_t,
    (q.candidate->>'reference_transcript_translation_id')::int as ref_tt_id
from q0 q
),
q2 as (
select
    q.*,
    ref.transcript_translation_id as candidate_tt_id,
    ref.accession as candidate_accession,
    ref.gene_symbol candidate_gene_symbol
from q1 q
join transcript_translation ref on ref.transcript_translation_id = q.ref_tt_id
)
select
    q.tt_acc tt_accession,
    q.tt_gene gene,
    q.tt_same_start tt_start,
    q.tt_same_end tt_end,
    q.tt_strand tt_strand,
    q.tt_seq tt_seq,
    q.tt_seq_len tt_len,
    array_agg(ARRAY [
        q.candidate_tt_id::text,
        q.candidate_accession,
        q.candidate_gene_symbol,
        q.embos_length,
        q.emboss_score,
        q.al_q,
        q.al_t
      ]) candidates
    from q2 q
group by 1,2,3,4,5,6,7
order by q.tt_acc,q.tt_gene
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_noflip_same_end.tsv

echo "isoform on same transcript as blast ref"
PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
COPY (
select
tt.transcript_translation_id as tt_id,
tt.accession as tt_acc,
tt.frame,
ref_refseq.frame as ref_refseq_frame,
ref_ensembl.frame as ref_ensembl_frame,
tt.transcript_id,
ref_refseq.transcript_id as ref_refseq_transcript_id,
ref_ensembl.transcript_id as ref_ensembl_transcript_id,
tt.gene_symbol as tt_gene,
tt.strand as tt_strand,
tt.blast_info_refseq,
tt.blast_info_ensembl,
tt.blast_info_uniprot,
tt.flip_instruction,
ref_refseq.transcript_translation_id as refseq_ttid,
ref_refseq.accession as refseq_acc,
ref_refseq.gene_symbol as refseq_gene,
ref_ensembl.transcript_translation_id as ensembl_ttid,
ref_ensembl.accession as ensembl_acc,
ref_ensembl.gene_symbol as ensembl_gene,
ref_uniprot.uniprot_accession_mapping_id as uniprot_ttid,
ref_uniprot.\"UniProtKB-AC\" as uniprot_acc,
ref_uniprot.openprot_gene_symbols as uniprot_gene
from transcript_translation tt
join annotation ann on ann.annotation_id=tt.annotation_id
left join transcript_translation ref_refseq on ((tt.flip_instruction->>'refIds')::json->>'refseq')::int = ref_refseq.transcript_translation_id
left join transcript_translation ref_ensembl on ((tt.flip_instruction->>'refIds')::json->>'ensembl')::int = ref_ensembl.transcript_translation_id
left join uniprot_accession_mapping ref_uniprot on ((tt.flip_instruction->>'refIds')::json->>'uniprot')::int = ref_uniprot.uniprot_accession_mapping_id
where
tt.flip_instruction->>'flipType' = 'BecomeIsoformBlast'
and ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE
and (
    ref_refseq.transcript_id = tt.transcript_id
    or ref_ensembl.transcript_id = tt.transcript_id
    )
ORDER BY tt.accession, tt.gene_symbol
) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
"  >$__task_output_dir/r0_isoform_same_transcript_ref.tsv


echo "fetch old assembly id in release $PREV_OPENPROT_RELID, for species $SPECIES_ID"

export OLD_ASSEMBLY_ID=`PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER \
-h $HOST -X -A -d $DB -p $PORT -t \
-c "
with q0 as (
select json_array_elements(r.frozen_species_structure) s
    from openprot_releases r
    where r.openprot_release_id = $PREV_OPENPROT_RELID
),
q1 as (
    select q.s->>'species_id' as species_id, json_array_elements(q.s->'assemblies') as assembly
    from q0 q
)
select (q.assembly->>'assembly_id')::int
from q1 q
where (q.species_id)::int = ${SPECIES_ID}
" | tr -d '\n'` > $__task_output_dir/old_assembly_id_fetch.log 2>&1


if [[ -z "${OLD_ASSEMBLY_ID}"  || "$OLD_ASSEMBLY_ID" == "" ]] ; then
  echo "no assembly exists for species $SPECIES_ID in previous release $PREV_OPENPROT_RELID"
else

  echo "generate validation tmp table specific to old release ->'${OLD_ASSEMBLY_ID}'"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      rprev.protein_seq_id r${PREV_OPENPROT_RELID}_protseq,
      rprev.transcript_translation_type r${PREV_OPENPROT_RELID}_type,
      rprev.species_id r${PREV_OPENPROT_RELID}_sp,
      array_agg(distinct rprev.annotation_id) r${PREV_OPENPROT_RELID}_ann
  from r_prot_search rprev
  where
      rprev.openprot_release_id = ${PREV_OPENPROT_RELID}
      and rprev.assembly_id=${OLD_ASSEMBLY_ID}
  group by 1,2,3
  ORDER BY rprev.protein_seq_id
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  " > $__task_output_dir/prot_r${PREV_OPENPROT_RELID}_release.tsv



  #release_diff_reports.py -r <prev_openprot_release_nbr> -p <prev_openprot_release_path> -n <openprot_release_path> -o <output>
  echo "merging prev release with new release prots"
  python3 ${__pipeline_code_dir}/src/openprot_pipelines/proteome_generation/release_diff_reports.py -r ${PREV_OPENPROT_RELID} \
  -p $__task_output_dir/prot_r${PREV_OPENPROT_RELID}_release.tsv \
  -n $__task_output_dir/prot_r0_release.tsv \
  -o $__task_output_dir/tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0.tsv

  #\copy <table_name>  from '/source_file.csv' delimiter ',' CSV HEADER ;
  echo "importing results to db"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  drop table if exists tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0;
  create table tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 (
  r0_protseq integer,
  r0_type text,
  r0_sp integer,
  r0_ann integer[],
  r_${PREV_OPENPROT_RELID}_protseq integer,
  r_${PREV_OPENPROT_RELID}_type text,
  r_${PREV_OPENPROT_RELID}_sp integer,
  r_${PREV_OPENPROT_RELID}_ann integer[]
  );
  "

  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c \
  "\copy tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0
  FROM '$__task_output_dir/tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0.tsv' CSV HEADER DELIMITER E'\t';
  "

  echo "comparing openprot previous release ${PREV_OPENPROT_RELID} with r0 -- summary"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      r${PREV_OPENPROT_RELID}_type,
      r0_type,
      count(distinct r${PREV_OPENPROT_RELID}_protseq) r${PREV_OPENPROT_RELID}_count,
      count(distinct r0_protseq) r0_count
  from tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 t
  group by 1,2
  ORDER BY r${PREV_OPENPROT_RELID}_type, r0_type
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/r${PREV_OPENPROT_RELID}_vs_r0.summary.tsv

  echo "comparing openprot previous release ${PREV_OPENPROT_RELID} with r0 -- difference"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      r${PREV_OPENPROT_RELID}_type,
      r0_type,
      r${PREV_OPENPROT_RELID}_protseq r${PREV_OPENPROT_RELID}_prot,
      r0_protseq r0_prot
  from tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 t
  where
      t.r${PREV_OPENPROT_RELID}_type <> t.r0_type
  ORDER BY r${PREV_OPENPROT_RELID}_protseq, r0_protseq
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/r${PREV_OPENPROT_RELID}_vs_r0.different_types.tsv

  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      r${PREV_OPENPROT_RELID}_protseq,
      r0_protseq,
      array_agg(distinct r${PREV_OPENPROT_RELID}_type) r${PREV_OPENPROT_RELID}_types,
      array_agg(distinct r0_type) r0_types,
      array_agg(distinct tt.type || ',' || tt.gene_symbol) r0_types_genes,
      array_agg(distinct prevr.transcript_translation_type || ',' || prevr.gene_symbol) r${PREV_OPENPROT_RELID}_types_genes
  from tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 t
  left join transcript_translation tt on tt.protein_seq_id=t.r0_protseq
  join annotation ann on ann.annotation_id=tt.annotation_id
  left join r_prot_search prevr on prevr.protein_seq_id=t.r${PREV_OPENPROT_RELID}_protseq
  where
      tt.assembly_id=${ASSEMBLY_ID}
      and ann.is_valid = TRUE
      and prevr.assembly_id=${OLD_ASSEMBLY_ID}
      and prevr.openprot_release_id=${PREV_OPENPROT_RELID}
  group by 1,2
  having count(distinct r${PREV_OPENPROT_RELID}_type) > 1 or count(distinct r0_type) > 1
  ORDER BY r${PREV_OPENPROT_RELID}_protseq, r0_protseq
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/r${PREV_OPENPROT_RELID}_vs_r0.multiple_types.tsv


  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select DISTINCT
      r${PREV_OPENPROT_RELID}_type,
      r0_type,
      r${PREV_OPENPROT_RELID}_protseq r${PREV_OPENPROT_RELID}_prot,
      r0_protseq r0_prot,
      prevr.transcript_translation_accession r${PREV_OPENPROT_RELID}_accession,
      prevr.gene_symbol r${PREV_OPENPROT_RELID}_gene
  from tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 t
  join r_prot_search prevr on prevr.protein_seq_id=t.r${PREV_OPENPROT_RELID}_protseq
  where
      t.r${PREV_OPENPROT_RELID}_type is not null
      and t.r0_type is null
      and prevr.assembly_id=${OLD_ASSEMBLY_ID}
      and prevr.openprot_release_id=${PREV_OPENPROT_RELID}
  ORDER BY prevr.transcript_translation_accession, prevr.gene_symbol
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/r${PREV_OPENPROT_RELID}_vs_r0.r${PREV_OPENPROT_RELID}_specific.tsv

  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      r${PREV_OPENPROT_RELID}_type,
      r0_type,
      r${PREV_OPENPROT_RELID}_protseq r${PREV_OPENPROT_RELID}_prot,
      r0_protseq r0_prot,
      tt.accession r0_accession,
      tt.gene_symbol r0_gene,
      tt.annotation_id,
      tt.flip_instruction
  from tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 t
  join transcript_translation tt on tt.protein_seq_id=t.r0_protseq and t.r0_type=tt.type and tt.annotation_id = ANY(t.r0_ann)
  join annotation ann on ann.annotation_id=tt.annotation_id
  where
      t.r${PREV_OPENPROT_RELID}_type is null
      and t.r0_type is not null
      and tt.assembly_id=${ASSEMBLY_ID}
      and ann.is_valid = TRUE
  ORDER BY tt.accession, tt.gene_symbol
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/r${PREV_OPENPROT_RELID}_vs_r0.r0_specific.tsv



  #flip II
  echo "flip II blast"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
  tt.protein_seq_id,
  tt.accession as tt_acc,
  array_agg(distinct tt.transcript_translation_id) as tt_id,
  array_agg(distinct COALESCE(tt.gene_symbol,'')) as tt_gene,
  array_agg(distinct tt.strand) as tt_strand,
  array_agg(distinct tt.annotation_source_id) as annotation_source_id,
  array_agg(distinct (tt.flip_instruction)::text) as flip_instruction,
  array_agg(distinct COALESCE((ref_refseq.transcript_translation_id)::text,'')) as refseq_ttid,
  array_agg(distinct COALESCE(ref_refseq.accession,'')) as refseq_acc,
  array_agg(distinct COALESCE((ref_refseq.protein_seq_id)::text,'')) as refseq_prot,
  array_agg(distinct COALESCE(ref_refseq.gene_symbol,'')) as refseq_gene,
  array_agg(distinct COALESCE((ref_ensembl.transcript_translation_id)::text,'')) as ensembl_ttid,
  array_agg(distinct COALESCE(ref_ensembl.accession,'')) as ensembl_acc,
  array_agg(distinct COALESCE(ref_ensembl.gene_symbol,'')) as ensembl_gene,
  array_agg(distinct COALESCE((ref_ensembl.protein_seq_id)::text,'')) as ensembl_prot,
  array_agg(distinct COALESCE((ref_uniprot.uniprot_accession_mapping_id)::text,'')) as uniprot_ttid,
  array_agg(distinct COALESCE(ref_uniprot.\"UniProtKB-AC\",'')) as uniprot_acc,
  array_agg(distinct COALESCE((ref_uniprot.protein_seq_id)::text,'')) as uniprot_prot,
  array_agg(distinct COALESCE((ref_uniprot.openprot_gene_symbols)::text,'')) as uniprot_gene,
  array_agg(distinct COALESCE((tt.blast_info_refseq)::text,'')) as blast_info_refseq,
  array_agg(distinct COALESCE((tt.blast_info_ensembl)::text,'')) as blast_info_ensembl,
  array_agg(distinct COALESCE((tt.blast_info_uniprot)::text,'')) as blast_info_uniprot
  from tmp_rel_comparison_${SPECIE_SN}_r${PREV_OPENPROT_RELID}_vs_r0 t
  join transcript_translation tt on tt.protein_seq_id=t.r0_protseq
  join annotation ann on ann.annotation_id=tt.annotation_id
  left join transcript_translation ref_refseq on
      (tt.flip_instruction->'refIds'->>'refseq')::int = ref_refseq.transcript_translation_id
  left join transcript_translation ref_ensembl on
      (tt.flip_instruction->'refIds'->>'ensembl')::int = ref_ensembl.transcript_translation_id
  left join uniprot_accession_mapping ref_uniprot on
      (tt.flip_instruction->'refIds'->>'uniprot')::int = ref_uniprot.uniprot_accession_mapping_id
  where
  tt.flip_instruction->>'flipType' = 'BecomeIsoformBlast'
  and ann.assembly_id = "$ASSEMBLY_ID" and ann.is_valid = TRUE
  group by 1,2
  ORDER BY tt.protein_seq_id, tt.accession
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/r0_flip_II_blast.tsv

  #### uniprot

  echo "retriving latest uniprot release date"
  export NEW_UNIPROT_RELDATE=`PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER \
  -h $HOST -X -A -d $DB -p $PORT -t \
  -c "
  select max(release_date) from uniprot_release where species_id = $SPECIES_ID
  LIMIT 1;
  " | tr -d '\n'`

  echo "latest uniprot release is $NEW_UNIPROT_RELDATE"
  NEW_UNIPROT_RELDATE_TMP=${NEW_UNIPROT_RELDATE//-/_}

  echo "comparing uniprot previous release '${PREV_UNIPROT_RELDATE}' with new ${NEW_UNIPROT_RELDATE}"
  PREV_UNIPROT_RELDATE_TMP=${PREV_UNIPROT_RELDATE//-/_}

  # echo "get all ${NEW_UNIPROT_RELDATE} uniprot release"
  # PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  # COPY (
  # select
  #     um.protein_seq_id new_protseq, r0_protseq,
  #     um.uniprot_gene r0_gene,
  #     um.species_id r0_sp,
  #     ur.uniprot_release_id r0_release_id
  # from uniprot_accession_mapping um
  # join uniprot_release ur on ur.uniprot_release_id = um.uniprot_release_id
  # where
  #     new_ur.release_date='${NEW_UNIPROT_RELDATE}'
  #     and new_ur.species_id=${SPECIES_ID}
  # ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  # " > $__task_output_dir/uniprot_release_${NEW_UNIPROT_RELDATE}.tsv
  #
  # echo "get all ${PREV_UNIPROT_RELDATE} uniprot release"
  # PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  # COPY (
  # select
  #     um.protein_seq_id new_protseq, ${PREV_UNIPROT_RELDATE_TMP}_protseq,
  #     um.uniprot_gene ${PREV_UNIPROT_RELDATE_TMP}_gene,
  #     um.species_id ${PREV_UNIPROT_RELDATE_TMP}_sp,
  #     ur.uniprot_release_id ${PREV_UNIPROT_RELDATE_TMP}_release_id
  # from uniprot_accession_mapping um
  # join uniprot_release ur on ur.uniprot_release_id = um.uniprot_release_id
  # where
  #     new_ur.release_date='${PREV_UNIPROT_RELDATE}'
  #     and new_ur.species_id=${SPECIES_ID}
  # ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  # " > $__task_output_dir/uniprot_release_${PREV_UNIPROT_RELDATE}.tsv



  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  drop table if exists tmp_uniprot_comparison_${SPECIE_SN}_${PREV_UNIPROT_RELDATE_TMP}vs${NEW_UNIPROT_RELDATE_TMP};
  create table tmp_uniprot_comparison_${SPECIE_SN}_${PREV_UNIPROT_RELDATE_TMP}vs${NEW_UNIPROT_RELDATE_TMP} as
  select
      'common' comp_type,
      prev_ur.release_date prev_reldate,
      new_ur.release_date new_reldate,
      prev_um.protein_seq_id prev_protseq,
      new_um.protein_seq_id new_protseq,
      prev_um.\"UniProtKB-AC\" prev_accession,
      new_um.\"UniProtKB-AC\" new_accession,
      prev_um.species_id prev_specie,
      new_um.species_id new_specie,
      prev_um.uniprot_gene prev_uniprot_gene,
      new_um.uniprot_gene new_uniprot_gene
  from uniprot_accession_mapping prev_um
      join uniprot_accession_mapping new_um on new_um.protein_seq_id=prev_um.protein_seq_id
      join uniprot_release prev_ur on prev_um.uniprot_release_id = prev_ur.uniprot_release_id
      join uniprot_release new_ur on new_ur.uniprot_release_id = new_um.uniprot_release_id
  where
      new_ur.release_date='${NEW_UNIPROT_RELDATE}'
      and new_ur.species_id=${SPECIES_ID}
      and prev_ur.release_date='${PREV_UNIPROT_RELDATE}'
      and prev_ur.species_id=${SPECIES_ID}
  union
  select
      'in_prev_only' comp_type,
      prev_ur.release_date prev_reldate,
      NULL new_reldate,
      prev_um.protein_seq_id prev_protseq,
      NULL new_protseq,
      prev_um.\"UniProtKB-AC\" prev_accession,
      NULL new_accession,
      prev_um.species_id,
      NULL,
      prev_um.uniprot_gene,
      NULL
  from uniprot_accession_mapping prev_um
      join uniprot_release prev_ur on prev_um.uniprot_release_id = prev_ur.uniprot_release_id
  where
      prev_ur.release_date = '${PREV_UNIPROT_RELDATE}'
      and prev_ur.species_id=${SPECIES_ID}
      and prev_um.protein_seq_id not in (
          select
              protein_seq_id
          from uniprot_accession_mapping new_um
          join uniprot_release new_ur on new_um.uniprot_release_id = new_ur.uniprot_release_id
          where new_um.species_id=${SPECIES_ID}
          and new_ur.release_date='${NEW_UNIPROT_RELDATE}'
      )
  union
  select
      'in_new_only' comp_type,
      NULL prev_reldate,
      new_ur.release_date new_reldate,
      NULL prev_protseq,
      new_um.protein_seq_id new_protseq,
      NULL prev_accession,
      new_um.\"UniProtKB-AC\" new_accession,
      NULL,
      new_um.species_id,
      NULL,
      new_um.uniprot_gene
  from uniprot_accession_mapping new_um
      join uniprot_release new_ur on new_ur.uniprot_release_id = new_um.uniprot_release_id
  where
      new_ur.release_date='${NEW_UNIPROT_RELDATE}'
      and new_ur.species_id=${SPECIES_ID}
      and new_um.protein_seq_id not in (
          select
          prev_um.protein_seq_id
          from uniprot_accession_mapping prev_um
          join uniprot_release prev_ur on prev_um.uniprot_release_id = prev_ur.uniprot_release_id
          where
              prev_ur.release_date = '${PREV_UNIPROT_RELDATE}'
              and prev_ur.species_id=${SPECIES_ID}
      )

  "

  echo "comparing uniprot previous release ${PREV_UNIPROT_RELDATE} with new ${NEW_UNIPROT_RELDATE} -- summary"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      t.comp_type,
      count(*)
  from tmp_uniprot_comparison_${SPECIE_SN}_${PREV_UNIPROT_RELDATE_TMP}vs${NEW_UNIPROT_RELDATE_TMP} t
  group by 1
  ORDER BY t.comp_type
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/uniprot_${PREV_UNIPROT_RELDATE}_vs_${NEW_UNIPROT_RELDATE}.summary.tsv

  echo "comparing uniprot previous release ${PREV_UNIPROT_RELDATE} with new ${NEW_UNIPROT_RELDATE} -- difference"
  PGPASSWORD=$DB_PASS psql -v ON_ERROR_STOP=1 -U $DB_USER  -d $DB -h $HOST -p $PORT -c "
  COPY (
  select
      *
  from tmp_uniprot_comparison_${SPECIE_SN}_${PREV_UNIPROT_RELDATE_TMP}vs${NEW_UNIPROT_RELDATE_TMP} t
  where comp_type != 'common'
  ORDER BY prev_protseq, new_protseq
  ) TO STDOUT WITH NULL AS '' CSV HEADER DELIMITER E'\t';
  "  >$__task_output_dir/uniprot_${PREV_UNIPROT_RELDATE}_vs_${NEW_UNIPROT_RELDATE}.difference.tsv

fi


echo "DONE!!!"
