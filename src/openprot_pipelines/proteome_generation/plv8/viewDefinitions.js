


const v = (viewName, viewDef) => ({
  name: viewName,
  def: "create or replace view ${viewName} as \n ${viewDef};"
})



const viewDefinitions = [

  v('ms_peptides_detected_per_prot_per_dataset_view', () =>`
create or replace view ms_protein_seq_detected_view(species_id, protein_seq_id, is_cryptic, summary, distinct_peptide_sequence_ids, score) as
WITH q0 AS (
    SELECT t.species_id,
           t.is_cryptic,
           unnest(t.protein_seq_ids) AS matching_protein_seq_id,
           t.dataset_ids     AS dataset_ids_to_unnest,
           t.peptide_sequence_id
    FROM ms_truth t
    WHERE array_length(t.protein_seq_ids,1) > 0
    ),
q1 AS (
        SELECT t.*, unnest(t.dataset_ids_to_unnest) AS dataset_id
        FROM q0 t
    ),
q2 as (
    select t.species_id, t.matching_protein_seq_id, t.is_cryptic, t.dataset_id, t.peptide_sequence_id
    from q1 t
        GROUP BY 1,2,3,4,5
    ),
    q3 AS (
         SELECT t.species_id,
                t.matching_protein_seq_id,
                t.is_cryptic,
                t.peptide_sequence_id,
                json_agg(t.dataset_id)                                    AS dataset_ids,
                count(DISTINCT ROW (t.dataset_id, t.peptide_sequence_id)) AS score
         FROM q2 t
         GROUP BY 1,2,3,4
    )
SELECT q.species_id,
       q.matching_protein_seq_id                                                 AS protein_seq_id,
       q.is_cryptic,
       json_agg(json_build_array(q.peptide_sequence_id, q.score, q.dataset_ids)) AS summary,
       count(DISTINCT q.peptide_sequence_id)                                     AS distinct_peptide_sequence_ids,
       sum(q.score)                                                              AS score
FROM q3 q
GROUP BY 1,2,3
`),
  v('ms_protein_seq_detected_view', () =>`
 WITH q0 AS (
         SELECT t.species_id,
            t.is_cryptic,
            unnest(t.protein_seq_ids) AS matching_protein_seq_id,
            unnest(t.dataset_ids) AS dataset_id,
            t.peptide_sequence_id,
            count(*) AS match_count
           FROM ms_truth t
          WHERE t.is_gene_specific
          GROUP BY t.species_id, t.is_cryptic, (unnest(t.protein_seq_ids)), (unnest(t.dataset_ids)), t.peptide_sequence_id
        ), q1 AS (
         SELECT q_1.species_id,
            q_1.matching_protein_seq_id,
            q_1.is_cryptic,
            q_1.peptide_sequence_id,
            json_agg(q_1.dataset_id) AS dataset_ids,
            count(DISTINCT ROW(q_1.dataset_id, q_1.peptide_sequence_id)) AS score
           FROM q0 q_1
          GROUP BY q_1.species_id, q_1.matching_protein_seq_id, q_1.is_cryptic, q_1.peptide_sequence_id
        )
 SELECT q.species_id,
    q.matching_protein_seq_id AS protein_seq_id,
    q.is_cryptic,
    json_agg(json_build_array(q.peptide_sequence_id, q.score, q.dataset_ids)) AS summary,
    count(DISTINCT q.peptide_sequence_id) AS distinct_peptide_sequence_ids,
    sum(q.score) AS score
   FROM q1 q
  GROUP BY q.species_id, q.matching_protein_seq_id, q.is_cryptic
  `),
  v('tis_results_view', ()=> `
     SELECT tr.transcript_translation_id,
        s.sample_type,
        s.name AS sample_name,
        ts.dataset_identifier,
        ts.experiment_name,
        td.score,
        ts.citation,
        ts.min_read_treshold,
        ts.url,
        tr.protein_seq_id
       FROM tis_detected td
         JOIN transcript_translation tr ON tr.transcript_translation_id = td.transcript_translation_id
         JOIN tis_analysis ta ON ta.tis_analysis_id = td.tis_analysis_id
         JOIN tis_track tt ON tt.tis_track_id = ta.tis_track_id
         JOIN tis_study ts ON ts.tis_study_id = tt.tis_study_id
         JOIN sample s ON s.sample_id = ts.sample_id
      ORDER BY (ts.min_read_treshold - td.score)
`),
  v('domain_prediction_results_view', ()=>`
     SELECT p.protein_seq_id,
        p.domain_prediction_id,
        p.library,
        p.accession,
        p.description,
        p.prediction_start,
        p.prediction_end,
        p.prediction_score,
        p.interpro_description,
        p.interpro_name,
        json_agg(DISTINCT json_build_object('gtname', t.name, 'gtid', t.go_id)::jsonb) AS go_terms,
        json_agg(DISTINCT json_build_object('db', pw.database, 'dbid', pw.database_id, 'name', COALESCE(pw.database_name, pw.database_id))::jsonb) AS pathways
       FROM domain_prediction p
         LEFT JOIN go_terms t ON t.domain_prediction_id = p.domain_prediction_id
         LEFT JOIN pathway pw ON pw.domain_prediction_id = p.domain_prediction_id
      GROUP BY p.domain_prediction_id, p.library, p.accession, p.description, p.prediction_start, p.prediction_end, p.prediction_score, p.interpro_description
  `),
  v('ms_bed_view', ()=> `
    WITH q0 AS (
           SELECT q_1.species_id,
              q_1.peptide_sequence_id,
              q_1.protein_seq_id,
              sum(q_1.matches) AS match_count
             FROM (
                       WITH q0 AS (
                               SELECT unnest(t.protein_seq_ids) AS protein_seq_id,
                                  t.matches_per_dataset_id AS to_unnest,
                                  t.peptide_sequence_id,
                                  t.species_id,
                                  t.is_cryptic
                                 FROM ms_truth t
                                WHERE array_length(t.protein_seq_ids,1) > 0
                              ),
                       q1 as (
                           SELECT
                               unnest(t.to_unnest) AS matches_per_dataset_id,
                               t.*
                           FROM q0 t
                       )
                       SELECT DISTINCT q.species_id,
                          q.protein_seq_id,
                          q.peptide_sequence_id,
                          (q.matches_per_dataset_id)._1 AS dataset_id,
                          (q.matches_per_dataset_id)._2 AS matches,
                          q.is_cryptic
                         FROM q1 q
               ) q_1
            GROUP BY q_1.peptide_sequence_id, q_1.protein_seq_id, q_1.species_id
          ),
    q1 as (
        SELECT
          q.*,
          p.sequence as protein_sequence,
          ps.sequence as peptide_sequence,
          tt.segments,
          tt.strand,
          t.contig_accession,
          tt.type as transcript_translation_type,
          tt.transcript_translation_id,
          tt.transcript_id,
          tt.assembly_id
        from q0 q
        JOIN protein_seq p on p.protein_seq_id = q.protein_seq_id
        JOIN peptide_sequence ps on ps.peptide_sequence_id = q.peptide_sequence_id
        JOIN transcript_translation tt on tt.protein_seq_id = q.protein_seq_id and q.species_id = tt.species_id and not tt.bad_coords
        JOIN transcript t on t.transcript_id = tt.transcript_id and (not t.dupl_tt_ref_acc)
      )
    SELECT
      q.assembly_id,
      q.transcript_translation_id as aligment_id,
      q.transcript_id,
      q.transcript_translation_id,
      q.transcript_translation_type,
      q.contig_accession AS chr,
      q.strand,
      q.peptide_sequence_id,
      q.match_count,
      al AS segments,
      locsel.s AS chrstart,
      locsel.e as chrend
     FROM q1 q
     join altorf_alignProteinSegmentOnDNALocations(
          q.protein_sequence::text,
          q.segments::json,
          q.strand,
          1,
          q.peptide_sequence::text,
          '{"applyBioPerlFix":true, "addStopCodon":false}'::json
      ) al  on json_array_length(al) > 0
      join altorf_locStartEndLength(al, q.strand, true, q.transcript_translation_id) locsel on true
  `),
  v('gene_search_locations_view', ()=> `
     SELECT t.assembly_id,
        's'::text AS search_key_type,
        g.symbol::citext AS search_key,
        t.location_chr AS chr,
        array_agg(DISTINCT g.gene_id) AS gene_ids,
        min(t.location_start) AS chrstart,
        max(t.location_end) + 1 AS chrend
       FROM gene g
         JOIN transcript t ON t.gene_id = g.gene_id and not t.dupl_tt_ref_acc
      GROUP BY t.assembly_id, (g.symbol::citext), t.location_chr
    UNION
     SELECT t.assembly_id,
        'a'::text AS search_key_type,
        g.accession::citext AS search_key,
        t.location_chr AS chr,
        array_agg(DISTINCT g.gene_id) AS gene_ids,
        min(t.location_start) AS chrstart,
        max(t.location_end) + 1 AS chrend
       FROM gene g
         JOIN transcript t ON t.gene_id = g.gene_id and not t.dupl_tt_ref_acc
      GROUP BY t.assembly_id, (g.accession::citext), t.location_chr
  `)
]