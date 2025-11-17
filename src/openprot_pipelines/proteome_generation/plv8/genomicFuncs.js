
import {prepareStatementCached,prepareStatement,logger} from './plv8Helpers.js'
import {parseTranseqRaw} from './transeq.js'
import {locStartEndLength} from './updateSpeedupColumns.js'
import _ from 'lodash'

/*
*  WARNING ALMOST OBSOLETE !!!
*  Returns AUG coordinantes given transcript, transcript_translation coordinates and strand
*
* */


export const augCoordinates = (t_segments, tt_segments, strand) => {

  //plv8.elog(NOTICE, "", t_segments, '|',tt_segments, '|', strand);

  const tt_length = tt_segments.map(([start, end]) => end - start + 1).reduce((sum, x) => sum + x);

  var aug_start = 0

  if (strand == 1) {

    let tt_start = tt_segments[0][0]

    t_segments.find(([start, end]) => {
      if (tt_start > end) {
        aug_start += end - start + 1
        return false
      }
      else {
        aug_start += tt_start - start + 1
        return true
      }
    })
  }
  else {

    let tt_start = tt_segments[0][1]

    t_segments.find(([start, end]) => {
      if (tt_start < start) {
        aug_start += end - start + 1
        return false
      }
      else {
        aug_start += end - tt_start + 1
        return true
      }
    })
  }

  return [aug_start, tt_length + aug_start - 1]
}

// expect(result.split('')).toEqual(expect.arrayContaining(['A','T','G','C']))

export const getDNASeq = (sequencesPath, contigAccession, strand, segments, applyBioPerlFix) => {

  if(!sequencesPath) {
    throw `bad sequencesPath: ${sequencesPath}`
  }

  if(!contigAccession) {
    throw `bad contigAccession: ${contigAccession}`
  }

  if(strand != 1 && strand != -1 ) {
    throw `bad strand: ${strand}`
  }

  if(segments == null) {
    throw `segments cannot be null`
  }

  //const log = logger(true)
  //log.message(JSON.stringify(segments))

  if(segments.find(e => {
      return e == null || isNaN(e[0]) || isNaN(e[1]) ||   e[0] == null || e[1] == null
    }) != null) {
    throw `segments has bad coordinate`
  }


  return prepareStatementCached(
    "select altorf_dna_seqence($1,$2,$3,$4,$5)",
    ['text', 'text', 'int', 'json', 'boolean']
  ).call([sequencesPath, contigAccession, strand, segments, applyBioPerlFix])[0].altorf_dna_seqence
}


export const getAssemblyPath = assemblyId =>
  prepareStatementCached(
    "select sequences_path from assembly a where a.assembly_id = $1",
    ['int']
  ).call([assemblyId])[0].sequences_path


export const getDNASequence = (transcriptOrTranscriptTranslation, assemblySubDir) => getDNASeq(
    assemblySubDir || getAssemblyPath(transcriptOrTranscriptTranslation.assembly_id),
    transcriptOrTranscriptTranslation.contig_accession,
    transcriptOrTranscriptTranslation.strand,
    transcriptOrTranscriptTranslation.segments,
    true
  )


export const getTranscript = tId =>
  prepareStatementCached(
    "select * from transcript t where t.transcript_id = $1",
    ['int']
  ).call([tId])[0]


export const getTranscriptTranslation = ttId =>
  prepareStatementCached(
    "select * from transcript_translation t where t.transcript_translation_id = $1",
    ['int']
  ).call([ttId])[0]



export const getDNASequenceForTranscriptId = (transcriptId, assemblySubDir) => {
  try {
    return getDNASequence(getTranscript(transcriptId), assemblySubDir)
  }
  catch (Error) {
    throw `transctiptId: ${transcriptId}, assemblySubDir: ${assemblySubDir} ${Error}`
  }
}


export const getDNASequenceForTranscriptTranslationId = (ttId, assemblySubDir) =>
  getDNASequence(getTranscriptTranslation(ttId), assemblySubDir)



export const addCoordinatesRelativeToSequence = segments =>
  segments.reduce(
    (o, [start, end]) => {
      const lEnd = o.lEnd + (end - start)
      return {
        lEnd,
        result: [...o.result, {lStart: o.lEnd, lEnd, start, end}]
      }
    },
    {lEnd: 0, result: []}
  ).result
/*

 https://docs.google.com/spreadsheets/d/1q_tavTnqm1k_lkuMkrP0TgaLBj_W5G_sD1fkJ4vHpEs/edit#gid=1381607559
 */
export const alignSeqOnLocations = (segments, strand, seqToAlignStartLocalCoord, seqToAlignEndLocalCoord) => {

  //const log = logger(true)
  //log.o(segments)
 return  addCoordinatesRelativeToSequence(segments)
    .map(({lStart, lEnd, start, end}) => {

      const segmentStartLocalCoord = Math.max(seqToAlignStartLocalCoord, lStart)
      const segmentEndLocalCoord = Math.min(seqToAlignEndLocalCoord, lEnd)
      const startLocalOffset = segmentStartLocalCoord - lStart
      const lengthOfAlignedSequenceOnSegment = segmentEndLocalCoord - segmentStartLocalCoord

      return (lengthOfAlignedSequenceOnSegment <= 0) ? null : (strand == 1) ? [
        start + startLocalOffset,
        start + startLocalOffset + lengthOfAlignedSequenceOnSegment
      ] : [
        end - startLocalOffset - lengthOfAlignedSequenceOnSegment,
        end - startLocalOffset
      ]
    })
    .filter(i => i)

}

export const alignProteinSegmentOnDNALocations = (protSeqOfSegments, startIdx, segments, strand, frame, seqToAlign, {applyBioPerlFix, addStopCodon}, startAdjustment=0) => {

  const idx = protSeqOfSegments.indexOf(seqToAlign, startIdx)

  if (idx == -1) {
    return [null, -1]
  }

  const frameAdjustment =  frame - 1
  const seqToAlignStartLocalCoord = idx * 3 + frameAdjustment + startAdjustment
  const seqToAlignEndLocalCoord = seqToAlignStartLocalCoord + 3 * seqToAlign.length + (addStopCodon ? 3 : 0)

  if (applyBioPerlFix) {
    segments = segments.map(([start,end]) => [start, end + 1])
  }

  const res = alignSeqOnLocations(segments, strand, seqToAlignStartLocalCoord, seqToAlignEndLocalCoord)

  /*
  if(addStopCodon) {

    let lastExon = res[res.length - 1]

    if(strand == 1) {
      lastExon[1] = lastExon[1] + 3
    }
    else {
      lastExon[0] = lastExon[0] - 3
    }
  }
  */

  return [res, idx]
}

export const augStartStopCoordinates = (tSegments, ttSegments, strand, applyBioPerlFix) => {

  if (applyBioPerlFix) {
    tSegments = tSegments.map(([start,end]) => [start, end + 1])
    ttSegments = ttSegments.map(([start, end]) => [start, end + 1])
  }

  const [{l,s,e}] = locStartEndLength(ttSegments, strand, false)

  const augStart = addCoordinatesRelativeToSequence(tSegments)
    .map(({lStart, lEnd, start, end})=> {
      if(strand == 1) {
        return (s < start || s > end) ? -1 : lStart + (s - start)
      }
      else {
        return (e > end || e < start) ? -1 : lStart + (end - e)
      }
    })
    .find(s => s != -1)

  return [augStart, augStart + l]
}


export const alignTTStartRegionsOnT = (tSegments, ttSegments, strand, startEndOffsets) => {

  const applyBioPerlFix = true

  if (applyBioPerlFix) {
    tSegments = tSegments.map(([start, end]) => [start, end + 1])
    ttSegments = ttSegments.map(([start, end]) => [start, end + 1])
  }

  const augStart = augStartStopCoordinates(tSegments, ttSegments, strand, false)[0]

  //const log = logger(true)

  const getPrefixCoords = (regionStartOffset, regionEndOffset) => {

    let seqToAlignStartLocalCoord = augStart + regionStartOffset
    let b4TranscriptOffset = 0;

    if(seqToAlignStartLocalCoord < 0) {
      b4TranscriptOffset = seqToAlignStartLocalCoord
      seqToAlignStartLocalCoord = 0
    }

    const seqToAlignEndLocalCoord = augStart + regionEndOffset

    const al = alignSeqOnLocations(tSegments, strand, seqToAlignStartLocalCoord, seqToAlignEndLocalCoord)

    if(b4TranscriptOffset < 0) {
      let firstExon = al[0]

      if(strand == 1) {
        firstExon[0] = firstExon[0] + b4TranscriptOffset
      }
      else {
        firstExon[1] = firstExon[1] - b4TranscriptOffset
      }
    }

    return al
  }

  return startEndOffsets.map(
    ([regionStartOffset, regionEndOffset]) =>
      getPrefixCoords(regionStartOffset, regionEndOffset)
  )
}

export const rnaOfTTStartRegionsOnT = (tSegments, ttSegments, strand, sequencePath, locationChr, startEndOffsets) =>
  alignTTStartRegionsOnT(tSegments, ttSegments, strand, startEndOffsets)
    .map(segments => {

      if(strand == 1 && ttSegments[0][0] < 3) {
        return ""
      }

      const seq = getDNASeq(
        sequencePath,
        locationChr,
        strand,
        segments,
        false
      )

      return seq
    })


const kosakRegex = /(A|G)..ATGG/

const highEffTisRegex = /(A|G)(T|C)(A|C)(A|G)(A|C)(A|C|G)ATGGC/

export const computeKosakAndHighEffTis = (tSegments, ttSegments, strand, sequencePath, locationChr) => {

  const [kosakRegion, highEffTisRegion] = rnaOfTTStartRegionsOnT(
    tSegments,
    ttSegments,
    strand,
    sequencePath,
    locationChr,
    [[-3,4], [-6, 5]]
  )

  return [kosakRegex.test(kosakRegion), highEffTisRegex.test(highEffTisRegion)]
}

export const zcomputeKosaks = (args, workerArgs) => {
  const [x,y] = [123,456]
  const log = logger(true)
  log.message("t0")

  return {x,y}
}

export const computeKosaks = (args, workerArgs) => {

  const log = logger(true)

  const {annotationId, singelTT} = args

  const {workerId, nWorkers, batchSize} = workerArgs ? workerArgs : {workerId:0, nWorkers:1, batchSize:1}

  const getCachedT = (() => {

    let cachedT = null
    const getT = prepareStatement(`
        select
          t.transcript_id,
          t.segments,
          t.sequences_path,
          t.contig_accession,
          r."end" - r.start as chr_length
        from transcript t
        join reference_sequence_contig r on 
            r.reference_sequence_id = t.reference_sequence_id
            and r.accession = t.contig_accession
        where t.transcript_id = $1
    `, ['int'])

    return tId => {
      if(cachedT && cachedT.transcript_id == tId) {
        return cachedT
      }
      cachedT = getT.call([tId])[0]
      return cachedT
    }
  })()


  const updateTT = prepareStatement(`
    update transcript_translation set
      as_kosak_motif = $1,
      high_eff_tis_motif = $2,
      bad_coords = $4
    where transcript_translation_id = $3
  `,
    ['boolean', 'boolean', 'int', 'boolean']
  )

  const candidates = prepareStatement(`
      select
        tt.segments,
        tt.strand,
        tt.transcript_id,
        tt.transcript_translation_id,
        tt.frame = 0 and ps.sequence not like 'M%' as no_kosak
      from transcript_translation tt
      JOIN protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
      where
       tt.annotation_id = ${annotationId}
       and tt.transcript_id % ${nWorkers} = ${workerId}
       and tt.as_kosak_motif is null
       ${singelTT ? ` and transcript_translation_id = ${singelTT}`: ""}
       order by tt.transcript_id
       limit ${batchSize}
  `)

  let count = 0
  let lastTranscripTranslationtId = null

  candidates.cursor([]).each(tt => {

    const t = getCachedT(tt.transcript_id)
    try {
      const [isKosak, isHFTis] =
        (tt.no_kosak) ? [false, false] :
        computeKosakAndHighEffTis(
          t.segments,
          tt.segments,
          tt.strand,
          t.sequences_path,
          t.contig_accession
        )

      updateTT.call([isKosak, isHFTis, tt.transcript_translation_id, false])

      lastTranscripTranslationtId = tt.transcript_translation_id
      count += 1
    }
    catch (Exception) {
      const log = logger(true)

      if(Exception.toString().indexOf("segments has bad coordinate") != -1) {
        log.message(`will skip kozak for: ${tt.transcript_translation_id}, ${Exception}`)
        updateTT.call([false, false, tt.transcript_translation_id, true])
        lastTranscripTranslationtId = tt.transcript_translation_id
        count += 1
      }
      else {
        throw `compute kozak chocked on TT: ${tt.transcript_translation_id} ${Exception}`
      }
    }
  })

  return {count, lastTranscripTranslationtId}
}


const isBetween = (i, n1,n2) => {
  return (i > n1 && i < n2)
}

export const validateTTSegmentsAgainstTSegments = (ttId, tsegments, ttsegments) => {

  let badTseg = null

  const badTTSeg =  _.find(ttsegments, tts => {
    const tts0 = tts[0]
    const tts1 = tts[1]

    return _.find(tsegments, ts => {
      if(isBetween(ts[0], tts0, tts1)) {
        badTseg = ts
        return tts
      }
      else if(isBetween(ts[1], tts0, tts1)) {
        badTseg = ts
        return tts
      }
    })
  })

  if(badTTSeg) {
    return {
      id: ttId,
      t: badTseg,
      tt: badTTSeg
    }
  }

  return null
}