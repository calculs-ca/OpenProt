
import {timeFuncInSeconds, logger} from './plv8Helpers.js'


export const deleteAnnotation = annotationId => {

  const log = logger(true)

  let nDeleted = 0;

  const d = table => {

    let n = 0
    const t = timeFuncInSeconds(() => {
      n = plv8.execute(`delete from ${table} where annotation_id = $1`, [annotationId])
      nDeleted += n
    })

    log.message(`${n} deleted from ${table} in ${Math.round(t,2)} seconds`);
  }

  const t = timeFuncInSeconds(() => {

    d("tis_analysis")
    d("transcript_translation")
    d("transcript")
    d("gene")
    d("annotation")
  })

  log.message(`total time ${Math.round(t,2)} seconds`);

  return nDeleted
}


export const deleteMSDatasets = datasetIds => {

  const log = logger(true)

  log.o(datasetIds)

  if((!datasetIds) || (datasetIds.length == 0)) {

    log.o(datasetIds)

    return {peptideMatchesDeleted:0, tasksDeleted:0, datasetsDeleted:0, nothingDone: true}
  }

  const q = `
    SELECT
       e.experiment_id, t.task_id, t.parent_task_id
    from dataset d
    join experiment e on e.dataset_id = d.dataset_id
    join task t on t.task_id = e.task_id
    where d.dataset_id = any ($1)
  `

  const qDeletePeptideMatches = `
    delete from peptide_match
    where experiment_id in (select distinct q.experiment_id from (${q}) q)
  `

  const qDeleteTasks = `
    delete from task
    where task_id in (select distinct q.task_id from (${q}) q)
  `

  const qDeleteLoadTask = `
    delete from task
    where task_id in (select distinct q.parent_task_id from (${q}) q)
  `

  const qDeleteDatasets = `
    delete from dataset where dataset_id = any ($1)
  `

  //const log = logger(true)
  //log.message(qDeletePeptideMatches)

  const peptideMatchesDeleted =
    plv8.execute(qDeletePeptideMatches, [datasetIds])

  const tasksDeleted =
    plv8.execute(qDeleteTasks, [datasetIds])

  plv8.execute(qDeleteLoadTask, [datasetIds])

  const datasetsDeleted =
    plv8.execute(qDeleteDatasets, [datasetIds])

  return {peptideMatchesDeleted, tasksDeleted, datasetsDeleted}
}
