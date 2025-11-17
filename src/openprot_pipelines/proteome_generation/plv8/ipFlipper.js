import _ from 'lodash'


import {prepareStatement, logger, beautifyJson} from './plv8Helpers.js'
import {genIIAccession} from './utils.js'
import {matcher, matcherWithRaw} from './emboss.js'


const setFlipInstructionS = () =>
  prepareStatement(
   ` update transcript_translation set flip_instruction = $2
     where transcript_translation_id = $1 `,
    ['int', 'json']
  )


export const assignSameUniprot = speciesId => {

  const latest_uniprot_release_id = plv8.execute(`
    SELECT max(u.uniprot_release_id) latest_uniprot_release_id
    from uniprot_accession_mapping u WHERE u.species_id = ${speciesId}`
  )[0].latest_uniprot_release_id

  plv8.execute(`
      UPDATE transcript_translation set same_uniprot = q.chosen_up_id
      from (
        SELECT
          tt.transcript_translation_id AS tt_to_update,
          array_agg(u.uniprot_accession_mapping_id)::integer[] AS chosen_up_id
        FROM transcript_translation tt
        JOIN uniprot_accession_mapping u
            ON u.protein_seq_id = tt.protein_seq_id AND
               u.species_id = tt.species_id AND
               u.uniprot_release_id = ${latest_uniprot_release_id}
        JOIN transcript t ON t.transcript_id = tt.transcript_id
        JOIN annotation a on a.annotation_id = tt.annotation_id
        WHERE tt.type = 'cryptic' AND tt.species_id = ${speciesId} and a.is_valid
        GROUP BY tt.transcript_translation_id
      ) q
      WHERE q.tt_to_update = transcript_translation.transcript_translation_id
  `)
}



const addLimitIf = (query, limit) =>
`${query}
 ${limit ? ("limit " + limit) : ""}`


const assignSameStartEndQ = (startOrEnd, speciesId, limit) => addLimitIf(`
    SELECT
      tt.contig_accession, tt.strand, tt.location_${startOrEnd},
      json_agg(json_build_object(
        'transcript_translation_id', tt.transcript_translation_id,
        'annotation_id', tt.annotation_id,
        'gene_symbol', tt.gene_symbol,
        'type', tt.type,
        'accession', tt.accession,
        'tt_contig_accession', tt.contig_accession,
        'tt_strand', tt.strand
      )) as tt_group
    FROM transcript_translation tt
    JOIN transcript t on t.transcript_id = tt.transcript_id
    JOIN annotation a on a.annotation_id = tt.annotation_id
    WHERE tt.species_id = ${speciesId}
     and ${startOrEnd == "start" ? "same_start" : "same_end"} is null
     and a.is_valid
    GROUP BY tt.contig_accession, tt.strand, tt.location_${startOrEnd}
    HAVING
      min(tt.type) = 'cryptic' and
      count(DISTINCT tt.type) > 1 and
      count(DISTINCT tt.transcript_translation_id) > 1
`, limit)


const assignSameAndOtherAnnotationQ = (speciesId, limit) =>  addLimitIf(`
   SELECT
      tt.protein_seq_id::INTEGER as group_sig,
      json_agg(json_build_object(
        'transcript_translation_id', tt.transcript_translation_id,
        'annotation_id', tt.annotation_id,
        'gene_symbol', tt.gene_symbol,
        'type', tt.type,
        'accession', tt.accession,
        'tt_contig_accession', tt.contig_accession,
        'tt_strand', tt.strand
      )) as tt_group
    FROM transcript_translation tt
    JOIN transcript t on t.transcript_id = tt.transcript_id
    JOIN annotation a on a.annotation_id = tt.annotation_id
    WHERE tt.species_id = ${speciesId} and a.is_valid
    GROUP BY tt.protein_seq_id
    HAVING count(DISTINCT tt.type) > 1 and min(tt.type) = 'cryptic'
`, limit)


export const assign_same_and_other_annotation = (speciesId) => {

  const limit = 0

  const sameProtGroupsQ = prepareStatement(
    assignSameAndOtherAnnotationQ(speciesId, limit)
  )

  const updateSameAnnotation =
    plv8.prepare(
      `update transcript_translation set same_prot_same_annot = $1
       where transcript_translation_id = $2`,
      ['int4[]','int']
    )

  const updateOtherAnnotation =
    plv8.prepare(
      `update transcript_translation set same_prot_other_annot = $1
       where transcript_translation_id = $2`,
      ['int4[]','int']
    )

  let c = 0

  sameProtGroupsQ.cursor().each(row => {

    c += 1

    row.tt_group.filter(tt => tt.type == 'cryptic')
      .forEach(ipToUpdate => {

        const refsInGroup = row.tt_group.filter(tt => tt.type == 'reference')

        const refsInSameAnnotAsIP =
          refsInGroup
            .filter(tt => tt.annotation_id == ipToUpdate.annotation_id)
            .map(tt => tt.transcript_translation_id)

        if (refsInSameAnnotAsIP.length > 0)
          updateSameAnnotation.execute([refsInSameAnnotAsIP, ipToUpdate.transcript_translation_id])

        const refsInOtherAnnotAsIP =
          refsInGroup
            .filter(tt => tt.annotation_id != ipToUpdate.annotation_id)
            .map(tt => tt.transcript_translation_id)

        if (refsInOtherAnnotAsIP.length > 0)
          updateOtherAnnotation.execute([refsInOtherAnnotAsIP, ipToUpdate.transcript_translation_id])
      })
  })

  sameProtGroupsQ.free()
  updateSameAnnotation.free()
  updateOtherAnnotation.free()

  return c
}


export const assign_same_start_end = speciesId => {

  const limit = 0 // 5000

  const updateSameStart =
    plv8.prepare(
      `update transcript_translation set same_start = $1
       where transcript_translation_id = $2`,
      ['int4[]','int']
    )

  const updateSameEnd =
    plv8.prepare(
      `update transcript_translation set same_end = $1
       where transcript_translation_id = $2`,
      ['int4[]','int']
    )

   const crypticsToUpdate = row =>
     row.tt_group
        .filter(tt => tt.type == 'cryptic')

   const ttIdsWithSameStartOrEnd = row =>
     row.tt_group
        .filter(tt => tt.type != 'cryptic')
        .map(tt => tt.transcript_translation_id)

  let c = 0

  const sameStartQ = prepareStatement(assignSameStartEndQ('start', speciesId, limit))

  sameStartQ.cursor().each(row => {

    c += 1

    crypticsToUpdate(row).forEach(crypticTTToUpdate => {
      updateSameStart.execute([
        ttIdsWithSameStartOrEnd(row),
        crypticTTToUpdate.transcript_translation_id
      ])
    })
  })

  const sameEndQ = prepareStatement(assignSameStartEndQ('end', speciesId, limit))

  sameEndQ.cursor().each(row => {

    c += 1

    crypticsToUpdate(row).forEach(crypticTTToUpdate => {
      updateSameEnd.execute([
        ttIdsWithSameStartOrEnd(row),
        crypticTTToUpdate.transcript_translation_id
      ])
    })
  })

  sameStartQ.free()
  sameEndQ.free()
  updateSameStart.free()
  updateSameEnd.free()

  return c
}


export const loadTTFunc = (uniprotCols, ttCols) => {

  const log = logger(true)

  const fetchTTsS = plv8.prepare(
    ` SELECT t.segments_length,
       transcript_translation_id,
       tt.transcript_id,
       tt.type,
       tt.accession,
       tt.gene_symbol,
       tt.protein_seq_id
      from transcript_translation tt
      join transcript t on t.transcript_id = tt.transcript_id
      WHERE tt.transcript_translation_id = any ($1) `,
    ['int4[]']
  )

  const fetchUnipS = prepareStatement(
   ` SELECT u."UniProtKB-AC" as accession, uniprot_accession_mapping_id, pe from uniprot_accession_mapping u
     WHERE u.uniprot_accession_mapping_id = any ($1) `,
    ['int4[]']
  )

  const loadTTCols = ipTT => {


    // convert non empty blast cols to array with single element
    ["same_blast_refseq",
     "same_blast_ensembl",
     "same_blast_uniprot"
    ].forEach(blastCol => {
        if(ipTT[blastCol]) {
          ipTT[blastCol] = [ipTT[blastCol]]
        }
    })


    var allUniprotIds = _.flatten(uniprotCols.map(col => ipTT[col])).filter(i=>i)

    var unips = []
    if(allUniprotIds.length > 0) {

      unips = fetchUnipS.call([allUniprotIds])

      const mapUnipIDsToUnips = unipIds =>
        unipIds.map(unipId => unips.find(u => u.uniprot_accession_mapping_id == unipId))


      uniprotCols.forEach(col => {
        if(ipTT[col]) {
          ipTT[col] = mapUnipIDsToUnips(ipTT[col])
        }
      })
    }

    var allTTIds = _.flatten(ttCols.map(col => ipTT[col])).filter(i=>i)
    var tts = fetchTTsS.execute([allTTIds])

    const mapTTIdsToTTs = ttIds =>
      ttIds.map(ttId => tts.find(tt => tt.transcript_translation_id == ttId))

    ttCols.forEach(col => {
       if(ipTT[col]) {
          ipTT[col] = mapTTIdsToTTs(ipTT[col])
       }
    })

    return ipTT
  }

  return [loadTTCols, fetchTTsS, fetchUnipS]
}


const candidatesForFlipBaseQuery = (filterCond, limit) => {

  limit = limit ? (" limit " + limit) : ""

  return `
     SELECT
       transcript_translation_id,
       tt.transcript_id,
       tt.protein_seq_id,
       tt.type,
       tt.accession,
       tt.gene_symbol,
       same_uniprot,
       same_prot_same_annot,
       same_prot_other_annot,
       same_blast_refseq,
       same_blast_ensembl,
       same_blast_uniprot,
       same_start,
       same_end
     from transcript_translation tt
     JOIN annotation a on a.annotation_id = tt.annotation_id
     WHERE tt.type = 'cryptic' and flip_instruction is null and tt.species_id = $1
     and a.is_valid
     and ${filterCond}
     ${limit} `
}

const PE_OrderedByEvidenceStrength = [
  'Experimental evidence at protein level',
  'Experimental evidence at transcript level',
  'Protein inferred from homology',
  'Protein predicted',
  'Protein uncertain',
  ''
]

/* 0 is strongest evidence, 5 is lowest */
const evidenceStrength = uniprot_accession_mapping_row => {
  const idx = PE_OrderedByEvidenceStrength.indexOf(uniprot_accession_mapping_row.pe)
  if(idx === -1) {
    throw `Unknown PE: ${uniprot_accession_mapping_row.pe}, uniprot_accession_mapping_id: ${uniprot_accession_mapping_row.transcript_translation_id}`
  }

  return idx
}


export const getFlipInstructioFor = ipTT => {

  if(ipTT.same_uniprot) {
    const uniprotWithStrongestPE =
        _.sortBy(ipTT.same_uniprot, evidenceStrength)[0]

    if(evidenceStrength(uniprotWithStrongestPE) <= 2) {
      return {
        becomeRef: uniprotWithStrongestPE.uniprot_accession_mapping_id,
        becomeAccession: uniprotWithStrongestPE.accession,
        uniprot_pe:  uniprotWithStrongestPE.pe,
        flipType: 'UniprotSameProtein'
      }
    }
  }

  const prioritizeTTs = otherTTs => _.orderBy(
    otherTTs,
    [tt => tt.gene_symbol == ipTT.gene_symbol,
     tt => tt.segments_length],
    ['asc', 'desc']
  )

  let chosenTT = null

  if(ipTT.same_prot_same_annot) {

    const sameT = ipTT.same_prot_same_annot
      .filter(tt => tt.type == 'reference')
      .filter(tt => tt.transcript_id == ipTT.transcript_id)

    if(sameT.length > 0) {
      return {
        duplicateOf: sameT[0].transcript_translation_id,
        duplicateOfAccession: sameT[0].accession,
        flipType: 'Delete'
      }
    }

    chosenTT = prioritizeTTs(ipTT.same_prot_same_annot)[0]

    return {
      becomeRef: chosenTT.transcript_translation_id,
      becomeAccession: chosenTT.accession,
      flipType: 'SameAnnotation'
    }
  }

  // icite
  if(ipTT.same_prot_other_annot) {

    chosenTT = prioritizeTTs(ipTT.same_prot_other_annot)[0]

    return {
      becomeRef: chosenTT.transcript_translation_id,
      becomeAccession: chosenTT.accession,
      flipType: 'OtherAnnotation',
      diffGene: chosenTT.gene_symbol != ipTT.gene_symbol ? chosenTT.gene_symbol: null
    }
  }

  /*
  if(ipTT.same_uniprot) {
      const uniprotWithStrongestPE =
          _.sortBy(ipTT.same_uniprot, evidenceStrength)[0]

      // assert evidenceStrength(uniprotWithStrongestPE.pe) >= 3

      return {
        becomeRef: uniprotWithStrongestPE.uniprot_accession_mapping_id,
        becomeAccession: uniprotWithStrongestPE.accession,
        uniprot_pe:  uniprotWithStrongestPE.pe,
        flipType: 'UniprotSameProtein'
      }
    }
   */

  if(ipTT.same_blast_ensembl || ipTT.same_blast_uniprot || ipTT.same_blast_refseq) {

    const mapFunc = a => {
      const [annot, arrayOfRowsRefseqEnsemblOrUniprotMatches] = a

      if(! arrayOfRowsRefseqEnsemblOrUniprotMatches) {
        return null
      }

      if(arrayOfRowsRefseqEnsemblOrUniprotMatches.length === 0) {
        return null
      }

      if(annot === "uniprot") {
        return ["uniprot", arrayOfRowsRefseqEnsemblOrUniprotMatches.map(r => r.uniprot_accession_mapping_id)[0]]
      }

      return [annot, arrayOfRowsRefseqEnsemblOrUniprotMatches.map(r => r.transcript_translation_id)[0]]
    }

    return {
      becomeIsoform: true,
      flipType: 'BecomeIsoformBlast',
      refIds: _.chain([
        ["ensembl", ipTT.same_blast_ensembl],
        ["uniprot", ipTT.same_blast_uniprot],
        ["refseq", ipTT.same_blast_refseq]
      ]).map(mapFunc).filter(i => i).fromPairs().value()
    }
  }
}

export const flip_single_ip = singleTTId => {

  const species_id = plv8.execute(
    `SELECT species_id from transcript_translation tt where transcript_translation_id = $1`,
    [singleTTId]
  )

  if(! species_id) {
    return `${singleTTId} not found`
  }

  return flip_ips(species_id[0].species_id, 1, singleTTId)
}

export const flip_ips = (speciesId, batchSize, singleTTId) => {

    const isDebug = false
    const log = logger(isDebug)

    const _setFlipInstruction = setFlipInstructionS()

    const setFlipInstruction = (tt, fi) => {
      //log.o([tt, fi])
      _setFlipInstruction.call([tt.transcript_translation_id, fi])
    }

    log.o({speciesId, batchSize, singleTTId})

    var c = 0;

    const flipCandidatesFilter = () => {
      const baseQ = `(coalesce(same_uniprot, same_prot_same_annot, same_prot_other_annot) is not null
          or coalesce(same_blast_refseq,same_blast_ensembl, same_blast_uniprot) is not null
         )`

      if (! singleTTId) {
        return baseQ
      }
      else {
        return `(${baseQ} and transcript_translation_id = ${singleTTId})`
      }
    }

    const ipsToUpdateQ = prepareStatement(
      candidatesForFlipBaseQuery(flipCandidatesFilter(), batchSize),
      ['int']
    )

    const ipsToUpdateCursor = ipsToUpdateQ.cursor([speciesId])
    const [loadTTCols, stmtLoadTTCols, unipS] = loadTTFunc(
      ["same_uniprot",
       "same_blast_uniprot"],
      [
      "same_prot_same_annot",
      "same_prot_other_annot",
      "same_blast_refseq",
      "same_blast_ensembl"
    ])

    ipsToUpdateCursor.each(ipTT => {
      c += 1
      loadTTCols(ipTT)
      const fi = getFlipInstructioFor(ipTT)
      setFlipInstruction(ipTT, fi)
    })

    _setFlipInstruction.free()
    ipsToUpdateQ.free()
    stmtLoadTTCols.free()
    unipS.free()

    return c
}


const genFlipInstructionStartEnd = (ipTT, loadTTCols, matcherWithCache, getProtSeq) => {

  const log = logger(true)

  loadTTCols(ipTT)

  if(!(ipTT.same_start || ipTT.same_end)) {
    return null
  }

  const connectedToRefs =
      _.flatten([ipTT.same_start, ipTT.same_end])
       .filter(i => i)
       .filter(tt => tt.type == 'reference')

  if(connectedToRefs.length == 0) {
    return null
  }

  const flipI = {
    becomeIsoform: true,
    refIds: connectedToRefs.map(tt => tt.transcript_translation_id),
    flipType: 'BecomeIsoformStartEnd'
  }

  const indirectFlips =
    connectedToRefs
      .filter(tt => tt.flip_instruction)
      .map(tt => ({
        indirectFlip: tt.flip_instruction,
        transcript_translation_id: tt.transcript_translation_id
      }))


  if (indirectFlips.length > 0)
    flipI.indirectFlips = indirectFlips

  const altSequence = getProtSeq(ipTT.protein_seq_id)

  const overlapScore = embossResults =>
    100.0 * (
      embossResults.length - ((embossResults.gaps / 100.0) * embossResults.length)
    ) / altSequence.length


  const embossRes = connectedToRefs.map(tt => {
    const refSequence = getProtSeq(tt.protein_seq_id)
    const embResults = matcherWithCache(
      ipTT.protein_seq_id, tt.protein_seq_id, altSequence, refSequence
    )

    return {
      reference_transcript_translation_id: tt.transcript_translation_id,
      accession: tt.accession,
      embossResults: embResults.results,
      overlapScore: overlapScore(embResults.results),
      embossRaw: embResults.raw
    }
  })

  flipI.chosenRef = _.find(embossRes, candidate => candidate.embossResults.score > 100 || candidate.overlapScore > 20)

  if (flipI.chosenRef) {
    flipI.becomeRef = flipI.chosenRef.transcript_translation_id
    flipI.becomeAccession = genIIAccession(ipTT.protein_seq_id)
    flipI.doFlip = true
  }
  else {
    flipI.doFlip = false
  }

  flipI.candidates = embossRes

  return flipI
}

export const get_flip_start_end_instruction = tt_id => {

  const log = logger(true)

  const [loadTTCols, stmtLoadTTCols, unipS] = loadTTFunc([],["same_start", "same_end"])

  let ipTT = plv8.execute(
    `SELECT * from transcript_translation tt where transcript_translation_id = $1`,
    [tt_id]
  )

  if(ipTT.length == 0) {
    throw "Not found !"
  }

  ipTT = ipTT[0]

  const matcherWithCache = createMatcherWithCache({})

  const getProtSeqQ = prepareStatement(
    "select p.sequence from protein_seq p where p.protein_seq_id = $1",
    ['int']
  )

  const getProtSeq = protein_seq_id =>
    getProtSeqQ.call([protein_seq_id])[0].sequence


  const flipI = genFlipInstructionStartEnd(ipTT, loadTTCols, matcherWithCache, getProtSeq)

  stmtLoadTTCols.free()
  unipS.free()
  getProtSeqQ.free()

  return flipI
}




const createMatcherWithCache = (cache => (protIdA, protIdB, seqA,seqB) => {

  const k = protIdA + ":" +protIdB
  let r = cache[k]
  if(!r) {
    const m = matcherWithRaw(seqA, seqB, 'EPAM10')
    cache[k] = m
    r = m
  }
  else {
    //log.message("cache hit !")
  }

  //log.message(beautifyJson(r))

  return r
})


/*
*
* */

export const flipIPsStartEnd = (speciesId, batchSize, multiTheadArgs) => {

  const isDebug = true
  const log = logger(isDebug)

  const _setFlipInstruction = setFlipInstructionS()

  const setFlipInstruction = (tt, fi) => {
    //log.o([tt, fi])
    _setFlipInstruction.call([tt.transcript_translation_id, fi])
  }

  let candidatesFilter = "(coalesce(same_start, same_end) is not null)"

  if(multiTheadArgs) {
    candidatesFilter += `
      and transcript_translation_id % ${multiTheadArgs.nWorkers} = ${multiTheadArgs.workerId}
    `
  }

  const ipsToUpdateQ = prepareStatement(
    candidatesForFlipBaseQuery(
      candidatesFilter,
      batchSize
    ),
    ['int']
  )

  const getProtSeqQ = prepareStatement(
    "select p.sequence from protein_seq p where p.protein_seq_id = $1",
    ['int']
  )

  const getProtSeq = protein_seq_id =>
    getProtSeqQ.call([protein_seq_id])[0].sequence


  const matcherWithCache = createMatcherWithCache({})

  const ipsToUpdateCursor = ipsToUpdateQ.cursor([speciesId])

  const [loadTTCols, stmtLoadTTCols, unipS] = loadTTFunc([],["same_start", "same_end"])

  var c = 0;
  let lastTTId = null

  ipsToUpdateCursor.each(ipTT => {
    c += 1
    lastTTId = ipTT.transcript_translation_id

    const flipI = genFlipInstructionStartEnd(ipTT, loadTTCols, matcherWithCache, getProtSeq)

    if(flipI) {
      setFlipInstruction(ipTT, flipI)
    }
    else {
      setFlipInstruction(ipTT, {
        flipType: 'DoNothing'
      })
    }
  })

  stmtLoadTTCols.free()
  unipS.free()
  getProtSeqQ.free()

  if(multiTheadArgs) {
    return {
      count:c,
      lastTTId
    }
  }
  return c
}


const resetAllSameColsExceptBlast = speciesId => plv8.execute(
  `UPDATE transcript_translation set
     same_prot_same_annot = null,
     same_prot_other_annot = null,
     same_uniprot = null,
     same_start = null,
     same_end = null,
     flip_instruction = null,
     accession = altorf_gen_ip_accession(protein_seq_id),
     type = 'cryptic'
   WHERE species_id = ${speciesId} and
    (flip_instruction is not null or type = 'isoform')
    and (annotation_id in (select q.annotation_id from annotation q where q.is_valid and q.annotation_id = transcript_translation.annotation_id))
`)


export const apply_flips = speciesId => {

  const allFlips = prepareStatement(`
    select
      transcript_translation_id,
      flip_instruction,
      protein_seq_id
    from transcript_translation tt
    where flip_instruction is not null and species_id = $1
    and (tt.annotation_id in (select q.annotation_id from annotation q where q.is_valid and q.annotation_id = tt.annotation_id))
  `, ['int'])


  const flipTypeAndAccession = prepareStatement(`
    update transcript_translation set accession = $2, type = $3
     where transcript_translation_id = $1
  `, ['int4','text', 'text'])

  const deleteTT = prepareStatement(`
    delete from transcript_translation where transcript_translation_id = $1
  `, ['int4'])

  let c = 0;

  allFlips.cursor([speciesId]).each(tt => {

    c += 1

    switch(tt.flip_instruction.flipType) {
        case 'UniprotSameProtein':
          if(!(tt.flip_instruction.uniprot_pe === "Protein uncertain" ||
               tt.flip_instruction.uniprot_pe === "Protein predicted" ||
               tt.flip_instruction.uniprot_pe === "")
          ) {
            flipTypeAndAccession.call([
              tt.transcript_translation_id, tt.flip_instruction.becomeAccession, 'reference'])
          }
          break
        case 'SameAnnotation':
        case 'OtherAnnotation':
          flipTypeAndAccession.call([
            tt.transcript_translation_id, tt.flip_instruction.becomeAccession, 'reference'])
          break

        case 'BecomeIsoformBlast':
          flipTypeAndAccession.call([
              tt.transcript_translation_id, genIIAccession(tt.protein_seq_id), 'isoform'])
          break;
        case 'BecomeIsoformStartEnd':
          if (tt.flip_instruction.doFlip) {
            flipTypeAndAccession.call([
              tt.transcript_translation_id, genIIAccession(tt.protein_seq_id), 'isoform'])
          }
          break
        case 'Delete':
          deleteTT.call([tt.transcript_translation_id])
          break
        case 'DoNothing':
          break
        default:
          throw "Unknown flip instruction " + beautifyJson(tt.flip_instruction)
    }
  })

  allFlips.free()
  flipTypeAndAccession.free()

  return c
}



export const flipIPsForSpeciesPhase1 = speciesId => {

  const log = logger(true)

  let hasFailed = false

  const block = (msg, f) => {
    try {
      if(! hasFailed) {
        log.message(msg)
        plv8.subtransaction(f)
      }
    }
    catch(e) {
      log.message(e)
      hasFailed = true
    }
  }

  //block("will reset all same cols except blast cols",  () => resetAllSameColsExceptBlast(speciesId))

  block("will assign same prot with uniprots",
    () => assignSameUniprot(speciesId)
  )

  block("will assign same prot with same and other annot",
    () => assign_same_and_other_annotation(speciesId)
  )

  block("will FLIP IPs, based on all same cols, except start end",
    () => flip_ips(speciesId)
  )

  block("will assign same start end",
    () => assign_same_start_end(speciesId)
  )
}


/**
 *
exemple d'invocation, avec un seul worker:

select altorf_flipIPsForSpeciesPhase2(
    '{"speciesId":2}'::json,
    '{"workerId":0, "nWorkers":1, "batchSize":1000}'::json
);

 */

export const flipIPsForSpeciesPhase2 = ({speciesId}, multiTheadArgs) => {

  const {workerId, nWorkers, batchSize} = multiTheadArgs ? multiTheadArgs : {workerId:0, nWorkers:1, batchSize:1}

  return flipIPsStartEnd(speciesId, batchSize, multiTheadArgs)
}

export const flipIPsForSpeciesPhase3 = speciesId => {
  const log = logger(true)
  apply_flips(speciesId)
  log.message("flip phase 3 completed")
}

const bilanFlips = annotationId => `
SELECT
tt.flip_instruction->>'flipType', count(*)
from transcript_translation tt
  where
    tt.flip_instruction IS not NULL and
    tt.annotation_id ${annotationId}
group by tt.flip_instruction->>'flipType'
`

