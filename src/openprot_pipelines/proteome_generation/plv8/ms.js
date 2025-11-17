import {prepareStatement, prepareStatementCached, logger, beautifyJson} from './plv8Helpers.js'
import _ from 'lodash'


const createQuerySpecificityFunc = (enableLog) => {

    const log = logger(true)

    const ilReplaceForMatch = peptideSequence => peptideSequence.replace(/[I,L]/g, "1")

    const _fetchProts = prepareStatementCached(`
        select ps.protein_seq_id, ps.sequence
        FROM protein_seq ps
        where ps.peptide_matcher like $1
       `, ['text'])

    const fetchProts = peptideSequence =>
        _fetchProts.call([
            `%${ilReplaceForMatch(peptideSequence)}%`
        ])


    const fetchUniprots = prepareStatementCached(`
      select
        m.protein_seq_id
      from uniprot_accession_mapping m
      where m.is_latest_for_species and m.species_id = $1 and protein_seq_id = any($2)
       `, ['int', 'int[]'])


    const fetchOriginatingGenes = prepareStatementCached(`
         select
            tt.annotation_id, g.symbol, tt.type, t.location_chr, t.location_start, t.location_end, tt.protein_seq_id, tt.strand
         from transcript_translation tt
         join transcript t ON t.transcript_id=tt.transcript_id
         join annotation a on a.annotation_id = tt.annotation_id
         join gene g on g.gene_id = t.gene_id
         where
           tt.protein_seq_id = any($2) and
           tt.species_id = $1
           and tt.accession is not null
           and a.is_valid
       `,
        ['INTEGER', 'INTEGER[]'])


    const getTypeDict = a => _
      .chain(a)
      .map(a0 => [a0.type, true])
      .fromPairs()
      .value()

    const isCryptic = typeDict =>
      !!(
        (typeDict["cryptic"] || typeDict["isoform"]) &&
        (! typeDict["reference"])
      )


    const isMixedMatch = typeDict =>
      !!(
        (typeDict["cryptic"] || typeDict["isoform"]) &&
        (typeDict["reference"])
      )

    const protType = typeDict => {
      if(typeDict["reference"]) {
        return 'r'
      }
      if(typeDict["cryptic"] && typeDict["isoform"]) {
        return 'h'
      }
      if(typeDict["isoform"]) {
        return 'i'
      }
      if(typeDict["cryptic"]) {
        return 'c'
      }

      return 'e'
    }

    const noHitResult = {
        is_gene_specific: false,
        is_mixed_match: false,
        is_cryptic: false,
        genes: null,
        protein_seq_ids: null,
        non_i_l_unamimous_segments: null,
        log_msg: null
    }

    const querySpecificity = (peptideSequence, speciesId) => {

        if(enableLog) {
          log.message("(peptideSequence, speciesId): "+ [peptideSequence, speciesId])
        }

        const protSeqRows = fetchProts(peptideSequence)

        if(protSeqRows.length === 0) {
            return _.assign(noHitResult, {
                 log_msg: "no match"
            })
        }

        const protSeqByProtId = _
            .chain(protSeqRows)
            .map(r => [r.protein_seq_id, r.sequence])
            .fromPairs()
            .value()

        const protIds = protSeqRows.map(r => r.protein_seq_id)

        const ttRes = fetchOriginatingGenes.call([speciesId, protIds])
        const ttResProtSeqIds = _.uniq(ttRes.map(r => r.protein_seq_id))

        const typeDict = getTypeDict(ttRes)
        const isMM = isMixedMatch(typeDict)
        const isCry = isCryptic(typeDict)
        const ttResWithoutCrypticIfMixedMatch = isMM ?
            ttRes.filter(r => r.type == 'reference') :
            ttRes

        const nonUnanimousSegments = () => {

            if(ttResWithoutCrypticIfMixedMatch.length === 1) {
                return true
            }

            const loosePeptideSeq = ilReplaceForMatch(peptideSequence)

            const res = _
                .chain(ttResWithoutCrypticIfMixedMatch)
                .filter(r => _.find(ttResProtSeqIds, pId => pId === r.protein_seq_id))
                .map(r => {

                    const seq = protSeqByProtId[r.protein_seq_id]

                    const idxOfMatch = ilReplaceForMatch(seq).indexOf(loosePeptideSeq)

                    if(idxOfMatch == -1) {
                        throw Error(`Should have matched, problem with peptide ${peptideSequence}, ${ilReplaceForMatch(peptideSequence)}`)
                    }

                    return seq.substr(idxOfMatch, peptideSequence.length)
                })
                .uniq()
                .value()

            return res
        }

        let cachedUniprotRes = null

        const fetchUniprotsFunc = () => {

            if(cachedUniprotRes) {
                return cachedUniprotRes
            }

            const exclUniprotIDs = _.difference(protIds, ttResProtSeqIds);

            if(exclUniprotIDs.length == 0 ) {
                return []
            }
            cachedUniprotRes = fetchUniprots.call([speciesId, exclUniprotIDs]).map(r => r.protein_seq_id)
            return cachedUniprotRes
        }

        if(ttRes.length == 0) {

           const uRes = fetchUniprotsFunc()

           if(uRes.length > 1) {
             return _.assign(noHitResult, {
                 log_msg: "uniprot multiple hits"
             })
           }

           if(uRes.length == 0) {
             return _.assign(noHitResult, {
                 log_msg: "no match"
             })
           }

           return {
             is_gene_specific: true,
             is_mixed_match: false,
             is_cryptic: false,
             genes: null,
             protein_seq_ids: uRes,
             non_i_l_unamimous_segments: null,
             log_msg: "uniprot excl"
           }
        }

        let equivalentGeneGroups = null

        if(protIds.length > 1) {

            const commonGenesForEveryProt = _.intersection(...
              _.chain(ttResWithoutCrypticIfMixedMatch)
               .groupBy(r => r.protein_seq_id)
               .toPairs()
               .map(([protein_seq_id, ttResRows]) => ttResRows.map(r => r.symbol))
               .value()
            )

            if(commonGenesForEveryProt.length === 0) {
                return _.assign(noHitResult, {
                 log_msg: "empty intersect"
                })
            }
            else {

                const nus = nonUnanimousSegments()

                equivalentGeneGroups =
                    _.chain(commonGenesForEveryProt).flatten().uniq().value()

                if(nus.length > 1) {

                    return {
                        is_gene_specific: true,
                        is_mixed_match: isMM,
                        is_cryptic: isCry,
                        genes: equivalentGeneGroups,
                        protein_seq_ids: null,
                        non_i_l_unamimous_segments: nus,
                        log_msg: "non unanimous"
                    }
                }
            }
        }


        if(isCry) {
          const upRes = fetchUniprotsFunc()

          if(upRes.length > 0) {
             return {
              is_gene_specific: true,
              is_mixed_match: false,
              is_cryptic: false,
              genes: null,
              protein_seq_ids: upRes,
              non_i_l_unamimous_segments: null,
              log_msg: "alt canceled by uniprot"
            }
          }
        }

        return {
           is_gene_specific: true,
           is_mixed_match: isMM,
           is_cryptic: isCry,
           genes: equivalentGeneGroups,
           non_i_l_unamimous_segments: null,
           protein_seq_ids:
             isMM ?
               Array.from(new Set(ttRes.filter(o => o.type == 'reference').map(o => o.protein_seq_id))) :
               ttResProtSeqIds
        }
     }

  return [querySpecificity, fetchOriginatingGenes]
}

const createQuerySpecificityFuncOLD = (enableLog) => {

    const log = logger(true)

    function group(list, prop) {
      return list.reduce(function(grouped, item) {
          var key = prop.apply(this, [item]);
          grouped[key] = grouped[key] || [];
          grouped[key].push(item);
          return grouped;
      }, {});
    }

    const fetchProts = prepareStatementCached(`
        select ps.protein_seq_id
        FROM protein_seq ps
        where
          ps.sequence like '%' || $1 || '%'
       `, ['text'])


    const fetchUniprots = prepareStatementCached(`
      select
        m.protein_seq_id
      from uniprot_accession_mapping m
      where m.is_latest_for_species and m.species_id = $1 and protein_seq_id = any($2)
       `, ['int', 'int[]'])



    const fetchOriginatingGenesQuery =
       `select
            tt.annotation_id, g.symbol, tt.type, t.location_chr, t.location_start, t.location_end, tt.protein_seq_id, tt.strand
         from transcript_translation tt
         join transcript t ON t.transcript_id=tt.transcript_id
         join annotation a on a.annotation_id = tt.annotation_id
         join gene g on g.gene_id = t.gene_id
         where
           tt.protein_seq_id = any($2) and
           tt.species_id = $1
           and tt.accession is not null
           and a.is_valid
       `

    const fetchOriginatingGenes = plv8.prepare(fetchOriginatingGenesQuery,['INTEGER', 'INTEGER[]'])


    const getTypeDict = a => _
      .chain(a)
      .map(a0 => [a0.type, true])
      .fromPairs()
      .value()

    const isCryptic = typeDict =>
      !!(
        (typeDict["cryptic"] || typeDict["isoform"]) &&
        (! typeDict["reference"])
      )


    const isMixedMatch = typeDict =>
      !!(
        (typeDict["cryptic"] || typeDict["isoform"]) &&
        (typeDict["reference"])
      )

    const protType = typeDict => {
      if(typeDict["reference"]) {
        return 'r'
      }
      if(typeDict["cryptic"] && typeDict["isoform"]) {
        return 'h'
      }
      if(typeDict["isoform"]) {
        return 'i'
      }
      if(typeDict["cryptic"]) {
        return 'c'
      }

      return 'e'
    }


    const noHitResult = {
       is_gene_specific: false,
       is_mixed_match: false,
       is_cryptic: false,
       genes: null,
       protein_seq_ids: null
    }

    const querySpecificity = (peptideSequence, speciesId) => {

         //if(enableLog) {
         //log.message("(peptideSequence, speciesId): "+ [peptideSequence, speciesId])
         //}

         let isSpecific = true

         const protIds = fetchProts.call([peptideSequence]).map(r => r.protein_seq_id)

         const ttRes = fetchOriginatingGenes.execute([speciesId, protIds])

         const fetchUniprotsFunc = () => {

           const exclUniprotIDs = _.difference(protIds, ttRes.map(r => r.protein_seq_id));

           if(exclUniprotIDs.length == 0 ) {
             return []
           }

           return fetchUniprots.call([speciesId, exclUniprotIDs]).map(r => r.protein_seq_id)
         }


         if(ttRes.length == 0) {

           const uRes = fetchUniprotsFunc()

           if((uRes.length > 1)||(uRes.length == 0)) {
             return noHitResult
           }

         log.message("z1")
           return {
             is_gene_specific: true,
             is_mixed_match: false,
             is_cryptic: false,
             genes: null,
             protein_seq_ids: uRes
           }
         }

         let equivalentGeneGroups = null

         for (let [annotation_id, rows] of Object.entries(group(ttRes, e=>e.annotation_id))) {

           log.message(annotation_id)
           if(rows.length == 1) {
             continue
           }

           if(_.uniqBy(rows, r => r.strand).length > 1) {
              isSpecific = false
               log.message("q1")
              break;
           }

           if(_.uniqBy(rows, r => r.location_chr).length > 1) {
              //isSpecific = false
               //log.message("q2")
              //break;
           }

           const genes = Array.from(new Set(rows.map(r => r.symbol)))

           if(genes.length == 1) {
             continue
           }

           rows = rows.sort((o1, o2) => o1.location_start > o2.location_start)

           var transcriptsAreSameGenes = rows.reduce((o1, o2) => {

              if((o1 == null) || (o1.location_end < o2.location_end)) {
                return null
              }

              return o2
           }) != null;

           if(! transcriptsAreSameGenes) {
              log.message("r3")
              isSpecific = false
              break;
           }

           equivalentGeneGroups = genes
         }

        const typeDict = getTypeDict(ttRes)
        const isMM = isMixedMatch(typeDict)

        if(isSpecific) {

            log.message("z3")
           const isCry = isCryptic(typeDict)


           if(isCry) {
             const upRes = fetchUniprotsFunc()

               log.message("z4")
             if(upRes.length > 0) {
                return {
                 is_gene_specific: true,
                 is_mixed_match: false,
                 is_cryptic: false,
                 genes: null,
                 protein_seq_ids: upRes
               }
             }
           }

         log.message("z5")
           return {
               is_gene_specific: true,
               is_mixed_match: isMM,
               is_cryptic: isCry,
               genes: equivalentGeneGroups,
               protein_seq_ids:
                 isMM ?
                   Array.from(new Set(ttRes.filter(o => o.type == 'reference').map(o => o.protein_seq_id))) :
                   Array.from(new Set(ttRes.map(o => o.protein_seq_id)))
           }
        }

         log.message("z6")
        return noHitResult
     }

  return [querySpecificity, fetchOriginatingGenes]
}


export const msTest = rows => {

}

export const specificityOfPeptide = (speciesId, peptideSequence) => {

  const [querySpecificity, fetchOriginatingGenes] = createQuerySpecificityFunc(true)

  const res = querySpecificity(peptideSequence, speciesId)

  //const rows = fetchOriginatingGenes.execute([peptideSequence, speciesId])

  return {res}
}

export const specificityOfPeptide2 = (speciesId, peptideSequence) => {

  const log = logger(true)

  const [querySpecificity, fetchOriginatingGenes] = createQuerySpecificityFunc(true)

  const res = querySpecificity(peptideSequence, speciesId)

  if(res.log_msg) {
      log.message(res.log_msg)
  }

  return res
}

export const processMSTrutnBatchNG = (ignoredArg, {workerId, nWorkers, batchSize}) => {

  return {
    count: processMSTruthBatch(batchSize, workerId, nWorkers)
  }
}

export const processMSTruthBatch = (
    _number_of_rows_to_process,
    worker,
    n_worker,
    dry_run,
    test_peptide,
    species_id
) => {

    const enableLog = test_peptide != null && test_peptide != ''

    const [querySpecificity, fetchOriginatingGenes] = createQuerySpecificityFunc(enableLog)

    const log = (msg1, msg2) => {
      if(enableLog)
        plv8.elog(NOTICE, msg1 +","+ msg2);
    }

    const llog = fMsg => {
        if (enableLog) {
          plv8.elog(NOTICE, fMsg());
        }
    }

     const updateMsTruth = plv8.prepare(
        `UPDATE ms_truth set
           genes = $1,
           is_gene_specific = $2,
           protein_seq_ids = $3,
           is_cryptic = $4,
           is_mixed_match = $5,
           non_i_l_unamimous_segments = $6,
           log_msg = $7
         WHERE
          species_id = $8 and
          peptide_sequence_id = $9`,
        ['JSON', 'BOOLEAN', 'INTEGER[]', 'BOOLEAN', 'BOOLEAN', 'JSON', 'TEXT', 'INTEGER', 'INTEGER']
     )

     const batchQuery = () => {
        const q =
          ` SELECT t.peptide_sequence_id, t.species_id, ps.sequence
            FROM ms_truth t
            join peptide_sequence ps on ps.peptide_sequence_id = t.peptide_sequence_id
            WHERE t.is_gene_specific IS NULL and (t.peptide_sequence_id % $1) = $2
            limit $3`

        llog(() => "batchQuery:"+ q);

        return plv8.execute(q, [n_worker, worker, _number_of_rows_to_process])
     }

     var counter = 0

     const logz = logger(true)

     batchQuery().forEach(row => {

       counter += 1

       const res = querySpecificity(row.sequence, row.species_id)

       //llog(() => JSON.stringify(res, null, 2));

       if(!dry_run) {
         updateMsTruth.execute([
           res.genes,
           res.is_gene_specific,
           res.protein_seq_ids,
           res.is_cryptic,
           res.is_mixed_match,
           res.non_i_l_unamimous_segments,
           res.log_msg,
           row.species_id,
           row.peptide_sequence_id
         ])
       }
     })

    updateMsTruth.free()

    return counter
}
