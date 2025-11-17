

const openProtSources = (annot1, annot2, uniprotLatest) => {

  const q = `
    with q0 as (
      SELECT DISTINCT
        tt.protein_seq_id,
        tt.annotation_id
      FROM transcript_translation tt
      WHERE tt.annotation_id IN (81, 82) AND tt.type = 'reference'
      UNION
      SELECT DISTINCT
        u.protein_seq_id,
        0 annotation_id
      FROM uniprot_accession_mapping u
      WHERE u.species_id = 2 AND u.uniprot_release_id = 13
    ),
    q1 as (
        SELECT
          s.protein_seq_id,
          array_agg(s.annotation_id ORDER BY s.annotation_id) sig
        FROM q0 s
      GROUP BY s.protein_seq_id
    )
    SELECT q.sig, count(*) cnt from q1 q GROUP BY q.sig
  `

  const orfOme = `
    with q0 as (
      SELECT DISTINCT
        tt.protein_seq_id,
        tt.annotation_id
      FROM transcript_translation tt
      WHERE tt.annotation_id IN (81, 82) --AND tt.type = 'reference'
    ),
    q1 as (
        SELECT
          s.protein_seq_id,
          array_agg(s.annotation_id ORDER BY s.annotation_id) sig
        FROM q0 s
      GROUP BY s.protein_seq_id
    )
    SELECT q.sig, count(*) cnt from q1 q GROUP BY q.sig
  `

  const transcriptome = `
    with q0 as (
      SELECT DISTINCT
        t.coord_hash,
        t.annotation_id
      FROM transcript t
      WHERE t.annotation_id IN (81, 82)
    ),
    q1 as (
        SELECT
          s.coord_hash,
          array_agg(s.annotation_id ORDER BY s.annotation_id) sig
        FROM q0 s
      GROUP BY s.coord_hash
    )
    SELECT q.sig, count(*) cnt from q1 q GROUP BY q.sig
  `

  const unirprotExclusivs = `
    with q_main as (
      SELECT
        distinct v.protein_seq_id
      from transcript_translation v
      WHERE
          v.annotation_id in (81,82)
    )
    SELECT
      count(distinct u.protein_seq_id)
    FROM uniprot_accession_mapping u
    WHERE
      u.uniprot_release_id = 13 and u.species_id = 2
      and  u.protein_seq_id not in (select distinct qm.protein_seq_id from q_main qm)
  `


  const protTypes = `
    create table tmp_pre_protein_types_summary_1 as
    with q0 as (
        SELECT
          r.species_id,
          r.protein_seq_id,
          sum(CASE WHEN r.transcript_translation_type = 'reference' THEN 1 ELSE 0 END) > 0 is_ref,
          sum(CASE WHEN r.transcript_translation_type = 'cryptic' THEN 1 ELSE 0 END) > 0 is_cry,
          sum(CASE WHEN r.transcript_translation_type = 'isoform' THEN 1 ELSE 0 END) > 0 is_iso
        FROM r_prot_search r
        WHERE r.openprot_release_id = 59
        group by 1,2
    ),
    q1 as (
          SELECT
            q.species_id,
            q.protein_seq_id,
            CASE
            WHEN q.is_ref AND NOT (q.is_iso OR q.is_cry) THEN 'ref' -- sanity check
            WHEN q.is_iso AND q.is_cry THEN 'hyb'
            WHEN q.is_iso AND NOT q.is_cry THEN 'iso'
            WHEN q.is_cry AND NOT q.is_iso THEN 'cry'
            ELSE 'bad'
            END protein_type
          FROM q0 q
      )
    SELECT
      q.*
      from q1 q
    UNION
    SELECT DISTINCT
      u.species_id,
      u.protein_seq_id,
      'ref' protein_type
    FROM uniprot_accession_mapping u
    WHERE u.uniprot_release_id = 13

    sanity check:

    select
      s.species_id,
      s.protein_seq_id
    from tmp_pre_protein_types_summary_1 s
    GROUP BY 1,2
    HAVING count(*) > 1

    create table tmp_pre_protein_types_summary_2 as
    select
      s.species_id,
      s.protein_type,
      count(DISTINCT protein_seq_id) proteins
    from  tmp_pre_protein_types_summary_1 s
    GROUP BY 1,2


    create table tmp_ms_summary_per_species_prot as
    WITH q0 AS (
     SELECT
        unnest(t.protein_seq_ids) AS protein_seq_id,
        unnest(t.matches_per_dataset_id) AS matches_per_dataset_id,
        t.peptide_sequence_id,
        t.species_id,
        t.is_cryptic
       FROM ms_truth t
      WHERE t.is_gene_specific
    )
    SELECT DISTINCT
      q.species_id,
      q.protein_seq_id,
      count(distinct q.peptide_sequence_id) unique_peptides,
      sum((q.matches_per_dataset_id)._2) psms
     FROM q0 q
    group by 1,2
    ;


    create table tmp_ms_summary_species as
    select
      t.species_id,
      t.protein_type,
      count(DISTINCT t.protein_seq_id) proteins,
      sum(case when z.protein_seq_id is not null then 1 else 0 end) detected,
      sum(z.unique_peptides) unique_peptides,
      sum(z.psms) psms
    from  tmp_pre_protein_types_summary_1 t
    left outer join tmp_ms_summary_per_species_prot z
        on z.species_id = t.species_id and z.protein_seq_id = t.protein_seq_id
    group by 1,2
    ;

    select
      s.common_name,
      t.protein_type,
      t.proteins,
      t.detected_ms,
      coalesce(t.unique_peptides,0) unique_peptides,
      coalesce(t.psms, 0) psms
    from  tmp_ms_summary_species t
    join species s on s.species_id = t.species_id
    where s.species_id in (2,11,13,1,6,14)
    ORDER BY 1, case
      when t.protein_type = 'ref' then 1
      when t.protein_type = 'cry' then 2
      when t.protein_type = 'iso' then 3
      else 4
    end
    ;


  `


}
