import csv
import glob
import itertools
import os.path
import textwrap
from dry_pipe import DryPipe

from openprot_pipelines import SPECIES_ID_BY_SN
from openprot_pipelines.fasta_utils import split_table_for_fasta
from openprot_pipelines.utils import batch_iterator, sqlite_insert_into, TimeLogger, \
    SqliteHelper, Counter, LocalizedFile

PARALOG_DB_NO_ROWID = """
create table paralogs (
qseqid              integer,
sseqid              integer,
pident              real,
length              integer,
mismatch            integer,
gapopen             integer,
qstart              integer,
qend                integer,
sstart              integer,
send                integer,
evalue              real,
bitscore            real,
qcovs               real,
qlen                integer,
slen                integer,
PRIMARY KEY (qseqid, sseqid)
) without rowid
"""

PARALOG_DB_MINI_LINENO = """
create table paralogs (
qseqid              integer,
sseqid              integer,
line                integer
PRIMARY KEY (qseqid, sseqid)
) without rowid
"""

BLAST_COLS = """
qseqid              integer,
sseqid              integer,
pident              real,
length              integer,
mismatch            integer,
gapopen             integer,
qstart              integer,
qend                integer,
sstart              integer,
send                integer,
evalue              real,
bitscore            real,
qcovs               real,
qlen                integer,
slen                integer
"""

CREATE_PARALOGS_DB = f"""
create table paralogs (
{BLAST_COLS},              
is_isoform          integer                       
)
"""

CREATE_ORTHOLOGS_DB = f"""
create table orthologs (
subject_species_id integer,
{BLAST_COLS},        
keep                integer                   
)
"""

QSEQID=0
SSEQID=1
BITSCORE=11
QCOV=12

verbose_level = 1
is_debug = True
def _write_row(row, writer):
    writer.write("\t".join([str(c) for c in row]))
    writer.write("\n")


row_parser = [
    int,
    int,
    float,
    int,
    int,
    int,
    int,
    int,
    int,
    int,
    float,
    float,
    float,
    int,
    int
]

def _parse_blast_row(row):
    for i in range(0, len(row)):
        row[i] = row_parser[i](row[i])
    return row


def _read_best_hits(blast_outs, quiet=False, expected_candidates_dict=None):

    def filter_good_enough_blast_hits():

        total_good_rows = 0
        total_rows = 0

        for blast_out in glob.iglob(blast_outs):
            with TimeLogger(f"digest {blast_out}") as tl:
                with open(blast_out) as fh_blast_out:
                    line_number = 1
                    good_rows = 0
                    for line in fh_blast_out:

                        if not quiet:
                            tl.log_once_every("lines parsed", 1000000)

                        line_number += 1
                        row = line.strip().split("\t")

                        # qseqid, sseqid, pident, length, mismatch, gapopen, \
                        #    qstart, qend, sstart, send, evalue, bitscore, qcovhsp, qlen, slen = row

                        bitscore = float(row[BITSCORE])
                        row[BITSCORE] = bitscore
                        qcovs = float(row[QCOV])
                        row[QCOV] = qcovs

                        if qcovs >= 50 and bitscore >= 40:
                            qseqid = int(row[QSEQID])
                            sseqid = int(row[SSEQID])

                            if qseqid == sseqid:
                                raise Exception(
                                    f"assertion failed, blast should not output self hits in {blast_out}\n: "+
                                    f"{qseqid}, line {line_number} "
                                )

                            row[QSEQID] = qseqid
                            row[SSEQID] = sseqid
                            good_rows += 1
                            yield row
                total_good_rows += good_rows
                total_rows += line_number
                percent_keep = round((good_rows / line_number)*100, 2)
                print(f"  filtered {good_rows} good rows out of {line_number} ({percent_keep}%)")

        if total_rows > 0:
            percent_keep = round((total_good_rows / total_rows) * 100, 2)
            print(f"Total good rows: {total_good_rows} out of {total_rows} ({percent_keep}%)")
        else:
            print(f"Zero rows in {blast_outs}")



    multi_hit_count = 0

    with TimeLogger("build db") as _:
        for _, hits in itertools.groupby(filter_good_enough_blast_hits(), key=lambda o: (o[QSEQID], o[SSEQID])):
            hits = list(hits)
            if len(hits) == 1:
                yield hits[0]
            else:
                multi_hit_count += 1
                yield max(hits, key=lambda o: (o[QCOV], o[BITSCORE]))

    print(f"multi_hit_count (hits with same qseqid, sseqid): {multi_hit_count}")

@DryPipe.python_call()
def gen_fasta_split_tsv(prot_fasta, fasta_split_tsv, protein_count_per_chunk):
    split_table_for_fasta(prot_fasta, fasta_split_tsv, block_size=protein_count_per_chunk)


@DryPipe.python_call()
def find_paralogs_from_blast_step0(all_blast_outs, all_blasts_db, __pipeline_instance_dir):

    all_blasts_db = LocalizedFile(all_blasts_db)

    with TimeLogger("=== step 0 ===") as tl:
        with SqliteHelper(all_blasts_db.local_copy, delete_if_exists=True) as con_paralogs_db:

            #con_paralogs_db.execute(f"PRAGMA page_size = {sqlite_page_size}")

            con_paralogs_db.execute(CREATE_PARALOGS_DB)

            col_list = [
                c.split()[0]
                for c in BLAST_COLS.strip().split("\n")
            ]

            q_insert = sqlite_insert_into("paralogs", 15, col_list)

            # digest good hits
            p = os.path.join(__pipeline_instance_dir, "output", all_blast_outs)
            print(f"will digest good hits from: {p}")
            for row_batch in batch_iterator(_read_best_hits(p), 10000):

                con_paralogs_db.executemany(q_insert, [tuple(row) for row in row_batch])

                tl.log_once_every(f"batches digested", 1000)

    all_blasts_db.down()

@DryPipe.python_call()
def find_paralogs_from_blast_step1(all_blasts_db, protein_genes_tsv):
    all_blasts_db = LocalizedFile(all_blasts_db)

    all_blasts_db.up_if_absent()

    with TimeLogger("=== step 1 ===") as tl:

        with SqliteHelper(all_blasts_db) as con_paralogs_db:

            dict_prot_id_to_gene_symbols = {}

            with TimeLogger(f"load dict_prot_id_to_gene_symbols: {protein_genes_tsv}") as _:
                if os.path.exists(protein_genes_tsv) or not is_debug:
                    with open(protein_genes_tsv) as reader_protein_genes_tsv:
                        for line in reader_protein_genes_tsv.readlines():
                            try:
                                prot_id, gene_symbols, _ = line.split("\t")
                                prot_id = int(prot_id)
                                dict_prot_id_to_gene_symbols[prot_id] = {s for s in gene_symbols.split(",")}
                            except ValueError as ex:
                                print(f"failed on line: '{line}'", file=sys.stderr)
                                raise ex

            tl.log_once_every(f"loaded {len(dict_prot_id_to_gene_symbols)} entries from {protein_genes_tsv}")

            def check_is_isoform(qseqid, sseqid):
                # some uniprots have no genes
                g1 = dict_prot_id_to_gene_symbols.get(sseqid)
                if g1 is not None:
                    g2 = dict_prot_id_to_gene_symbols.get(qseqid)
                    if g2 is not None:
                        is_isoform = len(g1.intersection(g2)) > 0
                        if is_isoform:
                            return 1
                return 0

            all_blasts_qseqid_sseqid = {}

            with TimeLogger("load para dict") as tl2:
                for qseqid, sseqid, rowid in con_paralogs_db.execute("select qseqid, sseqid, ROWID from paralogs"):
                    all_blasts_qseqid_sseqid[(qseqid, sseqid)] = ParaFlag(rowid)
                    tl2.log_once_every("100M tuples created", 100000000)

            tl.log_once_every("loaded paralogs in memory dict")

            for t, para_flag in all_blasts_qseqid_sseqid.items():
                qs, ss = t
                other_para_flag = all_blasts_qseqid_sseqid.get((ss, qs))
                if other_para_flag is not None:
                    is_isoform = check_is_isoform(qs, ss)
                    para_flag.value = is_isoform
                    other_para_flag.value = is_isoform

            tl.log_once_every("flagged all paralogs")

            dict_prot_id_to_gene_symbols = None

            def rowids_to_keep():
                for para_flag in all_blasts_qseqid_sseqid.values():
                    if para_flag.value is not None:
                        yield para_flag.value, para_flag.rowid

            for para_flags in batch_iterator(rowids_to_keep(), 10000):
                con_paralogs_db.executemany(
                    "update paralogs set is_isoform = ? where rowid = ?",
                    para_flags
                )

                tl.log_once_every("updated keep in db", 10000)
    all_blasts_db.down()

@DryPipe.python_call()
def find_paralogs_from_blast_step2(all_blasts_db, paralogs_db):

    all_blasts_db = LocalizedFile(all_blasts_db)
    paralogs_db = LocalizedFile(paralogs_db)

    all_blasts_db.up_if_absent()

    with TimeLogger("=== step 2 ===") as tl:

        with SqliteHelper(all_blasts_db) as con_paralogs_db:
            con_paralogs_db.execute("delete from paralogs where is_isoform is null")

            tl.log_once_every("non paralogs deleted")
            con_paralogs_db.reopen()

            con_paralogs_db.execute(f"vacuum main into '{paralogs_db.local_copy}'")
            tl.log_once_every("vacuum done")


        with SqliteHelper(paralogs_db.local_copy) as con_paralogs_db:
            con_paralogs_db.execute("CREATE INDEX paralogs_idx ON paralogs (qseqid, sseqid)")
            tl.log_once_every("index created")

    paralogs_db.down()


class ParaFlag:

    __slots__ = ('value', 'rowid')

    def __init__(self, rowid):
        self.value = None
        self.rowid = rowid


@DryPipe.python_call()
def find_paralogs_from_blast_step2_(protein_genes_tsv, all_blasts_db, paralogs_tsv, sqlite_cache_num_pages, sqlite_page_size):

    all_blasts_db = LocalizedFile(all_blasts_db)
    all_blasts_db.up_if_absent()

    with TimeLogger("=== step 2 ===") as tl:
        with SqliteHelper(all_blasts_db) as con_paralogs_db:

            (ps,) = con_paralogs_db.execute(f"PRAGMA page_size").fetchone()
            print(f"current page size {ps}")

            #print(f"cache size in pages: {sqlite_cache_num_pages}")
            #con_paralogs_db.execute(f"PRAGMA cache_size = -{sqlite_cache_num_pages}")

            dict_prot_id_to_gene_symbols = {}

            with TimeLogger(f"load dict_prot_id_to_gene_symbols: {protein_genes_tsv}") as _:
                if os.path.exists(protein_genes_tsv) or not is_debug:
                    with open(protein_genes_tsv) as reader_protein_genes_tsv:
                        for line in reader_protein_genes_tsv.readlines():
                            try:
                                prot_id, gene_symbols, _ = line.split("\t")
                                prot_id = int(prot_id)
                                dict_prot_id_to_gene_symbols[prot_id] = {s for s in gene_symbols.split(",")}
                            except ValueError as ex:
                                print(f"failed on line: '{line}'", file=sys.stderr)
                                raise ex

            print(f"loaded {len(dict_prot_id_to_gene_symbols)} entries from {protein_genes_tsv}")

            tl.log_once_every("...")

            con_paralogs_db.execute("ATTACH DATABASE ':memory:' AS mem_db")
            con_paralogs_db.execute("CREATE TABLE mem_db.pa(qseqid integer, sseqid integer)")
            con_paralogs_db.execute("CREATE INDEX mem_db.pa_idx ON pa (qseqid, sseqid, rid)")

            con_paralogs_db.execute("insert into pa (qseqid, sseqid) select qseqid, sseqid from paralogs")

            tl.log_once_every("loaded pa in memory")

            con_paralogs_db.execute("CREATE TABLE para(r1 integer, r2 integer)")

            con_paralogs_db.execute("""
                insert into para (r1, r2)
                select p1.rowid, p2.rowid 
                from mem_db.pa p1 
                join mem_db.pa p2 on 
                    (p1.qseqid, p1.sseqid) = (p2.sseqid, p2.qseqid) 
                where p1.rowid <> p2.rowid
            """)

            tl.log_once_every(f"")

            def check_is_isoform(qseqid, sseqid):
                # some uniprots have no genes
                g1 = dict_prot_id_to_gene_symbols.get(sseqid)
                if g1 is not None:
                    g2 = dict_prot_id_to_gene_symbols.get(qseqid)
                    if g2 is not None:
                        is_isoform = len(g1.intersection(g2)) > 0
                        if is_isoform:
                            return True

            with TimeLogger("query and dump paralogs") as tl:
                paralogs_tsv = LocalizedFile(paralogs_tsv)
                with open(paralogs_tsv, "w") as _paralogs_tsv:
                    paralogs_found = 0
                    for row in con_paralogs_db.execute(q_paralogs):

                        if paralogs_found == 0:
                            tl.log_once_every("first row returned")

                        paralogs_found += 1
                        is_isoform = check_is_isoform(row[0], row[1])
                        is_isoform = "1" if is_isoform else "0"

                        _paralogs_tsv.write("\t".join(map(str, row[:15])))
                        _paralogs_tsv.write(f"\t{is_isoform}")
                        _paralogs_tsv.write("\n")

                        _paralogs_tsv.write("\t".join(map(str, row[15:])))
                        _paralogs_tsv.write(f"\t{is_isoform}")
                        _paralogs_tsv.write("\n")

                        tl.log_once_every("dumped", 1000000)

                    print(f"{paralogs_found} paralogs found")

@DryPipe.python_call()
def find_paralogs_from_blast_step3(paralogs_tsv, paralogs_db):
    paralogs_tsv = LocalizedFile(paralogs_tsv)
    paralogs_db = LocalizedFile(paralogs_db)
    with SqliteHelper(paralogs_db, delete_if_exists=True) as db:
        db.execute(CREATE_PARALOGS_DB)
        db.swallow_tsv_files("paralogs", [paralogs_tsv.local_copy])
        with TimeLogger(f"create index") as _:
            db.execute("CREATE INDEX paralogs_idx ON paralogs (qseqid, sseqid)")

    paralogs_db.down()

@DryPipe.python_call()
def pre_digest_ortholog_candidates(sn, blast_out_against_others, ortholog_candidates, __pipeline_instance_dir):
    ortholog_candidates = LocalizedFile(ortholog_candidates)
    with TimeLogger(f"pre digest ortholog blast hit candidates for {sn}") as tl:

        q_insert = sqlite_insert_into("orthologs", 17)

        with SqliteHelper(ortholog_candidates, delete_if_exists=True) as db:

            db.execute(CREATE_ORTHOLOGS_DB)

            def tuples_to_insert():
                f_count = 0
                p_blast_out_against_others = os.path.join(__pipeline_instance_dir, "output", blast_out_against_others)
                for blast_out in glob.glob(p_blast_out_against_others):
                    f_count += 1
                    print(f"-->{blast_out}")
                    producing_task_key = os.path.basename(os.path.dirname(blast_out))
                    # "co_blast-orthologs.{sn}-{other_sn}-*"
                    e = producing_task_key.split(".")[1]
                    # {sn}-{other_sn}-*"
                    e_sn, e_othr_sn, e_block_num = e.split("-")
                    if sn != e_sn:
                        raise Exception(f"got {e_sn}, expected {sn}")

                    print(f"will insert hits from species {e_othr_sn}, from {blast_out}")
                    other_species_id = SPECIES_ID_BY_SN[e_othr_sn]
                    for row in _read_best_hits(blast_out):
                        row.insert(0, other_species_id)
                        row.append(None)
                        yield tuple(row)

                if f_count == 0:
                    raise Exception(f"no files matched: {p_blast_out_against_others}")

            for tuple_batch in batch_iterator(tuples_to_insert(), 10000):

                db.executemany(q_insert, tuple_batch)

                tl.log_once_every(f"batches digested", 1000)

            with TimeLogger("create index") as _:
                db.execute("create index idx_ortho on orthologs (subject_species_id, qseqid, sseqid)")

            db.commit()

            with TimeLogger(f"vacuum db") as _:
                db.vacuum()

    ortholog_candidates.down()

@DryPipe.python_call()
def validate_paralogs(paralogs_db, sn):
    paralogs_db = LocalizedFile(paralogs_db)

    expected_paralogs = os.path.join(
        os.path.dirname(__file__),
        f"qa-expected-paralogs.tsv"
    )

    def expected_hits():
        with open(expected_paralogs) as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or line == "":
                    continue
                _, sp, qseqid, sseqid = line.split("\t")
                if sp == sn:
                    yield qseqid, sseqid

    missing_hits = []
    expected_value_found = 0

    with SqliteHelper(paralogs_db.local_copy) as db:
        for qseqid, sseqid in expected_hits():
            (cnt,) = db.execute(
                "select count(*) from paralogs p where p.qseqid = ? and p.sseqid = ?",
                (qseqid, sseqid)
            )
            if cnt == 0:
                missing_hits.append(f"{qseqid, sseqid}")
            else:
                expected_value_found += 1

    if len(missing_hits) > 0:
        msg = f"Validation failed: expected blast hits {expected_paralogs} "+ \
            f"were not detected as paralogs:\n{','.join(missing_hits)}"
        raise Exception(msg)
    else:
        print(f"Validation OK, all {expected_value_found} from {expected_paralogs} hits were found in {paralogs_db}")

@DryPipe.python_call()
def filter_orthologs(sn, orthologs_db, pre_digest_glob, __pipeline_instance_dir):

    orthologs_db = LocalizedFile(orthologs_db)

    def g():
        pre_digested_dbs = os.path.join(
            __pipeline_instance_dir,
            "output",
            f"{pre_digest_glob}.*"
        )

        for task_out_dir in glob.glob(pre_digested_dbs):
            sn = task_out_dir.split(".")[1]
            d = os.path.join(task_out_dir, "ortholog-candidates.db")
            if not os.path.exists(d):
                raise Exception(f"expected {d} to exist")

            yield sn, d

    pre_digested_dbs_by_sn = {
        sn: db
        for sn, db in g()
    }

    print(f"{pre_digested_dbs_by_sn}")

    total_orthologs = Counter()

    copy_db_cmd = f"cp {pre_digested_dbs_by_sn[sn]} {orthologs_db.local_copy}"
    with TimeLogger(copy_db_cmd) as _:
        res = os.system(copy_db_cmd)
        if res != 0:
            raise Exception(f"copy failed: {copy_db_cmd}")

    with SqliteHelper(orthologs_db) as db:
        with TimeLogger(f"find orthologs for {sn}") as _:

            def search_against(other_db, other_sn):

                other_species_id = SPECIES_ID_BY_SN[other_sn]
                species_id = SPECIES_ID_BY_SN[sn]

                db.attach(other_db=other_db.local_copy)

                with TimeLogger(f"search orthologs for {sn} <- {other_sn}") as tl2:
                    q_orthologs = f"""                        
                        select p1.rowid
                        from orthologs p1
                        join other_db.orthologs p2 on                            
                            p2.subject_species_id = {species_id} and
                            (p1.qseqid, p1.sseqid) = (p2.sseqid, p2.qseqid) and
                            p1.qseqid <> p2.qseqid
                        where 
                            p1.subject_species_id = {other_species_id}                        
                    """

                    def hits():
                        for rowid, in db.execute(q_orthologs):
                            total_orthologs.c += 1
                            yield (rowid,)

                    n_hits = 0
                    for b in batch_iterator(hits(), 10000):
                        if n_hits:
                            tl2.log_once_every("first batch found")

                        db.executemany(f"update orthologs set keep = 1 where rowid = ?", list(b))
                        tl2.log_once_every("found and marked 100M orthologs", 10000)
                        n_hits += 1

                    if n_hits == 0:
                        print(f"warning, query returned nothing: \n {q_orthologs}")

                    db.reopen()

            for other_sn, other_db in pre_digested_dbs_by_sn.items():
                if other_sn != sn:
                    other_db = LocalizedFile(other_db)
                    other_db.up()
                    search_against(other_db, other_sn)
                    os.remove(other_db.local_copy)

            db.commit()
            db.execute("delete from orthologs where keep is null")
            db.commit()

        with TimeLogger(f"vacuum db, and create index") as _:
            db.vacuum()
            db.execute("CREATE INDEX idx_ortho2 on orthologs (qseqid, sseqid)")

        print(f"species {sn} has {total_orthologs.c} orthologs")

    orthologs_db.down()


expected_otrhologs = os.path.join(
    os.path.dirname(__file__),
    f"qa-expected-orthologs.tsv"
)

def _expected_hits(sn):

    for fe in glob.glob(expected_otrhologs):
        with open(fe) as f:
            line_number = 0
            try:
                for line in f:
                    line_number += 1
                    line = line.strip()
                    if line.startswith("#") or line == "":
                        continue

                    naming, query_sn, subject_sn, qseqid, sseqid = line.split()

                    if naming != "i":
                        raise Exception(f"only 'i' naming is currently supported, got: {naming}")

                    if query_sn == subject_sn:
                        raise Exception(f"query and subject species_sn cannot be the same")

                    if sn == query_sn:
                        other_species_sn = subject_sn
                        yield SPECIES_ID_BY_SN[other_species_sn], qseqid, sseqid, other_species_sn
                    elif sn == subject_sn:
                        other_species_sn = query_sn
                        yield SPECIES_ID_BY_SN[other_species_sn], sseqid, qseqid, other_species_sn

            except Exception as ex:
                print(f"error parsing {fe} at line {line_number}, '{line}':\n{ex}", file=sys.stderr)
                raise ex

@DryPipe.python_call()
def validate_orthologs(sn, orthologs_db):

    missing_hits_count = 0
    expected_value_found = 0

    orthologs_db = LocalizedFile(orthologs_db)
    orthologs_db.up_if_absent()

    orthologs_in_validation_set = 0

    with SqliteHelper(orthologs_db.local_copy) as db:
        for other_species_id, qseqid, sseqid, other_species_sn in _expected_hits(sn):
            orthologs_in_validation_set += 1
            (cnt,) = db.execute(
                """select count(*) 
                   from orthologs p 
                   where (p.qseqid = ? and p.sseqid = ?) and p.subject_species_id = ?""",
                (qseqid, sseqid, other_species_id)
            ).fetchone()
            msg = f"{qseqid}, {sseqid} {sn}<->{other_species_sn}"
            if cnt == 0:
                print(f"missing hit {msg}", file=sys.stderr)
                missing_hits_count += 1
            elif cnt == 1:
                print(msg)
                expected_value_found += 1
            else:
                print(f"DUPLICATES found: {msg}", file=sys.stderr)

    if orthologs_in_validation_set == 0:
        print(f"Warning, validation species {sn} has 0 orthologs in validation set {expected_otrhologs}")
    elif missing_hits_count > 0:
        msg = f"Validation failed: {missing_hits_count} expected blast hits " + \
            f"were not detected as orthologs:\n in {orthologs_db}"
        raise Exception(msg)
    else:
        print(f"Validation OK, all {expected_value_found} from qa-expected-orthologs.tsv hits were found in {orthologs_db}")


def read_oma_and_translate_accessions_to_protein_seq_ids(db1, db2, oma_file):

    def extract_oma_test_data():
        with open(oma_file) as f:
            for line in f:
                line = line.strip()
                row = line.split("\t")
                if row[2] != "1:1":
                    continue

                qseq_ac_s1 = row[0]
                qseq_ac_s2 = row[1]
                yield qseq_ac_s1, qseq_ac_s2

    with SqliteHelper(db1) as db_1:
        with SqliteHelper(db2) as db_2:

            q = "select t.protein_seq_id from transcript_translation t where t.accession = ?"

            for s1_ac, s2_ac in extract_oma_test_data():
                for s1_id, in db_1.execute(q, (s1_ac,)).fetchall():
                    for s2_id, in db_2.execute(q, (s2_ac,)).fetchall():
                        yield s1_id, s2_id, s1_ac, s2_ac
                        break
                    break


def expected_hs_paralog_hits(hs_g_t_tt_db):
    expected_paralogs = os.path.join(os.path.dirname(__file__), "qa-expected-paralogs-HS.tsv")
    with open(expected_paralogs) as _expected_paralogs:
        with SqliteHelper(hs_g_t_tt_db) as db:
            for line in expected_paralogs:
                if line.startswith("#"):
                    continue
                _, id_score, qseq_acc, sseq_acc, _, _ = line.strip().split("\t")

                q = "select t.protein_seq_id from transcript_translation t where t.accession = ?"

                for qseqid, in db.execute(q, (qseq_acc,)).fetchall():
                    for sseqid, in db.execute(q, (sseq_acc,)).fetchall():
                        yield qseqid, sseqid, qseq_acc, sseq_acc
                        break
                    break


@DryPipe.python_call()
def validate_paralogs_hs(para_hs_db, hs_g_t_tt_db, validation_db, report_md):

    create_expected_paralogs_hs = """
        create table expected_paralogs_hs (
          qseqid integer,
          sseqid integer,
          qseq_accession text,
          sseq_accession text                   
        )    
    """

    with SqliteHelper(validation_db, delete_if_exists=True) as db:

        db.invoke_script(create_expected_paralogs_hs)

        for b in batch_iterator(expected_hs_paralog_hits(hs_g_t_tt_db), 100):
            db.executemany(
                "insert into expected_paralogs_hs (qseqid, sseqid, qseq_accession, sseq_accession) values (?,?,?,?)",
                b
            )

        db.attach(para_hs_db=para_hs_db)

        db.execute("""
            create table expected_paralogs_found as
            select e.qseqid, e.sseqid 
            from expected_paralogs_hs e
            where (e.qseqid, e.sseqid) in (
                select p.qseqid, p.sseqid from para_hs_db.paralogs p 
            )            
        """)

        db.execute("""
            create table expected_paralogs_not_found as
            select e.qseqid, e.sseqid 
            from expected_paralogs_hs e
            where (e.qseqid, e.sseqid) not in (
                select p.qseqid, p.sseqid from para_hs_db.paralogs p 
            )            
        """)



@DryPipe.python_call()
def validate_orthologs_ce_sc(
    report_md, validation_db, ortho_sc, ortho_ce, sc_g_t_tt_db, ce_g_t_tt_db, __pipeline_instance_dir
):

    create_oma_orthologs_ce_sc = """
        create table oma_orthologs_ce_sc (
          qseqid integer,
          sseqid integer,
          qseq_accession text,
          sseq_accession text                   
        )    
    """

    def create_reject_bast_rows(sn1, sn2):
        return f"""
        create table blast_rows_oma_hits_not_identified_as_orthologs_{sn1}_{sn2} (
            {BLAST_COLS}                           
        )
        """

    oma_file = os.path.join(os.path.dirname(__file__), "omabrowser-CE-SC.tsv")

    with SqliteHelper(validation_db, delete_if_exists=True) as _validation_db:

        _validation_db.execute(create_oma_orthologs_ce_sc)

        _validation_db.execute(create_reject_bast_rows("ce", "sc"))
        _validation_db.execute(create_reject_bast_rows("sc", "ce"))

        for rows in batch_iterator(
            read_oma_and_translate_accessions_to_protein_seq_ids(ce_g_t_tt_db, sc_g_t_tt_db, oma_file), 1000
        ):
            _validation_db.executemany(
                "insert into oma_orthologs_ce_sc (qseqid, sseqid, qseq_accession, sseq_accession) values (?,?,?,?)",
                list(rows)
            )

        _validation_db.attach(db_ce=ortho_ce, db_sc=ortho_sc)

        _validation_db.execute("create table orthologs_ce as select * from db_ce.orthologs")
        _validation_db.execute("create table orthologs_sc as select * from db_sc.orthologs")

        _validation_db.execute("""
            create table orthologs_in_oma_identified_as_orthologs as
            select e.*
            from oma_orthologs_ce_sc e
            where (e.qseqid, e.sseqid) in (select e.qseqid, e.sseqid from orthologs_ce e)        
        """)

        _validation_db.execute("""
            create table orthologs_in_oma_not_identified_as_orthologs as
            select e.*
            from oma_orthologs_ce_sc e
            where (e.qseqid, e.sseqid) not in (select e.qseqid, e.sseqid from orthologs_ce e)        
        """)

        qseqid_sseqid_not_identified = {
            (qseqid, sseqid)
            for qseqid, sseqid in _validation_db.execute(
                "select o.qseqid, o.sseqid from orthologs_in_oma_not_identified_as_orthologs o"
            )
        }

        def read_blast_rows(sn, yield_func):
            p_blast_out_against_others = os.path.join(
                __pipeline_instance_dir, "output", f"co_blast-orthologs.{sn}-*-*/blast-out.tsv"
            )
            for blast_out in glob.iglob(p_blast_out_against_others):
                with open(blast_out) as fh_blast_out:
                    for line in fh_blast_out:
                        row = line.strip().split("\t")
                        qseqid = int(row[0])
                        sseqid = int(row[1])
                        if yield_func(qseqid, sseqid):
                            yield tuple(row)

        insert_ce_sc = sqlite_insert_into("blast_rows_oma_hits_not_identified_as_orthologs_ce_sc", 15)
        insert_sc_ce = sqlite_insert_into("blast_rows_oma_hits_not_identified_as_orthologs_sc_ce", 15)

        def is_rejected_ce_sc(qseqid, sseqid):
            return (qseqid, sseqid) in qseqid_sseqid_not_identified

        def is_rejected_sc_ce(qseqid, sseqid):
            return (sseqid, qseqid) in qseqid_sseqid_not_identified

        for b in batch_iterator(read_blast_rows("CE", is_rejected_ce_sc), 1000):
            _validation_db.executemany(insert_ce_sc, list(b))

        for b in batch_iterator(read_blast_rows("SC", is_rejected_sc_ce), 1000):
            _validation_db.executemany(insert_sc_ce, list(b))


        _validation_db.execute("""
            create table reasons_not_identified as
            select
                oocs.qseq_accession, oocs.sseq_accession,
                iif(
                    b_ce.bitscore is null,
                    'not in blast',
                    iif(b_ce.qcovs >= 50 and b_ce.bitscore >= 40, '?', 'cutoffs not met')
                ) reason,
                n.qseqid, n.sseqid,
                b_ce.bitscore, b_ce.qcovs
            from orthologs_in_oma_not_identified_as_orthologs n
            join oma_orthologs_ce_sc oocs on n.qseqid = oocs.qseqid and n.sseqid = oocs.sseqid
            left outer join blast_rows_oma_hits_not_identified_as_orthologs_ce_sc b_ce
                on n.qseqid = b_ce.qseqid and n.sseqid = b_ce.sseqid        
        """)

        _validation_db.execute("""    
            create table reason_not_identified_remaining as
            select
                t.qseq_accession, t.sseq_accession, s.bitscore, s.qcovs,
                iif(
                    s.qcovs is null,
                    'not in blast sc->ce',
                    iif(s.qcovs >= 50 and s.bitscore >= 40, '?', 'cutof not met, other side')
                ) as reason
            from reasons_not_identified t
            left outer join blast_rows_oma_hits_not_identified_as_orthologs_sc_ce s
                on t.qseqid = s.sseqid and t.sseqid =  s.qseqid
            where t.reason = '?'        
        """)

        _validation_db.commit()
        _validation_db.vacuum()

        (n_orthologs,) = _validation_db.execute("select count(*) from orthologs_ce")
        (n_identified,) = _validation_db.execute(
            "select count(*) from orthologs_in_oma_identified_as_orthologs").fetchone()
        (n_not_identified,) = _validation_db.execute(
            "select count(*) from orthologs_in_oma_not_identified_as_orthologs").fetchone()

        with open(report_md, "w") as report:

            report.write(textwrap.dedent(f"""
            # Validation report for SC<->CE orthologs 
            
            ### tables in validation db ({validation_db}):
             
            ##### oma_orthologs_ce_sc 
            
            the dataset we want to compare against
            orthologs downloaded from https://omabrowser.org/
            
            ##### orthologs_ce, orthologs_sc
            the orthologs we want to validate, computed in this study
            
            ##### blast_rows_oma_hits_not_identified_as_orthologs_ce_sc
            blast rows (ce->sc) that were rejected (cuttof not met), that are identified as orthologs in oma_orthologs_ce_sc

            ##### blast_rows_oma_hits_not_identified_as_orthologs_sc_ce
            blast rows (sc-ce) that were rejected (cuttof not met), that are identified as orthologs in oma_orthologs_ce_sc

            ##### reasons_not_identified, reasons_not_identified_remaining
            table with reasons for not agreeing with oma_orthologs_ce_sc
                        
            """))

            (n_oma_comparison_set,) = _validation_db.execute("select count(*) from oma_orthologs_ce_sc e")

            report.write(f"## Orthologs found: {n_orthologs}\n")

            report.write(f"## Agreement with {oma_file}:\n")

            report.write(f"{n_oma_comparison_set} orthologs in oma dataset (oma orthologs)\n")
            report.write(f"{n_identified} oma orthologs were identified as such\n")
            report.write(f"{n_not_identified} oma orthologs were NOT identified as orthologs\n")

            if n_identified > 0:
                report.write(f"{(n_not_identified/n_identified)} %\n")

            report.write(f"# reasons for the {n_not_identified} NOT identified as orthologs:\n")
            for reason, n in _validation_db.execute(
                "select r.reason, count(*) from reasons_not_identified r group by 1"
            ).fetchall():
                report.write(f"{n} : {reason}\n")

            report.write(f"# reasons for the remaining ? above, NOT identified as orthologs:\n")
            for reason, n in _validation_db.execute(
                "select r.reason, count(*) from reason_not_identified_remaining r group by 1"
            ).fetchall():
                report.write(f"{n} : {reason}\n")


def count_out(prog, f):
    with open(f) as file:
        tsvin = csv.reader(file, delimiter='\t')
        r = 0
        for row in tsvin:

            bitscore = float(row[11])
            qcovs = float(row[12])

            if qcovs >= 50 and bitscore >= 40:
                r += 1
    print(f"{prog}: {r}")


def compa(lA, lB, f1, f2):

    def d(f):
        def it_0():
            with open(f) as file:
                tsvin = csv.reader(file, delimiter='\t')
                r = 0
                for row in tsvin:

                    bitscore = float(row[11])
                    qcovs = float(row[12])

                    if qcovs >= 50 and bitscore >= 40 and row[0] != row[1]:
                        yield row

        def it():
            for _, hits in itertools.groupby(it_0(), lambda o: (o[0], o[1])):
                hits = list(hits)
                #if len(hits) > 1:
                yield max(hits, key=lambda o: (float(o[12]), float(o[11])))

        def sorted_t(row):
            t = [row[0], row[1]]
            return (t[0], t[1])

        def sorted_t_key(row):
            t = [row[0], row[1]]
            return (t[0], t[1]), row

        return set(
           sorted_t(row) for row in it_0()
        ), dict(
            sorted_t_key(row) for row in it_0()
        )

    r1, d1 = d(f1)
    r2, d2 = d(f2)

    only_in_a = sorted(list(r1 - r2))
    only_in_b = sorted(list(r2 - r1))

    print(f"hits by {lA}: {len(r1)}")
    print(f"hits by {lB}: {len(r2)}")
    print(f"only by {lA}: {len(only_in_a)}")
    print(f"only by {lB}: {len(only_in_b)}")
    print(f"intersection: {len(r2.intersection(r1))}")

    liA = itertools.islice(only_in_a, 10)
    liB = itertools.islice(only_in_b, 10)

    print(f"\n10 Hits only in {lA}")
    for a in liA:
        print("\t".join(d1[a]))

    print(f"\n10 Hits only in {lB}")
    for b in liB:
        print("\t".join(d2[b]))

def go_test():

    test_db = "/home/maxou/dev/site-altorf/tmp/para-hs.db"
    test_tsv = "/home/maxou/dev/site-altorf/altorf/sc_blast-out.tsv"
    cleaned_tsv = "/home/maxou/dev/site-altorf/altorf/cl.tsv"

    def tsv_iterator():
        yield test_tsv

    def find_paralogs(iter_test_tsv, db_file, create_table_stmt):
        find_paralogs_from_blast_step0.func(iter_test_tsv, db_file, create_table_stmt)
        find_paralogs_from_blast_step1.func(db_file)
        find_paralogs_from_blast_step2.func("", db_file)

    def find_paralogs_sc():
        def test_tsv():
            yield "/home/maxou/dev/site-altorf/altorf/sc_blast-out.tsv"
        test_db = "/home/maxou/dev/site-altorf/tmp/para-sc.db"
        find_paralogs(test_tsv, test_db)

    def find_paralogs_hs_trunc(db_file, create_t):
        with TimeLogger("PERF TEST") as _:
            def test_tsv():
                yield "/home/maxou/dev/site-altorf/altorf/hs-trunc1.tsv"
                yield "/home/maxou/dev/site-altorf/altorf/hs-trunc2.tsv"
            find_paralogs(test_tsv, db_file, create_t)

    def digest_with_python(tsv_iterator, test_db):
        find_paralogs_from_blast_step0.func(tsv_iterator, test_db)
        # 00:00:20.63

    def digest_with_import():
        with TimeLogger("digest with import") as _:
            with SqliteHelper(test_db, delete_if_exists=True) as con_paralogs_db:

                cr = f"create table paralogs ({BLAST_COLS})"
                con_paralogs_db.execute(cr)
                con_paralogs_db.swallow_tsv_files("paralogs", tsv_iterator(), verbose=True)
                con_paralogs_db.execute("alter table paralogs add column is_isoform integer")
                con_paralogs_db.execute("alter table paralogs add column keep integer")
        # 00:00:10.77

    def clean_tsv():
        def cl(s):
            if ";" in s:
                return s.split(";")[0]
            else:
                return s
        with open(test_tsv) as _in:
            with open(cleaned_tsv, "w") as _out:
                for line in _in:
                    row = line.strip().split("\t")
                    row[0] = cl(row[0])
                    row[1] = cl(row[1])
                    _out.write("\t".join(row))
                    _out.write("\n")


    #digest_with_import()
    #digest_with_python()
    #find_paralogs()
    if False:
        find_paralogs_hs_trunc(
            "/home/maxou/dev/site-altorf/tmp/para-hs-plain.db",
            CREATE_PARALOGS_DB
        )

        find_paralogs_hs_trunc(
            "/home/maxou/dev/site-altorf/tmp/para-hs-plain-no-rowid.db",
            PARALOG_DB_NO_ROWID
        )

        find_paralogs_hs_trunc(
            "/home/maxou/dev/site-altorf/tmp/para-hs-plain-mini.db",
            PARALOG_DB_MINI_LINENO
        )

    def one_blast_out():
        yield "/openprot-pipelines/prod/p-work/output/co_blast-paralogs.HS-34/blast-out.tsv"

    def all_blast_outs():
        for f in glob.glob("/openprot-pipelines/prod/p-work/output/co_blast-paralogs.HS-*/blast-out.tsv"):
            yield f

    def perf_test():

        import psutil

        process = psutil.Process(os.getpid())

        set_of_tuples = set()
        c = 1
        k = 1
        mb = 1024 ** 2
        with TimeLogger("perf test") as tl:
            for row in _read_best_hits(all_blast_outs, quiet=True):
                set_of_tuples.add((row[0], row[1]))

                if c % 1000000 == 0:
                    rss = int(process.memory_info().rss / mb)
                    t = tl.formated_time_since_last_call()
                    print(f"{k}\t{rss}\t{t}")
                    k += 1
                c += 1

    perf_test()


def test_u():
    o = '/nfs3_ib/ip32-ib/openprot-pipelines/co/output/co_pre-digest-ortholog-candidates.CE/ortholog-candidates.db'
    with SqliteHelper("/nfs3_ib/ip32-ib/openprot-pipelines/co/output/co_find-orthologs.SC/orthologs-SC.db") as db:
        db.attach(other_db=o)
        species_id = 1
        subject_species_id = 15
        q = f"""
                       update orthologs set keep = 1
                        from (  
                            select p1.rowid
                            from orthologs p1
                            join other_db.orthologs p2 on                            
                                p2.subject_species_id = {species_id} and
                                (p1.qseqid, p1.sseqid) = (p2.sseqid, p2.qseqid) and
                                p1.qseqid <> p2.qseqid
                            where 
                                p1.subject_species_id = {subject_species_id}
                        ) as q
                        where q.rowid = orthologs.rowid 
         """
        print(q)
        db.execute(q)


def find_reasons_for_missing_hits():

    dict_reason_sc_ce = {}

    "co_blast-orthologs.CE-SC-*/blast-out.tsv"

    def g(p):
        base_dir = f"/nfs3_ib/ip32-ib/openprot-pipelines/co/output"
        return os.path.join(base_dir, p)

    for other_species_id, qseqid, sseqid, other_species_sn, src_msg in _expected_hits("SC"):
        dict_reason_sc_ce[(qseqid, sseqid)] = OrthologCallDecision()

    for blast_out in glob.glob(g("co_blast-orthologs.SC-CE-*/blast-out.tsv")):
        for row in _read_best_hits(blast_out, expected_candidates_dict=dict_reason_sc_ce):
            qseqid = int(row[0])
            sseqid = int(row[1])
            reason = dict_reason_sc_ce.get((qseqid, sseqid))


if __name__ == '__main__':
    #from pympler import asizeof
    import pickle

    class ParaFlagH:

        def __init__(self, rowid):
            self.value = None
            self.rowid = rowid


    import sys

    p1 = ParaFlagH(234)
    p2 = ParaFlag(234)

    print(pickle.dumps(p1))
    print(pickle.dumps(p2))

    print(f"{sys.getsizeof(p1)}")
    print(f"{sys.getsizeof(p2)}")
