import csv
import glob
import json
import os
import shutil
import subprocess
from datetime import datetime
from itertools import islice
from pathlib import Path

import psycopg2
from psycopg2 import extras as psycopg2_extras

from openprot_pipelines.pg_utils import AltorfDbSession, AltorfDbConnection
from openprot_pipelines.bed_utils import start_end_from_segments_zero_based, block_sizes, block_starts
from altorf.formaters.gene_trees_as_gtf import generate_gtf
from dry_pipe import DryPipe

from openprot_pipelines.proteome_pipeline_seed_parser import species_by_name, annotation_tsv_rows_for_species_ensembl,\
    annotation_tsv_rows_for_species_refseq
from openprot_pipelines.utils import env_var, SqliteHelper
from openprot_pipelines.fasta_utils import split_into_fasta_sequence_lines
from openprot_pipelines.proteome_generation.call_multithreaded_db_func import update_transcript_frames_with_transeq, \
    update_kosaks, flip_ips_phase_2, create_new_transcript_translations




GENOMES_FOLDER = env_var("GENOMES_FOLDER", "/shared-genomes-folder")


def text(s):
    from sqlalchemy.sql import text
    return text(s)


def __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME):
    q = """
        select s.species_id, a.annotation_id, a.assembly_id
        from annotation a
        join assembly s on s.assembly_id = a.assembly_id
        join species s2 on s.species_id = s2.species_id
        where a.name = :a and s2.short_name = :s 
    """

    res = session.execute(q, {"s": SPECIE_SN, "a": ANNOTATION_NAME})

    if res.rowcount != 1:
        raise Exception(f"expected 1 row for {SPECIE_SN} {ANNOTATION_NAME}, got {res.rowcount}")

    for row in res:
        return row.species_id, row.annotation_id, row.assembly_id


def fetch_species_id_and_active_annotation_ids(session, species_sn):
    q = text("""
        select a.species_id, a.annotation_id
        from annotation a
        join species s on s.species_id = a.species_id
        where a.is_valid and s.short_name = :species_sn    
    """)

    res = list(session.execute(q, {"species_sn": species_sn}))

    if len(res) != 2:
        raise Exception(f"expected 2 row for {species_sn}, got {len(res)}")

    return res[0].species_id, [
        row.annotation_id for row in res
    ]


def __create_tmp_tables_for_test(annot_type, species_name):

    with AltorfDbSession() as session:

        t1 = f"tmp_{annot_type}_{species_name}_genes"
        session.execute(f"drop table if exists {t1}")
        session.execute(f"create table {t1} as select * from gene where false")
        print(f"created table {t1}")

        t2 = f"tmp_{annot_type}_{species_name}_transcripts"
        session.execute(text(f"drop table if exists {t2}"))
        session.execute(text(f"create table {t2} as select * from transcript where false"))
        print(f"created table {t2}")
        session.commit()


def _gene_tmp_insert(annot_type, species_name):
    return f"INSERT INTO tmp_{annot_type}_{species_name}_genes (gene_id, annotation_id, accession, symbol) VALUES %s"


def _transcript_tmp_insert(annot_type, species_name):
    return f"INSERT INTO tmp_{annot_type}_{species_name}_transcripts " + \
        "(gene_id,accession,type,reference_sequence_id,strand,segments,annotation_id) VALUES %s"


def _test_args_for_insert_genes_and_transcripts(annot_type, species_name, chromo_genbank_file):
    annot_type_lower = annot_type.lower()
    return {
        "args": [species_name, annot_type, "ex.txt"],
        "chromo_genbank_file": chromo_genbank_file,
        "insert_gene_q": _gene_tmp_insert(annot_type_lower, species_name),
        "insert_transcript_q": _transcript_tmp_insert(annot_type_lower, species_name),
        "init_func": lambda: __create_tmp_tables_for_test(annot_type_lower, species_name)
    }


insert_genes_and_transcripts_human_refseq_test_args = {
    "args": ["human", "RefSeq", "ex.txt"],
    "chromo_genbank_file": "NC_012920.1.gb",
    "insert_gene_q": _gene_tmp_insert("refseq", "human"),
    "insert_transcript_q": _transcript_tmp_insert("refseq", "human"),
    "init_func": lambda: __create_tmp_tables_for_test("refseq", "human")
}

insert_genes_and_transcripts_yeast_refseq_test_args = {
    "args": ["yeast", "RefSeq", "ex.txt"],
    "chromo_genbank_file": "NC_001224.1.gb",
    "insert_gene_q": _gene_tmp_insert("refseq", "yeast"),
    "insert_transcript_q": _transcript_tmp_insert("refseq", "yeast"),
    "init_func": lambda: __create_tmp_tables_for_test("refseq", "yeast")
}

insert_genes_and_transcripts_arabidopsis_thaliana_refseq_test_args = {
    "args": ["arabidopsis_thaliana", "RefSeq", "ex.txt"],
    "chromo_genbank_file": "NC_000932.1.gb",
    "insert_gene_q": _gene_tmp_insert("refseq", "arabidopsis_thaliana"),
    "insert_transcript_q": _transcript_tmp_insert("refseq", "arabidopsis_thaliana"),
    "init_func": lambda: __create_tmp_tables_for_test("refseq", "arabidopsis_thaliana")
}

insert_genes_and_transcripts_human_ensembl_test_args = _test_args_for_insert_genes_and_transcripts(
    "Ensembl",
    "human",
    "Homo_sapiens.GRCh38.106.chromosome.Y.dat"
)

insert_genes_and_transcripts_celegans_ensembl_test_args = _test_args_for_insert_genes_and_transcripts(
    "Ensembl",
    "celegans",
    "Caenorhabditis_elegans.WBcel235.115.chromosome.I.dat"
)


insert_genes_and_transcripts_sheep_refseq_test_args = _test_args_for_insert_genes_and_transcripts(
    "RefSeq",
    "sheep",
    "NC_001941.1.gb"
)

insert_genes_and_transcripts_pt_refseq_test_args = _test_args_for_insert_genes_and_transcripts(
    "RefSeq",
    "chimp",
    "NC_072416.2.gb"
)


@DryPipe.python_call(tests=[
    insert_genes_and_transcripts_yeast_refseq_test_args,
    insert_genes_and_transcripts_human_refseq_test_args,
    insert_genes_and_transcripts_arabidopsis_thaliana_refseq_test_args,
    insert_genes_and_transcripts_human_ensembl_test_args,
    insert_genes_and_transcripts_sheep_refseq_test_args,
    insert_genes_and_transcripts_pt_refseq_test_args,
    insert_genes_and_transcripts_celegans_ensembl_test_args
])
def insert_genes_and_transcripts(SPECIE_READABLE_NAME, ANNOTATION_SOURCE, exceptions, test=None):
    with AltorfDbSession() as session:

        def reference_sequence_id_for_chromo(name, assembly_id):
            return session.execute(
                "select reference_sequence_id from reference_sequence where name = :n AND assembly_id = :a",
                {"n": name, "a": assembly_id}
            ).fetchone()[0]

        def test_q(q_name):
            if test is not None:
                return test[q_name]
            return None

        insert_gene = test_q("insert_gene_q") or """
            INSERT INTO gene (gene_id, annotation_id, accession, symbol)
            VALUES %s
        """

        insert_transcript = test_q("insert_transcript_q") or """
            INSERT INTO transcript (
                gene_id,
                accession,
                type,
                reference_sequence_id,
                strand,
                segments,
                annotation_id
            ) VALUES %s 
        """

        species = species_by_name(SPECIE_READABLE_NAME)
        annot = species[ANNOTATION_SOURCE.lower()]
        annotation_name = annot["ANNOTATION_NAME"]

        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(
            session, species["SPECIE_SN"], annotation_name
        )

        if ANNOTATION_SOURCE == "Ensembl":
            genebank_chromosome_iterator = annotation_tsv_rows_for_species_ensembl(SPECIE_READABLE_NAME)
        elif ANNOTATION_SOURCE == "RefSeq":
            genebank_chromosome_iterator = annotation_tsv_rows_for_species_refseq(SPECIE_READABLE_NAME)
        else:
            raise Exception(f"unknown annotation source: {ANNOTATION_SOURCE}")

        with open(exceptions, "w") as exceptions_file:

            def log_exception_feature(msg):
                exceptions_file.write(f"{msg}\n")

            for row, gene_and_transcript_parser in genebank_chromosome_iterator:

                reference_sequence_name = row[0]
                genebank_file = row[2]

                if test is not None:
                    if not genebank_file.endswith(test["chromo_genbank_file"]):
                        continue

                to_insert = [
                    (g_args, t_args)
                    for g_args, t_args
                    in gene_and_transcript_parser(
                        genebank_file, reference_sequence_name, log_exception_feature
                    )
                ]

                reference_sequence_id = reference_sequence_id_for_chromo(reference_sequence_name, assembly_id)

                next_gene_id = session.get_multi_nextval('gene_gene_id_seq', len(to_insert))

                for g_args, t_args, in to_insert:
                    g_args["gene_id"] = next_gene_id
                    g_args["annotation_id"] = annotation_id

                    for t in t_args:
                        t["ge"] = next_gene_id
                        t["re"] = reference_sequence_id
                        t["se"] = json.dumps(t["se"])
                        t["an"] = annotation_id

                    next_gene_id += 1

                genes_to_insert = [
                    (o["gene_id"], o["annotation_id"], o["accession"], o["symbol"])
                    for o, t in to_insert
                ]
                generic_bulk_db_update(session, insert_gene, iterator=genes_to_insert, batch_size=5000)
                print(f"{len(genes_to_insert)} genes inserted")

                def iter_transcript_args():
                    for g, t in to_insert:
                        for o in t:
                            yield o["ge"], o["ac"], o["ty"], o["re"], o["st"], o["se"], o["an"]

                generic_bulk_db_update(session, insert_transcript, iterator=iter_transcript_args(), batch_size=5000)

                print(f"transcripts inserted")

        session.commit()


def get_psyco_session():
    db_user, db_pw, db_host, db_port, db_name = check_env_vars_and_get_db_args()

    return psycopg2.connect(user=db_user, password=db_pw, host=db_host, port=db_port, database=db_name)


def generic_bulk_db_update(session, sql, batch_size, tsv_file_name=None, iterator=None, row_converter=None):
    if tsv_file_name is None and iterator is None:
        raise Exception(f"need a tsv_file_name or iterator, both can't be None")

    if tsv_file_name is not None and iterator is not None:
        raise Exception(f"need a tsv_file_name OR iterator, not both")

    if tsv_file_name is not None:
        if row_converter is None:
            raise Exception("tsv_file_name needs a row_converter, from string to column type")

    psyco_conn = session.session.bind.connection.connection

    with psyco_conn.cursor() as curs:
        def args_list():
            with open(tsv_file_name) as f:
                for row in csv.reader(f, delimiter="\t"):
                    yield row

        i = iterator or args_list()

        psycopg2_extras.execute_values(curs, sql, i, page_size=batch_size)


@DryPipe.python_call()
def update_speedup_columns_phase_1(SPECIE_SN, ANNOTATION_NAME):
    with AltorfDbSession() as session:
        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)
        session.execute("select altorf_updateSpeedupColumnsPhase1(:annotation_id)", {"annotation_id": annotation_id})
        session.commit()


@DryPipe.python_call()
def transeq(SPECIE_SN, ANNOTATION_NAME, TRANSLATION_TABLE, MITO_TRANSLATION_TABLE, PT_TRANSLATION_TABLE):
    with AltorfDbSession() as session:
        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)
        update_transcript_frames_with_transeq(
            [annotation_id], TRANSLATION_TABLE, MITO_TRANSLATION_TABLE, PT_TRANSLATION_TABLE, 1
        )


@DryPipe.python_call()
def create_transcript_translations(SPECIE_SN, ANNOTATION_NAME):
    with AltorfDbSession() as session:
        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)
        create_new_transcript_translations(annotation_id, 1, 2000)


def init_test_extract_accession_mappings_from_genebanks(work_dir):
    p = Path(work_dir)
    if p.exists():
        shutil.rmtree(work_dir)
    p.mkdir()


this_dir = Path(__file__).parent

repo_root = this_dir.parent.parent.parent

def test_output_dirs(sub_dir):
    d = Path("/home/maxl/dev/altorf/env-laptop-dev", sub_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


test_extract_accession_mappings_from_genebanks_args_yeast = {
    "args": [
        test_output_dirs("test_R64-5-1").absolute(),
        "yeast",
        "RefSeq",
        f"{GENOMES_FOLDER}/yeast/R64-1-1/R64-5-1.2025-06-29",
        this_dir.parent.joinpath("annotation-files").joinpath("yeast.refseq.tsv").__str__(),
        #f"/home/maxou/dev/site-altorf/altorf/python-lib/openprot_pipeline/annotation-files/yeast.refseq.tsv",
        "R64-5-1"
    ],
    "init_func": lambda: init_test_extract_accession_mappings_from_genebanks(
        "./test_extract_accession_mappings_from_genebanks_work_dir"
    )
}

test_extract_accession_mappings_from_genebanks_args_arabidopsis_thaliana = {
    "args": [
        Path("./test_extract_accession_mappings_from_genebanks_args_arabidopsis_thaliana").absolute(),
        "arabidopsis_thaliana",
        "RefSeq",
        f"{GENOMES_FOLDER}/arabidopsis_thaliana/TAIR10/TAIR10",
        f"/home/maxou/dev/site-altorf/altorf/python-lib/openprot_pipeline/annotation-files/arabidopsis_thaliana.refseq.tsv",
        "TAIR10"
    ],
    "init_func": lambda: init_test_extract_accession_mappings_from_genebanks(
        "./test_extract_accession_mappings_from_genebanks_args_arabidopsis_thaliana"
    ),
    "single_genebank": "NC_003070.9.gb"
}

test_extract_accession_mappings_from_genebanks_args_celegans = {
    "args": [
        Path("./test_extract_accession_mappings_from_genebanks_args_celegans").absolute(),
        "celegans",
        "RefSeq",
        f"{GENOMES_FOLDER}/celegans/WBcel235.v2/WBcel235.2022-10-17",
        f"/home/maxou/dev/site-altorf/altorf/python-lib/openprot_pipeline/annotation-files/celegans.refseq.tsv",
        "WBcel235"
    ],
    "init_func": lambda: init_test_extract_accession_mappings_from_genebanks(
        "./test_extract_accession_mappings_from_genebanks_args_celegans"
    ),
    "single_genebank": "NC_003279.8.gb"
}

test_extract_accession_mappings_from_genebanks_args_ovis_aries = {
    "args": [
        Path("./test_extract_accession_mappings_from_genebanks_args_ovis_aries").absolute(),
        "sheep",
        "RefSeq",
        f"{GENOMES_FOLDER}/sheep/Oar_v3.1/Oar_v3.1.2022-10-17",
        f"/home/maxou/dev/site-altorf/altorf/python-lib/openprot_pipeline/annotation-files/sheep.refseq.tsv",
        "Oar_v3.1"
    ],
    "init_func": lambda: init_test_extract_accession_mappings_from_genebanks(
        "./test_extract_accession_mappings_from_genebanks_args_ovis_aries"
    ),
    "single_genebank": "NC_019462.1.gb"
}

test_extract_accession_mappings_from_genebanks_args_ovis_aries2 = {
    "args": [
        Path("/home/maxl/dev/OpenProt/tmp/instance-dir/pg/output/pg_insert_annot.OA-Oar_v3.0").absolute(),
        "sheep",
        "RefSeq",
        f"{GENOMES_FOLDER}/sheep/Oar_v3.0/Oar_v3.0.2024-08-27",
        f"{repo_root}/src/openprot_pipelines/annotation-files/sheep.refseq.tsv",
        "Oar_v3.0"
    ],
    "init_func": lambda: None,
    "single_genebank": "CM029819.1.gb"
}

test_extract_accession_mappings_from_genebanks_args_ovis_aries_mt = {
    "args": [
        Path("./test_extract_accession_mappings_from_genebanks_args_ovis_aries_mt").absolute(),
        "sheep",
        "RefSeq",
        f"{GENOMES_FOLDER}/sheep/Oar_v3.1/Oar_v3.1.2022-10-17",
        f"/home/maxou/dev/site-altorf/altorf/python-lib/openprot_pipeline/annotation-files/sheep.refseq.tsv",
        "Oar_v3.1"
    ],
    "init_func": lambda: init_test_extract_accession_mappings_from_genebanks(
        "./test_extract_accession_mappings_from_genebanks_args_ovis_aries_mt"
    ),
    "single_genebank": "NC_001941.1.gb"
}


test_extract_accession_mappings_from_genebanks_args_pt = {
    "args": [
        Path(repo_root, "tmp/test_extract_accession_mappings_from_genebanks_args_pt").absolute(),
        "chimp",
        "RefSeq",
        f"{GENOMES_FOLDER}/pan_troglodyte/Pan_tro_3.0/Pan_tro_3.0.2024-03-13",
        Path(repo_root,f"src/openprot_pipelines/annotation-files/sheep.refseq.tsv").absolute().__str__(),
        "Pan_tro_3.0"
    ],
    "init_func": lambda: init_test_extract_accession_mappings_from_genebanks(
        "./test_extract_accession_mappings_from_genebanks_args_pt"
    ),
    "single_genebank": "NC_072416.2.gb"
}



@DryPipe.python_call(tests=[
    test_extract_accession_mappings_from_genebanks_args_yeast,
    test_extract_accession_mappings_from_genebanks_args_arabidopsis_thaliana,
    test_extract_accession_mappings_from_genebanks_args_celegans,
    test_extract_accession_mappings_from_genebanks_args_ovis_aries,
    test_extract_accession_mappings_from_genebanks_args_ovis_aries_mt
])
def extract_accession_mappings_from_genebanks(
        __task_output_dir, SPECIE_READABLE_NAME, ANNOTATION_SOURCE, ANNOTATION_DIR, ANNOTATION_FILE, ANNOTATION_NAME, test=None
):

    from altorf.parsers.genes_and_transcripts_from_genebank import location_to_segments
    from altorf.parsers import genes_from_genbank

    if os.environ.get("RENAME_EXISTING_ANNOTATION") == "True":

        with AltorfDbSession() as session:
            row = session.execute(
                "select a.annotation_id from annotation a where a.name = :name",
                {"name": ANNOTATION_NAME}
            ).fetchone()

            if row is not None:
                (annotation_id,) = row
                new_name = f'{ANNOTATION_NAME}_{datetime.now():%Y_%m_%d__%Hh_%M_%S%z}'

                session.execute(
                    "update annotation set name = :new_name where annotation_id = :annotation_id",
                    {"new_name": new_name, "annotation_id": annotation_id}
                )
                session.commit()


    if ANNOTATION_SOURCE != "RefSeq":
        return

    # single_genbank_file_for_test = "NC_000019.10.gb"
    # single_genbank_file_for_test = "NC_012920.1.gb"
    single_genbank_file_for_test = None
    if test is not None:
        single_genbank_file_for_test = test.get("single_genebank")

    gene2acc_file = f"{__task_output_dir}/gene2acc.tsv"
    orphans_file = f"{__task_output_dir}/orhpans.tsv"

    def prot_seq_index_for_genbank_file(gb_file):
        f = os.path.basename(gb_file)
        return f"{__task_output_dir}/protsByAcc-{f}.tsv"

    print(f"will dump CDS sequences")


    missing_protein_id_exceptions = Path(__task_output_dir, "missing-protein-id-exceptions.txt")

    with open(missing_protein_id_exceptions, "w") as _exceptions_file:

        def warn_missing_protein_id(txt):
            _exceptions_file.write(f"{txt}\n")

        for row, _p in annotation_tsv_rows_for_species_refseq(SPECIE_READABLE_NAME):
            l_genebank_file = row[2]
            if single_genbank_file_for_test is not None and not l_genebank_file.endswith(single_genbank_file_for_test):
                continue
            index_file = prot_seq_index_for_genbank_file(l_genebank_file)
            print(f"will create {index_file} from\n {l_genebank_file}")
            with open(index_file, "w") as _prot_sequences_file:

                def write_row(cells):
                    _prot_sequences_file.write("\t".join(cells))
                    _prot_sequences_file.write("\n")

                for gene in genes_from_genbank.parse_all_genes_refseq(
                        SPECIE_READABLE_NAME, l_genebank_file, feature_set={"CDS"}
                ):
                    for cds in gene.cdss:
                        segments = json.dumps(list(location_to_segments(cds.location)))
                        protein_id = cds.qualifiers.get("protein_id")
                        if protein_id is not None:
                            protein_id = protein_id[0]
                        else:
                            msg = f"CDS has no protein_id {cds}, genbank file: {l_genebank_file}"
                            #raise Exception(msg)
                            warn_missing_protein_id(msg)
                            continue
                        line = [
                            protein_id,
                            segments,
                            cds.qualifiers.get("translation")[0]
                        ]
                        write_row(line)

        print("will extract accession mappings from genebank files")

        def gff_files():
            with open(ANNOTATION_FILE) as f:
                it = csv.reader(f, delimiter="\t")
                next(it)
                for row in it:
                    reference_sequence_name = row[0]
                    genbank_file = row[2]
                    genbank_file_path = os.path.join(
                        ANNOTATION_DIR,
                        genbank_file,
                    )
                    # run_bp_genbank2gff3(genbank_file_path)
                    yield genbank_file_path, reference_sequence_name

        def gff3_it():
            for genbank_file_path, reference_sequence_name in gff_files():

                if single_genbank_file_for_test is not None and not genbank_file_path.endswith(
                        single_genbank_file_for_test):
                    continue

                acc2seq_map = {}

                with open(prot_seq_index_for_genbank_file(genbank_file_path)) as _f:
                    for row in csv.reader(_f, delimiter="\t"):
                        acc, seg, seq = row
                        acc2seq_map[acc] = [seg, seq]

                gff_file = f"{genbank_file_path[0:-3]}.gff"

                print(f"will parse {gff_file}")

                with open(gff_file) as f_gff_file:
                    objects_to_preserve = {"gene", "mRNA", "CDS"}
                    line_count = 0

                    for line in f_gff_file.readlines():
                        line_count += 1
                        if line.startswith("#"):
                            continue
                        gff3_row = line.rstrip().split("\t")
                        if len(gff3_row) < 2:
                            continue
                        row_type = gff3_row[2]
                        if row_type not in objects_to_preserve:
                            continue

                        bundle = dict([
                            tuple(b.split("=")) for b in gff3_row[8].split(";")
                        ])

                        strand = gff3_row[6]

                        yield line_count, row_type, bundle, line, gff_file, acc2seq_map, reference_sequence_name, strand

        def gff3_bundle_it():
            last_gene_bundle = None
            mrna_bundles_of_gene = None
            for line_count, row_type, bundle, line, gff_file, acc2seq_map, reference_sequence_name, strand in gff3_it():
                if row_type == "gene":
                    last_gene_bundle = bundle
                    mrna_bundles_of_gene = {}
                elif row_type == "mRNA":
                    mrna_bundles_of_gene[bundle["ID"]] = bundle
                elif row_type == "CDS":
                    yield line_count, last_gene_bundle, mrna_bundles_of_gene, \
                        bundle, row_type, line, gff_file, acc2seq_map, reference_sequence_name, strand

        def write_line(outf, cells):
            outf.write("\t".join(cells))
            outf.write("\n")

        with open(gene2acc_file, "w") as out:

            line_count_in_gene2acc_file = [0]

            def write_line_in_gene2acc_file(row_2_write):
                write_line(out, row_2_write)
                line_count_in_gene2acc_file[0] += 1

            with open(orphans_file, "w") as orphans:
                last_triplet = None
                for line_count, gene_bundle, mrna_bundles_of_gene, prot_bundle, \
                        row_type, line, gff_file, acc2seq_map, reference_sequence_name, strand in gff3_bundle_it():
                    try:
                        prot_bundle_parent = prot_bundle.get("Parent")

                        if prot_bundle_parent is None:
                            write_line(orphans, [str(line_count), "no-parent", line.strip()])
                            continue

                        mrna_bundle = mrna_bundles_of_gene.get(prot_bundle_parent)

                        if mrna_bundle is None:
                            if reference_sequence_name != "MT":
                                write_line(orphans, [str(line_count), "no-mrna", line.strip()])
                                continue

                        protein_id = prot_bundle.get("protein_id")

                        if protein_id is None:
                            _exceptions_file.write(f"protein_id == None, line{line_count} \n")
                            continue

                        gene_id_raw = gene_bundle.get("ID")
                        gene_id = gene_id_raw[5:]

                        if reference_sequence_name != "MT":
                            transcript_id = mrna_bundle.get("transcript_id")
                            mrna_parent = mrna_bundle.get("Parent")
                            if gene_id_raw != mrna_parent:
                                write_line(orphans, [str(line_count), "gene_id_raw != mrna_parent", line.strip()])
                                continue
                                #raise Exception(f"mrna_bundle.get('Parent') != gene_id_raw, line: {line_count}")

                            if transcript_id is None:
                                transcript_id = prot_bundle.get("locus_tag")

                            if transcript_id is None:
                                raise Exception(f"transcript_id is None, gff_file={gff_file} line={line} bundle: {json.dumps(gene_bundle)} \n")
                        else:
                            transcript_id = prot_bundle.get("locus_tag")
                            if transcript_id is None:
                                transcript_id = gene_id

                        prot_seg_seq = acc2seq_map.get(protein_id)

                        if prot_seg_seq is None:
                            raise Exception(f"prot {protein_id} not found in gff file")

                        segments, prot_seq = prot_seg_seq

                        row_2_write = [
                            reference_sequence_name,
                            protein_id,
                            transcript_id,
                            gene_id,
                            strand,
                            segments,
                            prot_seq
                        ]

                        if last_triplet == row_2_write:
                            continue

                        write_line_in_gene2acc_file(row_2_write)

                        last_triplet = row_2_write
                    except Exception as ex:
                        raise Exception(f"parsing of {gff_file} failed at line {line_count}\n{ex}")

            if line_count_in_gene2acc_file[0] == 0:
                raise Exception(f"wrote zero lines in {gene2acc_file}")

            print(f"{line_count_in_gene2acc_file[0]} lines were written to in {gene2acc_file}")


@DryPipe.python_call()
def update_speedup_columns_phase_2(SPECIE_SN, ANNOTATION_NAME):
    with AltorfDbSession() as session:

        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)

        session.execute("select altorf_updateSpeedupColumnsPhase2(:annotation_id)", {"annotation_id": annotation_id})

        session.commit()

        print(f"altorf_updateSpeedupColumnsPhase2 {annotation_id} completed, and committed")



@DryPipe.python_call()
def recalc_localizations(SPECIE_SN, ANNOTATION_NAME):
    with AltorfDbSession() as session:
        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)
        session.execute("select altorf_recalc_localizations(:annotation_id)", {"annotation_id": annotation_id})
        session.commit()


@DryPipe.python_call()
def kozacs(SPECIE_SN, ANNOTATION_NAME):
    with AltorfDbSession() as session:
        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)
        update_kosaks(annotation_id, 1)


@DryPipe.python_call()
def prepare_annot_last_phase(SPECIE_SN, ANNOTATION_NAME):
    with AltorfDbSession() as session:

        species_id, annotation_id, assembly_id = __fetch_species_and_annotation_id(session, SPECIE_SN, ANNOTATION_NAME)

        # col validated is obsolete
        if False:
            session.execute(
                """
                    update protein_seq ps
                    set
                        validated = TRUE
                    from (
                        select tt.protein_seq_id
                        from transcript_translation tt
                        where tt.annotation_id = :annotation_id
                    ) upt_ps
                    where
                        (not protein_seq.validated) and 
                        ps.protein_seq_id=upt_ps.protein_seq_id                    
                """,
                {"annotation_id": annotation_id}
            )

        session.execute(
            """
            update transcript_translation 
            set bad_coords = true 
            where 
                altorf_hasOverlapingSegments(transcript_translation.strand, transcript_translation.segments) and 
                annotation_id = :annotation_id
            """,
            {"annotation_id": annotation_id}
        )

        session.execute(
            """
            with dupl_acc as (
            select tt.accession
              from transcript tt
              where tt.annotation_id = :annotation_id and tt.type='mRNA'
              group by tt.accession
              having count(tt.*) > 1
            )
            update transcript
              set
                  dupl_tt_ref_acc = TRUE
            from dupl_acc da
            where da.accession=transcript.accession and transcript.annotation_id = :annotation_id
            """,
            {"annotation_id": annotation_id}
        )

        session.execute("""
            delete from transcript_translation
            where transcript_id in (
              select transcript_id
              from transcript
              where dupl_tt_ref_acc = TRUE and annotation_id = :annotation_id
            )
            and type != 'reference'
            and annotation_id = :annotation_id
        """,
                        {"annotation_id": annotation_id}
                        )

        session.commit()

        print(f"insertion of annotation {annotation_id} species {species_id} asembly {assembly_id} completed.")

        return {
            "SPECIES_ID": species_id,
            "ANNOTATION_ID": annotation_id,
            "ASSEMBLY_ID": assembly_id
        }

def latest_uniprot_release_id(session, species_id):

    (latest_uniprot_release_id,) = session.execute(text(
        """SELECT max(u.uniprot_release_id) latest_uniprot_release_id
           from uniprot_accession_mapping u WHERE u.species_id = :SPECIES_ID"""),
        {"SPECIES_ID": species_id}
    ).fetchone()

    return latest_uniprot_release_id


def check_env_vars_and_get_db_args():
    db_uri = os.environ.get("SQLALCHEMY_DATABASE_URI")

    if db_uri is None:
        raise Exception(f"env var SQLALCHEMY_DATABASE_URI must be set")

    s1 = db_uri.split("//")[1]
    db_user, db_pw_host, rest = s1.split(":")
    db_pw, db_host = db_pw_host.split("@")
    db_port, db_name = rest.split("/")

    return db_user, db_pw, db_host, db_port, db_name


@DryPipe.python_call()
def gen_cryptic_and_ref_prots_for_species(
        ASSEMBLY_ID, SPECIES_ID, __task_output_dir, out_ref_ensembl, out_ref_refseq, out_ref_uniprot, all_alts,
        refseq_annotation_id, ensembl_annotation_id
):
    with AltorfDbSession() as session:

        # sanity checks:
        SPECIES_ID = int(SPECIES_ID)
        ASSEMBLY_ID = int(ASSEMBLY_ID)
        refseq_annotation_id = int(refseq_annotation_id)
        ensembl_annotation_id = int(ensembl_annotation_id)

        print(f"SPECIES_ID: {SPECIES_ID}")
        print(f"ASSEMBLY_ID: {ASSEMBLY_ID}")
        print(f"refseq_annotation_id: {refseq_annotation_id}")
        print(f"ensembl_annotation_id: {ensembl_annotation_id}")

        q_alts = f"""
            select
                protein_seq.protein_seq_id,
                protein_seq.sequence
            from protein_seq
            join transcript_translation tt on tt.protein_seq_id=protein_seq.protein_seq_id            
            where
                tt.annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id}) 
                and tt.type='cryptic'
        """

        with open(all_alts, 'w') as file_slice:
            for prot in session.execute(q_alts, {"ASSEMBLY_ID": ASSEMBLY_ID}).fetchall():
                file_slice.write(f">{prot.protein_seq_id}\n")

                for line in split_into_fasta_sequence_lines(prot.sequence):
                    file_slice.write(line)

        if file_slice is not None:
            file_slice.close()

        def q_refs_in_annotation(annotation_id):
            q = f"""
                select
                    protein_seq.protein_seq_id,
                    protein_seq.sequence
                from
                    protein_seq
                    join transcript_translation on transcript_translation.protein_seq_id=protein_seq.protein_seq_id                
                where                
                    transcript_translation.annotation_id = {annotation_id}                
                    and transcript_translation.type='reference'"""

            return session.execute(q, {"ASSEMBLY_ID": ASSEMBLY_ID})

        def gen_fasta_ref(resultset, out_fasta_file):
            c = 0
            with open(os.path.join(out_fasta_file), "w") as _f:
                for prot in resultset.fetchall():
                    c += 1
                    _f.write(f">{prot.protein_seq_id}\n")
                    for line in split_into_fasta_sequence_lines(prot.sequence):
                        _f.write(line)

            if c == 0:
                raise Exception(f"zero prots in  {out_fasta_file}")
            return c

        prot_count_ensembl = gen_fasta_ref(q_refs_in_annotation(ensembl_annotation_id), out_ref_ensembl)

        prot_count_refseq = gen_fasta_ref(q_refs_in_annotation(refseq_annotation_id), out_ref_refseq)

        _latest_uniprot_release_id = latest_uniprot_release_id(session, SPECIES_ID)

        print(f"latest_uniprot_release_id: {_latest_uniprot_release_id}")

        unip_q = """
            SELECT
                pseq.protein_seq_id,
                pseq.sequence
            FROM
                uniprot_accession_mapping m
                join protein_seq pseq on pseq.protein_seq_id=m.protein_seq_id
            where
                m.uniprot_release_id = :latest_uniprot_release_id    
        """

        prot_count_uniprot = gen_fasta_ref(
            session.execute(unip_q, {"latest_uniprot_release_id": _latest_uniprot_release_id}), out_ref_uniprot
        )

        res = {
            "latest_uniprot_release_id": _latest_uniprot_release_id,
            "prot_count_ensembl": prot_count_ensembl,
            "prot_count_refseq": prot_count_refseq,
            "prot_count_uniprot": prot_count_uniprot
        }

        print(json.dumps(res, indent=2))
        return res


@DryPipe.python_call()
def digest_alt_vs_ref_blasts(__pipeline_instance_dir, SPECIES_ID, SPECIES_SN, report,
                             refseq_annotation_id, ensembl_annotation_id):

    stats = {
        "ensembl": 0,
        "refseq": 0,
        "uniprot": 0
    }

    with AltorfDbConnection() as connection:

        def unflip():
            revert_flip_call = connection.execute(f"""
                UPDATE transcript_translation set
                     accession = initial_accession,
                     type = initial_type,
                     flip_instruction = null
                WHERE species_id = {SPECIES_ID}
                  and annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})
                  and initial_type is not null
                  and initial_accession is not null    
            """)

            if revert_flip_call.rowcount > 0:
                print(f"{revert_flip_call.rowcount} fliped TT were reverted (unflipped)")
            else:
                print(f"no TT flips reverted")

        def digest_blast(annotation_source):
            q_update_tt = f"""
                UPDATE transcript_translation
                SET
                    blast_info_{annotation_source} = %(blast_info)s
                WHERE
                    protein_seq_id = %(protein_seq_id)s
                    and annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})
                    and type = 'cryptic'                
            """

            blast_out = os.path.join(
                __pipeline_instance_dir,
                "output",
                f"pg_blast_alts_vs_refs.{SPECIES_SN}-{annotation_source}",
                "blast-out.tsv*"
            )

            def iterate_update_args():
                for blast_out_i in glob.glob(blast_out):
                    with open(blast_out_i) as _blast_out:
                        for row in csv.reader(_blast_out, delimiter="\t"):

                            # blast cols, as specified in blast_alt_vs_ref.sh:
                            # qseqid qlen sseqid slen qstart qend sstart send evalue bitscore score length pident nident mismatch
                            # 10444	49	10444	49	1	49	1	49	2.22e-31	100	249	49	100.000	49	0
                            # 7835	100	7835	100	1	100	1	100	5.36e-70	202	513	100	100.000	100	0

                            qseqid = int(row[0])
                            sseqid = int(row[2])
                            qlen = int(row[1])
                            slen = int(row[3])
                            length = int(row[11])
                            pident = float(row[12])

                            if pident == 100 and (length / slen) >= 1 and qlen > slen:
                                pass
                            elif pident == 100 and (length / slen) >= 1 and qlen == slen:
                                continue
                            elif pident >= 80 and (length / qlen) >= 0.5:
                                pass
                            else:
                                continue

                            stats[annotation_source] += 1

                            yield {
                                "protein_seq_id": qseqid,
                                "blast_info": json.dumps({
                                    "qseqid": qseqid,
                                    "sseqid": sseqid,
                                    "type": "isoform",
                                    "pident": pident,
                                    "sseq_overlap": length / slen,
                                    "qseq_overlap": length / qlen,
                                    "qlen": qlen,
                                    "slen": slen,
                                    "length": length
                                })
                            }

                if stats[annotation_source] == 0:
                    raise Exception(f"empty blast digest: {blast_out}")

            def iterate_update_args_batches():
                iterator = iter(iterate_update_args())
                while batch := list(islice(iterator, 4000)):
                    yield batch

            with connection.pg_cursor() as cursor:
                for b in iterate_update_args_batches():
                    cursor.executemany(q_update_tt, b)

        digest_blast("ensembl")
        digest_blast("refseq")
        digest_blast("uniprot")

        connection.commit()

        with open(report, "w") as _report:
            _report.write(json.dumps(stats, indent=2))



@DryPipe.python_call()
def update_same_blast_cols(
        SPECIES_ID, latest_uniprot_release_id, refseq_annotation_id, ensembl_annotation_id
):
    with AltorfDbSession() as session:

        session.execute("drop table if exists tmp_blast_info_to_update")

        session.execute(f"""
            create table tmp_blast_info_to_update as
            with tmp_blast_flip_q as (
                select
                    tt.transcript_translation_id,
                    tt.type,
                    tt.annotation_id,
                    tt.annotation_source_id,
                    tt.protein_seq_id,
                    tt.gene_symbol,
                    (tt.blast_info_refseq->>'sseqid')::int sseqid_r,
                    (tt.blast_info_ensembl->>'sseqid')::int sseqid_e,
                    (tt.blast_info_uniprot->>'sseqid')::int sseqid_u
                from transcript_translation tt
                join annotation a on tt.annotation_id = a.annotation_id
                join assembly a2 on a2.assembly_id = a.assembly_id
                where
                   tt.annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id}) and (
                   blast_info_ensembl is not null OR
                   blast_info_refseq is not null OR
                   blast_info_uniprot is not null
                   )
            )
            select b.transcript_translation_id,
                   same_blast_refseq.transcript_translation_id as same_blast_refseq,
                   same_blast_ensembl.transcript_translation_id as same_blast_ensembl,
                   uniprot.uniprot_accession_mapping_id as same_blast_uniprot
            from tmp_blast_flip_q b
            left outer join transcript_translation same_blast_refseq on
                b.sseqid_r = same_blast_refseq.protein_seq_id and
                same_blast_refseq.annotation_source_id = 1 and
                b.gene_symbol = same_blast_refseq.gene_symbol and
                same_blast_refseq.annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})
            left outer join transcript_translation same_blast_ensembl on
                b.sseqid_e = same_blast_ensembl.protein_seq_id and
                same_blast_ensembl.annotation_source_id = 3 and
                b.gene_symbol = same_blast_ensembl.gene_symbol and
                same_blast_ensembl.annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})
            left outer join uniprot_accession_mapping uniprot on
                b.sseqid_u = uniprot.protein_seq_id and
                array[b.gene_symbol] <@ uniprot.openprot_gene_symbols  and
                uniprot.species_id = {SPECIES_ID} and
                uniprot.uniprot_release_id = {latest_uniprot_release_id}    
        """)

        session.execute("""        
            update transcript_translation set
              same_blast_refseq = q.same_blast_refseq,
              same_blast_ensembl = q.same_blast_ensembl,
              same_blast_uniprot = q.same_blast_uniprot
            from tmp_blast_info_to_update q
            where
             transcript_translation.transcript_translation_id = q.transcript_translation_id    
        """)

        session.execute(f"""
            update annotation
            set
              is_valid = FALSE
            from
                assembly ass
            where
              ass.species_id = {SPECIES_ID}
              and ass.assembly_id=annotation.assembly_id    
        """)

        session.execute(f"""
            update annotation
            set          
              is_valid = TRUE
            where
              annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})    
        """)

        session.commit()


@DryPipe.python_call()
def flip(SPECIES_ID, ASSEMBLY_ID, refseq_annotation_id, ensembl_annotation_id):
    with AltorfDbSession() as session:

        session.execute(f"""
            UPDATE transcript_translation set
                 initial_accession = accession,
                 initial_type = type
            WHERE 
              annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})    
        """)

        session.execute(f"""
            UPDATE transcript_translation set
                 same_prot_same_annot = null,
                 same_prot_other_annot = null,
                 same_uniprot = null,
                 same_start = null,
                 same_end = null,
                 flip_instruction = null,
                 accession = initial_accession,
                 type = initial_type
               WHERE
                (flip_instruction is not null or type = 'isoform')
                and annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})             
        """)

        session.execute(f"select altorf_flipIPsForSpeciesPhase1({SPECIES_ID})")
        session.commit()

        flip_ips_phase_2(SPECIES_ID, 1)

        session.execute(f"select altorf_flipIPsForSpeciesPhase3({SPECIES_ID})")
        session.commit()

        session.execute(f"""
            with q0 as (
                select
                tt.transcript_translation_id,
                tt.transcript_id,
                ps.sequence seq,
                ps.protein_seq_id seqid
                from transcript_translation tt
                join annotation ann on ann.annotation_id=tt.annotation_id
                join protein_seq ps on tt.protein_seq_id = ps.protein_seq_id
                where tt.frame = 0 and ann.assembly_id = {ASSEMBLY_ID} and ann.is_valid = TRUE and tt.type='reference'
            ),
            q1 as (
                select
                tt.transcript_translation_id,
                tt.transcript_id,
                ps.sequence seq,
                ps.protein_seq_id seqid
                from transcript_translation tt
                join annotation ann on ann.annotation_id=tt.annotation_id
                join protein_seq ps on tt.protein_seq_id = ps.protein_seq_id
                where ann.assembly_id = {ASSEMBLY_ID} and ann.is_valid = TRUE and tt.type='isoform'
            )
            update transcript t
            set
                assembly_trasncript_seq_diff_exception = TRUE
            from q0
            join q1 on q1.transcript_id=q0.transcript_id and length(q0.seq)=length(q1.seq) and q0.seqid != q1.seqid
            where t.transcript_id=q0.transcript_id
        """)

        session.commit()

        session.execute(f"""
            update transcript_translation
            set
                ref_based_location = 'multiple'
            where
                transcript_id in (select transcript_id
                                  from transcript_translation
                                  where type = 'reference'
                                    and annotation_id in ({refseq_annotation_id}, {ensembl_annotation_id})
                                    and ref_based_location is null
                                  group by 1
                                  having count(transcript_translation_id) > 1)
                and type = 'cryptic'
        """)

        session.commit()
        session.execute("select altorf_recalc_localizations(:annotation_id)", {"annotation_id": refseq_annotation_id})
        session.execute("select altorf_recalc_localizations(:annotation_id)", {"annotation_id": ensembl_annotation_id})
        session.commit()

        (previous_openprot_release_id,) = session.execute(
            "select max(openprot_release_id) from openprot_releases where openprot_release >= 0"
        ).fetchone()

        return {
            "previous_openprot_release_id": previous_openprot_release_id
        }

@DryPipe.python_call()
def to_gtf(gtf_out, species_sn, ann_source, ann_id):
    print(f"to gtf {ann_id} {gtf_out}")
    generate_gtf(ann_id, gtf_out)
    return {
        "species_sn": species_sn,
        "ann_source": ann_source,
        "annot_id": ann_id
    }

test_hs_fasta_GRCh38_p13 = {
    "args": ["hs-test.fasta", "HS"],
    "limit": ""
}

@DryPipe.python_call(tests=[test_hs_fasta_GRCh38_p13])
def gen_protein_fasta_for_species(protein_fasta, protein_genes_tsv, species_sn, test=None):

    q1 = f"""    
        with q0 as (
            SELECT
                tt.protein_seq_id,
                array_agg(t.gene_symbol) as gene_symbols
            FROM transcript_translation tt
            JOIN protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
            JOIN transcript t 
                ON t.transcript_id = tt.transcript_id and 
                (t.dupl_tt_ref_acc is not null and not t.dupl_tt_ref_acc)
            where tt.annotation_id in :annotation_ids
            GROUP BY 1
        )
        select 
            q.protein_seq_id,            
            ps.sequence,
            q.gene_symbols
        from q0 q        
        join protein_seq ps on ps.protein_seq_id = q.protein_seq_id
        order by q.protein_seq_id
        {"" if test is None else test['limit']}
    """

    q2 = f"""    
        with q0 as (
            select distinct u.protein_seq_id
            from uniprot_accession_mapping u
            where
                u.uniprot_release_id = :uniprot_release_id and 
                u.species_id = :species_id
        ),
        q1 as (
            select tt.protein_seq_id
            from transcript_translation tt
            where tt.annotation_id in :annotation_ids
        )
        select             
            q.protein_seq_id,
            ps.sequence,
            array_agg(u.uniprot_gene) uniprot_genes
        from (select * from q0 except select * from q1) q        
        join protein_seq ps on ps.protein_seq_id = q.protein_seq_id
        join uniprot_accession_mapping u 
            on u.species_id = :species_id and
            u.protein_seq_id = q.protein_seq_id and
            u.uniprot_release_id = :uniprot_release_id
        group by 1, 2
        {"" if test is None else test['limit']}
    """

    prot_count_uniprot_exl = 0
    prot_count_tt = 0

    set_of_prot_ids = set()

    with AltorfDbSession() as session:

        species_id, annotation_ids = fetch_species_id_and_active_annotation_ids(session, species_sn)

        _latest_uniprot_release_id = latest_uniprot_release_id(session, species_id)

        with open(protein_fasta, 'w') as _protein_fasta:

            def write_protein(header, sequence):
                _protein_fasta.write(header)
                for line in split_into_fasta_sequence_lines(sequence):
                    _protein_fasta.write(line.replace("*", "X"))

            with open(protein_genes_tsv, 'w') as _protein_genes_map:

                def write_prot_gene_mapping(prot_id, gene_symbols, uniprot_exclusive):

                    gene_symbols = set(gene_symbols)

                    _protein_genes_map.write(str(prot_id))
                    _protein_genes_map.write("\t")
                    _protein_genes_map.write(','.join(gene_symbols))
                    _protein_genes_map.write("\t")
                    _protein_genes_map.write(uniprot_exclusive)
                    _protein_genes_map.write("\n")

                for prot in session.execute(
                    q1,
                    {"annotation_ids": tuple(annotation_ids)}
                ).fetchall():

                    if prot.protein_seq_id in set_of_prot_ids:
                        raise Exception(f"query returned duplicate prot: {prot.protein_seq_id}\n{q1}")

                    set_of_prot_ids.add(prot.protein_seq_id)

                    write_prot_gene_mapping(prot.protein_seq_id, prot.gene_symbols, '_')
                    write_protein(
                        f">{prot.protein_seq_id}\n",
                        prot.sequence
                    )
                    prot_count_tt += 1

                print(f"generated {prot_count_tt} transcriptome predicted prots that (may also exist in uniprot)")

                q2_args = {
                    "species_id": species_id,
                    "annotation_ids": tuple(annotation_ids),
                    "uniprot_release_id": _latest_uniprot_release_id
                }

                for prot in session.execute(q2, q2_args).fetchall():

                    if prot.uniprot_genes is not None and len(prot.uniprot_genes) > 0:

                        unique_uniprot_genes = list({
                            g
                            for g in prot.uniprot_genes
                            if g is not None and g != ""
                        })

                        write_prot_gene_mapping(prot.protein_seq_id, unique_uniprot_genes, 'u')

                    if prot.protein_seq_id in set_of_prot_ids:
                        raise Exception(
                            f"query returned duplicate (uniprot) prot: {prot.protein_seq_id}\n{q2}\n{q2_args}"
                        )

                    set_of_prot_ids.add(prot.protein_seq_id)

                    write_protein(
                        f">{prot.protein_seq_id}\n",
                        prot.sequence
                    )
                    prot_count_uniprot_exl += 1

                print(f"generated {prot_count_uniprot_exl} that are exclusively uniprot")

    prot_count = len(set_of_prot_ids)

    print(f"generated {prot_count} prots total")

    return {
        "prot_count": prot_count,
        "prot_count_uniprot_exl": prot_count_uniprot_exl
    }


@DryPipe.python_call()
def gen_t_tt_gene_for_species(species_sn, ensembl_annot_id, refseq_annot_id, g_t_tt_db, unified_gene_ids_tsv):
    from openprot_pipelines.pg_to_sqlite import populate_t_tt_gene_for_species

    populate_t_tt_gene_for_species(
        species_sn,
        ensembl_annot_id,
        refseq_annot_id,
        unified_gene_ids_tsv,
        g_t_tt_db
    )


@DryPipe.python_call()
def gen_protein_sequences_db(protein_sequences_db):

    from openprot_pipelines.pg_to_sqlite import populate_protein_seq

    #limit = "limit 1000"
    limit = None
    protein_count = populate_protein_seq(protein_sequences_db, limit)

    return {
        "protein_count": protein_count
    }

@DryPipe.python_call()
def gen_protein_types_db(protein_sequences_db, __pipeline_instance_dir):
    with SqliteHelper(protein_sequences_db) as ptdb:


        ptdb.execute("""
            create temp table tmp_protein_types as select * from protein_types;
        """)


        for gttt in Path(__pipeline_instance_dir, "output").glob("pg_gen-g-t-tt-db.*/genes-transcripts-transcript-translations-*.db"):

            print(f"will select from {gttt}")

            ptdb.attach(gttt=gttt)

            ptdb.execute("""
                insert into tmp_protein_types (protein_seq_id, type) 
                select distinct tt.protein_seq_id, tt.type from gttt.transcript_translation tt
            """)

            ptdb.execute("""
                insert into tmp_protein_types (protein_seq_id, type) 
                select m.protein_seq_id, 'reference' from gttt.uniprot_accession_mapping m 
            """)

            ptdb.commit()
            ptdb.execute("DETACH DATABASE 'gttt'")


        ptdb.execute("""
            insert into protein_types (protein_seq_id, type)
            select distinct protein_seq_id, type from tmp_protein_types
        """)

        ptdb.execute("CREATE INDEX protein_types_idx ON protein_types (protein_seq_id)")

        ptdb.execute("""            
            insert into protein_types_2
            select
              t.protein_seq_id,
              COUNT(*) FILTER (WHERE type = 'reference') AS r,
              COUNT(*) FILTER (WHERE type = 'isoform') AS i,
              COUNT(*) FILTER (WHERE type = 'cryptic') AS c
            from protein_types t
            group by 1        
        """)

        ptdb.execute("CREATE INDEX protein_types_2_idx ON protein_types_2 (protein_seq_id)")




def bed_track_line(row, rgb_func=lambda row:"0,153,0", ucsc_normalize=lambda x:x, accession_text_func=lambda row: row.accession):

    tt_start, tt_end = start_end_from_segments_zero_based(row.strand, row.segments)

    accession_text = accession_text_func(row)

    return "\t".join(map(str, [
            ucsc_normalize(row.contig_accession),# 1. chrom
            tt_start,                            # 2. chromStart
            tt_end,                              # 3. chromEnd
            accession_text,                      # 4. name
            0,                                   # 5. score (between 0 and 1000
            "-" if row.strand < 0 else "+",      # 6. strand
            tt_start,                            # 7. thickStart
            tt_end,                              # 8. thickEnd
            rgb_func(row),                       # 9. itemRgb
            len(row.segments),                   # 10. blockCount
            ",".join(block_sizes(row)),          # 11. blockSizes
            ",".join(block_starts(row))          # 12. blockStarts
    ]))


@DryPipe.python_call()
def gen_t_tt_beds(annotation_id, t_bed, tt_bed, t_bb, tt_bb, species_sn):

    def t_track_iterator():
        with AltorfDbSession(plv8_enabled=False) as session:
            q = """
                SELECT t.*
                from transcript t
                WHERE t.annotation_id = :annotation_id
                ORDER BY t.contig_accession, t.location_start, t.location_end                
            """

            for row in session.execute(text(q), {"annotation_id": annotation_id}):
                try:
                    def accession_with_gene_symbol(the_row):

                        def up(s):
                            if species_sn == "HS":
                                return s.upper()
                            return s

                        return "{0}_({1})".format(the_row.accession, up(the_row.gene_symbol))

                    yield bed_track_line(
                        row,
                        lambda row: "19,126,187", accession_text_func=accession_with_gene_symbol
                    )

                except Exception as ex:
                    print("exception with transcript {0}".format(row.transcript_id))
                    raise ex

    def tt_track_iterator():
        with AltorfDbSession(plv8_enabled=False) as session:
            q = """
                SELECT
                    tt.contig_accession,
                    tt.location_start,
                    tt.location_end,
                    tt.accession,
                    tt.strand,
                    tt.type,
                    tt.segments
                from transcript_translation tt
                WHERE  
                    tt.annotation_id = :annotation_id
                    and (not tt.bad_coords)
                ORDER BY tt.contig_accession, tt.location_start, tt.location_end
            """

            #def color(row):
            #    return color_for_score(100, row.type)

            for row in session.execute(text(q), {"annotation_id": annotation_id}):
                yield bed_track_line(row)

    with open(t_bed, "w") as f:
        for line in t_track_iterator():
            f.write(line)
            f.write("\n")

    with open(tt_bed, "w") as f:
        for line in tt_track_iterator():
            f.write(line)
            f.write("\n")


if __name__ == "__main__":

    #os.environ["GENOMES_FOLDER"] = "/home/maxl/dev/altorf/env-laptop-dev/genomes-0"
    #Path("/home/maxl/dev/altorf/python-lib/openprot_pipeline/proteome_generation/test_extract_accession_mappings_from_genebanks_work_dir").mkdir(parents=True, exist_ok=True)
    #extract_accession_mappings_from_genebanks.func(
    #    *test_extract_accession_mappings_from_genebanks_args_yeast["args"],
    #    test=test_extract_accession_mappings_from_genebanks_args_yeast
    #)




    def step1():
        extract_accession_mappings_from_genebanks.func(
            *test_extract_accession_mappings_from_genebanks_args_pt["args"],
            test=test_extract_accession_mappings_from_genebanks_args_pt
        )


    def step2():
        insert_genes_and_transcripts_pt_refseq_test_args["init_func"]()

        insert_genes_and_transcripts.func(
            *insert_genes_and_transcripts_pt_refseq_test_args["args"],
            test=insert_genes_and_transcripts_pt_refseq_test_args
        )


    def t3():
        insert_genes_and_transcripts_celegans_ensembl_test_args["init_func"]()
        insert_genes_and_transcripts.func(
            *insert_genes_and_transcripts_celegans_ensembl_test_args["args"],
            test=insert_genes_and_transcripts_celegans_ensembl_test_args
        )

    def t4():
        extract_accession_mappings_from_genebanks.func(
            *test_extract_accession_mappings_from_genebanks_args_ovis_aries2["args"],
            test=test_extract_accession_mappings_from_genebanks_args_ovis_aries2
        )

    #t4()

    genebank_chromosome_iterator = annotation_tsv_rows_for_species_refseq("sheep")
    for row, gene_and_transcript_parser in genebank_chromosome_iterator:

        reference_sequence_name = row[0]
        genebank_file = row[2]

        l = list(gene_and_transcript_parser(genebank_file, reference_sequence_name))

        print("..")

