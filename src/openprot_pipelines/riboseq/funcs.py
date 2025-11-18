import base64
import csv
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from os.path import join as opj
from altorf import AltorfDbSession
from dry_pipe import DryPipe
# from dry_pipe.script_lib import PortablePopen

from openprot_pipelines.utils import env_var, get_session, SqliteHelper, TimeLogger
from openprot_pipelines.fasta_utils import split_into_fasta_sequence_lines
from openprot_pipelines.riboseq import price_parser

GENOMES_FOLDER = env_var("GENOMES_FOLDER", "/shared-genomes-folder")


@DryPipe.python_call()
def generate_rrna_fasta(rrna_fasta, ann_id):
    total_rrna = 0
    # rrna_fasta = f"{__work_dir}/{species_sn}_{ann_id}_rRNA.fa"
    print(f"running generate_rrna_fasta")
    print(f"inputs: fa={rrna_fasta} ann_id={ann_id}")
    with AltorfDbSession() as session:
        q = """
            select
            accession,
            altorf_getDNASequenceForTranscriptId(transcript_id::int) dna_seq
            from transcript
            where annotation_id = :a and type = :t
        """

        print(f"executing query fetch rrna")
        rrna_res = session.execute(q, {"a": ann_id, "t": "rRNA"})

        # print(f"generating fasta with {rrna_res}")
        with open(rrna_fasta, 'w') as _rrna_fasta:

            def write_rrna(header, sequence):
                _rrna_fasta.write(header)
                for line in split_into_fasta_sequence_lines(sequence):
                    _rrna_fasta.write(line)

            for rrna in rrna_res.fetchall():
                write_rrna(
                    f">{rrna.accession}\n",
                    rrna.dna_seq
                )
                total_rrna += 1

    print(f"generated rrna fasta containing {total_rrna} rRNA")


def parse_samplesheet_header(file_path):
    with open(file_path, 'r') as samplesheet:
        reader = csv.reader(samplesheet, delimiter='\t')
        header = dict()
        for n, row in enumerate(reader):
            if n > 3:
                break

            # key, value = row.split("\t")
            header[row[0]] = row[1]
        return header


def parse_samplesheet_rows(file_path):
    with open(file_path, 'r') as samplesheet:
        reader = csv.reader(samplesheet, delimiter='\t')
        for n, row in enumerate(reader):
            if n == 0:
                sample_fields = row
                continue
            yield dict(zip(sample_fields, row))


@DryPipe.python_call()
def digest_sample_sheets(samplesheet_path, rs_sample_db):
    studies_list = []
    experiments_list = []

    # load list including ids
    # insert to db

    print(f"reading samplesheets {samplesheet_path}")
    study_id_gen = 1
    exp_id_gen = 1

    # pre_exist_list = {}
    for study in parse_samplesheet_rows(samplesheet_path):
        # study["id"] = study_id_gen
        # studies_list.append(study)

    # for sample_sheet in glob.glob(opj(samplesheet_path, "*.tsv")):
    #     study = parse_samplesheet_header(sample_sheet)

        # check if already in study list
        s = {}
        for ls in studies_list:
            if ls['study_name'] == study['Study_accession'] and ls['specie'] == study['Species']:
                s = ls

        if len(s) == 0:
            s["id"] = study_id_gen
            s['study_name'] = study['Study_accession']
            s['url'] = study['Project_link']
            s['citation'] = study['PMID']
            s['specie'] = study['Species']
            studies_list.append(s)
            study_id_gen += 1


        exp_list = study['Sample_accession'].split("; ")
        for exp in exp_list:
            # print(f"{exp}")
            if exp == "":
                continue
            e = {
                "id": exp_id_gen,
                "study_id": s["id"],
                "accession": exp,
                "sample_type": study['Biological_type'],
                "treatment_type": study['Treatment_type'],
                "drug": study['Drug'],
                "specie": study['Species']
            }
            experiments_list.append(e)
            exp_id_gen += 1



    print(f"Will insert {len(studies_list)} studies and {len(experiments_list)} experiments")

    def study_tuples_to_insert():
        for study in studies_list:
            yield study["id"], study['study_name'], study['url'], study['citation'], study['specie']

    def experiment_tuples_to_insert():
        for exp in experiments_list:
            yield exp['id'], exp['study_id'], exp['accession'], exp['sample_type'], exp['treatment_type'], exp['drug'], exp["specie"]

    q_insert_studies = """
        insert into studies (id, study_name, url, citation, specie)
        values (?, ?, ?, ?, ?)
    """

    q_insert_experiment = """
        insert into experiments
            (id, study_id, accession, sample_type, treatment_type, drug, specie)
        values (?, ?, ?, ?, ?, ?, ?)
    """

    with SqliteHelper(rs_sample_db, delete_if_exists=True) as db:

        print("creating sqlitedb")
        db.invoke_script(opj(
            os.path.dirname(__file__),
            "rs-schema-studies-meta-data.sql"
        ), verbose=True)

        print("inserting studies")
        studies = list(study_tuples_to_insert())
        db.executemany(q_insert_studies, studies)

        print("inserting experiments")
        experiments = list(experiment_tuples_to_insert())
        db.executemany(q_insert_experiment, experiments)

        db.commit()
        db.vacuum()

        print("done")

    return {
        "studies_count": len(studies),
        "experiment_count": len(experiments)
    }


def insert_price_data(pg_db, res_db, study, exp_list, ann_type, result_orfs, price_data_id):
    price_data_list = []
    sample_data_list = []
    orf_list = []

    print(f"Parsing price report {result_orfs}")
    for p_data in price_parser.parse(result_orfs):

        # if (price_data_id % 10000) == 0:
        #     print(f"# parsed line {price_data_id}")

        if len(study['experiments']) == 1:
            x = p_data.sample_readcount[0][0]
            p_data.sample_readcount[0][0] = study['experiments'][0]

        if p_data.nt_orf_len < 90:
            continue

        price_data_id += 1

        # digest(:location_chr || ':' || :location_strand || ':' || (:segments)::text, 'sha256'),
        segs = json.dumps(p_data.segments, separators=(',', ':'))
        coord_str = f"{p_data.chr}:{p_data.strand}:{segs}".encode("utf-8")
        coord_hash = hashlib.sha256(coord_str).hexdigest()

        price_data_list.append({
            "r_price_data_id": price_data_id,
            "study_id": study['id'],
            "annotation_source": ann_type,
            "price_gene": json.dumps(p_data.gene, separators=(',', ':')),
            "price_id": p_data.id,
            "location": p_data.location,
            "candidat_location": p_data.candidate_location,
            "location_chr": p_data.chr,
            "location_strand": p_data.strand,
            "segments": segs,
            "codon": p_data.codon,
            "type": p_data.type,
            "start_score": p_data.start,
            "range_score": p_data.range,
            "pvalue": p_data.pvalue,
            "total_value": p_data.total_readcount,
            "coord_hash": coord_hash,
            "transcript_id": p_data.transcript_id
        })

        # exact_match_tts = get_matching_tts(pg_db, coord_hash, p_data.transcript_id)
        match_tts = get_matching_tts(pg_db, p_data)
        for mt in match_tts:
            orf_list.append({
                "r_price_data_id": price_data_id,
                "transcript_translation_id": mt['id'],
                "annotation_source": mt['ann_source'],
                "protein_seq_id": mt['pseq_id'],
                "percent": mt['p']
            })

        for sr in p_data.sample_readcount:
            e = exp_list[sr[0]]
            sample_data_list.append({
                "r_price_data_id": price_data_id,
                "experiments_id": e['id'],
                "value": sr[1]
            })

    def price_data_tuples_to_insert():
        for pd in price_data_list:
            yield \
                pd["r_price_data_id"], \
                    pd["study_id"], \
                    pd["annotation_source"], \
                    pd["price_gene"], \
                    pd["price_id"], \
                    pd["location"], \
                    pd["candidat_location"], \
                    pd["location_chr"], \
                    pd["location_strand"], \
                    pd["segments"], \
                    pd["codon"], \
                    pd["type"], \
                    pd["start_score"], \
                    pd["range_score"], \
                    pd["pvalue"], \
                    pd["total_value"], \
                    pd["coord_hash"], \
                    pd["transcript_id"]

    def sample_data_tuples_to_insert():
        for sd in sample_data_list:
            yield sd['r_price_data_id'], sd['experiments_id'], sd['value']

    def tt_tuples_to_insert():
        for o in orf_list:
            yield o['r_price_data_id'], o['transcript_translation_id'], \
                o['annotation_source'], o['protein_seq_id'], o['percent']

    price_data_q = """
        INSERT INTO r_price_data (
          r_price_data_id,
          study_id,
          annotation_source,
          price_gene,
          price_id,
          location,
          candidat_location,
          location_chr,
          location_strand,
          segments,
          codon,
          type,
          start_score,
          range_score,
          pvalue,
          total_value,
          coord_hash,
          transcript_id
        )
        VALUES (
          ?, --:r_price_data_id,
          ?, --:study_id,
          ?, --:annotation_source,
          ?, --:price_gene,
          ?, --:price_id,
          ?, --:location,
          ?, --:candidat_location,
          ?, --:location_chr,
          ?, --:location_strand,
          ?, --:segments,
          ?, --:codon,
          ?, --:type,
          ?, --:start_score,
          ?, --:range_score,
          ?, --:pvalue,
          ?, --:total_value,
          ?, --digest(:location_chr || ':' || :location_strand || ':' || (:segments)::text, 'sha256'),
          ?  --:transcript_id
        )
    """.format()

    price_sample_q = """
        INSERT INTO r_price_sample_data (
          r_price_data_id,
          experiments_id,
          value
        )
        VALUES (?,?,?)
    """.format()

    tt_q = """
        INSERT INTO r_price_detected_tt (
          r_price_data_id,
          transcript_translation_id,
          annotation_source,
          protein_seq_id,
          percent
        )
        VALUES (?,?,?,?,?)
    """.format()

    print(f"inserting price data: {len(price_data_list)}")
    all_pd = list(price_data_tuples_to_insert())
    res_db.executemany(price_data_q, all_pd)

    print(f"inserting sample data: {len(sample_data_list)}")
    all_sd = list(sample_data_tuples_to_insert())
    res_db.executemany(price_sample_q, all_sd)

    print(f"inserting detected tt data: {len(orf_list)}")
    all_tt = list(tt_tuples_to_insert())
    res_db.executemany(tt_q, all_tt)

    res_db.commit()
    res_db.vacuum()

    print(f"done")

    return price_data_id


def get_matching_tts(pg_db, p_data):
    q = """
        select
            transcript_translation_id,
            annotation_source,
            protein_seq_id,
            segments
        from transcript_translation
        where
            transcript_id = :tid
            and location_chr = :chr
            and strand = :strand
    """

    def peek(it):
        try:
            return next(it)
        except StopIteration:
            return None

    price_tt_match_regex = re.compile("m*p?$")

    tts = pg_db.execute(q, {
        "tid": p_data.transcript_id,
        "chr": p_data.chr,
        "strand": p_data.strand
    }).fetchall()

    match_portion_dna_len = \
        sum([s[1] - s[0] for s in p_data.segments])

    def matching_tts():
        for tt in tts:
            tt_id = tt[0]
            ann_source = tt[1]
            pseq_id = tt[2]
            tt_segments = json.loads(tt[3])
            # price_segments = p_data.segments

            # tt_seg = json.loads(tt_segments)
            # for s, e in tt_seg:
            #     print(f"{s}")

            tt_dna_length = \
                sum([s[1] - s[0] for s in tt_segments])

            def seg_match():

                price_segments_it = iter(reversed(p_data.segments))
                tt_segments_it = iter(reversed(tt_segments))

                if match_portion_dna_len > tt_dna_length:
                    return

                while True:

                    pr = peek(price_segments_it)
                    tt = peek(tt_segments_it)

                    if pr is None or tt is None:
                        yield None, pr, tt
                        break
                    elif list(pr) == tt:
                        yield 'm', pr, tt
                    else:
                        if p_data.strand == 1:
                            if pr[1] == tt[1]:
                                yield 'p', pr, tt
                                break
                        elif pr[0] == tt[0]:
                            yield 'p', pr, tt
                            break
                        else:
                            yield None, pr, tt

            def match_sig_func():
                for match, _, _ in seg_match():
                    if match is None:
                        break
                    yield match

            match_sig = "".join(list(match_sig_func()))

            match_result = price_tt_match_regex.match(match_sig)

            if match_result is not None and match_sig != "" and match_result.group() == match_sig:

                pct_match = int(round(100 * match_portion_dna_len / tt_dna_length))

                # print("=========================================")
                # print("tt:\t{0}".format(tt_segments))
                # print("pr:\t{0}".format(p_data.segments))
                # for match, pr, _tt in seg_match():
                #     print("{0}\t{1}\t{2}\t{3}".format(match, pr, _tt, p_data.strand))
                #
                # print("{0},{1} --> {2}".format(match_result.span(), match_result.group(), match_sig))

                yield {
                    "id": tt_id,
                    "ann_source": ann_source,
                    "pseq_id": pseq_id,
                    "p": pct_match
                }

    m_tts = list(matching_tts())
    # print("match: {0}".format(m_tts))

    # tts_high_coverage_matches = [
    #     m["id"] for m in m_tts if m["p"] >= 70
    # ]

    return m_tts

    # if len(m_tts) > 0:
    #
    #     print("match: {0}".format(m_tts))
    #
    #     tts_high_coverage_matches = [
    #         m["id"] for m in m_tts if m["p"] >= 70
    #     ]
    #
    #     return {
    #         "tt_ids_partial": m_tts,
    #         "tt_high_coverage_partials": tts_high_coverage_matches
    #     }
    #
    # session.commit()
    #
    # print("{0} r_price_date rows updated with partial TT matches".format(partial_match_count))


# def get_matching_tts(pg_db, coord_hash, transcript_id):
#     q = """
#         select
#             transcript_translation_id
#         from transcript_translation
#         where
#             coord_hash = :coord
#             and transcript_id = :tid
#     """
#
#     # tts = pg_db.execute(q, {"coord": f"\\x{coord_hash}", "tid": transcript_id}).fetchall()
#
#     # if(len(tts) > 1):
#     #     print(f"WARNING: more then 1 tt retrived with coord_hash {coord_hash} and transcript_id {transcript_id}")
#     # elif(len(tts) == 1):
#     #     x = tts[0][0]
#     #     return x
#     # else:
#     #     return None
#     tts = [
#         s[0] for s in pg_db.execute(q, {"coord": coord_hash, "tid": transcript_id}).fetchall()
#     ]
#
#     # if (len(tts) == 0):
#     #     return None
#     # else:
#     #     return tts
#     return tts


@DryPipe.python_call()
def gen_resultdb(sample_db_path, pg_db_path, specie, result_db, __pipeline_instance_dir):
    print(f"generate result db for {specie}")

    # get all studies
    s = get_studies(sample_db_path, specie)

    def convert_study(lst):
        res_dict = {}
        for i in lst:
            res_dict[i['study_name']] = i
        return res_dict

    ns = convert_study(s)

    e = get_experiments(sample_db_path, specie)

    def convert_experiment(lst):
        res_dict = {}
        for i in lst:
            res_dict[i['accession']] = i
        return res_dict

    ne = convert_experiment(e)

    # create riboseq results db
    with SqliteHelper(pg_db_path, delete_if_exists=False) as pg_db:
        with SqliteHelper(result_db, delete_if_exists=True) as res_db:
            print("creating result sqlitedb")
            res_db.invoke_script(opj(
                os.path.dirname(__file__),
                "rs-schema-results.sql"
            ), verbose=True)

            res_db.commit()

            # get all result files for species
            list_f = glob.glob(f"{__pipeline_instance_dir}/output/rs_run_price.{specie}.*/price_fdr_1per/FDR_ORF.tsv")
            price_data_id = 0

            for f in list_f:
                p = re.compile(
                    f"{__pipeline_instance_dir}/output/rs_run_price\.{specie}\.(.*)\.(.*)/price_fdr_1per/FDR_ORF.tsv")
                m = p.match(f)
                ann_type = m.group(1)
                sid = m.group(2)
                print("##########################################################################")
                print(f"inserting results from price study {sid} and annotation source {ann_type}")
                last_id = insert_price_data(pg_db, res_db, ns[sid], ne, ann_type, f, price_data_id)
                price_data_id = last_id

            # db.commit()
            # db.vacuum()

            print(f"All {specie} price reports imported")


@DryPipe.python_call()
def download_missing_fastq(rs_sample_db, fastq_dir, __scratch_dir):
    print(f"in download_missing_fastq, will laod experiements")
    dnl_count = 0

    fq_acc = [
        ac['accession'] for ac in get_experiments(rs_sample_db)
    ]

    print(f"checking fastq for all {len(fq_acc)} experiments")
    for fq in fq_acc:
        fq_path = os.path.join(fastq_dir, f"{fq}.fastq")
        if not os.path.exists(fq_path):
            print(f"{fq_path} DOESNT exists. Need to download")
            fq_tag = _download_fq(fq, __scratch_dir, fastq_dir)
            print(f"done downloading {fq_tag}")
            dnl_count += 1
        else:
            print(f"{fq_path} ALREADY exists. No need to download")

    print(f"done downloading {dnl_count} fastq")
    return {
        "download_count": dnl_count
    }

@DryPipe.python_call()
def _download_fq(q, tmp_path, out_path):
    with subprocess.Popen(
            f"esearch -db sra -query {q} | efetch -format runinfo | awk 'NR>=2' | cut -d ',' -f1 ",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=True,
            text=True
    ) as p:

        esearch_out, err_str = p.communicate()
        # print(f"esearch out = {esearch_out}")
        # print(f"esearch err = {err_str}")
        if p.returncode != 0:
            raise Exception(f"esearch failed for {q}!!!")

    runacc = esearch_out.strip().split("\n")
    print(f"downloading {runacc} (might take some time to complete)... ")

    x = " --sra-id ".join(runacc)
    with subprocess.Popen(
            f"parallel-fastq-dump --threads 4 --tmpdir {out_path} --outdir {out_path} --sra-id {x} ",
            stdout=sys.stdout,
            stderr=sys.stderr,
            shell=True,
            text=True
    ) as p:

        fqdump_out, err_str = p.communicate()
        if p.returncode != 0:
            raise Exception(f"parallel-fastq-dump fails for {x}!!!")

    # No sheel method
    # cmd=["fasterq-dump", "--mem", "30G", "--threads", "8", "--progress", "--outdir", out_path, "--temp", tmp_path] + runacc.split(" ")
    # with subprocess.Popen(
    #         cmd,
    #         stdout=sys.stdout,
    #         stderr=sys.stderr
    #         # env = {** os.environ, **{"A": "123"}}
    # ) as p:
    #     # fqdump_out, err_str = p.communicate()
    #     p.wait()
    #     if p.returncode != 0:
    #         raise Exception(f"fasterq-dump fails for {runacc} -- '{' '.join(cmd)}'!!!")

    if len(runacc) > 1:
        # concat fastq
        print(f"concatenating sra {runacc} to {q}.fastq (might take some time to complete)... ")
        with open(os.path.join(out_path, f"{q}.fastq"), "wb") as outfile:
            for r in runacc:
                with open(os.path.join(out_path, f"{r}.fastq"), "rb") as infile:
                    shutil.copyfileobj(infile, outfile)

        # cleanup scratch dir
        print(f"Cleaning up scratch dir")
        for r in runacc:
            p = os.path.join(out_path, f"{r}.fastq")
            print(f"Deleting {p}")
            try:
                os.remove(p)
            except OSError:
                pass
    else:
        # change fastq name
        shutil.move(
            os.path.join(out_path, f"{runacc[0]}.fastq"),
            os.path.join(out_path, f"{q}.fastq")
        )

    # move to fastq folder
    # fq_dnl_path = os.path.join(out_path, f"{q}.fastq")
    # dump_path = os.path.join(tmp_path, f"{q}.fastq")
    # print(f"moving {dump_path} to {out_path}")
    # shutil.move(dump_path, out_path)



    return os.path.join(out_path, f"{q}.fastq")


def get_experiments(rs_db, specie):
    print(f"reading experiments in db: {rs_db}")

    with SqliteHelper(rs_db, delete_if_exists=False) as db:
        with TimeLogger("fetch exp accessions") as _:
            if specie is not None:
                q_fetch_fq_accession = """
                    select 
                        accession,
                        specie,
                        id
                    from experiments
                    where
                        specie = :sp
                """
                dbres = db.execute(q_fetch_fq_accession, {"sp": specie}).fetchall()
            else:
                q_fetch_fq_accession = """
                    select 
                        accession,
                        specie,
                        id
                    from experiments
                """
                dbres = db.execute(q_fetch_fq_accession).fetchall()

            fq_acc = [
                {
                    "accession": ac[0],
                    "specie": ac[1],
                    "id": ac[2]
                } for ac in dbres
            ]

    print(f"found {len(fq_acc)} experiments")
    return fq_acc


def get_studies(rs_db, specie):

    print(f"get_studies sqlitedb file: {rs_db}")

    with SqliteHelper(rs_db, delete_if_exists=False) as db:
        with TimeLogger("fetching studies") as _:
            if specie is not None:
                q_fetch_studies = """
                    select
                      s.study_name,
                      s.specie,
                      group_concat(e.accession, ","),
                      s.id
                    from studies s
                    join experiments e on e.study_id=s.id
                    where
                        s.specie = :sp
                    group by s.study_name,s.specie;
                """
                dbres = db.execute(q_fetch_studies, {"sp": specie}).fetchall()
            else:
                q_fetch_studies = """
                    select
                      s.study_name,
                      s.specie,
                      group_concat(e.accession, ","),
                      s.id
                    from studies s
                    join experiments e on e.study_id=s.id            
                    group by s.study_name,s.specie;
                """
                dbres = db.execute(q_fetch_studies).fetchall()

            studies = [
                {
                    "study_name": s[0],
                    "specie": s[1],
                    "experiments": s[2].split(","),
                    "id": s[3]
                } for s in dbres
            ]

    print(f"study nbr: {len(studies)}")
    return studies


if __name__ == '__main__':
    # rrna_fasta="/home/jflucier/tmp/riboseq/fasta.fa"
    # t = generate_rrna_fasta.func(rrna_fasta, 234)
    # t = digest_sample_sheets.func(
    #     "/storage/localhost/projet/site-altorf/altorf/python-lib/openprot_pipeline/riboseq/samplesheets/rs_samplesheets.tsv",
    #     "/home/jflucier/tmp/riboseq/test.db"
    # )
    #
    # print(f"{t}")

    # print("---->" + easearch_runinfo("SRX1356474"))

    # t = download_missing_fastq.func(
    #     "/home/jflucier/tmp/riboseq/test.db",
    #     "/home/jflucier/tmp/riboseq",
    #     "/home/jflucier/tmp/riboseq/tmp"
    # )

    # accs = [
    #     #"ERX609891",
    #     #"ERX609892",
    #     #"ERX609893",
    #     #"ERX609894",
    #     #"ERX609895",
    #     #"ERX609896",
    #     #"ERX609897",
    #     #"ERX609898",
    #     #"ERX609899",
    #     #"ERX609900",
    #     #"ERX609901",
    #     #"ERX609902",
    #     #"ERX609903",
    #     #"ERX609904",
    #     #"ERX609905",
    #     #"ERX609906",
    #     #"ERX609907",
    #     #"ERX609908",
    #     #"ERX609909",
    #     #"ERX609910",
    #     #"ERX609911",
    #     #"ERX609912",
    #     #"ERX609913",
    #     #"ERX609914",
    #     #"ERX609915",
    #     #"ERX609916",
    #     #"ERX609917",
    #     #"ERX609918",
    #     #"ERX609919",
    #     #"ERX609920",
    #     #"ERX609921",
    #     #"ERX609922",
    #     #"ERX609923",
    #     #"ERX609924",
    #     #"ERX609925",
    #     #"GSM1632594",
    #     #"GSM1632595",
    #     #"GSM1632598",
    #     #"GSM1632599",
    #     "GSM1487101"
    # ]

    # for f in accs:
    #     print(f"running: {f}")
    #     _download_fq.func(
    #         f,
    #         "/home/jflucier/tmp/fastq",
    #         "/home/jflucier/tmp/fastq"
    #     )

    #sample_db_path, pg_db_path, specie, result_db, __pipeline_instance_dir
    t = gen_resultdb.func(
        "/storage/Documents/service/externe/roucou/analysis/openprot_2.0/riboseq/rs/output/rs_digest-samplesheets/rs-samples-metadata.sqlite",
        "/storage/Documents/service/externe/roucou/analysis/openprot_2.0/riboseq/rs/output/pg_gen-g-t-tt-db.HS/genes-transcripts-transcript-translations-HS.db",
        "HS",
        "/storage/Documents/service/externe/roucou/analysis/openprot_2.0/riboseq/rs/output/rs_price_results.HS/rs-results.sqlite",
        "/storage/Documents/service/externe/roucou/analysis/openprot_2.0/riboseq/rs"
    )
