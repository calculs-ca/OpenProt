import {timeFuncInSeconds, logger, prepareStatement, prepareStatementCached} from './plv8Helpers.js'
import _ from 'lodash'

const psmReportPathFDR = (taskEnv, refOrAlt) =>
  `${taskEnv.__OUTPATH}/${refOrAlt}/${taskEnv.__IN_DATASET_NAME}/reports/${taskEnv.__IN_DATASET_NAME}_sample_1_Default_PSM_Report.txt`

const psmReportPath = (taskEnv, refOrAlt) =>
  `${taskEnv.__OUTPATH}/${taskEnv.__IN_DATASET_NAME}/reports/${taskEnv.__IN_DATASET_NAME}_sample_1_Default_PSM_Report.txt`

const traceFile = taskEnv =>
  `${taskEnv.__OUTPATH}/${taskEnv.__IN_DATASET_NAME}/task_trace.log`


const logDirFDR = (taskEnv, refOrAlt) =>
  `${taskEnv.__OUTPATH}/${refOrAlt}/${taskEnv.__IN_DATASET_NAME}/logs`

const logDirNonFDR = (taskEnv, refOrAlt) =>
  `${taskEnv.__OUTPATH}/${taskEnv.__IN_DATASET_NAME}/logs`


export const restartTasks = (taskIds, resetSteps) => {

  const restartQ = `
    update task set
        started_at = null,
        error_at = null,
        completed_at = null,
        on_hold = false,
        qsub_launched_at = null
        ${resetSteps ? ",step = 0": ""}
    where task_id = any ($1)
  `
  const log = logger(true)

  //log.message(restartQ)

  //log.o(taskIds)

  return plv8.execute(restartQ, [taskIds])
}

export const pauseTasks = taskIds => {

  return plv8.execute("update task set on_hold = true where task_id = any ($1)", [taskIds])
}

export const unpauseTasks = taskIds => {

  return plv8.execute("update task set on_hold = false where task_id = any ($1) and on_hold", [taskIds])
}


export const setMSFasta = (taskIds, fastaFile) => {

  const updateTask = plv8.prepare(
    `update task set args = $1 where task_id = $2`,
    ['json', 'uuid']
  )


  const tasks = plv8.execute("select args, task_id from task where task_id = any ($1)", [taskIds])

  const log = logger(true)

  let c = 0
  tasks.forEach(task => {
    const args = task.args
    args.task_env["__FASTA_DB_PATH"] = fastaFile
    updateTask.execute([args, task.task_id])

    log.message(`${task.task_id} -> ${args.task_env["__FASTA_DB_PATH"]}`)
    c += 1
  })

  return c
}


export const updateFastaInputForTasksInDataset = datasetId => {

  const updateTask = plv8.prepare(
    `update task set args = $1 where task_id = $2`,
    ['json', 'uuid']
  )


  const tasks = plv8.execute(
  `SELECT e.task_id, sp.input_fasta_for_ms, t.args
    from dataset d
    join experiment e on e.dataset_id = d.dataset_id
    join task t on t.task_id = e.task_id
    join sample s on s.sample_id = e.sample_id
    join species sp on sp.species_id = s.species_id
    where d.dataset_id = $1`,
    [datasetId]
  )

  const log = logger(true)

  let c = 0
  tasks.forEach(task => {
    const args = task.args

    args.task_env["__FASTA_DB_PATH"] = task.input_fasta_for_ms
    updateTask.execute([args, task.task_id])

    log.message(` ${task.task_id} --> ${args.task_env["__FASTA_DB_PATH"]}`)
    c += 1
  })

  return c
}

export const msExperimentSummary  = (experimentId, partialFetch) => {

  const sequences = partialFetch ? null : plv8.execute(`
      SELECT
        ps.sequence,
        pm.is_altprot,
        array_agg(pm.line) lines
      from experiment e
      join peptide_match pm on pm.experiment_id = e.experiment_id
      join peptide_sequence ps on ps.peptide_sequence_id = pm.peptide_sequence_id
      where e.experiment_id = $1
      group by
        e.experiment_id,
        ps.sequence,
        pm.is_altprot
  `, [experimentId])


  const taskDetails = plv8.execute(`
    SELECT
      t.args,
      t.step,
      t.completed_at,
      t.started_at,
      t.error_at,
      t.error_msg,
      e.experiment_id,
      t.job_id,
      t.task_id::TEXT task_id_string
    from task t
    join experiment e on e.task_id = t.task_id
    where e.experiment_id = $1
    `, [experimentId]
  )[0]


  const logTails = logPath => plv8.execute(`
    select altorf_fetch_logtails('${logPath}', 10)
  `)[0].altorf_fetch_logtails


  let ts = null

  if(!partialFetch) {
    ts = logTails(logDirNonFDR(taskDetails.args.task_env))
  }

  //traceFile(taskDetails.args.task_env),

  return {
      experimentId: taskDetails.experiment_id,
      lastStep: taskDetails.step,
      jobId: taskDetails.job_id,
      //refLogTails: partialFetch ? null : logTails(logDirFDR(taskDetails.args.task_env, 'ref')),
      //altLogTails: partialFetch ? null : logTails(logDirFDR(taskDetails.args.task_env, 'alt')),
      logTails: ts,
      taskId: taskDetails.task_id_string,
      completedAt: taskDetails.completed_at,
      startedAt: taskDetails.started_at,
      errorAt: taskDetails.error_at,
      errorMsg: taskDetails.error_msg,
      //psmReportPathRef: psmReportPathFDR(taskDetails.args.task_env, 'ref'),
      //psmReportPathAlt: psmReportPathFDR(taskDetails.args.task_env, 'alt'),
      reportPath: psmReportPath(taskDetails.args.task_env),
      mzxml: taskDetails.args.task_env.__IN_DATASET,
      name: taskDetails.args.task_env.__IN_DATASET_NAME,
      protFasta: taskDetails.args.task_env.__FASTA_DB_PATH,
      traceFile: traceFile(taskDetails.args.task_env),
      sequences: sequences
  }
}

export const msStudySummary = datasetId => {


  const getTask = prepareStatementCached(`
    SELECT t.*,t.task_id::TEXT task_id_string from task t WHERE t.task_id = $1
  `, ['uuid'])

  const qstatInfoByJobId = _.fromPairs(
    plv8.execute(`SELECT * from altorf_qstat`).map(r => [r.job_id, r])
  )

  const res = plv8.execute(`
    SELECT
      e.experiment_id,
      e.task_id,
      sum(case when pm.peptide_sequence_id is null then 0 else 1 end) n_hits
    from dataset d
    join experiment e on e.dataset_id = d.dataset_id
    join sample sa on sa.sample_id = e.sample_id
    left join peptide_match pm on pm.experiment_id = e.experiment_id and pm.species_id = sa.species_id
    where d.dataset_id = $1
    GROUP BY e.experiment_id,e.task_id
  `, [datasetId])

  return res.map(r => {


    const task = getTask.call([r.task_id])[0]

    return {
      experimentId: r.experiment_id,
      //altCount: r.n_alts,
      //refCount: r.n_refs,
      hits: r.n_hits,
      jobId: task.job_id,
      qstatInfo: qstatInfoByJobId[task.job_id],
      lastStep: task.step,
      taskId: task.task_id_string,
      completedAt: task.completed_at,
      startedAt: task.started_at,
      errorAt: task.error_at,
      //psmReportPathRef: psmReportPathFDR(task.args.task_env, 'ref'),
      //psmReportPathAlt: psmReportPathFDR(task.args.task_env, 'alt'),
      reportPath: psmReportPath(task.args.task_env),
      mzxml: task.args.task_env.__IN_DATASET,
      name: task.args.task_env.__IN_DATASET_NAME,
      traceFile: traceFile(task.args.task_env)
    }
  })
}

export const msAllStudiesSummary  = () => {

  return plv8.execute(`
    SELECT
      sp.common_name,
      sa.species_id,
      d.dataset_id,
      d.external_identifier,
      count(DISTINCT  e.experiment_id) n_exp,
      sum(case WHEN ms.error_at is not null then 1 else 0 end) ms_analysis_failed,
      sum(case WHEN ms.step >= 2 then 1 else 0 end) ms_analysis_complete,
      max(ms.completed_at) last_ms_completed,
      sum(case WHEN ms.step >= 3 then 1 else 0 end) imported_in_db,
      max(e.ng_loaded_at) last_imported_in_db
    from dataset d
    join experiment e on e.dataset_id = d.dataset_id
    join sample sa on e.sample_id = sa.sample_id
    join task ms on ms.task_id = e.task_id
    join species sp on sp.species_id = sa.species_id
    GROUP BY
      d.dataset_id,
      sa.species_id,
      sp.common_name,
      d.external_identifier
    order by d.external_identifier
  `)
}




const filters = {
  completed_not_digested: 't.step in (2)',
  digested: "t.step in (3,-2,-3)",
  digested_wmatch: "t.step =  3",
  empty_report: "t.step = -2",
  zero_confident_matches: "t.step = -3",
  no_report_file: "t.step = -1",
  ready: "t.step = 0 and t.completed_at is null and t.started_at is null and qs.status is null",
  queued: "t.step = 0 and qs.status = 'Q'",
  running: "t.step = 0 and qs.status = 'R'",
  failed: "t.error_at is not null",
  zombi: "t.step = 0 and qs.status is null and t.completed_at is null and t.started_at is not null and t.error_at is null"
}

const fi = name => {
  const f = filters[name]
  return `sum(case WHEN ${f} then 1 else 0 end) ${name}`
}

export const msOverview = openProtReleaseId => {

  const q = `
      with q0 as (
          select * from altorf_qstat
      )
      select
        d.dataset_id,
        d.external_identifier,
        d.soft_deleted,
        sa.species_id,
        sp.common_name,
        sp.display_rank,
        count(*) total_experiment,
        ${fi('completed_not_digested')},
        ${fi('digested')},
        ${fi('digested_wmatch')},
        ${fi('empty_report')},
        ${fi('zero_confident_matches')},
        ${fi('no_report_file')},
        ${fi('ready')},
        ${fi('queued')},
        ${fi('running')},
        ${fi('zombi')},
        ${fi('failed')}
        from dataset d
        join experiment e on e.dataset_id = d.dataset_id
        join task t on t.task_id = e.task_id
        join sample sa on sa.sample_id = e.sample_id
        join species sp on sp.species_id = sa.species_id
        left outer join q0  qs on qs.job_id = t.job_id
      GROUP BY 1,2,3,4,5,6
      order by sp.display_rank,6
  `

  const msByDatasetId = _.chain(plv8.execute(`
    select dataset_id, t.protein_type, count(DISTINCT t.protein_seq_id) cnt
    from  r_cryptic_and_iso_prots_with_peptides t
    where t.openprot_release_id = $1
    GROUP BY 1,2
  `,[openProtReleaseId])).groupBy(r => r.dataset_id)
     .mapValues(rows => _
         .chain(rows)
         .map(rr => [rr.protein_type, rr.cnt])
         .fromPairs()
         .value()
     )
     .value()

  const res = _.each(plv8.execute(q), r => {
    r.ms = msByDatasetId[r.dataset_id]
  })

  return res
}

export const msStudyOverview = (studyId, filter) => {

  //const needsQStat = (filter == "queued") || (filter == "running") || (filter == "zombi")

  const study = plv8.execute("select * from dataset d where d.dataset_id = $1",[studyId])[0]

  const q = `
   with q0 as (select * from altorf_qstat)
   select
      e.experiment_id,
      t.task_id,
      t.step,
      t.args->'task_env'->>'__IN_DATASET_NAME' experiment_name
   from dataset d
   join experiment e on e.dataset_id = d.dataset_id
   join task t on t.task_id = e.task_id
   left outer join q0  qs on qs.job_id = t.job_id
   where
    d.dataset_id = $1
    ${filter == 'all' ? '' : ('and '+ filters[filter])}
  `

  return {
    external_identifier: study.external_identifier,
    soft_deleted: study.soft_deleted,
    rows: plv8.execute(q,[studyId])
  }
}
