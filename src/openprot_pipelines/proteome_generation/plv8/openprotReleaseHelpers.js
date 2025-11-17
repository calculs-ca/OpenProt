import _ from 'lodash'

import {prepareStatement, prepareStatementCached, logger, beautifyJson} from './plv8Helpers.js'


export const speciesAssembliesAndAnnotations = (annotationFilter) => {

  /*
    SELECT
      s.species_id as "speciesId",
      s.scientific_name as "specieName",
      s.display_rank as "displayRank",
      a.name as "annotationName",
      ans.name as "annotationSourceName",
      a.annotation_source_id as "annotationSourceId",
      ass.name as "assemblyName",
      ass.accession as "assemblyAccession",
      ass.assembly_id as "assemblyId",
      a.annotation_id as "annotationId",
      ass.sequences_path as "assemblyPath",
      --sample_tt.tt_location_start, sample_tt.tt_location_end, sample_tt.tt_contig_accession
    from
      annotation a
      join assembly ass on ass.assembly_id = a.assembly_id
      join species s on s.species_id = ass.species_id
      join annotation_source ans on ans.annotation_source_id = a.annotation_source_id
      --left outer join (SELECT distinct * from sample_tts) sample_tt on sample_tt.annotation_id = a.annotation_id
      where a.is_valid
      and a.annotation_id in $1
    order by s.display_rank, a.annotation_id desc
  */

  const species = plv8.execute("select * from species")
  const assemblies = plv8.execute("select * from assembly")
  let annotations = plv8.execute(`
    select an.*, s.name as "annotationSourceName"
    from annotation an
    join annotation_source s on s.annotation_source_id = an.annotation_source_id
  `)

  if(annotationFilter) {
    annotations = annotations.filter(annotationFilter)
  }

  return  _.orderBy(species, s => s.display_rank)
     .map(s => {
       s.assemblies = _.filter(assemblies, a => a.species_id == s.species_id).map(a => {

         a.assemblyName = a.name
         a.assemblyAccession = a.accession
         a.assemblyId = a.assembly_id
         a.assemblyPath = a.sequences_path

         a.annotations = _.filter(annotations , an => an.assembly_id == a.assembly_id).map(an => {

           an.annotationName = an.name
           an.annotationSourceId = an.annotation_source_id
           an.annotationId = an.annotation_id
           return an
         })

         const latestAnnotationOfEachAnnotationSource = _
           .chain(a.annotations)
           .groupBy(an => an.annotation_source_id)
           .values()
           .value()
           .map(annotOfSource => _.last(_.sortBy(annotOfSource, an => a.annotation_id)))

         a.annotationCombo =
           latestAnnotationOfEachAnnotationSource.length > 1 ?
             _.sortBy(latestAnnotationOfEachAnnotationSource, an => an.annotationSourceName) // Ensembl before Refseq
             : null

         return a
       }).filter(ass => ass.annotations.length > 0)

       s.assemblies = _.sortBy(s.assemblies, a => -a.assemblyId)

       s.speciesId = s.species_id
       s.specieName = s.scientific_name
       s.displayRank = s.display_rank

       return s
     }).filter(s => s.assemblies.length > 0)
}

export const speciesAssembliesAndAnnotationsInRelease = openProtReleaseId => {

  const log = logger(true)

  const frozen = plv8.execute(`
      SELECT frozen_species_structure FROM openprot_releases WHERE openprot_release_id = $1
  `, [openProtReleaseId])


  if(frozen.length == 1 && (frozen[0].frozen_species_structure != null && frozen[0].frozen_species_structure.length > 0)) {
    return frozen[0].frozen_species_structure
  }

  const r = plv8.execute(`
    SELECT annotation_ids, uniprot_release_per_species
    FROM openprot_releases
    WHERE openprot_release_id = $1`,
    [openProtReleaseId]
  )

  if((!r) || r.length == 0) {
    throw `openprot release id=${openProtReleaseId} does not exist`
  }

  let cachedAnnotationIdsInRelease = null

  if(r[0].annotation_ids) {
    cachedAnnotationIdsInRelease = r[0].annotation_ids
  }
  else {
    const annotationIdsInRelease = plv8.execute(`
      SELECT DISTINCT a.annotation_id
      FROM annotation a WHERE a.is_valid`
    ).map(a => a.annotation_id)

    plv8.execute(`
      update openprot_releases set annotation_ids = $1
      where openprot_release_id = $2`,
      [annotationIdsInRelease, openProtReleaseId]
    )

    cachedAnnotationIdsInRelease = annotationIdsInRelease
  }

  const res = speciesAssembliesAndAnnotations(
      a => _.find(cachedAnnotationIdsInRelease, aId => aId == a.annotation_id)
  )

  let uniprotReleasesBySpeciesId = null


  if(r[0].uniprot_release_per_species) {
    uniprotReleasesBySpeciesId = r[0].uniprot_release_per_species
  }
  else {
    uniprotReleasesBySpeciesId = _.fromPairs(
      plv8.execute(
        `SELECT upr.species_id, max(upr.uniprot_release_id) uniprot_release_id, max(upr.release_date) as release_date
      from uniprot_release upr
      group BY upr.species_id`
      ).map(s => [s.species_id, s])
    )

    plv8.execute(`
      update openprot_releases set uniprot_release_per_species = $1
      where openprot_release_id = $2`,
      [uniprotReleasesBySpeciesId, openProtReleaseId]
    )
  }

  res.forEach(s => {
    s.uniprotRelease = uniprotReleasesBySpeciesId[s.species_id]
  })

  plv8.execute(`
    update openprot_releases set frozen_species_structure = $1
    where openprot_release_id = $2`,
    [res, openProtReleaseId]
  )

  return res
}


export const annotationGroupSignatures = openProtReleaseId => {

  /*
  const annotsPerSpecies =
    plv8.execute(`
     SELECT r.species_id, string_agg(r.annotation_id) annotation_ids
     from r_prot_search r
      where r.openprot_release_id = $1
     GROUP BY r.species_id`,
     [openProtReleaseId]
   )

   */

  const annotationGroupByAnnotationId = {}

  //const log = logger(true)

  const updateRows = plv8.prepare(`
    update annotation set annotation_group_sig = $1
    where annotation_id = $2
  `,['TEXT', 'INTEGER'])

  _.chain(speciesAssembliesAndAnnotationsInRelease(openProtReleaseId))
    .map(s => {

      const annotationIds =
        s.assemblies[0]
         .annotationCombo
         .map(combo => combo.annotationId)

        annotationIds.forEach(annotationId => {
          const sig = _.sortBy(annotationIds).join(":")
          annotationGroupByAnnotationId[annotationId] = sig

          updateRows.execute([sig, annotationId])
        })
    }).value()


  return annotationGroupByAnnotationId
}

export const precalcCountsForSearchScreen = openProtReleaseId => {

  const precalculatedCounts = {}

  const incrementCount = (path1,path2,path3) => {

    const k = [path1,path2,path3].join("-")
    const v = precalculatedCounts[k]

    if(!v) {
      precalculatedCounts[k] = 1
    }
    else {
      precalculatedCounts[k] = v + 1
    }
  }

  const z = _.toPairs({
    showOnlyWithExperimentalEvidence: r => r.ms_detection_summary > 0 || r.tis_max_detection_score > 0,
    showOnlyWithMSResults: r => r.ms_detection_summary > 0,
    showOnlyWithTISResults: r => r.tis_max_detection_score > 0,
    showOnlyWithPredictedDomains: r => r.domain_prediction_count > 0,
    showOnlyAltProts: r => r.transcript_translation_type == "cryptic" || r.transcript_translation_type == "isoform",
    showOnlyCryptics: r => r.transcript_translation_type == "cryptic",
    showOnlyIsoforms: r => r.transcript_translation_type == "isoform",
    showAll: r => true
    //"showOnlyWithMSResults+showOnlyWithPredictedDomains": r => r.ms_detection_summary > 0 && r.domain_prediction_count > 0
  })

   //const log = logger(true)


  const q = annotOrAnnotGroupSig => `
    select
      ${annotOrAnnotGroupSig},
      q.protein_seq_id,
      max(ms_detection_summary) as ms_detection_summary,
      max(domain_prediction_count) as domain_prediction_count,
      max(tis_max_detection_score) as tis_max_detection_score,
      max(transcript_translation_type) as transcript_translation_type
    from r_prot_search q
    where q.openprot_release_id = $1
    GROUP BY
      ${annotOrAnnotGroupSig},
      q.protein_seq_id
    `
  prepareStatementCached(q("annotation_group_sig"), ['int'])
    .cursor([openProtReleaseId])
    .each(row => {
      z.map(([k,testFunc]) => {
        if(testFunc(row)) {
          if(row.annotation_group_sig) {
            incrementCount('annotation_group_sig', row['annotation_group_sig'], k)
            //all species (latest annots are the ones with non null annotation_group_sig
            incrementCount('all', 'species', k)
          }
        }
      })
    })


  prepareStatementCached(q("annotation_id"), ['int'])
    .cursor([openProtReleaseId])
    .each(row => {
      z.map(([k,testFunc]) => {
        if(testFunc(row)) {
          incrementCount('annotation_id', row['annotation_id'], k)
        }
      })
    })

  //log.o(precalculatedCounts)
  return precalculatedCounts
}



export const populateProtTypesInRelease = openprotReleaseId => {

    // aprox 126 seconds :

    const protTypesQ = `
        with q0 as (
            SELECT
              r.species_id,
              r.protein_seq_id,
              sum(CASE WHEN r.type = 'reference' THEN 1 ELSE 0 END) > 0 is_ref,
              sum(CASE WHEN r.type = 'cryptic' THEN 1 ELSE 0 END) > 0 is_cry,
              sum(CASE WHEN r.type = 'isoform' THEN 1 ELSE 0 END) > 0 is_iso
            FROM transcript_translation r
            join annotation a on a.annotation_id = r.annotation_id and a.is_valid
            group by 1,2
        ),
        q1 as (
              SELECT
                q.species_id,
                q.protein_seq_id,
                CASE
                WHEN q.is_ref AND NOT (q.is_iso OR q.is_cry) THEN 'ref' -- sanity check
                WHEN q.is_iso AND q.is_cry THEN 'hyb'
                WHEN q.is_iso AND NOT q.is_cry THEN 'iso'
                WHEN q.is_cry AND NOT q.is_iso THEN 'cry'
                ELSE 'bad'
                END protein_type
              FROM q0 q
          )
        SELECT
          ${openprotReleaseId} openprot_release_id,
          q.*
          from q1 q
        UNION
        SELECT DISTINCT
          ${openprotReleaseId} openprot_release_id,
          u.species_id,
          u.protein_seq_id,
          'ref' protein_type
        FROM uniprot_accession_mapping u
        WHERE u.is_latest_for_species
  `

  return plv8.execute(`
      insert into r_prot_types (openprot_release_id,species_id, protein_seq_id, protein_type)
      (${protTypesQ})
  `)
}

export const populateMSOverviewInRelease = openprotReleaseId => {

  const msReport = `
    WITH q0 AS (
     SELECT
        unnest(t.protein_seq_ids) AS protein_seq_id,
        unnest(t.matches_per_dataset_id) AS matches_per_dataset_id,
        t.peptide_sequence_id,
        t.species_id
       FROM ms_truth t
      WHERE t.is_gene_specific
    ),
    q1 as (
      SELECT DISTINCT
        q.species_id,
        q.protein_seq_id,
        count(distinct q.peptide_sequence_id) unique_peptides,
        sum((q.matches_per_dataset_id)._2) psms
       FROM q0 q
      group by 1,2
    ),
    q2 as (
          SELECT
            t.species_id,
            t.protein_type,
            count(DISTINCT t.protein_seq_id) proteins,
            sum(CASE WHEN z.protein_seq_id IS NOT NULL THEN 1
                ELSE 0 END)                  detected_ms,
            sum(z.unique_peptides)           unique_peptides,
            sum(z.psms)                      psms
          FROM r_prot_types t
          LEFT OUTER JOIN q1 z
              ON z.species_id = t.species_id AND z.protein_seq_id = t.protein_seq_id
          where t.openprot_release_id = 59
          GROUP BY 1, 2
    )
    select
      ${openprotReleaseId} as openprot_release_id,
      s.common_name,
      t.protein_type,
      t.proteins,
      t.detected_ms,
      coalesce(t.unique_peptides,0) unique_peptides,
      coalesce(t.psms, 0) psms,
      t.species_id
    from  q2 t
    join species s on s.species_id = t.species_id
    ORDER BY s.display_rank, case
      when t.protein_type = 'ref' then 1
      when t.protein_type = 'cry' then 2
      when t.protein_type = 'iso' then 3
      else 4
    end
  `

  return plv8.execute(`
    insert into r_ms_detection_report(openprot_release_id, common_name, protein_type, proteins, detected_ms, unique_peptides, psms, species_id)
    (${msReport})
  `)
}


export const populateProtPeptideReport = openprot_release_id => {

  const q = `
    WITH q0 AS (
     SELECT
        unnest(t.protein_seq_ids) AS protein_seq_id,
        unnest(t.matches_per_dataset_id) AS matches_per_dataset_id,
        t.peptide_sequence_id,
        t.species_id
       FROM ms_truth t
      WHERE t.is_gene_specific
    )
    SELECT
      pt.openprot_release_id,
      q.species_id,
      q.protein_seq_id,
      (q.matches_per_dataset_id)._1 dataset_id,
      pt.protein_type,
      string_agg(DISTINCT tt.accession, ',') accession,
      string_agg(DISTINCT ps.sequence, ',') peptides
     FROM q0 q
     join r_prot_types pt on pt.species_id = q.species_id and pt.protein_seq_id = q.protein_seq_id
     join peptide_sequence ps on ps.peptide_sequence_id = q.peptide_sequence_id
     join transcript_translation tt on tt.protein_seq_id = q.protein_seq_id and tt.species_id = q.species_id
     join annotation a on a.annotation_id = tt.annotation_id and a.is_valid
     where pt.openprot_release_id = ${openprot_release_id}
    group by 1,2,3,4,5
  `

  return plv8.execute(`
    insert into r_cryptic_and_iso_prots_with_peptides
      (openprot_release_id, species_id, protein_seq_id, dataset_id, protein_type, accession, peptides)
      ${q}
  `)
}


export const populateExperimentForPeptides = openprotReleaseId => {

  /*
  const q = `
    SELECT
      ${openprotReleaseId} as openprot_release_id,
      pm.species_id,
      pm.peptide_sequence_id,
      e.dataset_id,
      array_agg(DISTINCT e.experiment_id) as experiment_ids,
      array_agg(DISTINCT t.args->'task_env'->>'__IN_DATASET_NAME') experiment_names
    from peptide_match pm
    join experiment e on e.experiment_id = pm.experiment_id
    join task t on t.task_id = e.task_id
    join peptide_sequence ps on ps.peptide_sequence_id = pm.peptide_sequence_id
    where not ps.is_crap
    GROUP BY 1,2,3,4
  `

  return plv8.execute(`
    insert into r_experiments_for_peptides
      (openprot_release_id, species_id, peptide_sequence_id, dataset_id, experiment_ids, experiment_names)
      ${q}
  `)
  */

  const q = `
      with q0 as (
          SELECT
            t.peptide_sequence_id,
            unnest(t.experiment_ids_per_dataset_ids) AS experiment_ids_per_dataset_id,
            unnest(t.protein_seq_ids) as protein_seq_id
          FROM ms_truth t
          WHERE t.is_gene_specific
      )
      SELECT
        distinct
        ${openprotReleaseId} openprot_release_id,
        (q.experiment_ids_per_dataset_id)._1 dataset_id,
        unnest((q.experiment_ids_per_dataset_id)._2) experiment_id,
        peptide_sequence_id,
        q.protein_seq_id
      from q0 q
  `
  return plv8.execute(`
    INSERT into r_peptide_per_dataset_experiment
    (openprot_release_id, dataset_id, experiment_id, peptide_sequence_id, protein_seq_id)
    ${q}
  `)
}