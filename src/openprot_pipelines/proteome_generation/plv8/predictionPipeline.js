import {prepareStatement, logger, beautifyJson, prepareStatementCached} from './plv8Helpers.js'

import {alignProteinSegmentOnDNALocations, alignSeqOnLocations, augStartStopCoordinates} from './genomicFuncs.js'
import {parseTranseqRaw} from './transeq.js'
import {genIPAccession} from './utils.js'
import {locStartEndLength} from './updateSpeedupColumns.js'

import _ from 'lodash'

const recalcLocalizationsQuery = annotationId =>`
    with qRef as (
       SELECT
         tt.transcript_translation_id,
         tt.transcript_id,
         aug[1] as aug_start,
         aug[2] as aug_stop
       FROM
         transcript_translation tt
         join transcript t on t.transcript_id = tt.transcript_id
         join altorf_augStartStopCoordinates(t.segments, tt.segments, tt.strand, true) aug on true
       WHERE
         tt.annotation_id = ${annotationId} AND tt.type = 'reference'
         and tt.aug_start is not null
    ),
     qAlt as (
       SELECT
         tt.transcript_translation_id,
         tt.transcript_id,
         aug[1] as aug_start,
         aug[2] as aug_stop,
         tt.ref_based_location
       FROM
         transcript_translation tt
         join transcript t on t.transcript_id = tt.transcript_id
         join altorf_augStartStopCoordinates(t.segments, tt.segments, tt.strand, true) aug on true
       WHERE
         tt.annotation_id = ${annotationId} AND tt.type = 'cryptic'
    )
    SELECT
       alt.transcript_translation_id,
       CASE
         WHEN (alt.aug_start < ref.aug_start) AND (alt.aug_stop <= ref.aug_start)
         THEN 'utr5'
         WHEN (alt.aug_start > ref.aug_stop) AND (alt.aug_stop > ref.aug_stop)
         THEN 'utr3'
         WHEN (alt.aug_start >= ref.aug_start) AND (alt.aug_stop <= ref.aug_stop)
         THEN 'orf'
         WHEN (alt.aug_start < ref.aug_start) AND (alt.aug_stop > ref.aug_start) AND (alt.aug_stop <= ref.aug_stop)
         THEN 'overlap5'
         WHEN (alt.aug_start >= ref.aug_start) AND (alt.aug_start <= ref.aug_stop) AND (alt.aug_stop > ref.aug_stop)
         THEN 'overlap3'
         WHEN (alt.aug_start < ref.aug_start) AND (alt.aug_stop > ref.aug_stop)
         THEN 'overlaporf'
       ELSE 'error'
       END AS localisation
    FROM  qAlt alt
    JOIN qRef ref ON alt.transcript_id = ref.transcript_id
  `

export const recalcLocalizations = (annotationId) => {


  /* REFAC des locs :
  *
         WHEN (alt.aug_start < ref.aug_start) AND (alt.aug_stop <= ref.aug_start)
         THEN '5''UTR'
         WHEN (alt.aug_start > ref.aug_stop) AND (alt.aug_stop > ref.aug_stop)
         THEN '3''UTR'
         WHEN (alt.aug_start >= ref.aug_start) AND (alt.aug_stop <= ref.aug_stop)
         THEN 'CDS'
         WHEN (alt.aug_start < ref.aug_start) AND (alt.aug_stop > ref.aug_start) AND (alt.aug_stop <= ref.aug_stop)
         THEN '5''UTR'
         WHEN (alt.aug_start >= ref.aug_start) AND (alt.aug_start <= ref.aug_stop) AND (alt.aug_stop > ref.aug_stop)
         THEN 'CDS'
         WHEN (alt.aug_start < ref.aug_start) AND (alt.aug_stop > ref.aug_stop)
         THEN '5''UTR'

  * */
  //const log = logger(true)

  return plv8.execute(`
    update transcript_translation
      set ref_based_location = q.localisation
    from (${recalcLocalizationsQuery(annotationId)}) q
    where 
        q.transcript_translation_id = transcript_translation.transcript_translation_id
        and transcript_translation.ref_based_location is null
  `)
}

export const generateTTsFromTranscriptId = transcriptId => {
  const transcript = plv8.execute(
    `select t.*
     from transcript t
     where t.transcript_id = $1
    `, [transcriptId])[0]

  return generateTTsFromTranscript(transcript, [1,2,3], true)
}

export const generateTTsFromTranscript = (transcript, frameNumbers, applyBioPerlFix) => {

  const frameDict = parseTranseqRaw(transcript.transeq_raw)

  return  _.flatten(frameNumbers.map(frameNumber => {

      const completeFrame = frameDict[frameNumber+""]
      const predictedProtSeqs = transcript["transeq_frame"+frameNumber]

      let startIdx = 0

      return predictedProtSeqs.map(predictedSeq => {

        let [alignedSegmentsOfPeptide, nextStartIdx] = alignProteinSegmentOnDNALocations(
          completeFrame,
          startIdx,
          transcript.segments,
          transcript.strand,
          frameNumber,
          predictedSeq,
          {applyBioPerlFix, addStopCodon: true}
        )

        startIdx = nextStartIdx + predictedSeq.length

        if(applyBioPerlFix) {
          alignedSegmentsOfPeptide = alignedSegmentsOfPeptide.map(([s, e]) => [s, e - 1]) // bioperl "fix"
        }

        return {
          frame: frameNumber,
          offsetInFrame: completeFrame.indexOf(predictedSeq),
          sequence: predictedSeq,
          strand: transcript.strand,
          segments: alignedSegmentsOfPeptide
        }
      })
  }))
}

export const insertTranscriptTranslation = (
    sequence,
    accession,
    transcript_id,
    annotationId,
    frame,
    strand,
    tt_type,
    segments,
    sequences_path,
    contig_accession,
    bad_coords
) => {

  const proteinSeqQ = prepareStatementCached(`
    select protein_seq_id from protein_seq ps where ps.sequence = $1
  `, ['text'])

  const insertProteinSeqQ = prepareStatementCached(`
    insert into protein_seq (sequence, peptide_matcher) 
    values($1, translate($1, 'I,L','1,1')) returning protein_seq_id
  `, ['text'])

  const insertTranscriptTranslationQ = prepareStatementCached(`
    insert into transcript_translation (
      transcript_id,
      annotation_id,
      protein_seq_id,
      accession,
      frame,
      strand,
      type,
      segments,
      dna_hash,
      bad_coords
    ) values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) returning transcript_translation_id
  `, [
      'int',
      'int',
      'int',
      'text',
      'int',
      'int',
      'text',
      'json',
      'text',
      'boolean'
  ])

  const ttHash = prepareStatementCached(
    "select altorf_dna_seqence_hash($1,$2,$3,$4,$5,$6)",
    ['text', 'text', 'int', 'json', 'boolean', 'text']
  )

  const preExistingProtSeq = proteinSeqQ.call([sequence])

  let protSeqId = 0

  if(preExistingProtSeq.length === 1) {
    protSeqId = preExistingProtSeq[0].protein_seq_id
  }
  else if(preExistingProtSeq.length > 1) {
    // that should be impossible with the unicity constraint
    throw `More than one prot seq ${newTT.sequence}`
  }
  else {
    try {
      plv8.subtransaction(() => {
        protSeqId = insertProteinSeqQ.call([sequence])[0].protein_seq_id
      })
    }
    catch(Exc) {
      protSeqId = proteinSeqQ.call([sequence])
    }
  }

  if(!protSeqId) {
    throw `prot did not insert : ${sequence}, ${protSeqId}, ${preExistingProtSeq.join(",")} !`
  }

  let dnaH = null
  const dnaHArgs = [sequences_path, contig_accession, strand, segments, true, null]
  try {
    dnaH = ttHash.call(dnaHArgs)[0].altorf_dna_seqence_hash
  }
  catch(Error) {
    throw `ttHash failed: ${Error}, args: ${JSON.stringify(dnaHArgs)}`
  }

  if(accession == null) {
    accession = genIPAccession(protSeqId)
  }

  const newTTId = insertTranscriptTranslationQ.call([
    transcript_id,
    annotationId,
    protSeqId,
    accession,
    frame,
    strand,
    tt_type,
    segments,
    dnaH,
    bad_coords
  ])[0].transcript_translation_id

  if(!newTTId) {
    throw `TT did not insert`
  }

  return newTTId
}


const _annotationInfo = annotationId => {

  const res = plv8.execute(
   `select
      ass.sequences_path,
      ass.assembly_id,
      ass.species_id,
      an.annotation_source_id
    from assembly ass
    join annotation an on an.assembly_id = ass.assembly_id
    where an.annotation_id = $1`,
    annotationId
  )[0]

  return res
}

export const createNewTranscriptTranslations = ({annotationId}, multiTheadArgs) => {

  try {

    const {workerId, nWorkers, batchSize} = multiTheadArgs ? multiTheadArgs : {workerId: 0, nWorkers: 1, batchSize: 1}

    const bioPerlFix = true

    const transcriptsQ = prepareStatementCached(`
      select *
      from transcript t
      where t.annotation_id = $1
        and not t.tts_generated
        and t.transcript_id % ${nWorkers} = ${workerId} ${batchSize ? 'limit ' + batchSize : ''}
    `, ['int'])

    const setTranscriptDone = prepareStatementCached(`
      update transcript
      set tts_generated = true
      where transcript_id = $1
    `, ['int'])

    const sequences_path = _annotationInfo(annotationId).sequences_path

    let newTTount = 0;
    let newProtCount = 0
    let tcount = 0
    let lastTTId = null

    transcriptsQ.cursor([annotationId]).each(t => {


      const newTTs = generateTTsFromTranscript(t, [1, 2, 3], bioPerlFix)

      newTTs.forEach(newTT => {

        newTTount += 1

        const insertTranscriptTranslationArgs = [
          newTT.sequence,
          null,
          t.transcript_id,
          annotationId,
          newTT.frame,
          t.strand,
          'cryptic',
          newTT.segments,
          sequences_path,
          t.contig_accession
        ]

        try {
          const newTTId = insertTranscriptTranslation(...insertTranscriptTranslationArgs)
          lastTTId = newTTId
        } catch (Exc) {
          throw `insertTranscriptTranslation crashed on ${JSON.stringify(insertTranscriptTranslationArgs)}, ${Exc}`
        }
      })

      setTranscriptDone.call([t.transcript_id])

      tcount += 1
    })

    return {count: tcount, newTTount, newProtCount, lastTTId}
  }
  catch(Error) {
    const errorMsg = JSON.stringify(Error)
    return {count: 0, newTTount: 0, newProtCount: 0, lastTTId: -1, errorMsg}
  }
}



export const fixTT = batchSize => {

  const applyBioPerlFix = true

  const updateTT = prepareStatementCached(
   `update tmp_transcript_translation_fix_all set fixed_segments = $2 where transcript_translation_id = $1`,
    ['int','json']
  )

  const tts = plv8.execute(
    `   select
            t.*,
            tt.frame,
            tt.transcript_translation_id,
            ps.sequence
        from tmp_transcript_translation_fix_all tt
        join transcript t on t.transcript_id = tt.transcript_id
        join protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
        where fixed_segments is null
        limit ${batchSize}
    `)

  /*
  const seqPathsByAssemblyIds = _
    .chain(plv8.execute(`select ass.sequences_path, ass.assembly_id from assembly ass`))
    .map(o => [o.assembly_id, sequences_path])
    .fromPairs()
    .value()

  const seqPath = assId => {
    const res = seqPathsByAssemblyIds[assId]
    if(!res) throw `bad assId ${assId}`
    return res
  }


  const ttHash = prepareStatementCached(
    "select altorf_dna_seqence_hash($1,$2,$3,$4,$5,$6)",
    ['text', 'text', 'int', 'json', 'boolean', 'text']
  )
  */

  let c = 0

  const log = logger(true)

  tts.forEach(ttt => {

    const frameDict = parseTranseqRaw(ttt.transeq_raw)

    const completeFrame = frameDict[ttt.frame+""]
    //const predictedProtSeqs = ttt["transeq_frame"+ttt.frame]

    if(! completeFrame) {
      log.message(`${ttt.translation_id}: ${ttt.transcript_translation_id}: ${ttt.frame}`)
      return
    }

    let alignedSegmentsOfPeptide = alignProteinSegmentOnDNALocations(
      completeFrame,
      ttt.segments,
      ttt.strand,
      ttt.frame,
      ttt.sequence,
      {applyBioPerlFix, addStopCodon: true}
    )

    if(applyBioPerlFix) {
      alignedSegmentsOfPeptide = alignedSegmentsOfPeptide.map(([s, e]) => [s, e - 1]) // bioperl "fix"
    }

    /*
    const dnaH = ttHash.call(
      [seqPath(ttt.assembly_id), ttt.contig_accession, ttt.strand, alignedSegmentsOfPeptide, true, null]
    )[0].altorf_dna_seqence_hash
    */


    updateTT.call([ttt.transcript_translation_id, alignedSegmentsOfPeptide])


    c++

  })

  return c


  //digest(tt.contig_accession || ':' || tt.strand || ':' || tt.segments::text, 'sha256') as coord_hash
}

const alignProteinSegmentOnDNALocations4Fix = (protSeqOfSegments, nOccurence, segments, strand, frame, seqToAlign, {applyBioPerlFix, addStopCodon}, startAdjustment=0) => {

  function nthIndex(str, pat, n) {
    var L= str.length, i= -1;
    while(n-- && i++<L){
        i= str.indexOf(pat, i);
        if (i < 0) break;
    }
    return i;
  }

  const idx = nthIndex(protSeqOfSegments, seqToAlign, nOccurence)

  if(idx === -1) {
    return [null, -1]
  }

  const frameAdjustment =  frame - 1
  const seqToAlignStartLocalCoord = idx * 3 + frameAdjustment + startAdjustment
  const seqToAlignEndLocalCoord = seqToAlignStartLocalCoord + 3 * seqToAlign.length + (addStopCodon ? 3 : 0)

  if (applyBioPerlFix) {
    segments = segments.map(([start,end]) => [start, end + 1])
  }

  const res = alignSeqOnLocations(segments, strand, seqToAlignStartLocalCoord, seqToAlignEndLocalCoord)

  return [res, idx]
}


const QUERIES_4FIX = `

 https://docs.google.com/spreadsheets/d/15CG-njy-BSL9HGuka86ilDN3xRCULUvwXd0XHHXJ400/edit#gid=0

create table tmp_d_dup_tts as
with q0 as (
    select
           t.species_id,
           t.annotation_id,
           t.transcript_id,
           array_length(array(select distinct a from unnest(transeq_frame1) a), 1) <>
           array_length(t.transeq_frame1, 1) f1,
           array_length(array(select distinct a from unnest(transeq_frame2) a), 1) <>
           array_length(t.transeq_frame2, 1) f2,
           array_length(array(select distinct a from unnest(transeq_frame3) a), 1) <>
           array_length(t.transeq_frame3, 1) f3
    from transcript t
    join annotation a2 on t.annotation_id = a2.annotation_id
    where a2.is_valid
)
select q.* from q0 q where q.f1 or q.f2 or q.f3
;

create table tmp_d_dup_tts_2 as
with q0 as (
    select t.species_id,
           t.annotation_id,
           t.transcript_id,
           unnest(array [
               case when t.f1 then 1 else null end,
               case when t.f2 then 2 else null end,
               case when t.f3 then 3 else null end
               ]) bad_frame
    from tmp_d_dup_tts t
)
select *
from q0 q where q.bad_frame is not null;
;

create table tmp_d_dup_tts_3 as
select
    t.species_id, t.annotation_id, t.transcript_id, tt.frame, array_agg(tt.transcript_translation_id) transcript_translation_ids, false is_fixed
from tmp_d_dup_tts_2 t
join transcript_translation tt on t.transcript_id = tt.transcript_id and tt.frame = t.bad_frame
group by 1,2,3,4
;

create table tmp_d_dup_tts_4_fix as
select
    tt.transcript_translation_id, tt.transcript_id, null::json fixed_segments
from tmp_d_dup_tts_2 t
join transcript_translation tt on t.transcript_id = tt.transcript_id and tt.frame = t.bad_frame
;

`

export const fixTT2 = batchSize => {

  const applyBioPerlFix = true

  const updateTT = prepareStatementCached(
      `update tmp_d_dup_tts_4_fix
       set fixed_segments = $2
       where transcript_translation_id = $1`,
      ['int', 'json']
  )

  const flagAsFixed = prepareStatementCached(
      `update tmp_d_dup_tts_3
       set is_fixed = true
       where transcript_id = $1 and frame = $2`,
      ['int', 'int']
  )

  const getT =  prepareStatementCached(`
      select t.*
      from transcript t
      where t.transcript_id = $1        
    `, ['int'])

  const getTTs =  prepareStatementCached(`
      select tt.*, tt.segments::text segments_key
      from transcript_translation tt
      where tt.transcript_id = $1 and tt.frame = $2        
    `, ['int', 'int'])

  let to_fix_batch = plv8.execute(`      
    select
      t.transcript_id, t.frame, t.transcript_translation_ids
      from tmp_d_dup_tts_3 t      
      where not t.is_fixed
      limit ${batchSize}
   `)

  let c = 0

  const log = logger(true)

  to_fix_batch.forEach(to_fix_batch_row => {

    const transcript = getT.call([to_fix_batch_row.transcript_id])[0]

    const frames = parseTranseqRaw(transcript.transeq_raw)

    const frameASeq = frames[to_fix_batch_row.frame+""]

    const predictedAminoSeqs = transcript["transeq_frame"+to_fix_batch_row.frame]

    let nextIdx = 0

    const fixed_segments_for_frame = _
      .chain(predictedAminoSeqs)
      .map(aSeq => {

        let [alignedSegmentsOfPeptide, idx] = alignProteinSegmentOnDNALocations(
          frameASeq,
          nextIdx,
          transcript.segments,
          transcript.strand,
          to_fix_batch_row.frame,
          aSeq,
          {applyBioPerlFix, addStopCodon: true}
        )

        alignedSegmentsOfPeptide = alignedSegmentsOfPeptide.map(([s, e]) => [s, e - 1])

        nextIdx = idx + aSeq.length

        let [alignedSegmentsOfPeptideBad, zaz] = alignProteinSegmentOnDNALocations(
          frameASeq,
          0,
          transcript.segments,
          transcript.strand,
          to_fix_batch_row.frame,
          aSeq,
          {applyBioPerlFix, addStopCodon: true}
        )

        alignedSegmentsOfPeptideBad = alignedSegmentsOfPeptideBad.map(([s, e]) => [s, e - 1])

        return {
          k: JSON.stringify(alignedSegmentsOfPeptideBad),
          s: alignedSegmentsOfPeptide
        }
      })
      .groupBy(o => o.k)
      .mapValues(l => l.map(o => o.s))
      .value()

    const tts = getTTs.call([to_fix_batch_row.transcript_id, to_fix_batch_row.frame])

    const toFix = _
      .chain(tts)
      .groupBy(tt => JSON.stringify(tt.segments))
      .toPairs()
      .map(([segmentsAsString, ttGroup]) => {

        if(ttGroup.length === 1) {

          if(segmentsAsString !== JSON.stringify(ttGroup[0].segments)) {
            throw `expecting eq ${to_fix_batch_row.transcript_id}, ${ttGroup[0].transcript_translation_id}`
          }
          return null
        }

        const goodSeqs = fixed_segments_for_frame[segmentsAsString]

        if(goodSeqs.length !== ttGroup.length) {
          throw `expected eq length: ${goodSeqs.length} ${ttGroup.length} ... ${to_fix_batch_row.transcript_id}: ${to_fix_batch_row.frame}`
        }

        return [ttGroup, goodSeqs]
      })
      .filter(x => x)
      .value()

    toFix.forEach(([ttGroup, goodSeqs]) => {

      _.zip(ttGroup, goodSeqs).forEach(([tt, godSeq]) => {

        updateTT.call([tt.transcript_translation_id, godSeq])
        flagAsFixed.call([tt.transcript_id, tt.frame])
      })
    })

  })

  return c
}