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

# psm_fields = [
#     'proteinIds', 
#     'peptide', 
#     'experiment_name', 
#     'study_name', 
#     'PSMId', 
#     'score', 
#     'posterior_error_prob',
#     'spectrum_block_start', 
#     'spectrum_block_end', 
#     'spec_annotation_block_start',
#     'spec_annotation_block_end'
# ]
#specificity_fields = ['is_gene_specific', 'is_mixed_match', 'is_cryptic', 'log_msg']
#psm_tsv_fields = psm_fields + specificity_fields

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

#@vvsbiocode needed?
cached_lazy_db = CachedLazyDb()

if "__task_key" in os.environ:
    tk = os.environ['__task_key']
    if tk.startswith("ms_filter-good-psms-in-study-"):
        print(f"running within DryPipe task {tk}")
        cached_lazy_db.get_and_init_from_env_vars()


# def load_protein_seq_id_to_type_dict(pg_pipeline_instance_dir, species_sn):
#     db = cached_lazy_db.get(pg_pipeline_instance_dir, species_sn)
#     try:
#         res = {}
#         for o in db.execute("select tt.protein_seq_id, tt.type from g_t_tt.transcript_translation tt"):
#             res[o['protein_seq_id']] = o['type']
#         return res
#     finally:
#         cached_lazy_db.close()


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


def get_ms_report_blocks_and_ptmprobs(fpath):
    report_index = dict()
    report_ptmprobs = dict()
    ptmprobs_i = -6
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
                    spec_title = sanitize_spectrum_title(psm_attrs['Spectrum Title'])
                    report_index[spec_title] = {'spec_annotation_block_start':block_start, 'spec_annotation_block_end':block_end}
                    report_ptmprobs[spec_title] = row[ptmprobs_i]
                psm_attrs = dict(zip(psm_attr_columns.keys(), row[1:]))
                block_start = cur
                
            cur += len(l)
        # Save the last PSM
        if psm_attrs:
            spec_title = sanitize_spectrum_title(psm_attrs['Spectrum Title'])
            report_index[spec_title] = {'spec_annotation_block_start': block_start, 'spec_annotation_block_end': cur}
            report_ptmprobs[spec_title] = row[ptmprobs_i]
            
    return report_index , report_ptmprobs


# def set_dtypes(df, dtypes):    
#     for field in df:
#         try:
#             df[field] = dtypes[field](df[field])
#         except ValueError as e:
#             print(field, e)
#     return df

def sanitize_spectrum_title(st):
    if 'scan=' in st:
        return st.split('scan=')[-1]
    return st

# def parse_pout(fpath):
#     pout_dtype_proc = {
#         'PSMId':str,
#         'score':float,
#         'q-value':float,
#         'posterior_error_prob':float,
#         'peptide': lambda x: x.strip('_').strip('.'),
#         'proteinIds': str
#     }    
#     with open(fpath, 'r') as f:
#         reader = csv.reader(f, delimiter='\t')
#         for n,row in enumerate(reader):
#             if n==0:
#                 cols = row
#                 continue
#             prot_ids = ';'.join(row[5:])
#             row = dict(zip(cols[:5], row[:5]))
#             row['PSMId'] = sanitize_spectrum_title(row['PSMId'])
#             row.update({cols[-1]:prot_ids})
#             for k, fun in pout_dtype_proc.items():
#                 row[k] = fun(row[k])
#             yield row


# def gen_experiments_in_study(
#     pipeline_instance_dir, studies_metadata_db_file, dataset_identifier, species_sn, query_filter, N=None
# ):

#     from openprot_pipelines.mass_spec.dag import analysis_task_key_func

#     studies_meta_data_cols = [
#         'dataset_identifier',
#         'id',
#         'study_id',
#         'species_sn',
#         'experiment_name',
#         'dataset_path',
#         'enzyme_list',
#         'variable_mods_list',
#         'fixmods_list',
#         'ms_type',
#         'replicate',
#         'note',
#         'msgf_protocol',
#         'msgf_fragmentation'
#     ]

#     with SqliteHelper(studies_metadata_db_file) as studies_meta_data_db:

#         q = f"""select distinct s.dataset_identifier, e.* 
#                 from studies s 
#                 join experiments e on s.id = e.study_id
#                 where 
#                     s.dataset_identifier = ? and 
#                     e.species_sn = ? {query_filter}                
#             """
#         print(f"query: {q}, {[dataset_identifier, species_sn]}")

#         result_count = 0

#         for n, row in enumerate(studies_meta_data_db.execute(
#         q,
#             (dataset_identifier, species_sn)
#         )):
#             result_count += 1
#             if N is not None and n > N:
#                 print(f"WARNING: truncated run: N={N}")
#                 break
#             row = dict(zip(studies_meta_data_cols, row))
#             experiment_name = row["experiment_name"]
#             study_name = row["dataset_identifier"]
#             task_key = analysis_task_key_func(study_name, experiment_name, species_sn)
#             experiment_task_output_dir = os.path.join(pipeline_instance_dir, "output", task_key)

#             pout_fpath = os.path.join(
#                 experiment_task_output_dir,
#                 f"{experiment_name}_searchengine_ms2pip_rt_features.pout"
#             )

#             # Fix: mauvaise config ms2 qui dompe les fichiers dans ./output:
#             #if not os.path.exists(pout_fpath):
#             #    task_out = os.path.join(pipeline_instance_dir, "output")
#             #    for f in glob.glob(os.path.join(task_out, f"{task_key}_searchengine_ms2pip_rt_features.*")):
#             #        os.rename(f, task_out)

#             if not os.path.exists(pout_fpath):
#                 #raise Exception(f"file {pout_fpath} not found")
#                 print(f"WARNING file {pout_fpath} not found")
#                 continue
#             else:
#                 print(f"will filter from {pout_fpath}")

#             if os.stat(pout_fpath) == 0:
#                 print(f"WARNING empty pout file, will skip: {pout_fpath}")

#             report_path = os.path.join(
#                 experiment_task_output_dir,
#                 f"{experiment_name}_Extended_PSM_Annotation_Report.txt"
#             )

#             yield row, study_name, experiment_name, pout_fpath, report_path, 0.01

#         if result_count == 0:
#             print(f"WARNING: query matched nothing {q}")

# def extract_all_good_psms_of_study_into_tsvs_per_experiment(
#     species_sn, dataset_identifier, studies_metadata_db_file, MS_MGF_DIR,
#     pipeline_instance_dir, study_out_tsv_dir, N=None, time_logger=None,
#     parallelize_process_per_experiment=True, experiment_name=None
# ):

#     if experiment_name is not None:
#         query_filter = f" and e.experiment_name = '{experiment_name}'"
#         print(f"query_filter: {query_filter}")
#     else:
#         MS_BATCH = os.environ.get("MS_BATCH")

#         if MS_BATCH is None:
#             query_filter = ""
#         else:
#             query_filter = f" and e.batch = '{MS_BATCH}'"
#             print(f"batch filter: {query_filter}")
    
#     # could SqliteHelper also return list(map(lambda x: x[0], cursor.description)) when extending execute?
#     if parallelize_process_per_experiment:
#         print(f"max_workers: {max_workers}")
#         with ProcessPoolExecutor(max_workers=max_workers) as p:
#             def g():
#                 for row, study_name, experiment_name, pout_fpath, report_path, fdr in gen_experiments_in_study(
#                     pipeline_instance_dir, studies_metadata_db_file, dataset_identifier, species_sn, query_filter, N
#                 ):
#                     mgf_path = opj(MS_MGF_DIR, row["dataset_path"])
#                     good_psms_file = _good_psm_tsv_file(study_out_tsv_dir, experiment_name)
#                     if os.path.exists(good_psms_file):
#                         if os.stat(good_psms_file).st_size > 0:
#                             print(f"already generated, and not empty: {good_psms_file}")
#                             continue
#                         else:
#                             print(f"already generated BUT empty, will regenerate, pout_fpath: {pout_fpath}")
#                             yield study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir
#                             continue

#                     print(f"will generate {good_psms_file}")
#                     yield study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir

#             n_analysis_filtered = 0
#             for experiment_name, exception_if_failed_else_none in p.map(_extract_all_good_psms_of_experiment_tuple, g()):
#                 if exception_if_failed_else_none is None:
#                     print(f"done filtering good psms for experiment {experiment_name}")
#                     n_analysis_filtered += 1
#                 else:
#                     print(f"failed filtering psms for experiment {experiment_name}\n{exception_if_failed_else_none}")

#             print(f"{n_analysis_filtered} n analysis filtered")
#             if n_analysis_filtered == 0:
#                 print(f"WARNING: 0 is a small number !")
#     else:
#         print(f"-->{experiment_name}")
#         for row, study_name, experiment_name, pout_fpath, report_path, fdr in gen_experiments_in_study(
#             pipeline_instance_dir, studies_metadata_db_file, dataset_identifier, species_sn, query_filter, N
#         ):
#             mgf_path = opj(MS_MGF_DIR, row["dataset_path"])
#             _extract_all_good_psms_of_experiment(
#                 study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir,
#                 parallelize_within_experiment=True
#             )
#             time_logger.log_once_every(f"processed psms for experiment {experiment_name}")


# def _extract_all_good_psms_of_experiment_tuple(t):
#     experiment_name = t[1]
#     try:
#         _extract_all_good_psms_of_experiment(*t)
#         return experiment_name, None
#     except Exception:
#         return experiment_name, traceback.format_exc()


# def _good_psm_tsv_file(study_out_tsv_dir, experiment_name):
#     return opj(study_out_tsv_dir, f'{experiment_name}_psms.tsv')


# def _extract_all_good_psms_of_experiment(
#     study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, study_out_tsv_dir,
#     parallelize_within_experiment=None
# ):
#     results_tsv = _good_psm_tsv_file(study_out_tsv_dir, experiment_name)
#     current_processid = os.getpid()
#     if "SLURM_JOB_ID" in os.environ:
#         results_tsv_tmp = os.path.join(os.environ["__scratch_dir"], f"local_results-{experiment_name}.tsv")
#     else:
#         results_tsv_tmp = os.path.join(study_out_tsv_dir, f"tmp_results_{experiment_name}.tsv")

#     print(f"->worker {current_processid} will dump good peptides into: {results_tsv_tmp}")
#     with open(results_tsv_tmp, 'w') as out_file:

#         log_interval = 1 if PERF_DEBUG else 1000

#         with TimeLogger("scan-and-filter-good-peptides") as t:

#             for psm, specificity in process_expriment_psms(
#                 study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr,
#                 parallelize_within_experiment=parallelize_within_experiment
#             ):
#                 _psm = [psm[f] for f in psm_fields]
#                 _specificity = [specificity[f] for f in specificity_fields]

#                 def row():
#                     yield from map(str, _psm)
#                     yield from map(str, _specificity)

#                 out_file.write("\t".join(row()))
#                 out_file.write("\n")

#                 t.log_once_every(f"found ", every_n=log_interval)

#                 # flush the first row, so we know t
#                 if PERF_DEBUG and t.counter % 100 == 1:
#                     out_file.flush()

#     if os.stat(results_tsv_tmp) == 0:
#         print(f"WARNING: empty results file, will delete: {results_tsv_tmp}")
#         os.remove(results_tsv_tmp)
#     else:
#         print(f"shutil.move completed results: {results_tsv_tmp} -> {results_tsv} ")
#         shutil.move(results_tsv_tmp, results_tsv)

# def validate_peptide(psm):
#     db = cached_lazy_db.get_and_init_from_env_vars()
#     peptide = psm['peptide']
#     specificity = query_specificity(db, peptide, quiet=not PERF_DEBUG)
#     for f in ['is_gene_specific', 'is_mixed_match', 'is_cryptic']:
#         specificity[f] = int(specificity[f])

#     if IS_DEBUG:
#         print(f"{peptide} -> {specificity}")

#     return psm, specificity


# def process_expriment_psms(
#     study_name, experiment_name, pout_fpath, mgf_path, report_path, fdr, parallelize_within_experiment
# ):
#     mgf_blocks = get_mgf_blocks(mgf_path)
#     report_blocks = get_ms_report_blocks(report_path)
    
#     def iterate_psms():
#         for psm in parse_pout(pout_fpath):
#             if psm['q-value'] > fdr:
#                 continue
#             yield {
#                 **psm,
#                 **mgf_blocks[psm['PSMId']],
#                 **report_blocks[psm['PSMId']],
#                 'experiment_name': experiment_name,
#                 'study_name': study_name
#             }

#     if not parallelize_within_experiment:
#         for psm in iterate_psms():
#             yield validate_peptide(psm)
#     else:
#         max_workers = 8
#         print(f"will use {max_workers} workers")
#         with ProcessPoolExecutor(max_workers=max_workers) as p:
#             for res in p.map(validate_peptide, iterate_psms()):
#                 yield res


def incremental_id():
    num = 0
    while True:
        yield num
        num += 1

# def set_pms_dtypes(psm):
#     psm_dtypes = {
#         'score':float, 
#         'posterior_error_prob':float, 
#         'spectrum_block_start':int,
#         'spectrum_block_end':int,
#         'spec_annotation_block_start':int,
#         'spec_annotation_block_end':int,
#         'is_mixed_match': int,
#         'is_cryptic': int,
#         'is_gene_specific': int
#     }
#     for f, dtype in psm_dtypes.items():
#         psm[f] = dtype(psm[f])
#     return psm

# def read_psm_tsv(psm_tsv_path):
#     with open(psm_tsv_path, 'r') as f:
#         reader = csv.reader(f, delimiter='\t')
#         line_in_tsv = 0
#         for psm in reader:
#             psm = dict(zip(psm_tsv_fields, psm))
#             o = set_pms_dtypes(psm) # TODO: rename to ms2r feilds
#             o["line_in_tsv"] = line_in_tsv
#             o["PSMId"] = sanitize_spectrum_title(o["PSMId"])
#             line_in_tsv += 1
#             yield o

# """
#     psm_fields = ['proteinIds', 'peptide', 'experiment_name', 'study_name', 'PSMId', 'score', 'posterior_error_prob', 'mgf_blocks', 'report_blocks']
#     specificity_fields = ['is_gene_specific', 'is_mixed_match', 'is_cryptic', 'log_msg']
 
#     psm_id integer primary key,
#     peptide_seq text,
#     experiment_id integer,
#     study_id integer,
#     scan_number text,
#     psm_score float,
#     psm_pep float,
#     spectrum_block_start integer,
#     spectrum_block_end integer,
#     spec_annotation_block_start integer,
#     spec_annotation_block_end integer
# """
def insert_psm(psm, ms_results_db):
    # """ current 'experiment_name', 'study_name' should probably be changed to ids...
    # PSMId == scan_number
    # """
    # caution, mind the order! have to match db shema!!
    psm_table_cols = [
        'psm_id', 
        'peptide_id', 
        'experiment_name', 
        'study_name', 
        'spectrum_id',
        'score', 
        'posterior_error_prob', 
        'spectrum_block_start', 
        'spectrum_block_end', 
        'spec_annotation_block_start',
        'spec_annotation_block_end',
        # add new (v3)
        'qvalue',
        'rescued_ct_term_nt'
        ]
    values = [psm[c] for c in psm_table_cols]
    values = ', '.join([f'"{x}"' if type(x) == str else str(x) for x in values])
    ms_results_db.execute(f'insert into peptide_spectrum_matches values ({values});')


def insert_prot_psm(prot_psm, ms_results_db):
    values = ', '.join([str(prot_psm[c]) for c in ['prot_psm_id', 'protein_seq_id', 'psm_id']])
    ms_results_db.execute(f'insert into detection_per_prot values ({values});')


# def filter_psm_tsv_rows(psms, psm_id_gen, ms_results_db, protein_seq_id_to_type_dict):
#     """ filter psm row according to query_specificity output and yield psm per protseq_id (more than one per row...) according to assignation rules
#     """

#     def log_details(psm, *args):
#         pep = psm["peptide"]
#         if pep == LOG_PEPTIDE:
#             print(f"{psm}")
#             print(" ".join(map(str, args)))

#     for psm in psms:
#         if not psm['is_gene_specific']:
#             log_details(psm, "not is_gene_specific")
#             continue
        
#         psm['psm_id'] = next(psm_id_gen)
#         insert_psm(psm, ms_results_db)
#         protein_seq_ids = [int(x) for x in psm.pop('proteinIds').split(',')]
#         if psm['is_mixed_match']: # assign only to ref
#             log_details(psm, "1")
#             for protein_seq_id in protein_seq_ids:
#                 log_details(psm, "2")
#                 if protein_seq_id not in protein_seq_id_to_type_dict or \
#                         protein_seq_id_to_type_dict[protein_seq_id] == 'reference':
#                     # assume that is prot_seq_id is missing it is a ref from uniprot?
#                     log_details(psm, "3")
#                     yield {'protein_seq_id':protein_seq_id, **psm}
#         else:
#             log_details(psm, "4")
#             # if not mixed match give peptide to all prots (will be either all refs or all cryp)
#             for protein_seq_id in protein_seq_ids:
#                 log_details(psm, "5")
#                 yield {'protein_seq_id':protein_seq_id, **psm}


# def populate_db_with_good_psms(study_out_tsv_dir, psm_id_gen, prot_psm_id_gen, ms_results_db, protein_seq_id_to_type_dict, single_tsv):
#     """ Loops through psm tsvs of all experiments for one study
#     """

#     for psm_tsv_path in glob.iglob(f'{study_out_tsv_dir}/*_psms.tsv'):

#         if single_tsv is not None:
#             if single_tsv != psm_tsv_path:
#                 continue

#         print(f"will ingest {psm_tsv_path}")
#         for prot_psm in filter_psm_tsv_rows(read_psm_tsv(psm_tsv_path), psm_id_gen, ms_results_db, protein_seq_id_to_type_dict):
#             prot_psm['prot_psm_id'] = next(prot_psm_id_gen)
#             insert_prot_psm(prot_psm, ms_results_db)


def insert_mods(psm_mods, ms_results_db):
    # ['psm_id', 'psm_mod_id', 'mod_pep_pos', 'modification_id', 'mod_bestpos_score']
    query = f'insert into psm_modifications values (?, ?, ?, ?, ?);'
    ms_results_db.executemany(query, psm_mods)

def get_modification_score(position, localization_string):
    # this function assumes that the best score coresponds to the actual position of a givven modification
    # it also assumes that two or more variable/mass offset modifications are never localised on same residue
    import re
    """
    Return the highest localization score for a given modification position.

    Parameters
    ----------
    position : int
        Modification position to query.
    localization_string : str
        String such as:
        'Acetylation of protein N-term (0: 100.0), '
        'Acetylation of protein N-term (1: 100.0)'

    Returns
    -------
    float | None
        Highest score for the requested position, or None if absent.
    """
    pattern = re.compile(r"\((\d+):\s*([\d.]+)\)")
    scores = [
        float(score)
        for pos, score in pattern.findall(localization_string)
        if int(pos) == position
    ]
    return float(max(scores)) if scores else None #ValueError(f" Modification on position {position} is not in {localization_string}")

def extract_modifications(peptidoform):
    import re
    """
    Extract modification positions and UNIMOD IDs.

    Position convention:
      0       = N-terminus
      len+1   = C-terminus
      1..len  = residue positions

    Returns:
      {position: unimod_id}
    """
    mods = {}
    pos = 0  # current residue position

    i = 0
    while i < len(peptidoform):
        # stop before charge state
        if peptidoform[i] == "/":
            break

        # N-terminal modification
        m = re.match(r"\[UNIMOD:(\d+)\]-", peptidoform[i:])
        if m:
            mods[0] = int(m.group(1))
            i += m.end()
            continue

        # amino acid
        if peptidoform[i].isalpha():
            pos += 1
            i += 1

            # residue modification immediately following AA
            m = re.match(r"\[UNIMOD:(\d+)\]", peptidoform[i:])
            if m:
                mods[pos] = int(m.group(1))
                i += m.end()
            continue

        # C-terminal modification
        m = re.match(r"-\[UNIMOD:(\d+)\]", peptidoform[i:])
        if m:
            mods[pos + 1] = int(m.group(1))
            i += m.end()
            continue

        i += 1

    return mods

def get_pep_mod_ids(peptidoform):
    mod_dict = extract_modifications(peptidoform)
    return "||".join([ f"{pos}|{unimod_id}" for pos, unimod_id in mod_dict.items()])

def select_modid_from_modinfo(position, unimod_id, peptide, unimod_db_file):
    term = None
    if position == 0:
        term = "N-term"
    elif position == len(peptide) + 1:
        term = "C-term"

    # correct position from convention to python indexing
    specificity = peptide[position] if term=="N-term" else peptide[-1] if term=="C-term" else peptide[position-1]

    query = "select u.modification_id from unimod u where u.specificity = ? and u.unimod_id = ?"

    modification_id = None

    with SqliteHelper(unimod_db_file) as unimod_db:
        # first select by -term, assuming modn/c_protein/peptide
        if term:
            modification_id = unimod_db.execute(
                query, (term, unimod_id)
            ).fetchone()
            modification_id = modification_id[0] if modification_id else None

        # if none, select by specificity
        if not modification_id:
            modification_id = unimod_db.execute(
                query, (specificity, unimod_id)
            ).fetchone()
            modification_id = modification_id[0] if modification_id else None

    if modification_id:
        return modification_id

    raise ValueError(f"Modification {unimod_id} on peptide {peptide} (position {position}) with specificity {specificity} and term {term} was not found in unimod.db")

def parse_ms2r(fpath, report_ptmprobs, unimod_db_file):
    # reworked parse_pout()
    ms2r_dtype_proc = {
        'spectrum_id':str,
        'score':float,
        'qvalue':float, #global q-value from PSM level
        'posterior_error_prob':float,
        'peptide': lambda x: get_pep(x),
        # add new (v3) columns
        #'peptidoform': lambda x: x.split("/")[0], #dtype str #leave as proforma though takes mem
        #'modifications_ids': lambda x: get_pep_mod_ids(x), #dtype str #this is redundant with peptidoform column
        # skip for a test
        #'modifications_loc_scores' : str, #lambda x: map_pep_mod_loc_scores(x)
        ##'prot_ids': str, # this will be retrieved from peptide-level file
        ## 'rescued_ct_term_nt': bool,

    }

    feild_col_map = {
        "posterior_error_prob":"pep",
        "peptide":"peptidoform",
        }
    
    with open(fpath, 'r') as f:
        reader = csv.reader(f, delimiter='\t')
        for n,row in enumerate(reader):
            if n==0:
                cols = row
                sel_cols_indx = [ (cols.index(c) if c in cols else cols.index(feild_col_map[c])) for i, c in enumerate(ms2r_dtype_proc) if i<6]
                cols = [cols[i] for i in sel_cols_indx]
                print(cols)
                continue
            #prot_ids = ';'.join(row[5:])
            row = dict(zip(cols, [row[i] for i in sel_cols_indx]))
            row['spectrum_id'] = sanitize_spectrum_title(row['spectrum_id'])
            #row.update({cols[-1]:prot_ids})
            for k, fun in ms2r_dtype_proc.items():
                if k in feild_col_map:
                    row[k] = fun(row[feild_col_map[k]])
                else:
                    row[k] = fun(row[k])
            if "]" in row["peptidoform"]: # if modified fixed/var/mo
                mods = extract_modifications(row["peptidoform"])
                mod_pep_pos = sorted([int(pos) for pos in mods])
                # match unimod_id and specificity into modification_id
                #print(row["peptidoform"])
                modification_id = [int(select_modid_from_modinfo(pos, mods[pos], row["peptide"], unimod_db_file)) for pos in mod_pep_pos]
                # dtype float
                mod_bestpos_score = [get_modification_score(pos, report_ptmprobs[row['spectrum_id']]) if report_ptmprobs[row['spectrum_id']]!='' else None  for pos in mod_pep_pos] # if None - fixed modification
                modifications_info_tuple = tuple(zip(mod_pep_pos, modification_id, mod_bestpos_score))
            else:
                modifications_info_tuple = [(None,None,None)] #unmodified
            row["modifications_info_tuple"] = modifications_info_tuple
            yield row

# from entrapment_filtration.py
def get_pep(peptidoform):
    import re
    return re.sub(r"[^A-Z]", "", peptidoform.replace('UNIMOD','')).split("/")[0]

#@vvsbiocode
def transform_filtered_ms2r(study_out_tsv_dir, experiment, unimod_db_file):
    # reworked process_expriment_psms()
    # this function has to filter PSMs at 1% level and select those retained on peptide level after entrapment_filtration
    import pandas as pd
    print("hi")
    mgf_path = os.path.join(MS_MGF_DIR, experiment.dataset_path)
    mgf_blocks = get_mgf_blocks(mgf_path)

    seed="s0"
    task_key = f"ms-{experiment.species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{experiment.normalized_enzyme_list}-{seed}"
    report_suffix = "_Extended_PSM_Annotation_Report.txt"
    report_path = os.path.join(pipeline_instance_dir, "output", task_key , experiment.experiment_name + report_suffix)
    report_blocks , report_ptmprobs = get_ms_report_blocks_and_ptmprobs(report_path) # select modification localisation scores from report
    print(len(mgf_blocks), len(report_blocks), len(report_ptmprobs))
    if mgf_blocks and report_blocks:
        print("retrieved spec block successfully")
        #print(mgf_blocks)
        #print(report_blocks)

    #return 1

    ms2r_psm_basename = "ms2out.psms.tsv"
    ms2r_psm_path = os.path.join(pipeline_instance_dir, "output", task_key , ms2r_psm_basename)

    # read and concatinate nc and can filtered files from s0
    # select retained peptides
    basenames = ["final-c-detection.tsv", "final-nc-detection.tsv"]
    ms2r_pep_df = pd.concat([pd.read_csv(os.path.join(study_out_tsv_dir, f), sep="\t") for f in basenames], ignore_index=True)
    ms2r_pep_df["peptide"] = ms2r_pep_df['peptidoform'].apply(get_pep)
    ms2r_retained_peptides = ms2r_pep_df["peptide"].unique()
    if "rescued_ct_term_nt" in ms2r_pep_df.columns.to_list():
        print("WARNING: no column rescued_ct_term_nt. Database ms_results_db, table peptide_spectrum_matches will have False for all rescued_ct_term_nt column values")
    #print(ms2r_df.head())
    
    fdr = 0.01
    def iterate_psms():
            import ast
            print("parcing",ms2r_psm_path)
            for psm in parse_ms2r(ms2r_psm_path, report_ptmprobs, unimod_db_file):
                if psm['qvalue'] > fdr:
                    continue
                if psm["peptide"] not in ms2r_retained_peptides:
                    continue
                sub = ms2r_pep_df[(ms2r_pep_df["peptide"]==psm["peptide"])] # expect 1 row per peptide
                prot_ids = ';'.join(
                    ast.literal_eval(sub["prot_ids"].iloc[0]) # prot_ids should account on rescued_ct_term_nt
                )
                rescued_ct_term_nt = sub["rescued_ct_term_nt"].any() if "rescued_ct_term_nt" in sub.columns.to_list() else False
                pep_type = sub["pep_type"].iloc[0]
                pep_type = pep_type=='semi-enzymatic'
                unique = sub["unique"].iloc[0] == "unique"
                yield {
                    **psm,
                    **mgf_blocks[psm['spectrum_id']],
                    **report_blocks[psm['spectrum_id']],
                    "prot_ids" : prot_ids, #dtype str
                    'experiment_name': experiment.experiment_name,
                    'study_name': experiment.dataset_identifier, #study_name
                    # add new (v3) columns
                    "rescued_ct_term_nt" : rescued_ct_term_nt, #dtype bool
                    'pep_type': pep_type, #dtype bool
                    'is_unique': unique, #dtype bool

                }

    #if not parallelize_within_experiment:
    yield from iterate_psms()
    #else:
    #    max_workers = 8
    #    print(f"will use {max_workers} workers")
    #    with ProcessPoolExecutor(max_workers=max_workers) as p:
    #        for res in p.map(iterate_psms()): #works?
    #            yield res

def get_peptides_info(kiwi):
    peptides_set = set()
    with open(kiwi) as f:
        for line in f:
            parts = line.strip().split(', ')
            key = parts[0]
            u = parts[3]
            if key not in peptides_set:
                peptides_set.update(key)
                yield {"sequence": key , "is_unique" : u=="unique"}

def insert_peptide(pep, ms_results_db):
    # check if peptide in table
    peptide = pep['sequence']
    peptide_exists = ms_results_db.execute(f"select exists(select 1 from peptides where sequence = '{peptide}')").fetchone()[0]
    #print(peptide_exists)
    if not peptide_exists:
        values = ', '.join([f'"{pep[c]}"' if type(pep[c]) == str else str(pep[c]) for c in ['peptide_id', 'sequence', 'pep_type', 'is_unique']])
        ms_results_db.execute(f'insert into peptides values ({values});')
    else:
        print(f"WARNING: peptide {peptide} is already in `peptides` table - skipping")

def populate_default_peptides_table(kiwi, ms_results_db, rerun=False):
    #from openprot_pipelines.mass_spec.entrapment_filtration import get_kiwi_dict
    print(f"populate peptides table in {ms_results_db}") 
    
    peptide_id_gen = incremental_id()
    pep_type = 0 # from kiwi - always enzymatic

    # should we include protein_seq_id in table ?
    # should it be a separate db (outside ms_results_db)?

    with SqliteHelper(ms_results_db) as db:

        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)

        # check if table table exist
        table_nrows= db.execute("select count(*) from peptides").fetchone()[0]
        print(table_nrows)
        if table_nrows:
            print(f"WARNING: table `peptides` is not empty. Number of rows: {table_nrows}. Rerun: {rerun}")

        if rerun or table_nrows==0:
            for pep in get_peptides_info(kiwi):
                pep["peptide_id"] = next(peptide_id_gen)
                pep["pep_type"] = pep_type
                insert_peptide(pep, db)
        


def populate_unimod_db(unimod_db_file):
    import pandas as pd
    
    with SqliteHelper(unimod_db_file, delete_if_exists=True) as db:

        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-unimod.sql")
        db.invoke_script(schema_file)

        unimod_mininfo = os.path.join(os.path.dirname(__file__), "dmo_params", "mods", "unimod_mininfo.tsv")

        unimod_df = pd.read_csv(unimod_mininfo, sep="\t")
        # rename columns to match db schema
        unimod_df.columns = ["full_name","specificity","position_scope","mass","mod_type","modfactory_name","unimod_id","code_name"]
        # ignore last column
        unimod_df = unimod_df[unimod_df.columns[:-1]]
        # add flags (when multiple, separate by | )
        unimod_df["flags"] = unimod_df["full_name"].apply(lambda x: "substitution" if "substitution" in x else None)
        # add links to unimod
        base="https://www.unimod.org/modifications_view.php?editid1="
        unimod_df["unimod_link"] = unimod_df["unimod_id"].apply(lambda x: base+str(x))
        # add modification_id based on sorted mass
        unimod_df.sort_values("mass", inplace=True)
        unimod_df.reset_index(drop=True, inplace=True)
        unimod_df["modification_id"] = unimod_df.index

        unimod_df.to_sql(
            "unimod",
            db,
            if_exists="replace",
            index=False,
        )

def insert_semienz_peptide(psm, ms_results_db):
    pep_type = 1
    # has to be the last index!!! - correct!
    new_peptide_id = ms_results_db.execute("select p.peptide_id from peptides p").fetchone()
    pep={'peptide_id':new_peptide_id,
            'sequence':psm['peptide'],
            'pep_type':pep_type,
            'is_unique':psm['is_unique']
            }
    insert_peptide(pep, ms_results_db)

def regen_tables(tables_to_rerun, db):
    query = "drop table if exists "
    for table in tables_to_rerun:
        db.execute(query+table)

def create_and_populate_ms_results_db(good_psms_tsv_dir_iterable, ms_results_db, experiment, unimod_db_file):
    psm_id_gen = incremental_id()
    prot_psm_id_gen = incremental_id()
    psm_mod_id_gen = incremental_id()
    print(f"will populate {ms_results_db} with good PSMs")

    with SqliteHelper(ms_results_db) as db: #do not delete db as peptides table is long

        # rerun
        tables_to_rerun = ["peptide_spectrum_matches", "psm_modifications", "detection_per_prot"]
        regen_tables(tables_to_rerun, db)

        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)

        for study_out_tsv_dir in good_psms_tsv_dir_iterable:
            print(f"will digest psms in {study_out_tsv_dir}")
            #@vvsbiocode looks like this function was not always here, because it assumes that the tsvs are already ready for insertion... (or they were filtered by a different code that I cant find)
            # this function updates only `detection_per_prot` table
            # ah ok, the inner function `insert_psm()` inside `filter_psm_tsv_rows()` also updates `peptide_spectrum_matches` table
            # so next tables of ms-results-{sn}.db are not populated by this code: `peptides` , `detection_summary` ~~~ do we need them?
            # I will add also a table `peptides_positions` and add columns existing tables
            #populate_db_with_good_psms(study_out_tsv_dir, psm_id_gen, prot_psm_id_gen, db, protein_seq_id_to_type_dict, single_tsv)

            #@vvsbiocode to start from actually parsing I probably need this function `extract_all_good_psms_of_study_into_tsvs_per_experiment()`
            # but I first need to get all input arguments...
            # `dataset_identifier` can be found in `study_out_tsv_dir`
            # `studies_metadata_db_file` is path to `studies_meta_data_db` which has tables `studies` and `experiments`. 
            #       The schema is in ms-schema-studies-meta-data.sql . It should be populated by `digest_sample_sheets()` in funcs.py (I guess this is outdated?).
            #       Maybe instead I should use StudiesWorkChunks class from samplesheets.py similar to dag.py ?? ("experiments = studies_chunk.experiments_as_list()")
            # `MS_MGF_DIR`- root to all mgf files by studies
            # `pipeline_instance_dir` - required by `gen_experiments_in_study()` to make path to task results, same as in `study_out_tsv_dir`
            # is taken from env?

            #@vvsbiocode temporal solution
            dataset_identifier = experiment.dataset_identifier #study_out_tsv_dir.split("/")[-1].split("-")[3]
            studies_metadata_db_file = None
            # dir parent to ../output/task
            #pipeline_instance_dir = os.path.dirname(os.path.dirname(study_out_tsv_dir)) # available in function level-up
            print(dataset_identifier, studies_metadata_db_file, pipeline_instance_dir)
            #break
            #@vvsbiocode make itterator on experiment_name here, so no need in `gen_experiments_in_study()` inside next function

            # extract_all_good_psms_of_study_into_tsvs_per_experiment(
            #     species_sn, dataset_identifier, studies_metadata_db_file, MS_MGF_DIR,
            #     pipeline_instance_dir, study_out_tsv_dir, N=None, time_logger=None,
            #     parallelize_process_per_experiment=True, experiment_name=None
            # )
            
            #@vvsbiocode
            # Actually, this big function is best suited outside of current one
            # And I do not need this big function at all, because we have already filtered data
            # The only missing part is selection of nessesary feilds which is handled by `process_expriment_psms()`
            # end I have to account on that we have two filtered files: for can and nc
            #
            # Even better: I can handle all of that inside here before `populate_db_with_good_psms()`
            print("hi")
            # hoe to parallelise this?
            line_in_tsv = 0
            for psm in transform_filtered_ms2r(study_out_tsv_dir, experiment, unimod_db_file):
                # insert semi-enzymatic peptides into `peptides` table
                if psm['pep_type']:
                    insert_semienz_peptide(psm, db)
                # find existing peptide_id from `peptides` table
                psm['peptide_id'] = db.execute(f"select p.peptide_id from peptides p where p.sequence = '{psm['peptide']}'").fetchone()
                # next do similar as `populate_db_with_good_psms()`
                # this partialy takes on function `read_psm_tsv()`, skip feilds selection and dtype assigment (done above)
                psm["line_in_tsv"] = line_in_tsv # in ms2out.psms.tsv of s0 
                print(line_in_tsv)
                line_in_tsv += 1 #is it needed?
                # this partialy takes on function `filter_psm_tsv_rows()`, 
                # its okay that I skipp 'is_gene_specific' filtering?
                psm['psm_id'] = next(psm_id_gen)
                insert_psm(psm, db)
                # populate detection_per_prot
                protein_seq_ids = [int(x) for x in psm.pop('prot_ids').split(';')]
                for protein_seq_id in protein_seq_ids: # would it be better to do this with yeild?
                    prot_psm = {'protein_seq_id':protein_seq_id, **psm}
                    prot_psm['prot_psm_id'] = next(prot_psm_id_gen)
                    insert_prot_psm(prot_psm, db)
                # new: populate psm_modification table - all psm mods at once
                # ['psm_id', 'psm_mod_id', ('mod_pep_pos', 'modification_id', 'mod_bestpos_score')]
                psm_mods = [(psm['psm_id'], next(psm_mod_id_gen), _3, _4, _5) for _3, _4, _5 in psm['modifications_info_tuple']]
                print(psm_mods)
                insert_mods(psm_mods, db)

def assign_modcat(n_studies):
    # rethink values ! placeholders for now
    n = 10 ; m=3
    if n_studies > n: return 0 #gold
    elif n_studies < n and n_studies > m: return 1 #silver
    else: return 2 #bronze

def insert_protmod(pm, ms_results_db):
    values = ', '.join([str(pm[c]) for c in ['protmod_id', 'protein_seq_id', 'modification_id', 'mod_pep_pos', 'mod_category']])
    ms_results_db.execute(f'insert into protein_modification_summary values ({values});')
    

def populate_protein_modification_summary(species_sn, pg_pipeline_instance_dir, ms_results_db, unimod_db_file):
    # aasignation rule: correct?
    # give modification to all canonical if peptide maps to at least one canonical
    # else give to non-canonical
    # Alternatively? : do not give modification to any protein for peptides mapping to both can and nc ; give to one class when peptide maps to one class
    
    with SqliteHelper(ms_results_db) as db:
        # rerun
        tables_to_rerun = ["protein_modification_summary"]
        regen_tables(tables_to_rerun, db)

        #  CHECK IF CAN BE DONE EFFITIANTLY!!
        # itterate through unique values protein_seq_id of `detection_per_prot` table
        # protein_seq_ids = db.execute("select distinct d.protein_seq_id from detection_per_prot d").fetchone()
        # for protein_seq_id in protein_seq_ids:
        #     # get protein sequence from `pg`
        #     # check!!
        #     db_pg = cached_lazy_db.get(pg_pipeline_instance_dir, species_sn)
        #     protein_seq = db_pg.execute("select tt.protein_seq from g_t_tt.transcript_translation tt where tt.protein_seq_id = ?", protein_seq_id).fetchone()
            
        #     # key lvl 1 : (modification_id, mod_prot_pos) ; keys lvl 2: psm_count , n_studies
        #     modpos_dict = {'psm_count': 1 , 'studies': 0}
        #     protmodsum_dict = {}            
            
        #     for psm_id in db.execute("select d.psm_id from detection_per_prot d where d.protein_seq_id = ?", protein_seq_id).fetchone():
        #         # get peptide from `peptide_spectrum_matches`
        #         peptide = db.execute("""select p.peptide 
        #                             from peptides p
        #                             join peptide_spectrum_matches psm on psm.peptide_id = p.peptide_id
        #                             where psm.psm_id = ?""", psm_id).fetchone()
        #         # get peptide position in protein to infer modification position in protein
        #         pep_start = protein_seq.index(peptide)

        #         for modification_id, mod_pep_pos in db.execute("""select pm.modification_id, mod_pep_pos
        #                     from psm_modifications pm 
        #                     where pm.psm_id = ?""", psm_id).fetchone():
        #             mod_prot_pos = pep_start + mod_pep_pos
        #             key = ()
        #             if key not in protmodsum_dict:
        #                 protmodsum_dict[key] = 


        # join type revise !
        # get peptide sequence from `peptides` by peptide_id of `peptide_spectrum_matches` selected on psm_id from `psm_modifications`
        # get protein_seq_id from `detection_per_prot` by psm_id from `psm_modifications`
        protmodsum_dict = {} # key - tuple, values - ...
        # here expecting all value combinations to appear once (distinct)
        # concider that same protein position may have different modifications on different peptides
        for protein_seq_id, peptide, peptide_id, modification_id, mod_pep_pos in db.execute("""
                                                                    select distinct prot.protein_seq_id pep.sequence, psm.peptide_id, m.modification_id, m.mod_pep_pos
                                                                    from psm_modifications m
                                                                    join peptide_spectrum_matches psm on m.psm_id = psm.psm_id
                                                                    where  detection_per_prot d d.psm_id = m.psm_id
                                                                   where peptides pep pep.peptide_id = psm.peptide_id
                                                                    """).fetchone():
            # get protein sequence from `pg`
            # check!!
            db_pg = cached_lazy_db.get(pg_pipeline_instance_dir, species_sn)
            protein_seq = db_pg.execute("select tt.protein_seq from g_t_tt.transcript_translation tt where tt.protein_seq_id = ?", protein_seq_id).fetchone()
            # get peptide position in protein to infer modification position in protein
            mod_prot_pos = protein_seq.index(peptide) + mod_pep_pos
            
            key = (protein_seq_id, modification_id, mod_pep_pos)
            if key not in protmodsum_dict[key]:
                protmodsum_dict[key] = {'psm_count': 0 , 'n_studies': 0}
            # select all studies where psms with this peptide_id, modification_id, mod_pep_pos - count psm and studies
            psm_study = db.execute("""
                                                select m.psm_id, psm.study_id
                                                from psm_modifications m
                                                join peptide_spectrum_matches psm on m.psm_id = psm.psm_id
                                                where psm.peptide_id = ? and m.modification_id = ? and m.mod_pep_pos = ?
                                                """).fetchone()
            import numpy as np
            new_counts = {'psm_count': len(psm_study) , 'studies': np.unique(np.array(psm_study)[:,1])}
            protmodsum_dict[key]['psm_count'] += new_counts['psm_count']
            protmodsum_dict[key]['studies'].append(new_counts['psm_count'])
            
        # insert after collecting all info
        protmod_id_gen = incremental_id()
        for key in protmodsum_dict:
            protein_seq_id, modification_id, mod_pep_pos = key
            pm = {
                'protmod_id' : next(protmod_id_gen),
                'protein_seq_id' : protein_seq_id,
                'modification_id' : modification_id,
                'mod_pep_pos' : mod_pep_pos,
                'n_studies':np.nunique(protmodsum_dict[key]['studies'])
            }
            pm['mod_category'] = assign_modcat(pm['n_studies'])
            insert_protmod(pm, db)

    
#@vvsbiocode
new_tsvs = """
ms-filter-SC-PXD011929-20171013_OR15_Ag2_Leijt008_SA_Yeast_10_reinjected
""".strip().split("\n")

from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
from pathlib import Path

# TODO: do not foget to adress diff_match_other_search​ feild for ui!!

if __name__ == '__main__':

    new_tsvs = [
        os.path.join("/project/def-xroucou/openprot-v3/ms", "SC-g-a-filter", "output", d)
        for d in new_tsvs
    ]

    #@vvsbiocode temporal solution? best if taken from env?
    MS_MGF_DIR = "/home-vhost32/xroucou_group/no_backup/public_data"

    ms_results_db='/project/def-xroucou/openprot-v3/valeria-openprot/mytests/ms_results-SC-test.db'

    # before iterating on experiments, populate unimod.db
    unimod_db_file = "/project/def-xroucou/openprot-v3/valeria-openprot/mytests/test_unimod.db"
    populate_unimod_db(unimod_db_file)

    #@vvsbiocode TODO: code in work_chunks here?
    # tmp? form dag.py
    # guess
    chunk_name = "SC-g-a"
    pipeline_instance_dir = "/project/def-xroucou/openprot-v3/ms/SC-g-a"

    # from dag.py
    pipeline_instance_dir = Path(pipeline_instance_dir) #dsl.pipeline_instance_dir()

    studies_chunk = StudiesWorkChunk.create_from_chunk_name(chunk_name) #pipeline_instance_dir.name

    studies_chunk.load_extra_filter_from_env_if_exists()

    experiments = studies_chunk.experiments_as_list()
    
    # populate peptide table for each species if not exist from kiwi results
    # during experiment itteration uppend identified semi-tryptic peptides
    kiwi = "/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-SC-TnP/digested_db.txt"
    populate_default_peptides_table(kiwi, ms_results_db, rerun=False) # has to containe peptides of one species!

    test = "20171013_OR15_Ag2_Leijt008_SA_Yeast_10_reinjected"

    for experiment in experiments:
        if experiment.experiment_name != test: continue
        print(experiment)
        species_sn = experiment.species_sn

        create_and_populate_ms_results_db(
            #species_sn=species_sn,
            #pg_pipeline_instance_dir='/openprot-pipelines-ssd/v3.0/pg/',
            good_psms_tsv_dir_iterable=new_tsvs,
            ms_results_db=ms_results_db, # TODO: per dmo and closed?
            experiment=experiment,
            unimod_db_file=unimod_db_file
        )

    # TODO: when all experiments of species are populated
    populate_protein_modification_summary(
        species_sn=species_sn,
        pg_pipeline_instance_dir='/openprot-pipelines-ssd/v3.0/pg/',
        ms_results_db=ms_results_db,
        unimod_db_file=unimod_db_file
    )

#@vvsbiocode
# """    pg_pipeline_instance_dir = "/openprot-pipelines/pg"

#     good_psms_tsv_file_iglob_iterator = [
#         None
#     ]

#     create_and_populate_ms_results_db(
#         "HS",
#         pg_pipeline_instance_dir,
#         good_psms_tsv_file_iglob_iterator,
#         "/openprot-pipelines/test-4j.db",
#         single_tsv="/openprot-pipelines/ms-1/output/ms_filter-good-psms-in-study-BioPlex_1.HS/b3779_psms.tsv"
#     )"""

