import csv
import glob
import json
import pathlib
from os.path import join as opj
import os
import random
import sqlite3
from dry_pipe import DryPipe

from altorf import AltorfDbSession
from openprot_pipelines import OpenProtPipelineConf

from openprot_pipelines.fasta_utils import read_fasta
from openprot_pipelines.mass_spec.digest_ms_results \
    import create_and_populate_ms_results_db, extract_all_good_psms_of_study_into_tsvs_per_experiment
from openprot_pipelines.utils import batch_iterator, SqliteHelper, Counter, TimeLogger


def parse_samplesheet_rows(file_path):
    with open(file_path, 'r') as samplesheet:
        reader = csv.reader(samplesheet, delimiter='\t')
        for n, row in enumerate(reader):
            if n == 0:
                sample_sheet_fields = row
                sample_sheet_fields[0] = sample_sheet_fields[0].strip('#')
                continue
            yield dict(zip(sample_sheet_fields, row))


species_sn_by_species_fragile_text = {
    'Homo sapiens':                   'HS',
    'Homo Sapiens':                   'HS',
    'human':                          'HS',
    'Mus musculus':                   'MM',
    'Rattus norvegicus':              'RN',
    'Caenorhabditis elegans':         'CE',
    'Zea mays': 	                  'ZM',
    'Trypanosoma brucei': 	          'TB',
    'Xenopus tropicalis': 	          'XT',
    'Saccharomyces cerevisiae S288c': 'SC',
    'Danio rerio': 	                  'DR',
    'Pan troglodytes': 	              'PT',
    'Drosophila melanogaster': 	      'DM',
    'Bos taurus': 	                  'BT',
    'Ovis aries': 	                  'OA',
    'Arabidopsis thaliana': 	      'AT'
}

@DryPipe.python_call()
def create_test_set_tsv_from_postgres(test_peptides_tsv, test_peptides_db):
    with AltorfDbSession() as session:
        q = """
            select ps.sequence, ps.is_crap
            from peptide_sequence ps
            where ps.included_in_dev_test    
        """

        def is_crap_number(true_false_or_none):
            if true_false_or_none is None:
                return -1
            elif true_false_or_none:
                return 1
            else:
                return 0

        with open(test_peptides_tsv, "w") as _test_peptides_tsv:
            for row in session.execute(q):
                _test_peptides_tsv.write(f"{row.sequence}\t{is_crap_number(row.is_crap)}\n")

    schema_file = os.path.join(os.path.dirname(__file__), "test-peptides.sql")

    with SqliteHelper(test_peptides_db, delete_if_exists=True) as db:
        db.invoke_script(schema_file, verbose=True)
        db.swallow_tsv_files("test_peptides", [test_peptides_tsv], verbose=True)
        db.commit()
        db.vacuum()


@DryPipe.python_call()
def digest_sample_sheets(
        __pipeline_instance_dir, __pipeline_code_dir, ms_studies_db,
        prev_ms_studies_db=None
    ):

    studies_by_dataset_identifier = {}
    experiments_by_dataset_identifier_and_experiment_name = {}

    #pipeline_conf = OpenProtPipelineConf(__pipeline_instance_dir)

    #samplesheet_include_globs = pipeline_conf.get_property("samplesheet_match_glob")

    samplesheet_dir = opj(__pipeline_code_dir, "python-lib", "openprot_pipeline", "mass_spec", "samplesheets")

    samplesheet_glob = opj(samplesheet_dir, "*.tsv")

    samplesheet_loaded = 0

    def included(samplesheet):

        #if samplesheet.endswith("PXD000419__SampleSheet_MAB_20200504.tsv"):
        #    return True
        #if samplesheet.endswith("PXD015850__SampleSheet_MAB_20200504.tsv"):
        #    return True

        #for st in ["PXD004556", "PXD004989", "PXD013822", "PXD014050", "PXD013868"]:
        #    if st in samplesheet:
        #        return True
        #if "PXD009577" in samplesheet:
        #    return True
        #return False
        return True

        #if samplesheet_include_globs is None:
        #    return True
        #for samplesheet_include_glob in samplesheet_include_globs:
        #    if pathlib.PurePath(samplesheet).match(samplesheet_include_glob):
        #        return True

    study_id_by_dataset_identifier = {}

    excluded_sheets = [
        #"/openprot-pipelines-ssd/prod/maxl-altorf/python-lib/openprot_pipeline/mass_spec/samplesheets/Syn10147608__SampleSheet_MAB_JFJ_20210216.tsv",
        #"/openprot-pipelines-ssd/prod/maxl-altorf/python-lib/openprot_pipeline/mass_spec/samplesheets/PXD004452_SampleSheet_JFJ-MAB_20201228.tsv"
    ]

    for sample_sheet in glob.glob(samplesheet_glob):

        if not included(sample_sheet):
            #print(f"sample sheet excluded: {sample_sheet}")
            continue

        if sample_sheet in excluded_sheets:
            print(f"will exclude {sample_sheet}")
            continue

        print(f"will digest sample sheet: {sample_sheet}")

        samplesheet_loaded += 1

        for row in parse_samplesheet_rows(sample_sheet):
            specie_name = row['specie_name']
            species_sn = species_sn_by_species_fragile_text[specie_name]
            dataset_identifier = row['dataset_identifier']

            #if species_sn == "HS":
            #continue

            study = {
                "dataset_identifier": dataset_identifier,
                "citation": row['citation'],
                "download": row['download']
            }

            if study['dataset_identifier'] in studies_by_dataset_identifier:
                pass
            else:
                studies_by_dataset_identifier[study['dataset_identifier']] = study

            experiment = row

            experiment["species_sn"] = species_sn

            # for duplicate error reporting:
            experiment['_tsv_file'] = sample_sheet
            experiment['_dataset_identifier'] = dataset_identifier

            # standardize and validate:
            experiment['msgf_protocol'] = int(experiment['msgf_protocol'])

            experiment_name = experiment['experiment_name']

            dataset_path = experiment["dataset_path"]

            mgf_dir = os.environ["MS_MGF_DIR"]

            mgf_file = os.path.join(mgf_dir, dataset_path)
            if not os.path.exists(mgf_file):
                msg = f"dataset not found {mgf_file}, in {mgf_dir}, study {dataset_identifier}, experiment_name: {experiment_name}"
                #print(msg)
                #raise Exception(msg)

            pre_existing_experiment = experiments_by_dataset_identifier_and_experiment_name.get(experiment_name)

            if pre_existing_experiment is not None:
                if pre_existing_experiment["dataset_identifier"] == experiment["dataset_identifier"]:
                    raise Exception(
                        f"duplicate experiment {experiment_name} in {sample_sheet}, " +
                        f"also in {pre_existing_experiment['_tsv_file']}"
                    )
            else:
                experiments_by_dataset_identifier_and_experiment_name[experiment_name] = experiment

    print(f"{samplesheet_loaded} samplesheets loaded")

    q_insert_into_studies = """
        insert into studies (id, dataset_identifier, download, citation)
        values (?, ?, ?, ?)    
    """

    q_insert_experiment = """
        insert into experiments    
            (id, study_id, species_sn, experiment_name, dataset_path, enzyme_list, variable_mods_list, 
             fixmods_list, ms_type, replicate, note, msgf_protocol, msgf_fragmentation)      
        values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)    
    """


    def studies_tuples_to_insert(get_or_gen_study_id):
        for study in studies_by_dataset_identifier.values():
            study_id = get_or_gen_study_id(study['dataset_identifier'])
            yield study_id, study['dataset_identifier'], study['download'], study['citation']
            study_id_by_dataset_identifier[study['dataset_identifier']] = study_id

    def experiment_tuples_to_insert(get_or_gen_experiment_id):
        for experiment in experiments_by_dataset_identifier_and_experiment_name.values():
            study_id = study_id_by_dataset_identifier.get(experiment['_dataset_identifier'])
            if study_id is None:
                raise Exception(f"{experiment['_dataset_identifier']} not in dict {study_id_by_dataset_identifier}")
            species_sn = experiment['species_sn']
            experiment_name = experiment['experiment_name']
            dataset_path = experiment['dataset_path']
            enzyme_list = experiment['enzyme_list']
            variable_mods_list = experiment['variable_mods_list']
            fixmods_list = experiment['fixmods_list']
            ms_type = experiment['ms_type']
            replicate = experiment['replicate']
            note = experiment['note']
            msgf_protocol = experiment['msgf_protocol']
            msgf_fragmentation = experiment.get('msgf_fragmentation')
            if msgf_fragmentation is None:
                #print(f"{experiment['_dataset_identifier']}, {experiment['experiment_name']}")
                msgf_fragmentation = 3

            experiment_id = get_or_gen_experiment_id(experiment_name, study_id)

            yield experiment_id, study_id, species_sn, experiment_name, dataset_path, enzyme_list, variable_mods_list, \
                fixmods_list, ms_type, replicate, note, msgf_protocol, msgf_fragmentation


    with SqliteHelper(ms_studies_db, delete_if_exists=True) as db:

        db.invoke_script(opj(
            os.path.dirname(__file__),
            "ms-schema-studies-meta-data.sql"
        ), verbose=True)

        if prev_ms_studies_db is None:

            raise Exception(f"1111")
            counter_studies = Counter(0)
            counter_experiments = Counter(0)
            def get_or_gen_study_id(dataset_identifier):
                try:
                    return counter_studies.c
                finally:
                    counter_studies.next()

            def get_or_gen_experiment_id(experiment_name, study_id):
                try:
                    return counter_experiments.c
                finally:
                    counter_experiments.next()

            studies = list(studies_tuples_to_insert(get_or_gen_study_id))
            experiments = list(experiment_tuples_to_insert(get_or_gen_experiment_id))
        else:
            with SqliteHelper(prev_ms_studies_db) as prev_db:

                for max_study_id, in prev_db.execute("select max(id) from studies"):
                    counter_studies = Counter(int(max_study_id))

                for max_experiment_id, in prev_db.execute("select max(id) from experiments"):
                    counter_experiments = Counter(int(max_experiment_id))

                def get_or_gen_study_id(dataset_identifier):
                    for study_id, in prev_db.execute(
                            "select id from studies where dataset_identifier = ?",
                            (dataset_identifier,)
                    ):
                        print(f"{study_id} : {dataset_identifier}")
                        return study_id

                    counter_studies.next()
                    return counter_studies.c

                def get_or_gen_experiment_id(experiment_name, study_id):
                    for experiment_id, in prev_db.execute(
                        "select id from experiments where experiment_name = ? and study_id = ?",
                        (experiment_name, study_id,)
                    ):
                        return experiment_id

                    counter_experiments.next()
                    return counter_experiments.c

                studies = list(studies_tuples_to_insert(get_or_gen_study_id))
                experiments = list(experiment_tuples_to_insert(get_or_gen_experiment_id))

        db.executemany(q_insert_into_studies, studies)
        db.executemany(q_insert_experiment, experiments)

        if prev_ms_studies_db is not None:
            print(f"New studies imported, new studies ids start at: {max_study_id + 1}")
            print(f"New experiments imported, new experiment ids start at: > {max_experiment_id + 1}")

            for total_studies, new_studies in db.execute("""
                select
                    count(*) total_studies,
                    COUNT(IIF(s.id > ?, 1, NULL)) new_studies
                from studies s            
            """, (max_study_id,)):
                print(f"Total studies: {total_studies}")
                print(f"New studies: {new_studies}")

            for total_experiments, new_experiments in db.execute("""
                select
                    count(*) total_experiments,
                    COUNT(IIF(s.id > ?, 1, NULL)) new_experiments
                from experiments s            
            """, (max_experiment_id,)):
                print(f"Total experiments {total_experiments}")
                print(f"New experiments: {new_experiments}")

        db.commit()
        db.vacuum()

        return {
            "studies_count": len(studies),
            "experiment_count": len(experiments)
        }


def random_prot_seqs(n, min_length, max_length):
    alphabet = [
        'A', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'K', 'L', 'M', 'N',
        'P', 'Q', 'R', 'S', 'T', 'V', 'W', 'Y', 'X', 'B', 'Z', 'J'
    ]
    r = random.Random()
    for i in range(0, n):
        prot_length = r.randint(min_length, max_length)
        yield ''.join([
            alphabet[r.randint(0, len(alphabet) - 1)]
            for _ in range(0, prot_length)
        ])


def create_prot_seq_sqlite_db(prot_fasta, db_file):

    if os.path.exists(db_file):
        os.remove(db_file)

    con = sqlite3.connect(db_file)

    con.execute("create table protein_seq (protein_seq_id integer PRIMARY KEY, sequence text)")

    def prot_rows():
        for name, seq in read_fasta(prot_fasta):
            if ";" in name:
                yield int(name.split(";")[0]), seq
            else:
                yield int(name), seq

    c = 0
    for b in batch_iterator(prot_rows(), 10000):
        print(f"t {c}")
        con.executemany("insert into protein_seq values (?, ?)", list(b))
        c += 1

    con.execute("""
        CREATE VIRTUAL TABLE fts_protein_seq_4_peptides
        USING fts5(sequence, content=protein_seq, content_rowid=protein_seq_id, detail=none, tokenize="trigram")        
    """)

    con.execute("""
        insert into fts_protein_seq_4_peptides (rowid, sequence)
        select protein_seq_id, replace(sequence) from protein_seq    
    """)
    con.commit()

    con.execute("vacuum")

    con.commit()

def t():
    #populate_t_tt_for_species("HS", "/home/maxou/dev/site-altorf/tmp/sqlite3/hs.db")
    create_prot_seq_sqlite_db(
        "/home/maxou/dev/site-altorf/test_proteome_pid/hs-test.fasta",
        "/home/maxou/dev/site-altorf/tmp/sqlite3/prot-hs.db"
    )


@DryPipe.python_call()
def ms_extract_all_good_psms_of_study_into_tsvs_per_experiment(
    species_sn, dataset_identifier, studies_metadata_db_file,
    MS_MGF_DIR, __pipeline_instance_dir, __task_output_dir, __task_key, pg_pipeline_instance_dir
):
    # pg_pipeline_instance_dir and sn_species will be accessed as env variables, downstream

    slurm_array_task_id = os.environ.get("SLURM_ARRAY_TASK_ID")

    experiment_name = None

    if slurm_array_task_id is not None:
        array_file = os.path.join(__pipeline_instance_dir, ".drypipe", __task_key, "array.txt")

        slurm_array_task_id = int(slurm_array_task_id)

        with open(array_file) as _array_file:
            c = 1
            for _experiment_name in _array_file:
                if c == slurm_array_task_id:
                    experiment_name = _experiment_name.strip()
                    break
                c += 1

        parallelize_process_per_experiment = False
    else:
        parallelize_process_per_experiment = True

    with TimeLogger(
        f"ms_extract_all_good_psms_of_study_into_tsvs_per_experiment for {dataset_identifier} {species_sn}"
    ) as tl:
        extract_all_good_psms_of_study_into_tsvs_per_experiment(
            species_sn,
            dataset_identifier,
            studies_metadata_db_file,
            MS_MGF_DIR,
            __pipeline_instance_dir,
            study_out_tsv_dir=__task_output_dir,
            N=None,
            time_logger=tl,
            parallelize_process_per_experiment=parallelize_process_per_experiment,
            experiment_name=experiment_name
        )


@DryPipe.python_call()
def ms_create_and_populate_ms_results_db(species_sn, ms_results_db, __pipeline_instance_dir, pg_pipeline_instance_dir):

    matcher = os.path.join(
        __pipeline_instance_dir,
        "output",
        f"ms_filter-good-psms-in-study-*.{species_sn}"
    )

    print(f"Good PSM matcher: {matcher}")

    good_psms_tsv_dir_iterator = glob.iglob(matcher)


    #ms_results_db = "/openprot-pipelines-ssd/t1.db"

    #single_tsv = '/nfs3_ib/ip32-ib/openprot-pipelines-ssd/ms-1/output/ms_filter-good-psms-in-study-BioPlex_1.HS/q4652_psms.tsv'
    single_tsv = None
    create_and_populate_ms_results_db(
        species_sn, pg_pipeline_instance_dir, good_psms_tsv_dir_iterator, ms_results_db, single_tsv
    )
