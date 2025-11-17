
import {prepareStatement, logger, logTrace, beautifyJson} from './plv8Helpers.js'
import {getDNASequenceForTranscriptId} from './genomicFuncs.js'
import _ from 'lodash'

export const transeqWithRaw = (seqa, frame, table) =>
  plv8.execute("select r.results, r.raw from emboss_transeq($1,$2,$3) r", [seqa, frame, table])[0]


export const transeq = (seqa, frame, table) =>
  transeqWithRaw(seqa, frame, table).results



export const splitTranseqFrame = frame =>
  _.dropRight(frame.split("*"))
    .map(s => {
      const firstM = s.indexOf("M")
      return firstM == -1 ? null : s.substring(firstM)
    })
    .filter(s => s)

export const splitTranseqFrameKeep29OrLonger = frame =>
  splitTranseqFrame(frame).filter(s => s.length >= 29)


export const parseTranseqRaw = raw =>
  _.fromPairs(_.drop(raw.split(">in")).map(f => {
    const [head,...rest] = f.split("\n")

    return [head.replace("_",""), rest.join("")]
  }))

export const parseTranseqRawInTranscript = transcriptId => {

  const transcript = plv8.execute(
    `select *
     from transcript t
     where t.transcript_id = $1
    `, [transcriptId])[0]

  return parseTranseqRaw(transcript.transeq_raw)
}

export const updateTranscriptRawFrames =
    ({annotationIds, transeqTable, transeqTableMT, transeqTablePT}, multiTheadArgs) => {

  const {workerId, nWorkers, batchSize} = multiTheadArgs ? multiTheadArgs : {workerId:0, nWorkers:1, batchSize:1}

  const log = logger(true)

  const toUpdate = prepareStatement(`
    select
      t.transcript_id,
      t.location_chr
    from transcript t
    where
      t.annotation_id in (${annotationIds.join(",")})
      and t.transeq_raw is null
      and t.transcript_id % ${nWorkers} = ${workerId}
      ${batchSize ? 'limit '+batchSize : ''}
  `)

  const updateT =
    prepareStatement(
     `update transcript set
        transeq_frame1 = $1,
        transeq_frame2 = $2,
        transeq_frame3 = $3,
        transeq_frame4 = $4,
        transeq_frame5 = $5,
        transeq_frame6 = $6,
        transeq_table = $7,
        transeq_raw = $8
      where transcript_id = $9 `,
      ['text[]',
       'text[]',
       'text[]',
       'text[]',
       'text[]',
       'text[]',
       'int',
       'text',
       'int']
    )

  let count = 0;
  let lastTranscriptId = null;

  const splitT = dna =>
    splitTranseqFrame(dna).filter(s => s.length >= 29)

  toUpdate.cursor([annotationIds]).each(t => {

    if(t.location_chr == "MT" && (!transeqTableMT)) {
      throw `No transeq table specified, and MT exist in annotation ${annotationIds}`
    }

    if(t.location_chr == "PT" && (!transeqTablePT)) {
      throw `No transeq table specified, and PT exist in annotation ${annotationIds}`
    }

    const ttableToUse =
        (t.location_chr == "MT" && transeqTableMT) ? transeqTableMT :
            (t.location_chr == "PT" && transeqTablePT) ? transeqTablePT :
                transeqTable

    const seq = getDNASequenceForTranscriptId(t.transcript_id)

    const tseqResWRaw = transeqWithRaw(seq, 6, ttableToUse)

    const tseqRes = tseqResWRaw.results

    updateT.call([
      splitT(tseqRes["1"]),
      splitT(tseqRes["2"]),
      splitT(tseqRes["3"]),
      splitT(tseqRes["4"]),
      splitT(tseqRes["5"]),
      splitT(tseqRes["6"]),
      ttableToUse,
      tseqResWRaw.raw,
      t.transcript_id
    ])

    lastTranscriptId = t.transcript_id
    count ++
  })

  toUpdate.free()
  updateT.free()

  return {count, lastTranscriptId}
}

const initPythonFunc = `

CREATE or replace FUNCTION emboss_transeq(seq text, frame text DEFAULT null, _table int DEFAULT null) RETURNS
  setof emboss_result
AS '
from subprocess import Popen, PIPE, STDOUT
import tempfile
import os
import shutil
import json

tmp_dir = tempfile.mkdtemp(dir="/tmp")
try:
  in_file = os.path.join(tmp_dir, "in.fa")
  out_file = os.path.join(tmp_dir, "out.transeq")

  with open(in_file, "w") as in_file_desc:
      in_file_desc.write(">in\n{0}\n".format(seq))

  if frame is not None and frame not in ["1","2","3","F","-1","-2","-3","R","6"]:
      raise Exception("frame argument passed not recongnised: " + frame)

  if _table is not None and (_table < 0 or _table > 23):
      raise Exception("table id passed not a valid (must be between 0 and 23): " + _table)


  cmd = "transeq -alternative true {0} {1} {2} {3}".format(
      "-frame F" if frame is None else "-frame {0}".format(frame),
      "" if _table is None else "-table {0}".format(_table),
      in_file,
      out_file
  )

  call_qstat = Popen(cmd, shell=True, stdin=PIPE, stdout=PIPE, stderr=PIPE, close_fds=True)
  std_out, _ = call_qstat.communicate()

  with open(out_file) as f_:
      out_text = f_.read()
finally:
  shutil.rmtree(tmp_dir)

results = {}

def extract_frame(l):
    s = l.split("_")[1]
    return int(s)

translated_seq = ""
current_frame = 0
for l in out_text.split("\n"):

    if l.startswith(">"):
        if current_frame != 0:
            results[current_frame] = translated_seq
        current_frame = extract_frame(l)
        translated_seq = ""
    else:
        translated_seq += l

results[current_frame] = translated_seq

return [(json.dumps(results), out_text)]
'
LANGUAGE plpython3u;

`