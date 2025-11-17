import _ from 'lodash'
import {logger, prepareStatementCached} from './plv8Helpers.js'


import {speciesBySpeciesId} from './openprotHelpers.js'


export const getConservationInfo = (openprot_release_id, species_id, qseqid) => {

  const getHits = (table,otherCol) => plv8.execute(`
    SELECT
      ${otherCol ? otherCol : ""}
      qseqid,
      sseqid,
      pident,
      length,
      mismatch,
      gapopen,
      qstart,
      qend,
      sstart,
      send,
      evalue,
      bitscore,
      qcovs,
      qlen,
      slen
     from ${table} p
    where p.openprot_release_id = $1 and p.species_id = $2 and p.qseqid = $3
  `,[openprot_release_id, species_id, qseqid])

  const h0 = getHits("r_conservation_paralog", "species_id,is_isoform,")
  const [paralogs, paralogsIso] =
      _.partition(h0, h => ! h.is_isoform)

  const res = {
    paralogs,
    paralogsIso,
    orthologs: getHits("r_conservation_ortholog", "other_species_id,")
  }

  const tts = protein_seq_ids => plv8.execute(`
      select distinct
        t.protein_seq_id,
        t.transcript_translation_accession accession,
        t.transcript_translation_id,
        t.species_id,
        t.annotation_id,
        t.assembly_id
      from r_prot_search t
      where
        t.openprot_release_id = $1 and
        t.protein_seq_id = any ($2)

  `, [openprot_release_id, protein_seq_ids])

  const protSeqIdMapper = hit => hit.sseqid

  const log = logger(true)

  const allProtTTs = tts(_.flattenDeep([
    res.orthologs.map(protSeqIdMapper),
    res.paralogs.map(protSeqIdMapper),
    res.paralogsIso.map(protSeqIdMapper),
    qseqid
  ]))

  const getProtTTs = protSeqId =>
    allProtTTs
      .filter(tt => tt.protein_seq_id == protSeqId)


  //log.o(res)
  //log.o(allProtTTs)

  res.paralogs.forEach(hit => {
    hit.stts = getProtTTs(hit.sseqid).filter(tt => tt.species_id == hit.species_id)
  })

  res.paralogsIso.forEach(hit => {
    hit.stts = getProtTTs(hit.sseqid).filter(tt => tt.species_id == hit.species_id)
  })

  res.orthologs.forEach(hit =>  {
    hit.stts = getProtTTs(hit.sseqid).filter(tt => tt.species_id == hit.other_species_id)
  })


  const sp = speciesBySpeciesId()

  const protNameFromTT = tts => _.chain(tts).map(tt => tt.accession).uniq().value().join(",")

  const hitToD3Node = hit => {
    hit.stts = hit.stts.map(tt => _.omit(tt,["protein_seq_id"]))
    hit.label = protNameFromTT(hit.stts)
    hit.type = 'hit'
    return hit
  }


  const groupBySpecies = hits => _
    .chain(hits)
    .groupBy(h => h.other_species_id)
    .toPairs()
    .map(([species_id, hits]) => {
      const ch = _.sortBy(hits.map(hitToD3Node), h => -h.pident)
      return {
        species_id,
        type:'species',
        label: sp[species_id].scientific_name,
        children: ch,
        maxChildPIdent: ch[0].pident
      }
    })
    .sortBy(speciesNode => - speciesNode.maxChildPIdent)
    .value()


  return {
    label: protNameFromTT(getProtTTs(species_id, qseqid)),
    children: [
      {label: "Orthologs",
       children: groupBySpecies(res.orthologs),
       type: "orthologs"
      },
      {label: "Paralogs",
       children: _.sortBy(res.paralogs.map(hitToD3Node), h => -h.pident),
       type: "paralogs"
      },
      {label: "Isoforms",
       children: _.sortBy(res.paralogsIso.map(hitToD3Node), h => -h.pident),
       type: "paralogs"
      }
    ]
  }
}

const getHits = (table, otherCol) => prepareStatementCached(`
  SELECT
    ${otherCol ? otherCol : ""}
    qseqid,
    sseqid,
    pident,
    length,
    mismatch,
    gapopen,
    qstart,
    qend,
    sstart,
    send,
    evalue,
    bitscore,
    qcovs,
    qlen,
    slen
   from ${table} p
  where p.openprot_release_id = $1 and p.species_id = $2 and p.qseqid = $3
`,['int','int','int'])


export const getConservationInfoReciprocal = (openprot_release_id, species_id, other_species_id, qseqid, sseqid) => {

  const getHitsStatement = getHits("r_conservation_ortholog", "other_species_id,")

  const orthoHits = getHitsStatement
    .call([openprot_release_id, species_id, qseqid])
    .filter(h => h.other_species_id == other_species_id && h.sseqid == sseqid)

  return orthoHits
}

export const conservationParalogHit = (openprot_release_id, species_id, qseqid, sseqid) => {

  const getHitsStatement = getHits("r_conservation_paralog", "species_id, is_isoform,")

  const paraHits = getHitsStatement
    .call([openprot_release_id, species_id, qseqid])
    .filter(h => h.sseqid == sseqid)
    .filter(h => ! h.is_isoform)

  return paraHits
}

export const conservationParalogHitIso = (openprot_release_id, species_id, qseqid, sseqid) => {

  const getHitsStatement = getHits("r_conservation_paralog", "species_id, is_isoform,")

  const paraHits = getHitsStatement
    .call([openprot_release_id, species_id, qseqid])
    .filter(h => h.sseqid == sseqid)
    .filter(h => h.is_isoform)

  return paraHits
}