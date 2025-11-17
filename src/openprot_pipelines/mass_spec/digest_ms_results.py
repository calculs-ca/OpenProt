import mmap
import csv
import os
import glob
import shutil
import sqlite3
import traceback
from os.path import join as opj
from openprot_pipelines.utils import TimeLogger, SqliteHelper, LocalizedFile
from openprot_pipelines.mass_spec.query_specificity import query_specificity
from concurrent.futures import ProcessPoolExecutor

COPY_ON_NODE = False
IS_DEBUG = False
PERF_DEBUG = False
LOG_PEPTIDE = "QPAELGPVPR"

psm_attr_columns = {
    'Rank':int,
    'Protein(s)':str,
    'Sequence':str,
    'Missed Cleavages':str,
    'Modified Sequence':str,
    'Variable Modifications':str,
    'Fixed Modifications':str,
    'Spectrum File':str,
    'Spectrum Title':str,
    'Spectrum Scan Number':str,
    'RT':float,
    'm/z':float,
    'Measured Charge':lambda x: 'na' if not x else int(x[:-1]),
    'Total Spectrum Intensity':float,
    'Intensity Coverage [%]':float,
    'Maximal Spectrum Intensity':float,
    'Identification Charge':lambda x: int(x[:-1]),
    'Theoretical Mass':float,
    'Precursor m/z Error [ppm]':float,
    'Precursor m/z Error [Da]':float,
    'Algorithm Score':str,
    'Algorithm Confidence [%]':float,
    'Delta Confidence [%]':float,
    'Decoy':int,
    'Localization Confidence':str,
    'Probabilistic PTM score':str,
    'D-score':str,
    'Confidently Localized Modification Sites':str,
    '# Confidently Localized Modification Sites':str,
    'Score':float,
    'Raw score':float,
    'Confidence [%]':float,
    'Validation':str
}

peak_annotation_columns = {
    'Peak Annotation':str,
    'Type':str,
    'Subtype':str,
    'Number':lambda x: 0 if not x else int(x),
    'Neutral losses':str,
    'Name':str,
    'Fragment Charge':int,
    'Theoretic m/z':float,
    'm/z':float,
    'Intensity':float,
    'm/z Error (Da)':float
}

psm_fields = [
    'proteinIds', 
    'peptide', 
    'experiment_name', 
    'study_name', 
    'PSMId', 
    'score', 
    'posterior_error_prob',
    'spectrum_block_start', 
    'spectrum_block_end', 
    'spec_annotation_block_start',
    'spec_annotation_block_end'
]
specificity_fields = ['is_gene_specific', 'is_mixed_match', 'is_cryptic', 'log_msg']
psm_tsv_fields = psm_fields + specificity_fields

parallelize_process_per_experiment = True

if 'MS_PEPTIDE_DIGEST_WORKER_COUNT' in os.environ:
    max_workers = int(os.environ['MS_PEPTIDE_DIGEST_WORKER_COUNT'])
else:
    max_workers = os.cpu_count()


class CachedLazyDb:
    def __init__(self):
        self.db = None

    def close(self):
        self.db.close()
        self.db = None

    def get(self, pg_pipeline_instance_dir, species_sn):
        if self.db is None:
            pg_out_dir = os.path.join(pg_pipeline_instance_dir, "output")

            self.db = SqliteHelper(row_factory=sqlite3.Row, mode="bigread")
            self.db.__enter__()

            g_t_tt = os.path.join(
                pg_out_dir,
                f"pg_gen-g-t-tt-db.{species_sn}",
                f"genes-transcripts-transcript-translations-{species_sn}.db"
            )
            if not os.path.exists(g_t_tt):
                raise Exception(f"file {g_t_tt} must exist")
            all_prots = os.path.join(
                pg_out_dir,
                "pg_gen-protein-seq-db.all",
                "protein-sequences.db"
            )
            if not os.path.exists(all_prots):
                raise Exception(f"file {all_prots} must exist")

            if COPY_ON_NODE:
                print("WILL COPY LOCAL DBs")
                l_g_t_tt = LocalizedFile(g_t_tt)
                l_g_t_tt.up_if_absent()
                l_all_prots = LocalizedFile(all_prots)
                l_all_prots.up_if_absent()
                print(str(l_g_t_tt))
                print(str(l_all_prots))
                g_t_tt = l_g_t_tt.local_copy
                all_prots = l_all_prots.local_copy

            print(f"sqlite attach {g_t_tt}")
            print(f"sqlite attach {all_prots}")

            self.db.attach(
                g_t_tt=g_t_tt,
                all_prots=all_prots
            )

        return self.db

    def get_and_init_from_env_vars(self):
        if self.db is not None:
            return self.db
        else:
            pg_pipeline_instance_dir, species_sn = pg_pipeline_instance_dir_and_species_sn_from_env_vars()
            return self.get(pg_pipeline_instance_dir, species_sn)


def pg_pipeline_instance_dir_and_species_sn_from_env_vars():

    pg_pipeline_instance_dir = os.environ.get("pg_pipeline_instance_dir")

    if pg_pipeline_instance_dir is None:
        raise Exception(f"env variable 'pg_pipeline_instance_dir' must be defined")

    species_sn = os.environ.get("species_sn")

    if species_sn is None:
        raise Exception(f"env variable 'species_sn' must be defined")

    return pg_pipeline_instance_dir, species_sn


cached_lazy_db = CachedLazyDb()

if "__task_key" in os.environ:
    tk = os.environ['__task_key']
    if tk.startswith("ms_filter-good-psms-in-study-"):
        print(f"running within DryPipe task {tk}")
        cached_lazy_db.get_and_init_from_env_vars()


def load_protein_seq_id_to_type_dict(pg_pipeline_instance_dir, species_sn):
    db = cached_lazy_db.get(pg_pipeline_instance_dir, species_sn)
    try:
        res = {}
        for o in db.execute("select tt.protein_seq_id, tt.type from g_t_tt.transcript_translation tt"):
            res[o['protein_seq_id']] = o['type']
        return res
    finally:
        cached_lazy_db.close()


def get_mgf_blocks(file_path):
    specs = dict()
    with open(file_path, 'r') as f:
        cur = 0
        for l in f:
            line = l.strip()
            if line == 'BEGIN IONS':
                block_start = cur + len('BEGIN IONS\n')
                
            if 'TITLE=' in line:
                spec_title = sanitize_spectrum_title(line.replace('TITLE=',''))
                
            if line == 'END IONS':
                block_end = int(cur)
                specs[spec_title] = {'spectrum_block_start': block_start, 'spectrum_block_end': block_end}
            
            if not l:
                cur += 1
                continue
            cur += len(l)
            
    return specs


def get_ms_report_blocks(fpath):
    report_index = dict()
    with open(fpath, 'r') as f:
        psm_attrs = 0
        cur = 0
        for n, l in enumerate(f):
            row = l.split('\t')
            
            if not row[0]:
                cur += len(l)
                continue
                
            h_level = row[0].count('.')

            if h_level == 0:
                block_end = cur
                if psm_attrs:
                    report_index[sanitize_spectrum_title(psm_attrs['Spectrum Title'])] = {'spec_annotation_block_start':block_start, 'spec_annotation_block_end':block_end}
                psm_attrs = dict(zip(psm_attr_columns.keys(), row[1:]))
                block_start = cur
                
            cur += len(l)
            
    return report_index


def set_dtypes(df, dtypes):    
    for field in df:
        try:
            df[field] = dtypes[field](df[field])
        except ValueError as e:
            print(field, e)
    return df

def sanitize_spectrum_title(st):
    if 'scan=' in st:
        return st.split('scan=')[-1]
    return st

def parse_pout(fpath):
    pout_dtype_proc = {
        'PSMId':str,
        'score':float,
        'q-value':float,
        'posterior_error_prob':float,
        'peptide': lambda x: x.strip('_').strip('.'),
        'proteinIds': str
    }    
    with open(fpath, 'r') as f:
        reader = csv.reader(f, delimiter='\t')
        for n,row in enumerate(reader):
            if n==0:
                cols = row
                continue
            prot_ids = ';'.join(row[5:])
            row = dict(zip(cols[:5], row[:5]))
            row['PSMId'] = sanitize_spectrum_title(row['PSMId'])
            row.update({cols[-1]:prot_ids})
            for k, fun in pout_dtype_proc.items():
                row[k] = fun(row[k])
            yield row


def gen_experiments_in_study(
    pipeline_instance_dir, studies_metadata_db_file, dataset_identifier, species_sn, query_filter, N=None
):

    from openprot_pipelines.mass_spec.dag import analysis_task_key_func

    studies_meta_data_cols = [
        'dataset_identifier',
        'id',
        'study_id',
        'species_sn',
        'experiment_name',
        'dataset_path',
        'enzyme_list',
        'variable_mods_list',
        'fixmods_list',
        'ms_type',
        'replicate',
        'note',
        'msgf_protocol',
        'msgf_fragmentation'
    ]

    with SqliteHelper(studies_metadata_db_file) as studies_meta_data_db:

        q = f"""select distinct s.dataset_identifier, e.* 
                from studies s 
                join experiments e on s.id = e.study_id
                where 
                    s.dataset_identifier = ? and 
                    e.species_sn = ? {query_filter}                
            """
        print(f"query: {q}, {[dataset_identifier, species_sn]}")

        result_count = 0

        for n, row in enumerate(studies_meta_data_db.execute(
        q,
            (dataset_identifier, species_sn)
        )):
            result_count += 1
            if N is not None and n > N:
                print(f"WARNING: truncated run: N={N}")
                break
            row = dict(zip(studies_meta_data_cols, row))
            experiment_name = row["experiment_name"]
            study_name = row["dataset_identifier"]
            task_key = analysis_task_key_func(study_name, experiment_name, species_sn)
            experiment_task_output_dir = os.path.join(pipeline_instance_dir, "output", task_key)

            pout_fpath = os.path.join(
                experiment_task_output_dir,
                f"{experiment_name}_searchengine_ms2pip_rt_features.pout"
            )

            # Fix: mauvaise config ms2 qui dompe les fichiers dans ./output:
            #if not os.path.exists(pout_fpath):
            #    task_out = os.path.join(pipeline_instance_dir, "output")
            #    for f in glob.glob(os.path.join(task_out, f"{task_key}_searchengine_ms2pip_rt_features.*")):
            #        os.rename(f, task_out)

            if not os.path.exists(pout_fpath):
                #raise Exception(f"file {pout_fpath} not found")
                print(f"WARNING file {pout_fpath} not found")
                continue
            else:
                print(f"will filter from {pout_fpath}")

            if os.stat(pout_fpath) == 0:
                print(f"WARNING empty pout file, will skip: {pout_fpath}")

            report_path = os.path.join(
                experiment_task_output_dir,
                f"{experiment_name}_Extended_PSM_Annotation_Report.txt"
            )

            yield row, study_name, experiment_name, pout_fpath, report_path, 0.01

        if result_count == 0:
            print(f"WARNING: query matched nothing {q}")

def extract_all_good_psms_of_study_into_tsvs_per_experiment(
    species_sn, dataset_identifier, studies_metadata_db_file, MS_MGF_DIR,
    pipeline_instance_dir, study_out_tsv_dir, N=None, time_logger=None,
    parallelize_process_per_experiment=True, experiment_name=None
):

    if experiment_name is not None:
        query_filter = f" and e.experiment_name = '{experiment_name}'"
        print(f"query_filter: {query_filter}")
    else:
        MS_BATCH = os.environ.get("MS_BATCH")

        if MS_BATCH is None:
            query_filter = ""
        else:
            query_filter = f" and e.batch = '{MS_BATCH}'"
            print(f"batch filter: {query_filter}")
    
    # could SqliteHelper also return list(map(lambda x: x[0], cursor.description)) when extending execute?
    if parallelize_process_per_experiment:
        print(f"max_workers: {max_workers}")
        with ProcessPoolExecutor(max_workers=max_workers) as p:
            def g():
                for row, study_name, experiment_name, pout_fpath, report_path, fdr in gen_experiments_in_study(
                    pipeline_instance_dir, studies_metadata_db_file, dataset_identifier, species_sn, query_filter, N
                ):
                    mgf_path = opj(MS_MGF_DIR, row["dataset_path"])
                    good_psms_file = _good_psm_tsv_file(study_out_tsv_dir, experiment_name)
                    if os.path.exists(good_psms_file):
                        if os.stat(good_psms_file).st_size > 0:
                            print(f"already generated, and not empty: {good_psms_file}")
                            continue
                        else:
                            print(f"already generated BUT empty, will regenerate, pout_fpath: {pout_fpath}")
                            yield study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir
                            continue

                    print(f"will generate {good_psms_file}")
                    yield study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir

            n_analysis_filtered = 0
            for experiment_name, exception_if_failed_else_none in p.map(_extract_all_good_psms_of_experiment_tuple, g()):
                if exception_if_failed_else_none is None:
                    print(f"done filtering good psms for experiment {experiment_name}")
                    n_analysis_filtered += 1
                else:
                    print(f"failed filtering psms for experiment {experiment_name}\n{exception_if_failed_else_none}")

            print(f"{n_analysis_filtered} n analysis filtered")
            if n_analysis_filtered == 0:
                print(f"WARNING: 0 is a small number !")
    else:
        print(f"-->{experiment_name}")
        for row, study_name, experiment_name, pout_fpath, report_path, fdr in gen_experiments_in_study(
            pipeline_instance_dir, studies_metadata_db_file, dataset_identifier, species_sn, query_filter, N
        ):
            mgf_path = opj(MS_MGF_DIR, row["dataset_path"])
            _extract_all_good_psms_of_experiment(
                study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir,
                parallelize_within_experiment=True
            )
            time_logger.log_once_every(f"processed psms for experiment {experiment_name}")


def _extract_all_good_psms_of_experiment_tuple(t):
    experiment_name = t[1]
    try:
        _extract_all_good_psms_of_experiment(*t)
        return experiment_name, None
    except Exception:
        return experiment_name, traceback.format_exc()


def _good_psm_tsv_file(study_out_tsv_dir, experiment_name):
    return opj(study_out_tsv_dir, f'{experiment_name}_psms.tsv')


def _extract_all_good_psms_of_experiment(
    study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir,
    parallelize_within_experiment=None
):
    results_tsv = _good_psm_tsv_file(study_out_tsv_dir, experiment_name)
    current_processid = os.getpid()
    if "SLURM_JOB_ID" in os.environ:
        results_tsv_tmp = os.path.join(os.environ["__scratch_dir"], f"local_results-{experiment_name}.tsv")
    else:
        results_tsv_tmp = os.path.join(study_out_tsv_dir, f"tmp_results_{experiment_name}.tsv")

    print(f"->worker {current_processid} will dump good peptides into: {results_tsv_tmp}")
    with open(results_tsv_tmp, 'w') as out_file:

        log_interval = 1 if PERF_DEBUG else 1000

        with TimeLogger("scan-and-filter-good-peptides") as t:

            for psm, specificity in process_expriment_psms(
                study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr,
                parallelize_within_experiment=parallelize_within_experiment
            ):
                _psm = [psm[f] for f in psm_fields]
                _specificity = [specificity[f] for f in specificity_fields]

                def row():
                    yield from map(str, _psm)
                    yield from map(str, _specificity)

                out_file.write("\t".join(row()))
                out_file.write("\n")

                t.log_once_every(f"found ", every_n=log_interval)

                # flush the first row, so we know t
                if PERF_DEBUG and t.counter % 100 == 1:
                    out_file.flush()

    if os.stat(results_tsv_tmp) == 0:
        print(f"WARNING: empty results file, will delete: {results_tsv_tmp}")
        os.remove(results_tsv_tmp)
    else:
        print(f"shutil.move completed results: {results_tsv_tmp} -> {results_tsv} ")
        shutil.move(results_tsv_tmp, results_tsv)

def validate_peptide(psm):
    db = cached_lazy_db.get_and_init_from_env_vars()
    peptide = psm['peptide']
    specificity = query_specificity(db, peptide, quiet=not PERF_DEBUG)
    for f in ['is_gene_specific', 'is_mixed_match', 'is_cryptic']:
        specificity[f] = int(specificity[f])

    if IS_DEBUG:
        print(f"{peptide} -> {specificity}")

    return psm, specificity


def process_expriment_psms(
    study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, parallelize_within_experiment
):
    mgf_blocks = get_mgf_blocks(mgf_path)
    report_blocks = get_ms_report_blocks(report_path)
    
    def iterate_psms():
        for psm in parse_pout(pout_fpath):
            if psm['q-value'] > fdr:
                continue
            yield {
                **psm,
                **mgf_blocks[psm['PSMId']],
                **report_blocks[psm['PSMId']],
                'experiment_name': experiment_name,
                'study_name': study_name
            }

    if not parallelize_within_experiment:
        for psm in iterate_psms():
            yield validate_peptide(psm)
    else:
        max_workers = 8
        print(f"will use {max_workers} workers")
        with ProcessPoolExecutor(max_workers=max_workers) as p:
            for res in p.map(validate_peptide, iterate_psms()):
                yield res


def incremental_id():
    num = 0
    while True:
        yield num
        num += 1

def set_pms_dtypes(psm):
    psm_dtypes = {
        'score':float, 
        'posterior_error_prob':float, 
        'spectrum_block_start':int,
        'spectrum_block_end':int,
        'spec_annotation_block_start':int,
        'spec_annotation_block_end':int,
        'is_mixed_match': int,
        'is_cryptic': int,
        'is_gene_specific': int
    }
    for f, dtype in psm_dtypes.items():
        psm[f] = dtype(psm[f])
    return psm

def read_psm_tsv(psm_tsv_path):
    with open(psm_tsv_path, 'r') as f:
        reader = csv.reader(f, delimiter='\t')
        line_in_tsv = 0
        for psm in reader:
            psm = dict(zip(psm_tsv_fields, psm))
            o = set_pms_dtypes(psm)
            o["line_in_tsv"] = line_in_tsv
            o["PSMId"] = sanitize_spectrum_title(o["PSMId"])
            line_in_tsv += 1
            yield o

"""
    psm_fields = ['proteinIds', 'peptide', 'experiment_name', 'study_name', 'PSMId', 'score', 'posterior_error_prob', 'mgf_blocks', 'report_blocks']
    specificity_fields = ['is_gene_specific', 'is_mixed_match', 'is_cryptic', 'log_msg']
 
    psm_id integer primary key,
    peptide_seq text,
    experiment_id integer,
    study_id integer,
    scan_number text,
    psm_score float,
    psm_pep float,
    spectrum_block_start integer,
    spectrum_block_end integer,
    spec_annotation_block_start integer,
    spec_annotation_block_end integer
"""
def insert_psm(psm, ms_results_db):
    """ current 'experiment_name', 'study_name' should probably be changed to ids...
    PSMId == scan_number
    """
    psm_table_cols = [
        'psm_id', 
        'peptide', 
        'experiment_name', 
        'study_name', 
        'PSMId', 
        'score', 
        'posterior_error_prob', 
        'spectrum_block_start', 
        'spectrum_block_end', 
        'spec_annotation_block_start',
        'spec_annotation_block_end'
        ]
    values = [psm[c] for c in psm_table_cols]
    values = ', '.join([f'"{x}"' if type(x) == str else str(x) for x in values])
    ms_results_db.execute(f'insert into peptide_spectrum_matches values ({values});')


def insert_prot_psm(prot_psm, ms_results_db):
    values = ', '.join([str(prot_psm[c]) for c in ['prot_psm_id', 'protein_seq_id', 'psm_id']])
    ms_results_db.execute(f'insert into detection_per_prot values ({values});')


def filter_psm_tsv_rows(psms, psm_id_gen, ms_results_db, protein_seq_id_to_type_dict):
    """ filter psm row according to query_specificity output and yield psm per protseq_id (more than one per row...) according to assignation rules
    """

    def log_details(psm, *args):
        pep = psm["peptide"]
        if pep == LOG_PEPTIDE:
            print(f"{psm}")
            print(" ".join(map(str, args)))

    for psm in psms:
        if not psm['is_gene_specific']:
            log_details(psm, "not is_gene_specific")
            continue
        
        psm['psm_id'] = next(psm_id_gen)
        insert_psm(psm, ms_results_db)
        protein_seq_ids = [int(x) for x in psm.pop('proteinIds').split(',')]
        if psm['is_mixed_match']: # assign only to ref
            log_details(psm, "1")
            for protein_seq_id in protein_seq_ids:
                log_details(psm, "2")
                if protein_seq_id not in protein_seq_id_to_type_dict or \
                        protein_seq_id_to_type_dict[protein_seq_id] == 'reference':
                    # assume that is prot_seq_id is missing it is a ref from uniprot?
                    log_details(psm, "3")
                    yield {'protein_seq_id':protein_seq_id, **psm}
        else:
            log_details(psm, "4")
            # if not mixed match give peptide to all prots (will be either all refs or all cryp)
            for protein_seq_id in protein_seq_ids:
                log_details(psm, "5")
                yield {'protein_seq_id':protein_seq_id, **psm}


def populate_db_with_good_psms(study_out_tsv_dir, psm_id_gen, prot_psm_id_gen, ms_results_db, protein_seq_id_to_type_dict, single_tsv):
    """ Loops through psm tsvs of all experiments for one study
    """

    for psm_tsv_path in glob.iglob(f'{study_out_tsv_dir}/*_psms.tsv'):

        if single_tsv is not None:
            if single_tsv != psm_tsv_path:
                continue

        print(f"will ingest {psm_tsv_path}")
        for prot_psm in filter_psm_tsv_rows(read_psm_tsv(psm_tsv_path), psm_id_gen, ms_results_db, protein_seq_id_to_type_dict):
            prot_psm['prot_psm_id'] = next(prot_psm_id_gen)
            insert_prot_psm(prot_psm, ms_results_db)


def create_and_populate_ms_results_db(species_sn, pg_pipeline_instance_dir, good_psms_tsv_dir_iterable, ms_results_db, single_tsv=None):
    protein_seq_id_to_type_dict = load_protein_seq_id_to_type_dict(pg_pipeline_instance_dir, species_sn)
    psm_id_gen = incremental_id()
    prot_psm_id_gen = incremental_id()
    print(f"will populate {ms_results_db} with good PSMs")
    with SqliteHelper(ms_results_db, delete_if_exists=True) as db:

        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)

        for study_out_tsv_dir in good_psms_tsv_dir_iterable:
            print(f"will digest psms in {study_out_tsv_dir}")
            populate_db_with_good_psms(study_out_tsv_dir, psm_id_gen, prot_psm_id_gen, db, protein_seq_id_to_type_dict, single_tsv)

new_tsvs = """
ms_filter-good-psms-in-study-PXD002815.HS
ms_filter-good-psms-in-study-PXD003115.HS
ms_filter-good-psms-in-study-PXD003289.HS
ms_filter-good-psms-in-study-PXD003431.HS
ms_filter-good-psms-in-study-PXD003531.HS
ms_filter-good-psms-in-study-PXD003668.HS
ms_filter-good-psms-in-study-PXD003702.HS
ms_filter-good-psms-in-study-PXD003937.HS
ms_filter-good-psms-in-study-PXD003947.HS
ms_filter-good-psms-in-study-PXD003963.HS
ms_filter-good-psms-in-study-PXD003965.HS
ms_filter-good-psms-in-study-PXD003966.HS
ms_filter-good-psms-in-study-PXD003967.HS
ms_filter-good-psms-in-study-PXD003971.HS
ms_filter-good-psms-in-study-PXD004242.HS
ms_filter-good-psms-in-study-PXD004352.HS
ms_filter-good-psms-in-study-PXD004424.HS
ms_filter-good-psms-in-study-PXD004452.HS
ms_filter-good-psms-in-study-PXD004624.HS
ms_filter-good-psms-in-study-PXD004625.HS
ms_filter-good-psms-in-study-PXD004626.HS
ms_filter-good-psms-in-study-PXD004683.HS
ms_filter-good-psms-in-study-PXD004710.HS
ms_filter-good-psms-in-study-PXD004724.HS
ms_filter-good-psms-in-study-PXD004764.HS
ms_filter-good-psms-in-study-PXD004778.HS
ms_filter-good-psms-in-study-PXD004788.HS
ms_filter-good-psms-in-study-PXD004796.HS
ms_filter-good-psms-in-study-PXD004816.HS
ms_filter-good-psms-in-study-PXD005021.HS
ms_filter-good-psms-in-study-PXD005080.HS
ms_filter-good-psms-in-study-PXD005123.HS
ms_filter-good-psms-in-study-PXD005276.HS
ms_filter-good-psms-in-study-PXD005479.HS
ms_filter-good-psms-in-study-PXD005814.HS
ms_filter-good-psms-in-study-PXD005846.HS
ms_filter-good-psms-in-study-PXD007985.HS
ms_filter-good-psms-in-study-PXD010138.HS
ms_filter-good-psms-in-study-PXD010603.HS
ms_filter-good-psms-in-study-PXD010756.HS
ms_filter-good-psms-in-study-PXD011929.HS
ms_filter-good-psms-in-study-PXD013647.HS
ms_filter-good-psms-in-study-PXD014031.HS
ms_filter-good-psms-in-study-PXD014557.HS
ms_filter-good-psms-in-study-PXD015850.HS
ms_filter-good-psms-in-study-PXD017269.HS
ms_filter-good-psms-in-study-PXD018933.HS
ms_filter-good-psms-in-study-PXD019678.HS
ms_filter-good-psms-in-study-syn10142580.HS
ms_filter-good-psms-in-study-syn10147608.HS
ms_filter-good-psms-in-study-TCGA_BRCA.HS
ms_filter-good-psms-in-study-TCGA_COCA.HS
ms_filter-good-psms-in-study-TCGA_OVCA.HS
ms_filter-good-psms-in-study-BioPlex_1.HS
ms_filter-good-psms-in-study-BioPlex_2.HS
ms_filter-good-psms-in-study-CCLE_2020.HS
ms_filter-good-psms-in-study-Chorus1043.HS
ms_filter-good-psms-in-study-CPTAC3_S041.HS
ms_filter-good-psms-in-study-CPTAC3_S044.HS
ms_filter-good-psms-in-study-CPTAC3_S051.HS
ms_filter-good-psms-in-study-CPTAC3_S053.HS
ms_filter-good-psms-in-study-MSV000082644.HS
ms_filter-good-psms-in-study-PXD000612.HS
ms_filter-good-psms-in-study-PXD001225.HS
ms_filter-good-psms-in-study-PXD001874.HS
ms_filter-good-psms-in-study-PXD001889.HS
ms_filter-good-psms-in-study-PXD001994.HS
ms_filter-good-psms-in-study-PXD002214.HS
ms_filter-good-psms-in-study-PXD002516.HS
ms_filter-good-psms-in-study-PXD002612.HS
""".strip().split("\n")

if __name__ == '__main__':
    new_tsvs = [
        os.path.join("/openprot-pipelines-ssd", "ms_filter-27-mai", d)
        for d in new_tsvs
    ]

    create_and_populate_ms_results_db(
        species_sn='HS',
        pg_pipeline_instance_dir='/openprot-pipelines-ssd/pg/',
        good_psms_tsv_dir_iterable=new_tsvs,
        ms_results_db='./ms_results-HS-29-mai.db'
        #,single_tsv="/openprot-pipelines-ssd/ms_filter-27-mai/ms_filter-good-psms-in-study-PXD002815.HS/MCP_ky_0002915_0236_30_JBA_psms.tsv"
    )

"""    pg_pipeline_instance_dir = "/openprot-pipelines/pg"

    good_psms_tsv_file_iglob_iterator = [
        None
    ]

    create_and_populate_ms_results_db(
        "HS",
        pg_pipeline_instance_dir,
        good_psms_tsv_file_iglob_iterator,
        "/openprot-pipelines/test-4j.db",
        single_tsv="/openprot-pipelines/ms-1/output/ms_filter-good-psms-in-study-BioPlex_1.HS/b3779_psms.tsv"
    )"""

