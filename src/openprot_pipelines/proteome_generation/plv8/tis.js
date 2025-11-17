
import _ from 'lodash'

import {logger,prepareStatementCached} from './plv8Helpers.js'


export const priceDetailsForProtein = (openprot_release_id, species_id, protein_seq_id) => {

  const log = logger(true)

  const tts = _
    .chain(plv8.execute(`
      select
        r.transcript_translation_id,
        r.transcript_translation_accession,
        r.transcript_accession
      from r_prot_search r
      where
        r.openprot_release_id = $1 and
        r.species_id = $2 and
        r.protein_seq_id = $3
    `, [openprot_release_id, species_id, protein_seq_id])
    )
    .map(row => [row.transcript_translation_id, row])
    .fromPairs()
    .value()

  const ttIds = _.keys(tts)

  const pds = plv8.execute(
    `select p.* from r_price_data p 
      where 
       (p.tt_ids && $1 or p.tt_high_coverage_partials && $1) 
       and openprot_release_id = $2
       and p.species_id = $3
     `,
    [ttIds, openprot_release_id, species_id]
  )

  const sampleIds = _
    .chain(pds)
    .map(pd => pd.sample_value.map(pair => pair[0]))
    .flattenDeep()
    .uniq()
    .value()

  const samples = _
    .chain(
      plv8.execute(
        "select s.name, s.sample_id, s.drug, s.accession from sample s where s.sample_id = any($1)",
        [sampleIds]
      )
    )
    .map(s => [s.sample_id, s])
    .fromPairs()
    .value()

  const studyIds = _
    .chain(pds)
    .map(pd => pd.r_price_study_id)
    .uniq()
    .value()

  const studies = _
    .chain(
      plv8.execute(
        "select s.* from r_price_study s where s.r_price_study_id = any($1) and openprot_release_id = $2",
        [studyIds, openprot_release_id]
      )
    )
    .map(s => [s.r_price_study_id, s])
    .fromPairs()
    .value()

  return {
    rows: pds.map(row => {

      let ttMatchFull = []
      let ttMatchPartial = []

      if(row.tt_ids) {
        ttMatchFull = row.tt_ids.map(ttid => {
          let tt = tts[ttid]
          if(!tt) {
            return
          }
          tt = Object.assign({}, tt)
          tt.pct_match = 100
          return tt
        }).filter(x=>x)
      }

      if(row.tt_ids_partial) {
        ttMatchPartial = row.tt_ids_partial.map(ttIdP => {
          let tt = tts[ttIdP.id]
          if(!tt) {
            //log.message(`no tt for ${ttIdP.id}`)
            return
          }
          tt = Object.assign({}, tt)
          tt.pct_match = ttIdP.p
          return tt
        }).filter(x=>x)
      }

      row.tt_matches = [
          ...ttMatchFull,
          ...ttMatchPartial
      ]

      //if(openprot_release_id < 71) {
      row.tts = ttMatchFull
      //}

      return _.omit(row,["segments","coord_hash","candidat_location","price_gene","tt_ids"])
    }),
    samples,
    studies
  }
}


export const associateTTsWithPriceRows = openprot_release_id => {}

