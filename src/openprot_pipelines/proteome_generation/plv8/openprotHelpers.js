
import {prepareStatement, prepareStatementCached, logger, beautifyJson} from './plv8Helpers.js'

import _ from 'lodash'


export const speciesBySpeciesId = () => {

  return _
    .chain(plv8.execute(`select * from species`))
    .map(s => [s.species_id, s])
    .fromPairs()
    .value()

}


export const getTTAccessionsForProtSeqs = (proteinSeqIds, annotation_ids) => {

  //proteinSeqIds

  return prepareStatementCached(
    `select distinct tt.accession from transcript_translation tt
     where tt.protein_seq_id = any($1) and tt.annotation_id = any($2)
    `,
    ['int[]', 'int[]']
  ).call([proteinSeqIds, annotation_ids]).map(tt => tt.accession).join(",")

}

export const getTTAccessionsForProtSeqsAndSpecies = (proteinSeqIds, speciesId) => {

  return prepareStatementCached(
    `select distinct tt.accession from transcript_translation tt
     where tt.protein_seq_id = any($1) and tt.annotation_id = $2
    `,
    ['int[]', 'int']
  ).call([proteinSeqIds, speciesId]).map(tt => tt.accession).join(",")

}
