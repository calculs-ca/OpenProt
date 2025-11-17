import _ from 'lodash'
import {prepareStatement, logger, logTrace, beautifyJson, timeFuncInSeconds} from './plv8Helpers.js'

const returntype = `

create type altorf_start_end_len as (s bigint, e bigint, length: int);

`

export const locStartEndLength = (segments, strand, applyBioPerlFix, debugTag) => {

  try {

    const adjust = applyBioPerlFix ? 1 : 0

    const len = _.sum(segments.map(([s,e]) => e - s + applyBioPerlFix))

    if (strand == 1) {
      return [{
        l: len,
        s: segments[0][0],
        e: segments[segments.length - 1][1]
      }]
    }

    return [{
      l: len,
      s: segments[segments.length - 1][0],
      e: segments[0][1]
    }]
  }
  catch(error) {
     throw  "Bad segments: "+debugTag +", " + error
  }
}


export const updateSpeedupColumnsPhase1 = annotationId => {

  const q1 = `
    UPDATE gene set species_id = q.species_id -- 39 seconds
    from (
     SELECT
       DISTINCT
       g.gene_id,
       ass.species_id
     FROM gene g
       JOIN annotation a ON a.annotation_id = g.annotation_id
       JOIN assembly ass ON ass.assembly_id = a.assembly_id
       ${annotationId ? `where g.annotation_id = ${annotationId}`: ''}
    ) q
    WHERE q.gene_id = gene.gene_id
    `

  const q2 = `DROP TABLE IF EXISTS tmp_t_denormalize_${annotationId}`

  const q3 = `
    create table tmp_t_denormalize_${annotationId} as
      SELECT
        a.transcript_id,
        rs.name as t_location_chr,
        a.strand as t_strand,
        g.symbol as gene_symbol,
        g.gene_id as gene_id,
        g.annotation_id,
        ass.species_id,
        ass.assembly_id,
        locsel.s as t_location_start,
        locsel.e as t_location_end,
        min(ass.sequences_path) as t_sequences_path,
        min(contig.accession) as t_contig_accession,
        locsel.l as t_segments_lenght,
        rs.reference_sequence_id,
        contig.start as contig_start
      from transcript a
      join altorf_locStartEndLength(a.segments, a.strand, true, a.transcript_id) locsel on true
      JOIN reference_sequence rs ON rs.reference_sequence_id = a.reference_sequence_id
      JOIN reference_sequence_contig contig ON contig.reference_sequence_id = rs.reference_sequence_id
      JOIN assembly ass ON rs.assembly_id = ass.assembly_id
      JOIN gene g on g.gene_id = a.gene_id
      join annotation an on an.annotation_id = g.annotation_id
      where a.annotation_id = ${annotationId} and a.coord_hash is null
      GROUP BY
        a.transcript_id,
        a.strand,
        rs.name,
        g.symbol,
        g.gene_id,
        g.annotation_id,
        ass.species_id,
        ass.assembly_id,
        rs.reference_sequence_id,
        contig.start,
        locsel.s,
        locsel.e,
        locsel.l
  `

  const q4 = `
    update transcript set
      assembly_id = q.assembly_id,
      species_id = q.species_id,
      location_chr = q.t_location_chr,
      location_start = q.t_location_start,
      location_end = q.t_location_end,
      gene_symbol = q.gene_symbol,
      contig_accession = q.t_contig_accession,
      sequences_path = q.t_sequences_path,
      coord_hash = digest(q.t_contig_accession || ':' || strand || ':' || segments::text, 'sha256'),
      contig_start = q.contig_start
    from tmp_t_denormalize_${annotationId} q
    where transcript.transcript_id = q.transcript_id`


  plv8.execute(q1)
  plv8.execute(q2)
  plv8.execute(q3)
  plv8.execute(q4)

  return "done."
}


export const updateSpeedupColumnsPhase2 = annotationId => {


  const q1 = `drop table IF EXISTS tmp_tt_denormalize_${annotationId}`

  const q2 = `create table tmp_tt_denormalize_${annotationId} as
      SELECT
        tt.transcript_translation_id,
        tt.transcript_id,
        t.annotation_id,
        an.annotation_source_id,
        t.assembly_id,
        t.species_id,
        t.location_chr,
        t.gene_symbol gene_symbol,
        t.gene_id as gene_id,
        t.contig_accession AS contig_accession,
        locsel.s as location_start,
        locsel.e as location_end,
        locsel.l as tt_segments_lenght,
        f[1]+1 as aug_start,
        f[2]+1 as aug_stop,
        tt_h as dna_hash,
        digest(t.contig_accession || ':' || t.strand || ':' || tt.segments::text, 'sha256') as coord_hash
      FROM transcript_translation tt
        JOIN transcript t ON t.transcript_id = tt.transcript_id
        join altorf_locStartEndLength(tt.segments, tt.strand, true, tt.transcript_translation_id) locsel on true
        join altorf_augStartStopCoordinates(t.segments, tt.segments, tt.strand, true) f on true
        join altorf_dna_seqence_hash(t.sequences_path, t.contig_accession, t.strand, tt.segments, true, tt.dna_hash) tt_h on true
        join annotation an on t.annotation_id = an.annotation_id
        where tt.annotation_id = ${annotationId} and tt.coord_hash is null
  `

  const q3 = `update transcript_translation set
      annotation_source_id = q.annotation_source_id,
      assembly_id = q.assembly_id,
      species_id = q.species_id,
      gene_id = q.gene_id,
      location_chr = q.location_chr,
      gene_symbol = q.gene_symbol,
      contig_accession = q.contig_accession,
      aug_start = q.aug_start,
      aug_stop = q.aug_stop,
      location_start = q.location_start,
      location_end = q.location_end,
      segments_length = q.tt_segments_lenght,
      coord_hash = q.coord_hash,
      dna_hash = q.dna_hash
    from tmp_tt_denormalize_${annotationId} q
    where transcript_translation.transcript_translation_id = q.transcript_translation_id`


  //const q4 = "update protein_seq set validated = true"

  plv8.execute(q1)
  plv8.execute(q2)
  plv8.execute(q3)
  //plv8.execute(q4)

  return "done."
}

export const updateSpeedupColumnsAllPhases = annotationId => {
  updateSpeedupColumnsPhase1()
  return updateSpeedupColumnsPhase2()
}



const LAST_RUN_OF_OBSOLETE_DENORMALIZE_QUERIES = `

   create table bak_t_denormalize as
      SELECT
        a.transcript_id,
        rs.name as t_location_chr,
        a.strand as t_strand,
        g.symbol as gene_symbol,
        g.gene_id as gene_id,
        g.annotation_id,
        ass.species_id,
        ass.assembly_id,
        min(loc.start - contig.start) as t_location_start,
        max(loc."end" - contig.start ) as t_location_end,
        min(ass.sequences_path) as t_sequences_path,
        min(contig.accession) as t_contig_accession,
        json_agg(json_build_array(loc.start - contig.start, loc."end" - contig.start) order by loc.start * a.strand) as t_segments,
        sum(loc."end" - loc.start ) as t_segments_lenght,
        rs.reference_sequence_id,
        contig.start as contig_start
      from aligment a
      JOIN reference_sequence rs ON rs.reference_sequence_id = a.reference_sequence_id
      JOIN reference_sequence_contig contig ON contig.reference_sequence_id = rs.reference_sequence_id
      JOIN assembly ass ON rs.assembly_id = ass.assembly_id
      join location loc on loc.aligment_id = a.aligment_id
      join transcript t on t.transcript_id = a.transcript_id
      JOIN gene g on g.gene_id = t.gene_id
      join annotation an on an.annotation_id = g.annotation_id
      WHERE a.transcript_id is not null
      GROUP BY
        a.transcript_id,
        a.strand,
        rs.name,
        g.symbol,
        g.gene_id,
        g.annotation_id,
        ass.species_id,
        ass.assembly_id,
        rs.reference_sequence_id,
        contig.start;



create table bak_tt_denormalize as
    with q0 as (
        SELECT
          a.transcript_translation_id,
          tt.transcript_id,
          g.annotation_id,
          ann.annotation_source_id,
          ass.assembly_id,
          ass.species_id,
          a.strand                                AS strand,
          rs.name                                 AS location_chr,
          g.symbol                                   gene_symbol,
          g.gene_id as gene_id,
          min(contig.accession)                   AS contig_accession,
          min(loc.start - contig.start)           AS location_start,
          max(loc."end" - contig.start)           AS location_end,
          t.location_start as t_location_start,
          t.location_end as t_location_end,
          json_agg(json_build_array(loc.start - contig.start, loc."end" - contig.start) ORDER BY loc.start * a.strand) AS segments,
          sum(loc."end" - loc.start ) as tt_segments_lenght
        FROM aligment a
          JOIN transcript_translation tt ON tt.transcript_translation_id = a.transcript_translation_id
          JOIN transcript t ON t.transcript_id = tt.transcript_id
          JOIN gene g ON g.gene_id = t.gene_id
          JOIN annotation ann ON ann.annotation_id = g.annotation_id
          JOIN reference_sequence rs ON rs.reference_sequence_id = a.reference_sequence_id
          JOIN assembly ass ON rs.assembly_id = ass.assembly_id
          JOIN reference_sequence_contig contig ON contig.reference_sequence_id = rs.reference_sequence_id
          JOIN location loc ON loc.aligment_id = a.aligment_id
        WHERE a.transcript_translation_id IS NOT NULL
        GROUP BY
          a.transcript_translation_id,
          tt.transcript_id,
          g.annotation_id,
          ann.annotation_source_id,
          ass.assembly_id,
          ass.species_id,
          g.symbol,
          g.gene_id,
          a.strand,
          rs.name,
          t.location_start,
          t.location_end
    )
    SELECT
      q.*,
      f[1] as aug_start,
      f[2] as aug_stop
      from q0 q
      JOIN transcript t on t.transcript_id = q.transcript_id
      join altorf_aug_coordinates(t.segments, q.segments, q.strand) f on true
  ;
`