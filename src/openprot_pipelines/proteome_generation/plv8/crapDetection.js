import _ from 'lodash'

import {logger, prepareStatementCached} from './plv8Helpers.js'


export const hasOverlapingSegments = (strand, segments) => {

  if(segments.length <= 1) {
    return false
  }

  if(strand == 1) {

      for(let i = 0; i < segments.length -1; i++) {
        const s1 = segments[i]
        const s2 = segments[i+1]
        const s1End = s1[1]
        const s2Start = s2[0]

        if(s2Start - s1End <= 1) {
          return true
        }
      }
  }
  else {

      for(let k = 0; k < segments.length -1; k < k++) {
        const s1 = segments[k]
        const s2 = segments[k+1]
        const s2End = s2[1]
        const s1Start = s1[0]

        if(s1Start - s2End <= 1) {
          return true
        }
      }
  }

  return false
}


export const testBC = () => {

  const getProtSeqQ = prepareStatement(
    `select p.protein_seq_id
        from protein_seq p
        join tmp_human_uniprot h on h.protein_seq_id = p.protein_seq_id
        where p.sequence like '%' || '' || '%'
    `
    ['text']
  )

  const rows = plv8.execute(
  `select ps.sequence, ps.peptide_sequence_id
    from tmp_cryptic_peptides c
    join peptide_sequence ps on ps.peptide_sequence_id = c.peptide_sequence_id
    where c.species_id = 2
  `)

}