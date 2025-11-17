


export const matcherWithRaw = (seqa, seqb, datafile) => {
    let res = null
    try {
        res = plv8.execute("select r.results, r.raw from emboss_matcher($1,$2,$3) r", [seqa, seqb, datafile])
    }
    catch (Error) {
        throw `emboss_matcher failed: emboss_matcher('${seqa}', '${seqb}', '${datafile}')\n${Error}`
    }

    return res[0]
}



export const matcher = (seqa, seqb, datafile) =>
  matcherWithRaw(seqa, seqb, datafile).results


const initPythonFunc = `

create type emboss_result as (results json, raw text);


CREATE or replace FUNCTION emboss_matcher(seq_alt text, seq_ref text, datafile text DEFAULT null) RETURNS
  setof emboss_result
AS '
from subprocess import Popen, PIPE, STDOUT
import tempfile
import os
import shutil
import json

tmp_dir = tempfile.mkdtemp(dir="/tmp")
try:
  alt_file = os.path.join(tmp_dir, "alt.fa")
  ref_file = os.path.join(tmp_dir, "ref.fa")
  out_file = os.path.join(tmp_dir, "out.matcher")

  with open(alt_file, "w") as alt_file_desc:
      alt_file_desc.write(">alt\n{0}".format(seq_alt))

  with open(ref_file, "w") as ref_file_desc:
      ref_file_desc.write(">ref\n{0}".format(seq_ref))


  cmd = "matcher -sprotein1 -sprotein2 {0} {1} {2} {3}".format(
      "" if datafile is None else "-datafile {0}".format(datafile),
      alt_file,
      ref_file,
      out_file
  )

  call_qstat = Popen(cmd, shell=True, stdin=PIPE, stdout=PIPE, stderr=PIPE, close_fds=True)
  std_out, std_err = call_qstat.communicate()


  if call_qstat.returncode != 0:
      plpy.error("emboss command returned {0}, seq_alt={1}, seq_ref={2}, datafile={3}, output:\n{4}\n{5}".format(
          call_qstat.returncode,
          seq_alt,
          seq_ref,
          datafile,
          std_out,
          std_err
      ))


  with open(out_file) as f_:
      out_text = f_.read()
finally:
  shutil.rmtree(tmp_dir)



body_separators_encountered = False
results = {}


def parse_percent(s):
    s = s.split(":")[1]
    s = s.split("(")[1]
    s = s.split("%")[0]
    return float(s)


def parse_int(s):
    return int(s.split(":")[1].strip())

matched_regions = {}

aligned_query_segments = []
aligned_target_segments = []

for l in out_text.split("\n"):

    if l.startswith("#================="):
        body_separators_encountered += 1

    if body_separators_encountered == 0:
        continue

    if body_separators_encountered == 1:
        if l.startswith("# Length:"):
            results["length"] = parse_int(l)
        elif l.startswith("# Identity:"):
            results["identity"] = parse_percent(l)
        elif l.startswith("# Similarity:"):
            results["similarity"] = parse_percent(l)
        elif l.startswith("# Gaps:"):
            results["gaps"] = parse_percent(l)
        elif l.startswith("# Score:"):
            results["score"] = parse_int(l)

    else:
        if l.startswith("#------------------------"):
            break

        if len(l) == 0 or l.startswith("#================="):
            continue

        striped_line = l.strip()

        if striped_line.startswith("alt "):
            seq_line_split = striped_line.split(" ")
            #results["alignedQuery"] = seq_line_split[1]
            aligned_query_segments.append(seq_line_split[1])

        elif striped_line.startswith("ref "):
            seq_line_split = striped_line.split(" ")
            #results["alignedTarget"] = seq_line_split[1]
            aligned_target_segments.append(seq_line_split[1])

results["alignedQuery"] = "".join(aligned_query_segments)
results["alignedTarget"] = "".join(aligned_target_segments)

return [(json.dumps(results), out_text)]
'
LANGUAGE plpython3u;

`