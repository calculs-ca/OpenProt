import mmap
import csv
import os
import glob
import shutil
import sqlite3
import traceback
from os.path import join as opj
from openprot_pipelines.databases import Databases
from openprot_pipelines.utils import TimeLogger, SqliteHelper, LocalizedFile, get_file_block
from openprot_pipelines.mass_spec.query_specificity import query_specificity
from concurrent.futures import ProcessPoolExecutor
import re
import itertools as itt
from tqdm import tqdm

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


def sanitize_spectrum_title(st):
    if 'scan=' in st:
        return st.split('scan=')[-1]
    return st



def incremental_id(num=0):
    #num = 0 # to start id from the middle, pass the next num to be inserted
    while True:
        yield num
        num += 1

def insert_psm(psm, ms_results_db, search_mode):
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
    table = "peptide_spectrum_matches" if search_mode=="cs" else "peptide_spectrum_matches_DMO" if search_mode=="dmo" else "na"
    ms_results_db.execute(f'insert into {table} values ({values});')


def insert_prot_psm(prot_psm, ms_results_db, search_mode):
    values = [prot_psm[c] for c in ['prot_psm_id', 'protein_seq_id', 'psm_id']]
    values = ', '.join([f'"{x}"' if type(x) == str else str(x) for x in values])
    table = "detection_per_prot" if search_mode=="cs" else "detection_per_prot_DMO" if search_mode=="dmo" else "na"
    ms_results_db.execute(f'insert into {table} values ({values});')


def insert_mods(psm_mods, ms_results_db, search_mode):
    # ['psm_id', 'psm_mod_id', 'mod_pep_pos', 'modification_id', 'mod_bestpos_score']
    table = "psm_modifications" if search_mode=="cs" else "psm_modifications_DMO" if search_mode=="dmo" else "na"
    query = f'insert into {table} values (?, ?, ?, ?, ?);'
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

def select_modid_from_unimoddb(unimod_id, specificity, position_scope, unimod_db_file):
    query = "select u.modification_id from unimod u where u.specificity = ? and u.position_scope = ? and u.unimod_id = ?"
    with SqliteHelper(unimod_db_file) as unimod_db:
        modification_id = unimod_db.execute(
            query, (specificity, position_scope, unimod_id)
        ).fetchone()
        modification_id = modification_id[0] if modification_id else None
    return modification_id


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
            #print(query, (term, unimod_id))
            modification_id = unimod_db.execute(
                query, (term, unimod_id)
            ).fetchone()
            modification_id = modification_id[0] if modification_id else None
            #print(modification_id)

        # if none, select by specificity
        if not modification_id:
            #print(query, (specificity, unimod_id))
            modification_id = unimod_db.execute(
                query, (specificity, unimod_id)
            ).fetchone()
            modification_id = modification_id[0] if modification_id else None
            #print(modification_id)

    if modification_id or modification_id==0:
        return modification_id

    raise ValueError(f"Modification {unimod_id} on peptide {peptide} (position {position}) with specificity {specificity} and term {term} was not found in unimod.db")

def parse_ms2r(fpath, report_ptmprobs, unimod_db_file, fdr, ms2r_retained_peptides):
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

            if row['qvalue'] > fdr:
                    continue
            if row["peptide"] not in ms2r_retained_peptides:
                    continue
            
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

def get_pep(peptidoform):
    import re
    return re.sub(r"[^A-Z]", "", peptidoform.replace('UNIMOD',''))

def I_to_L(seq):
    return seq.replace('I', 'L')

def get_kiwi_dict_il(kiwi):
    kiwi_dict_il = {}
    with open(kiwi) as f:
        for line in f:
            parts = line.strip().split(', ')
            key_il = I_to_L(parts[0])
            value = parts[1]
            u = parts[3]
            if key_il not in kiwi_dict_il:
                kiwi_dict_il[key_il] = [[], None]
            kiwi_dict_il[key_il][0].append(value)
            kiwi_dict_il[key_il][1] = u
    # recheck uniqueness, as kiwi , when assigning uniqueness, did not concider I->L
    for key_il, values in kiwi_dict_il.items():
        if len(set(values[0]))>1:
            kiwi_dict_il[key_il][1] = "non-unique"
        else:
            kiwi_dict_il[key_il][1] = "unique"
    return kiwi_dict_il



def mismatch_pattern(query, n, full_enz=True):
    import re
    from itertools import combinations
    alternatives = [re.escape(query)]  # 0 mismatches
    for k in range(1, n + 1):
        for positions in combinations(range(len(query)), k):
            pattern = []
            for i, char in enumerate(query):
                if i in positions:
                    pattern.append(".")  # mismatch position
                else:
                    pattern.append(re.escape(char))
            alternatives.append("".join(pattern))
    if full_enz:
        return re.compile("^(?:" + "|".join(alternatives) + ")$")
    else:
        return re.compile("(?:" + "|".join(alternatives) + ")")

# modified from entrapment_filtration.py
def get_proteins_ids_il(peptide, kiwi_dict_il, rescue_ct_term_nt, ct_term_nt_terminus, term_nt_map_ct_il, prots_nc_il):

    peptide_il = I_to_L(peptide)
    if peptide_il in kiwi_dict_il:
        # check if peptide assigment to proteins have to be corrected to only-non-canonical
        # in case it was detected with protein terminal modification characteristic only to non-canonical proteins in list
        if (peptide_il in term_nt_map_ct_il or peptide in term_nt_map_ct_il) and rescue_ct_term_nt:
            return str(term_nt_map_ct_il[peptide_il][1]), 'enzymatic', kiwi_dict_il[peptide_il][1]
        
        return str(kiwi_dict_il[peptide_il][0]), 'enzymatic', kiwi_dict_il[peptide_il][1]
    else:
        # check if rescue needed - already accounted for semi-enz
        if rescue_ct_term_nt:
            # select only non-canonical acessions from prots list that start/end with this peptide
            term = ct_term_nt_terminus
            prots = [prot_id for prot_id, prot_seq in prots_nc_il.items() if (not (peptide_il in prot_seq) and (prot_seq.startswith(peptide_il) if term=="n" else prot_seq.endswith(peptide_il)))]
        else: 
            prots = []
            for pep, l in kiwi_dict_il.items():
                if peptide_il in pep:
                    prots+=l[0]

        if len(prots) == 0:
            # explore a possability, that found sequence maps peptide with one "X" amino acid
            # from https://compomics.github.io/projects/compomics-utilities/wiki/IdentificationParametersCLI
            # -sequence_matching_x      The maximal share of Xs in a sequence, 0.25 means 25% of Xs, default is 0.25.
            sequence_matching_x = 0.25
            sequence_x_max = round(len(peptide_il)*sequence_matching_x)
            #peptide_il_xs_pattern = mismatch_pattern(peptide_il, sequence_x_max)
            # select from kiwi only peptides with X
            kiwi_dict_il_x = {k:v for k,v in kiwi_dict_il.items() if "X" in k and k.count("X")<=sequence_x_max}
            # select the matches with smallest number of Xs #bool(pattern.fullmatch("PEPTIDE"))
            # assume that the peptide is fully-enzimatic
            xs_matches = [(pep, bool(mismatch_pattern(peptide_il, n_xs).fullmatch(pep))) for n_xs in range(1,sequence_x_max+1) for pep in kiwi_dict_il_x if pep.count("X")==n_xs]
            xs_matches_pep = [pep for pep, match in xs_matches if match]
            if len(xs_matches_pep)>0:
                prots = [] # as it is Xs, fully enzimatic may match several peptides. take proteins of all of them
                for pep_x in xs_matches_pep:
                    prots += kiwi_dict_il_x[pep_x][0]
                logger.info(f"A new peptide matching X-tags peptides was found. {peptide_il}: {str(xs_matches_pep)} map to {str(prots)}")
                return str(prots), 'enzymatic', ("unique" if len(prots)==0 else "non-unique")
            else:
                # check if it is a semi-enzimatic match with Xs
                xs_matches_semi = [(pep, bool(mismatch_pattern(peptide_il, n_xs, False).fullmatch(pep))) for n_xs in range(1,sequence_x_max+1) for pep in kiwi_dict_il_x if pep.count("X")==n_xs]
                xs_matches_semi_pep = [pep for pep, match in xs_matches_semi if match]
                if len(xs_matches_semi)>0:
                    prots = []
                    for pep_x in xs_matches_semi_pep:
                        for pep, l in kiwi_dict_il_x.items():
                            if pep_x in pep:
                                prots+=l[0]
                        logger.info(f"A new peptide matching X-tags peptides was found. {peptide_il}: {str(xs_matches_semi_pep)} map to {str(prots)}")
                        return str(prots), 'semi-enzymatic', ("unique" if len(prots)==0 else "non-unique")
                else:
                    raise ValueError(f'WARNING NOTHING FOUND {peptide} / {peptide_il}')
        if len(prots) > 1:
            return str(prots), 'semi-enzymatic', 'non-unique'
        else:
            return str(prots), 'semi-enzymatic', 'unique'

#@vvsbiocode
def transform_filtered_ms2r(study_out_tsv_dir, work_chunk_name, experiment, unimod_db_file, search_mode="cs" ): #kiwi_dict_il, term_nt_map_ct, term_nt_map_ct_il, prots_nc_il, search_mode="cs"):
    # reworked process_expriment_psms()
    # this function has to filter PSMs at 1% level and select those retained on peptide level after entrapment_filtration
    import pandas as pd
    mgf_path = os.path.join(MS_MGF_DIR, experiment.dataset_path)
    mgf_blocks = get_mgf_blocks(mgf_path)

    seed="s0"
    search_mode_task = "ms" if search_mode=="cs" else "msdmo" if search_mode=="dmo" else "na"
    task_key = f"{search_mode_task}-{experiment.species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{experiment.normalized_enzyme_list}-{seed}"
    report_suffix = "_Extended_PSM_Annotation_Report.txt"
    #report_path = os.path.join(study_out_tsv_dir, experiment.experiment_name + report_suffix)
    report_path = os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, work_chunk_name, "output", task_key , experiment.experiment_name + report_suffix)
    report_blocks , report_ptmprobs = get_ms_report_blocks_and_ptmprobs(report_path) # select modification localisation scores from report
    #print(len(mgf_blocks), len(report_blocks), len(report_ptmprobs))
    if mgf_blocks and report_blocks:
        print("retrieved spec block successfully")
        #print(mgf_blocks)
        #print(report_blocks)

    #return 1

    ms2r_psm_basename = "ms2out.psms.tsv"
    ms2r_psm_path = os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, work_chunk_name, "output", task_key, ms2r_psm_basename)
    #ms2r_psm_path = os.path.join(pipeline_instance_dir, "output", task_key , ms2r_psm_basename)

    # read and concatinate nc and can filtered files from s0
    # select retained peptides
    basenames = ["final-c-detection.tsv", "final-nc-detection.tsv"]
    ms2r_pep_df = pd.concat([pd.read_csv(os.path.join(study_out_tsv_dir, f), sep="\t") for f in basenames], ignore_index=True)
    # TODO: peptide column exists?
    # ms2r_pep_df["peptide"] = ms2r_pep_df['peptidoform'].apply(get_pep)
    ms2r_retained_peptides = set(ms2r_pep_df["peptide"].unique())
    #if "rescued_ct_term_nt" not in ms2r_pep_df.columns.to_list():
    #    print("WARNING: no column rescued_ct_term_nt. Database ms_results_db, table peptide_spectrum_matches will have False for all rescued_ct_term_nt column values")
    #print(ms2r_df.head())
    
    fdr = 0.01
    def iterate_psms():
            # import ast
            print("parcing",ms2r_psm_path)
            # filter out by q-value and peptide right away
            for psm in parse_ms2r(ms2r_psm_path, report_ptmprobs, unimod_db_file, fdr, ms2r_retained_peptides):
                sub = ms2r_pep_df[(ms2r_pep_df["peptide"]==psm["peptide"])] # expect 1 row per peptide
                # # remap peptides to protein_ids concidering I->L. For rescued_ct_term_nt==True it is unneeded(?check!?) because I->L was accounted
                # new_values = [
                #     get_proteins_ids_il(peptide, kiwi_dict_il, rescue_term_nt, ct_term_nt_terminus, term_nt_map_ct_il, prots_nc_il)
                #     for peptide, rescue_term_nt, ct_term_nt_terminus
                #     in zip(sub['peptide'], sub['rescue_term_nt'], sub['ct_term_nt_terminus'])
                # ]

                # sub[['prot_ids', 'pep_type', 'unique']] = pd.DataFrame(
                #     new_values, columns=['prot_ids', 'pep_type', 'unique'], index=sub.index
                # )
                # prot_ids = sub["prot_ids"].iloc[0]
                # prot_ids = ';'.join(
                #     ast.literal_eval(prot_ids) if isinstance(prot_ids, str) else  prot_ids
                # )
                # if prot_ids == "":
                #     print(f"EMPTY prot_ids. Skipp spectrum_id={psm['spectrum_id']}, peptide={psm['peptide']}")
                #     continue
                #if psm["peptide"]=="QERDPANLPWGSLK" or psm["peptide"]=="KEPVSDWTDDVEAR":
                #    print(psm)
                #    print(sub)
                rescued_ct_term_nt = sub["rescued_ct_term_nt"].any() if "rescued_ct_term_nt" in sub.columns.to_list() else False
                # pep_type = sub["pep_type"].iloc[0]
                # pep_type = int(pep_type=='semi-enzymatic')
                # remove flag from PSMs that do not have a protein terminal modification
                # give back canonical protein ids
                if rescued_ct_term_nt:
                    modifications_info_tuple = psm["modifications_info_tuple"]
                    prottermmods=[1 for mod_pep_pos, modification_id, _ in modifications_info_tuple if (mod_pep_pos==0 and (modification_id in modid_prot_n) ) or (mod_pep_pos==(len(psm["peptide"])+1) and (modification_id in modid_prot_c) )]
                #     # map back canonical proteins
                    if len(prottermmods)==0:
                #         peptide_il = I_to_L(psm["peptide"])
                #         print("giving back canonical protien ids to rescued_ct_term_nt=True peptide without terminal modifications")
                        rescued_ct_term_nt = False
                #         # logic from get_proteins_ids() of entrapment_filtration.py
                #         term = psm["ct_term_nt_terminus"]
                #         if pep_type: # semienz
                #             prot_ids = [prot_id for prot_id, prot_seq in prots_nc_il.items() if (not (peptide_il in prot_seq) and (prot_seq.startswith(peptide_il) if term=="n" else prot_seq.endswith(peptide_il)))]
                #         else:
                #             prot_ids = term_nt_map_ct_il[psm["peptide"]][2] if peptide_il in term_nt_map_ct_il  else term_nt_map_ct[psm["peptide"]][2]#canonical
                #         prot_ids = ";".join(prot_ids)
                #         print(psm["peptide"], pep_type, term, prot_ids, modifications_info_tuple)

                # unique = int(sub["unique"].iloc[0] == "unique")
                yield {
                    **psm,
                    **mgf_blocks[psm['spectrum_id']],
                    **report_blocks[psm['spectrum_id']],
                    # "prot_ids" : prot_ids, #dtype str
                    'experiment_name': experiment.experiment_name,
                    'study_name': experiment.dataset_identifier, #study_name
                    # add new (v3) columns
                    "rescued_ct_term_nt" : int(rescued_ct_term_nt), #dtype bool
                    # 'pep_type': pep_type, #dtype bool
                    # 'is_unique': unique, #dtype bool

                }

    #if not parallelize_within_experiment:
    yield from iterate_psms()
    #else:
    #    max_workers = 8
    #    print(f"will use {max_workers} workers")
    #    with ProcessPoolExecutor(max_workers=max_workers) as p:
    #        for res in p.map(iterate_psms()): #works?
    #            yield res

def check_default_peptides_table_completeness(ms_results_db, enzyme_species, species_sn):
    with SqliteHelper(ms_results_db) as db:
        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)
        completeness = {}
        reverse_enzyme_codes = {enzyme_code: enzyme for enzyme, enzyme_code in enzyme_codes.items()}
        for enzyme in enzyme_species:
            enzyme_code = enzyme_codes[enzyme]
            # check number of fully-enzymatic peptides for enzyme in database
            enzyme_fullenz_nrows = db.execute(f"select count(*) from peptides where enzyme_code = {enzyme_code} and pep_type = 0").fetchone()
            enzyme_fullenz_nrows = 0 if enzyme_fullenz_nrows is None else enzyme_fullenz_nrows[0]
            # check number of peptides in kiwi
            kiwi = get_kiwi_results_path(species_sn, enzyme)
            result = subprocess.run(
                f"cut -d',' -f1 {kiwi} | sort -u | wc -l",
                shell=True,
                capture_output=True,
                text=True,
                check=True
            )
            enzyme_kiwi_nrows = int(result.stdout.strip())
            print(enzyme, enzyme_code, enzyme_fullenz_nrows, enzyme_kiwi_nrows)
            completeness[enzyme_code] = {"Empty":enzyme_fullenz_nrows==0, "Complete": enzyme_fullenz_nrows == enzyme_kiwi_nrows}
        logger.info("\n".join([f"Enzyme {reverse_enzyme_codes[enzyme_code]} ({enzyme_code}): empty {v['Empty']}, complete {v['Complete']}" for enzyme_code, v in completeness.items()]))
        if all( v["Empty"] for _, v in completeness.items()):
            logger.info("The `peptides` table has no rows for fully-enzimatic peptides of any enzyme.")
            return 0
        elif all( v["Complete"] for _, v in completeness.items()):
            logger.info("All fully-enzimatic peptides from kiwi output were inserted into `peptides` table.")
            return 1
        else:
            logger.info("At least one enzyme kiwi output was not inserted completely into `peptides` table.")
            return 0

def quickly_populate_default_peptides_table(kiwi_path, peptides_path, enzyme_code, ms_results_db):
    # leave only first and forth column from csv file
    # substitute "unique" values with 1 and "non-unique" with zeros
    # deduplicate rows by first column
    # insert two columns before existing one. First is a number starting from user input (last peptide_id+1 in peptides table). Second one is enzyme_code value (same for every row)
    # insert fifth column with all values zeros (fully-enzimatic peptides)
    # insert file into sql
    import subprocess
    with SqliteHelper(ms_results_db) as db:
    
            # # check if table table exist
            # table_exists = db.execute("""
            #     select exists (
            #         select 1
            #         from sqlite_master
            #         where type = 'table'
            #         and name = ?
            #     )
            # """, ("peptides",)).fetchone()[0]
            # print(table_exists)
            # table_nrows = 0
            # if table_exists:
            #     print(bool(table_exists))
            #     table_nrows= db.execute(f"select count(*) from peptides where enzyme_code = {enzyme_code}").fetchone()[0]
            #     print(table_nrows)
            #     if table_nrows!=0:
            #         print(f"WARNING: table `peptides` is not empty for enzyme {enzyme_code}. Number of rows: {table_nrows}.")
            #         if rerun:
            #             print(f"Rerun {rerun}. The peptides table will be constructed from scratch with enzyme {enzyme_code} being first.")
            #             print(f"WARNING: if you already have PSMs-related tables populated, be sure that new peptide_ids match an enzyme and sequence from previous peptides table.")
            #             print(f"To avoid any problems, rerun psm population too, to update peptide_ids.")
            #             regen_tables(["peptides"], db)
            #         else:
            #             print(f"Rerun {rerun}. Aborting `peptides` table population. Values of peptides_id has to be continous. Better rerun full peptides table in full.")
            #             return 1

            schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
            db.invoke_script(schema_file)

            first_peptide_id = db.execute("select peptide_id from peptides order by peptide_id desc limit 1").fetchone()
            first_peptide_id = 0 if first_peptide_id is None else first_peptide_id[0]+1

            awk_script = r'''
            BEGIN {
                FS = ", "
                OFS = "\t"
                peptide_id = START_ID
            }

            {
                # Deduplicate by column 1
                if ($1 in seen)
                    next

                seen[$1] = 1

                # Convert column 4
                if ($4 == "unique")
                    uniqueness = 1
                else if ($4 == "non-unique")
                    uniqueness = 0
                else {
                    print "Unexpected value in column 4: " $4 > "/dev/stderr"
                    exit 1
                }

                # peptide_id, enzyme_code, peptide, uniqueness, fully_enzymatic
                print peptide_id, ENZYME_CODE, $1, uniqueness, 0

                peptide_id++
            }
            '''

            logger.info(f"Preparing `peptides` table insert from {kiwi_path}")

            with open(peptides_path, "w") as out:
                subprocess.run(
                    [
                        "awk",
                        "-v", f"START_ID={first_peptide_id}",
                        "-v", f"ENZYME_CODE={enzyme_code}",
                        awk_script,
                        kiwi_path,
                    ],
                    stdout=out,
                    check=True,
                )

            logger.info(f"Inserting {peptides_path} into `peptides` table with first peptide_id {first_peptide_id}")

            cmd = [
                "sqlite3",
                ms_results_db,
            ]

            sql = (
                ".mode tabs\n"
                f".import {peptides_path} peptides\n"
            )

            subprocess.run(
                cmd,
                input=sql,
                text=True,
                check=True
            )


# def get_peptides_info(kiwi):
#     peptides_set = set()
#     with open(kiwi) as f:
#         for line in f:
#             parts = line.strip().split(', ')
#             key = parts[0]
#             u = parts[3]
#             if key not in peptides_set:
#                 peptides_set.add(key)
#                 yield {"sequence": key , "is_unique" : int(u=="unique")}

def insert_peptide(pep, ms_results_db):
    # check if table is not empty
    table_nrows= ms_results_db.execute("select count(*) from peptides").fetchone()[0]
    if table_nrows:
        # check if peptide in table
        peptide = pep['sequence']
        enzyme_code = pep['enzyme_code']
        peptide_exists = ms_results_db.execute(f"select exists(select 1 from peptides where sequence = '{peptide}' and enzyme_code = {enzyme_code})").fetchone()[0]
        #print(peptide_exists)
        if peptide_exists:
            print(f"WARNING: peptide {peptide} is already in `peptides` table - skipping")
            return
    values = ', '.join([f'"{pep[c]}"' if type(pep[c]) == str else str(pep[c]) for c in ['peptide_id', 'enzyme_code', 'sequence', 'pep_type', 'is_unique']])
    ms_results_db.execute(f'insert into peptides values ({values});')
        

# def populate_default_peptides_table(peptide_id_gen, enzyme_code, kiwi, ms_results_db, rerun=False):
#     #from openprot_pipelines.mass_spec.entrapment_filtration import get_kiwi_dict
#     print(f"populate peptides table in {ms_results_db}") 
    
#     pep_type = 0 # from kiwi - always enzymatic

#     # should we include protein_seq_id in table ?
#     # should it be a separate db (outside ms_results_db)?

#     with SqliteHelper(ms_results_db) as db:

#         # check if table table exist
#         table_exists = db.execute("""
#             select exists (
#                 select 1
#                 from sqlite_master
#                 where type = 'table'
#                 and name = ?
#             )
#         """, ("peptides",)).fetchone()[0]
#         print(table_exists)
#         table_nrows = 0
#         if table_exists:
#             print(bool(table_exists))
#             table_nrows= db.execute("select count(*) from peptides").fetchone()[0]
#             print(table_nrows)
#             print(f"WARNING: table `peptides` is not empty. Number of rows: {table_nrows}. Rerun: {rerun}")

#         if rerun or table_nrows==0:
#             # rerun
#             print("REGEN")
#             regen_tables(["peptides"], db)
#             schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
#             db.invoke_script(schema_file)
#             for pep in get_peptides_info(kiwi):
#                 pep["peptide_id"] = next(peptide_id_gen)
#                 pep["pep_type"] = pep_type
#                 pep["enzyme_code"] = enzyme_code
#                 insert_peptide(pep, db)
        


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
        flags = {"substitution":["substitution"],
                 "residue_loss":["Loss of arginine", "Removal of initiator methionine", "Loss of Lysine", "glycine removal"]}
        unimod_df["flags"] = unimod_df["full_name"].apply(lambda x: "|".join(sorted([flag for flag, substrings in flags.items() if any( subs.lower() in x.lower() for subs in substrings) ])))
        # add links to unimod
        base="https://www.unimod.org/modifications_view.php?editid1="
        unimod_df["unimod_link"] = unimod_df["unimod_id"].apply(lambda x: base+str(x))
        # add modification_id based on sorted mass
        unimod_df.sort_values("mass", inplace=True)
        unimod_df.reset_index(drop=True, inplace=True)
        unimod_df["modification_id"] = unimod_df.index
        keys = (unimod_df["specificity"].astype(str) + "|" + unimod_df["position_scope"].astype(str) + "|" + unimod_df["mass"].astype(str) )
        mod_mass_spec_id = {key: i for i, key in enumerate(keys.unique())}
        unimod_df["mod_mass_spec_id"] = keys.map(mod_mass_spec_id)

        unimod_df.to_sql(
            "unimod",
            db,
            if_exists="replace",
            index=False,
        )

def insert_semienz_peptide(psm, ms_results_db):
    #pep_type = 1
    # has to be the last index!!! - correct!
    new_peptide_id = 1+ms_results_db.execute("select peptide_id from peptides order by peptide_id desc limit 1").fetchone()[0]
    #pep={'peptide_id':psm['peptide_id'],
    #        'sequence':psm['peptide'],
    #        'pep_type':pep_type,
    #        'is_unique':int(psm['is_unique'])
    #        }
    #print("+")
    psm["sequence"] = psm["peptide"]
    psm["peptide_id"] = new_peptide_id
    #print(psm)
    insert_peptide(psm, ms_results_db)

def regen_tables(tables_to_rerun, db):
    logger.info(f"Clear "+", ".join([f"`{t}`" for t in tables_to_rerun])+"tables.")
    query = "drop table if exists "
    for table in tables_to_rerun:
        db.execute(query+table)

def insert_psm_tsv(psm, tsv_writer):
    psm_table_cols = [
        'psm_id', 
        #'peptide_id', 
        'experiment_name', 
        'study_name', 
        'spectrum_id',
        'score', 
        'posterior_error_prob', 
        'spectrum_block_start', 
        'spectrum_block_end', 
        'spec_annotation_block_start',
        'spec_annotation_block_end',
        'qvalue',
        'rescued_ct_term_nt'
        ]
    values = [psm[c] for c in psm_table_cols]
    tsv_writer.writerow(values)

def insert_mods_tsv(psm_mods, tsv_writer):
    # ['psm_id', 'psm_mod_id', 'mod_pep_pos', 'modification_id', 'mod_bestpos_score']
    tsv_writer.writerows(psm_mods)

def select_good_psms(good_psms_dict, species_sn, unimod_db_file, search_mode): #, start_from):
    # init unique ids
    #psm_id_gen = incremental_id(num=start_from["psm_id_gen"])
    #prot_psm_id_gen = incremental_id(num=start_from["prot_psm_id_gen"])
    # psm_mod_id_gen = incremental_id(num=start_from["psm_mod_id"]) # TODO: inore psm_mod_id_gen! its wrongly populated

    ms_results_db = get_ms_results_db_path(species_sn)
    search_mode_task = "ms" if search_mode=="cs" else "msdmo" if search_mode=="dmo" else "na"

    # load non-canonical proteins accessions
    #prots_fasta = Path(pg_pipeline_instance_dir, f"output/pg_gen-prot-fasta-for-species.{species_sn}", f"proteome-{species_sn}.fasta")
    #canonicals_seq_pkl = os.path.join("/project/def-xroucou/openprot-v3", "ms", "entrap", "output", f"can-seq.{species_sn}", "canonicals_seq.pkl")
    #canonicals_seq = pkl.load(open(canonicals_seq_pkl, 'rb'))
    #prots_nc_il = {record.id: I_to_L(str(record.seq)) for record in SeqIO.parse(prots_fasta, "fasta") if record.id not in canonicals_seq}
    #del prots_fasta, canonicals_seq_pkl, canonicals_seq
    
    #logger.info(f"Populate {ms_results_db} with PSMs for {search_mode} search")

    #with SqliteHelper(ms_results_db) as db:
        # rerun, unless restart was passed
        # if all(num==0 or num is None for _, num in start_from.items()):
        #     #return 1
        #     tables_to_rerun = ["peptide_spectrum_matches", "psm_modifications", "detection_per_prot"]
        #     regen_tables(tables_to_rerun, db)
        # else:
        #     logger.info(f"Tables population will be restarted from "+", ".join([f"{k}={v}" for k,v in start_from.items()]))
        #     # filter good_psms_dict according to restart criteria, assuming same order for every itteration
        #     found = False
        #     for work_chunk_name in list(good_psms_dict):
        #         if found: break
        #         experiments = good_psms_dict[work_chunk_name]
        #         for i, exp in enumerate(experiments):
        #             if (exp.experiment_name == start_from["restart_experiment_id"] and exp.dataset_identifier == start_from["restart_study_id"] ):
        #                 # Remove experiments preceding start_from
        #                 good_psms_dict[work_chunk_name] = experiments[i:]
        #                 found = True
        #                 break
        #         if not found:
        #             # This entire work chunk precedes the start_from work chunk
        #             del good_psms_dict[work_chunk_name]
        #     if len(good_psms_dict)==0:
        #         logger.warning("After restart filtering, the good_psms_dict is empty. Aborting.")
        #         return 0
        #     logger.info(
        #         f"Will process {len(good_psms_dict)} work chunks and {n_experiments} experiments: "+", ".join([f"{wch} (n={len(exps)})" for wch, exps in good_psms_dict.items()])
        #     )

            
        #schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        #db.invoke_script(schema_file)

    psm_id_last = 0 ; psm_mod_id_last = 0
    work_chunk_done = 0
    for work_chunk_name, experiments in good_psms_dict.items():
        import csv
        import sys
        csv.field_size_limit(sys.maxsize) # for long rows

        # write tsvs per chunk
        work_chunk_psm_tsv = os.path.join(os.path.dirname(ms_results_db), f"{work_chunk_name}_{search_mode}.psm.tsv")
        if os.path.exists(work_chunk_psm_tsv): os.remove(work_chunk_psm_tsv)
        logger.info(f"Start writing peptide_spectrum_matches into {work_chunk_psm_tsv}")
        psm_f = open(work_chunk_psm_tsv, "w", newline="")
        psm_writer = csv.writer(psm_f, delimiter="\t")

        work_chunk_psm_mod_tsv = os.path.join(os.path.dirname(ms_results_db), f"{work_chunk_name}_{search_mode}.psm.mod.tsv")
        if os.path.exists(work_chunk_psm_mod_tsv): os.remove(work_chunk_psm_mod_tsv)
        logger.info(f"Start writing psm_modifications into {work_chunk_psm_mod_tsv}")
        psm_mod_f = open(work_chunk_psm_mod_tsv, "w", newline="")
        psm_mod_writer = csv.writer(psm_mod_f, delimiter="\t")

        logger.info(f"Digest work chunk {work_chunk_name}.")

        psm_id_start = psm_id_last # start from last psm_id from previous chunk
        psm_id_gen = incremental_id(num=psm_id_start)

        psm_mod_id_start = psm_mod_id_last
        psm_mod_id_gen = incremental_id(num=psm_mod_id_start)

        experiment_done = 0
        # previous_enzyme = None
        for experiment in experiments:
            logger.info(f"Digest experiment {work_chunk_name} : {experiment.experiment_name}")
            study_out_tsv_dir  = get_good_psms_tsv_dir(work_chunk_name, search_mode_task, species_sn, experiment)

            #enzyme = experiment.normalized_enzyme_list
            #enzyme_code = enzyme_codes[enzyme]

            # do not reload heavy variables if enzyme is same
            # if enzyme != previous_enzyme:
            #     kiwi = get_kiwi_results_path(species_sn, enzyme)
            #     kiwi_dict_il = get_kiwi_dict_il(kiwi) # used by get_protein_ids_il()
            #     # load table with potential protein-term-mod rescue peptides info
            #     term_nt_map_ct_tsv = os.path.join("/project/def-xroucou/openprot-v3", "ms", "entrap", "output", f"entrap-{species_sn}-{enzyme}", "term_nt_map_ct.tsv")
            #     term_df = pd.read_csv(term_nt_map_ct_tsv, sep="\t")
            #     term_nt_map_ct = (term_df.set_index("peptide")[["term", "prot_seq_id_nc", "prot_seq_id_can", "org_header"]].T.to_dict("list"))
            #     # the term_nt_map_ct was constracted considerng I>L, but just in case still transform the keys
            #     term_nt_map_ct_il = {}
            #     for key, values in term_nt_map_ct.items():
            #         new_key = I_to_L(key)
            #         if new_key not in term_nt_map_ct_il:
            #             term_nt_map_ct_il[new_key] = values
            #         else:
            #             # try to merge by terminus
            #             if values[0] == term_nt_map_ct_il[new_key][0]:
            #                 term_nt_map_ct_il[new_key][1]+=values[1]
            #                 term_nt_map_ct_il[new_key][2]+=values[2]
            #                 term_nt_map_ct_il[new_key][3]+=values[3]
            #             else: #use original peptide
            #                 logger.info(f"I->L duplicate was found in term_nt_map_ct {key}. Writing original peptide into term_nt_map_ct_il")
            #                 term_nt_map_ct_il[key] = values

            #line_in_tsv = 0
            for psm in transform_filtered_ms2r(study_out_tsv_dir, work_chunk_name, experiment, unimod_db_file, search_mode): #kiwi_dict_il, term_nt_map_ct, term_nt_map_ct_il, prots_nc_il, search_mode):
                # find existing peptide_id from `peptides` table
                # psm["enzyme_code"] = enzyme_code
                # # insert semi-enzymatic peptides into `peptides` table
                # if psm['pep_type']:
                #     insert_semienz_peptide(psm, db)
                # row = db.execute("SELECT peptide_id FROM peptides WHERE sequence = ? and enzyme_code = ?", (psm["peptide"], psm["enzyme_code"])).fetchone()
                # #print(row)
                # # if row is None, than it is a peptide, that was matched to proteins only thanks to I->L rule (otherwise it does not exist in the database)
                # # or thanks to X-tags mapping
                # # add this peptide to table and select peptide_id again
                # if row is None:
                #     insert_semienz_peptide(psm, db)
                #     row = db.execute("SELECT peptide_id FROM peptides WHERE sequence = ? and enzyme_code = ?", (psm["peptide"], psm["enzyme_code"])).fetchone()
                # psm["peptide_id"] = None # if row is None else row[0]
                # next do similar as `populate_db_with_good_psms()`
                # this partialy takes on function `read_psm_tsv()`, skip feilds selection and dtype assigment (done above)
                #psm["line_in_tsv"] = line_in_tsv # in ms2out.psms.tsv of s0 
                #print(line_in_tsv)
                #line_in_tsv += 1 #is it needed?
                # this partialy takes on function `filter_psm_tsv_rows()`, 
                # its okay that I skipp 'is_gene_specific' filtering?
                psm['psm_id'] = next(psm_id_gen)
                #print(psm)
                #insert_psm(psm, db, search_mode)
                insert_psm_tsv(psm, psm_writer)

                # populate detection_per_prot
                # protein_seq_ids = set([int(x) for x in psm['prot_ids'].split(';')])
                # for protein_seq_id in protein_seq_ids: # would it be better to do this with yeild?
                #     prot_psm = {'protein_seq_id':protein_seq_id, **psm}
                #     prot_psm['prot_psm_id'] = next(prot_psm_id_gen)
                #     insert_prot_psm(prot_psm, db, search_mode)
                # new: populate psm_modification table - all psm mods at once
                # ['psm_id', 'psm_mod_id', ('mod_pep_pos', 'modification_id', 'mod_bestpos_score')]
                psm_mods = [[psm['psm_id'], next(psm_mod_id_gen), _3, _4, _5] for _3, _4, _5 in psm['modifications_info_tuple'] if any((_3, _4, _5))]
                #print(psm_mods)
                #insert_mods(psm_mods, db, search_mode)
                insert_mods_tsv(psm_mods, psm_mod_writer)

            #previous_enzyme = enzyme
            experiment_done +=1
            logger.info(f"Finished experiment. Done {experiment_done}/{len(experiments)}")
        psm_id_last = psm["psm_id"]+1
        psm_mod_id_last = psm_mods[-1][1]+1
        work_chunk_done += 1
        logger.info(f"Finished work chunk. Done {work_chunk_done}/{len(good_psms_dict)}")
        psm_f.close()
        psm_mod_f.close()

        # handle permissions
        for path in [work_chunk_psm_tsv,work_chunk_psm_mod_tsv]:
            os.chown(path, uid, gid) # assign group
            mode = os.stat(path).st_mode # let write
            os.chmod(path, mode | stat.S_IWGRP)

def assign_modcat(pm, species_modcat_criteria, modenrich_experiments):
    #studies = pm["studies"]
    n_studies = pm["n_studies"]
    modification_id = pm["modification_id"]
    # select category assigment criteria based on the build size (number of datasests)
    n, m = species_modcat_criteria
    # if modification_id is one of those any the experiment enriched on - concider (check by experiment, as some study have mix enrich/non-enrich)
    # concider all modification_id in modenrich_experiments with same mass and specificity
    is_modenrich = any( modification_id in modenrich_experiments[experiment] for experiment in pm["experiments"] if experiment in modenrich_experiments)
    if n_studies >= n: return 0 #gold
    elif (n_studies >= m and n_studies < n) or is_modenrich: return 1 #silver
    else: return 2 #bronze

def insert_protmod(pm, ms_results_db):
    # only for DMO
    values = ', '.join([str(pm[c]) for c in ['protmod_id', 'protein_seq_id', 'modification_id', 'mod_prot_pos', 'psm_count', 'mod_category']])
    ms_results_db.execute(f'insert into protein_modification_summary_DMO values ({values});')

# def insert_protmod_nomodcat(pm, ms_results_db):
#     columns = ['protmod_id', 'protein_seq_id', 'modification_id', 'mod_prot_pos', 'psm_count']
#     values = ", ".join(str(pm[c]) for c in columns)
#     ms_results_db.execute(f"insert into protein_modification_summary ({', '.join(columns)}) values ({values});")
    
def get_build_size(species_sn):
    n_studies_in_chunk = [ len(work_chunk.studies) for work_chunk in StudiesWorkChunk.all_work_chunks() if work_chunk.species_sn == species_sn]
    return sum(n_studies_in_chunk)

def get_modcategory_criteria(species_sn):
    # set different n & m for builds of different size (like in UniProt)
    # number of datasets in a build to be considered small
    small_build = 20
    n_studies_species = get_build_size(species_sn)
    if n_studies_species <= small_build:
        n , m = 4 , 2
    else:
        n , m = 10, 5
    return (n, m)

def get_species_experiments(species_sn):
    sp_exp = []
    for work_chunk in StudiesWorkChunk.all_work_chunks():
        if work_chunk.species_sn == species_sn:
            sp_exp += work_chunk.experiments_as_list()
    return sp_exp

def get_modenrich_experiments(species_sn):
    # map samplesheets modification names to all modification_ids with same mass and specificity
    from openprot_pipelines.mass_spec.dag_dmo import DmoParams
    from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
    dmo_params = DmoParams()
    unimod_mininfo = dmo_params.unimod_mininfo
    species_experiments = get_species_experiments(species_sn)
    modenrich_experiments = {}
    # modifications from ./dmo_params/maps/mods_sample_sheet_to_unimodfactory.yaml list that experiments could be enriched on
    # TODO: idealy we would mark each experiment when they are PTM-enrichment
    mods_to_enrich = [
        "ADP  Ribose addition of C",
        "ADP  Ribose addition of D",
        "ADP  Ribose addition of E",
        "ADP  Ribose addition of H",
        "ADP  Ribose addition of K",
        "ADP  Ribose addition of R",
        "ADP  Ribose addition of S",
        "ADP  Ribose addition of T",
        "ADP  Ribose addition of Y",
        "Phosphorylation of S",
        "Phosphorylation of T",
        "Phosphorylation of Y",
        "Ubiquitination of K"
    ]
    for experiment in species_experiments:
        #experiment = experiment.experiment_name
        searchgui_args = gen_searchgui_args_from_samplesheet_row(experiment)
        dmo_args = dmo_params.gen_dmo_args_from_searchgui_args(experiment, searchgui_args)
        #print(dmo_args)
        modsenrich =  set(mod for mod in dmo_args['variable_mods_list'] if mod in mods_to_enrich)
        if len(modsenrich) > 0:
            # consider mods of same mass and specificity
            sub = unimod_mininfo[unimod_mininfo["unimodFactory_name"].isin(modsenrich)].drop_duplicates(['specificity','position_scope', 'monoisotopic_mass'])
            modification_ids = sub.merge(unimod_mininfo, on=['specificity','position_scope', 'monoisotopic_mass'])["modification_id_y"].unique().tolist()

            modenrich_experiments[experiment.experiment_name] = modification_ids
    return modenrich_experiments

def get_peptide_start_positions(protein_seq, peptide, cleavage_pattern, max_missed_cleavages=2, semi_enzymatic=False,):
    import re
    # Find all enzyme cleavage sites
    cleavage_sites = {0, len(protein_seq)}
    for match in re.finditer(cleavage_pattern, protein_seq):
        cleavage_sites.add(match.end())
    cleavage_sites = sorted(cleavage_sites)

    valid_positions = []
    # Find every occurrence
    for match in re.finditer(f"(?={re.escape(peptide)})", protein_seq):
        start = match.start()
        end = start + len(peptide)

        missed_cleavages = sum(
            start < site < end
            for site in cleavage_sites
        )

        if missed_cleavages > max_missed_cleavages:
            continue

        # Are terminus enzymatic?
        n_term_enzymatic = start in cleavage_sites
        c_term_enzymatic = end in cleavage_sites

        if semi_enzymatic:
            # At least one terminus must be enzymatic
            valid = n_term_enzymatic or c_term_enzymatic
        else:
            valid = n_term_enzymatic and c_term_enzymatic

        if valid:
            valid_positions.append(start)

    return valid_positions

def populate_protein_modification_summary(species_sn, pg_pipeline_instance_dir, ms_results_db):
    import numpy as np
    # select thresholds for assigning a modification on a protein position to either of categories: gold, silver, bronz
    # categories depend on number of same-species datasets modification was detected in
    species_modcat_criteria = get_modcategory_criteria(species_sn)

    # get a list of same-species experiments which were enriched on modification
    # currently such experiments are selected by presence of expected modifications in variable modifications column in sample sheets 
    # (Phospho, Ubiquitination, ADP-ribosilation etc.) + all modifications of same mass and specificity
    # Idealy, we would have all experiments marked (in sample sheets?) when they are PTM-enriched
    modenrich_experiments = get_modenrich_experiments(species_sn)

    with SqliteHelper(ms_results_db) as db:
        # rerun table population (delete table if exists) each time the function is invoked
        tables_to_rerun = ["protein_modification_summary"]
        regen_tables(tables_to_rerun, db)

        # create empty table
        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)

        # cach protein annotation sql dbs
        db_pg = cached_lazy_db.get(pg_pipeline_instance_dir, species_sn)

        # initialise a dictianary with structure
        # key 1 :  (protein_seq_id, modification_id, mod_prot_pos) -> this conciders that same protein position may have different modifications on different peptides
        # values : {"psm_count": int , "studies": [], "experiments": []}
        # size of a dictuanary depends on (i) number of proteins (ii) length of proteins (iii) number of PTMs in analyses
        protmodsum_dict = {}

        # match tables based on psm_id and peptide_id
        # select proteins IDs of PSMs with `detection_per_prot` table
        # select peptide sequence form `peptide` table
        # select PSM modifications ID and in-peptide position from `psm_modifications` table
        # here expecting all value combinations to appear once (distinct) 
        rows = db.execute("""
            select distinct d.protein_seq_id, pep.sequence, psm.peptide_id, m.modification_id, m.mod_pep_pos
            from psm_modifications m
            join peptide_spectrum_matches psm on m.psm_id = psm.psm_id
            join peptides pep on pep.peptide_id = psm.peptide_id
            join detection_per_prot d on d.psm_id = psm.psm_id
        """).fetchall()

        # itterate through modification+peptide+protein combinations
        for protein_seq_id, peptide, peptide_id, modification_id, mod_pep_pos in rows:
            # select protein sequence
            protein_seq_row = db_pg.execute(
                "select ps.sequence from all_prots.protein_seq ps where ps.protein_seq_id = ?",
                (protein_seq_id,),
            ).fetchone()
            protein_seq = protein_seq_row[0]
            #print(protein_seq_id, peptide, peptide_id, modification_id, mod_pep_pos)
            #print(protein_seq_row)
            #print(protein_seq)

            # get position of modification in protein
            # consider when peptide occures several times in one protein
            is_semi = db.execute(f"select pep_type from peptides where peptide_id = {peptide_id}").fetchone()
            enzyme_code = db.execute(f"select enzyme_code from peptides where peptide_id = {peptide_id}").fetchone()
            # code -> normalized name -> kiwi name -> cleavage regex
            cleavage_pattern = kiwi_cleavage_site[denormalized_enzyme_table[[name for name, code in enzyme_codes.items() if code==enzyme_code][0]]]
            inprot_positions = get_peptide_start_positions(protein_seq, peptide, cleavage_pattern, max_missed_cleavages=2, semi_enzymatic=is_semi,)
            mod_prot_positions = [ p + mod_pep_pos for p in inprot_positions] # 0-based
            # if modification is protein n/c terminal - leave only one position (most "left" (n, smallest) or most "right" (c, largest) )
            # double-check that the peptide is terminal
            is_modN_protein = modification_id in modid_prot_n
            is_modC_protein = modification_id in modid_prot_c
            if is_modN_protein and inprot_positions[0]==0:
                mod_prot_positions = [mod_prot_positions[0]]
            elif is_modC_protein and inprot_positions[-1]+len(peptide)==len(protein_seq):
                mod_prot_positions = [mod_prot_positions[-1]]
            print(is_semi, enzyme_code, is_modN_protein, is_modC_protein, inprot_positions, mod_prot_positions)
                
            # flag that modification will be split between several locations in the protein due to intra-protein multimapping of a peptide
            mod_pep_split = len(mod_prot_positions) > 1 # do not report as it becomes complecated (same mode&pos, but diff peptides -> yes/no split)
            
            keys = []
            for mod_prot_pos in mod_prot_positions:
                key = (protein_seq_id, modification_id, mod_prot_pos)
                keys.append(keys)
                if key not in protmodsum_dict:
                    protmodsum_dict[key] = {"psm_count": 0, "studies": [], "experiments": []}
            # get all PSMs with current peptide+modification+in-peptide position
            psm_study_rows = db.execute("""
                select distinct m.psm_id, psm.study_id, psm.experiment_id
                from psm_modifications m
                join peptide_spectrum_matches psm on m.psm_id = psm.psm_id
                where psm.peptide_id = ? and m.modification_id = ? and m.mod_pep_pos = ?
            """, (peptide_id, modification_id, mod_pep_pos)).fetchall()

            psm_study_arr = np.array(psm_study_rows)
            #print(psm_study_arr)
            new_psm_count = len(psm_study_rows)
            new_studies = list(np.unique(psm_study_arr[:, 1])) if new_psm_count > 0 else []
            #print(new_studies)
            new_experiments = list(np.unique(psm_study_arr[:, 2])) if new_psm_count > 0 else []
            
            # increment PSM count when an overlapping peptide with same modification+in-protein position is concidered
            for key in keys:
                protmodsum_dict[key]["psm_count"] += new_psm_count
                protmodsum_dict[key]["studies"].extend(new_studies)
                protmodsum_dict[key]["experiments"].extend(new_experiments)

            #break
        # populate a `protein_modification_summary` table
        # agregate modifications_id by mod_mass_spec_id
        protmodsum_dict_agg = {}
        for key in protmodsum_dict:
            protein_seq_id, modification_id, mod_prot_pos = key
            with SqliteHelper(unimod_db_file) as unimod_db:
                mod_mass_spec_id = unimod_db.execute(f"select mod_mass_spec_id from unimod where modification_id = {modification_id}").fetchone()[0]
            new_key = protein_seq_id, mod_mass_spec_id, mod_prot_pos
            if new_key not in protmodsum_dict_agg:
                protmodsum_dict_agg[new_key]=protmodsum_dict[key]
            else:
                protmodsum_dict_agg[new_key]["psm_count"] += protmodsum_dict[key]["psm_count"]
                protmodsum_dict_agg[new_key]["studies"].extend(protmodsum_dict[key]["studies"])
                protmodsum_dict_agg[new_key]["experiments"].extend(protmodsum_dict[key]["experiments"])

        protmod_id_gen = incremental_id()
        for key in protmodsum_dict_agg:
            protein_seq_id, mod_mass_spec_id, mod_prot_pos = key
            pm = {
                "protmod_id": next(protmod_id_gen),
                "protein_seq_id": protein_seq_id,
                "mod_mass_spec_id": mod_mass_spec_id,
                "mod_prot_pos": mod_prot_pos,
                "psm_count": protmodsum_dict_agg[key]["psm_count"],
                "studies": np.unique(protmodsum_dict_agg[key]["studies"]),
                "experiments": np.unique(protmodsum_dict_agg[key]["experiments"]),
            }
            pm["n_studies"] = len(pm["studies"])
            pm["mod_category"] = assign_modcat(pm, species_modcat_criteria, modenrich_experiments)
            #print(pm)
            insert_protmod(pm, db)

def populate_compare_searches_psms(ms_results_db):
    with SqliteHelper(ms_results_db) as db:
        # rerun table population (delete table if exists) each time the function is invoked
        tables_to_rerun = ["compare_searches_psms"]
        regen_tables(tables_to_rerun, db)

        # create empty table
        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)

        query = """
                INSERT INTO compare_searches_psms (
                    experiment_id,
                    scan_number,
                    psm_id_closed,
                    psm_id_dmo,
                    diff
                )
                WITH matched AS (
                    SELECT
                        COALESCE(c.experiment_id, d.experiment_id) AS experiment_id,
                        COALESCE(c.scan_number, d.scan_number) AS scan_number,

                        c.psm_id AS psm_id_closed,
                        d.psm_id AS psm_id_dmo,

                        c.peptide_id AS peptide_id_closed,
                        d.peptide_id AS peptide_id_dmo

                    FROM peptide_spectrum_matches c
                    FULL OUTER JOIN peptide_spectrum_matches_DMO d
                        ON  c.experiment_id = d.experiment_id
                        AND c.scan_number = d.scan_number
                ),

                mod_comparison AS (
                    SELECT
                        m.*,

                        CASE
                            -- PSM exists only in one search
                            WHEN m.psm_id_closed IS NULL
                            OR m.psm_id_dmo IS NULL
                            THEN 2

                            -- Peptide IDs differ
                            WHEN m.peptide_id_closed != m.peptide_id_dmo
                            THEN 1

                            -- Peptides match, check modifications
                            WHEN
                                NOT EXISTS (
                                    SELECT 1
                                    FROM psm_modifications cm
                                    WHERE cm.psm_id = m.psm_id_closed
                                    AND NOT EXISTS (
                                        SELECT 1
                                        FROM psm_modifications_DMO dm
                                        WHERE dm.psm_id = m.psm_id_dmo
                                            AND dm.mod_pep_pos = cm.mod_pep_pos
                                            AND dm.modification_id = cm.modification_id
                                    )
                                )

                                AND

                                NOT EXISTS (
                                    SELECT 1
                                    FROM psm_modifications_DMO dm
                                    WHERE dm.psm_id = m.psm_id_dmo
                                    AND NOT EXISTS (
                                        SELECT 1
                                        FROM psm_modifications cm
                                        WHERE cm.psm_id = m.psm_id_closed
                                            AND cm.mod_pep_pos = dm.mod_pep_pos
                                            AND cm.modification_id = dm.modification_id
                                    )
                                )

                            THEN 0

                            -- Peptides match but modifications differ
                            ELSE 1
                        END AS diff

                    FROM matched m
                )

                SELECT
                    experiment_id,
                    scan_number,
                    psm_id_closed,
                    psm_id_dmo,
                    diff
                FROM mod_comparison;
                """
        db.execute(query)

def get_kiwi_results_path(species_sn, enzyme):
    return os.path.join("/project/def-xroucou/openprot-v3", "ms", "entrap", "output", f"entrap-{species_sn}-{enzyme}", "digested_db.txt")

def get_good_psms_tsv_dir(work_chunk_name, search_mode_task, species_sn, experiment):
    return os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, f"{work_chunk_name}-filter", "output", f"ms-filter-{species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}")

def get_ms_results_db_path(species_sn):
    return os.path.join("/openprot-pipelines-ssd/v3.0", "ms", "output", f"ms_results-db.{species_sn}", f"ms-results-{species_sn}.db")

def select_psm_data(species_sn, chunk_name_filter, experiment_filter):
    good_psms_dict = {}
    for work_chunk in StudiesWorkChunk.all_work_chunks():
        if work_chunk.species_sn != species_sn: continue
        work_chunk_name = work_chunk.name
        # test run
        if chunk_name_filter and work_chunk_name != chunk_name_filter: continue
        good_psms_dict[work_chunk_name] = []
        experiments = work_chunk.experiments_as_list()
        for experiment in experiments:            
            # test run
            if experiment_filter and experiment.experiment_name != experiment_filter: continue
            good_psms_dict[work_chunk_name].append(experiment)
    return good_psms_dict

def get_restart_from_point(species_sn, search_mode, start_from):
    ms_results_db = get_ms_results_db_path(species_sn)
    with SqliteHelper(ms_results_db) as db:
        # select table depending on search_mode
        psm_table = "peptide_spectrum_matches" if search_mode=="cs" else "peptide_spectrum_matches_DMO" if search_mode=="dmo" else "na"
        is_empty = db.execute(f"select not exists (select 1 from {psm_table});").fetchone()[0]
        if is_empty:
            logger.warning(f"PSM-related tables are empty. Ignore RESTART_PSM_SN argument.")
            return start_from
        # get last experiment processed
        restart_experiment_id, restart_study_id = db.execute(f"select experiment_id, study_id from {psm_table} order by psm_id desc limit 1;").fetchone()
        start_from["restart_experiment_id"] = restart_experiment_id
        start_from["restart_study_id"] = restart_study_id
        logger.info(f"Population will restart from last study={restart_study_id}, experiment={restart_experiment_id}")
        # delete all rows of this experiment
        db.execute(f"delete from {psm_table} where experiment_id = ? and study_id = ?;", (restart_experiment_id, restart_study_id))
        logger.info(f"Number of rows deleted from {psm_table}: {db.execute('select changes();').fetchone()[0]}")
        # get new last psm_id + 1
        restart_psm_id = 1+db.execute(f"select psm_id from {psm_table} order by psm_id desc limit 1;").fetchone()[0]
        # delete rows from other tables with psm_id>= restart_psm_id
        dp_table = "detection_per_prot" if search_mode=="cs" else "detection_per_prot_DMO" if search_mode=="dmo" else "na"
        pm_table = "psm_modifications" if search_mode=="cs" else "psm_modifications_DMO" if search_mode=="dmo" else "na"
        db.execute(f"delete from {dp_table} where psm_id >= {restart_psm_id};")
        logger.info(f"Number of rows deleted from {dp_table}: {db.execute('select changes();').fetchone()[0]}")
        db.execute(f"delete from {pm_table} where psm_id >= {restart_psm_id};")
        logger.info(f"Number of rows deleted from {pm_table}: {db.execute('select changes();').fetchone()[0]}")
        # get new last prot_psm_id_gen+1 and psm_mod_id_gen+1
        restart_prot_psm_id = 1+db.execute(f"select prot_psm_id from {dp_table} order by prot_psm_id desc limit 1;").fetchone()[0]
        restart_psm_mod_id = 1+db.execute(f"select psm_mod_id from {pm_table} order by psm_mod_id desc limit 1;").fetchone()[0]
        # update _id counters
        start_from["psm_id_gen"] = restart_psm_id
        start_from["prot_psm_id_gen"] = restart_prot_psm_id
        start_from["psm_mod_id"] = restart_psm_mod_id
    return start_from

if __name__ == '__main__':

    from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
    from pathlib import Path
    import json
    import pandas as pd
    from Bio import SeqIO
    import pickle as pkl
    import subprocess
    import os
    import grp
    import pwd
    import stat
    import multiprocessing as mp

    uid = pwd.getpwnam("vvshazia").pw_uid
    gid = grp.getgrnam("def-xroucou").gr_gid

    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    logger = logging.getLogger(__name__)

    import argparse

    parser = argparse.ArgumentParser()

    parser.add_argument("--search-mode", choices=["cs", "dmo"], default="cs")

    parser.add_argument("--unimod-rerun", action="store_true")
    parser.add_argument("--peptides-rerun", action="store_true")
    parser.add_argument("--psms-rerun", action="store_true")
    parser.add_argument("--insertpsms-rerun", action="store_true")
    parser.add_argument("--detectprot-rerun", action="store_true")
    parser.add_argument("--protmod-rerun", action="store_true")
    parser.add_argument("--comsearchs-rerun", action="store_true")

    parser.add_argument("--restart-psm-sn", default=None)

    parser.add_argument("--species-sn-filter", default=None)
    parser.add_argument("--chunk-name-filter", default=None)
    parser.add_argument("--experiment-filter", default=None)
    parser.add_argument("--enzyme-filter", default=None)

    args = parser.parse_args()

    SEARCH_MODE = args.search_mode
    search_mode_task = "ms" if SEARCH_MODE=="cs" else "msdmo" if SEARCH_MODE=="dmo" else "na"

    # rerun settings
    UNIMOD_RERUN = args.unimod_rerun # rerun unimod database population
    PEPTIDES_RERUN = args.peptides_rerun # rerun `peptides` table population
    PSMS_RERUN = args.psms_rerun # rerun PSM-related tsv generation
    INSERTPSMS_RERUN = args.insertpsms_rerun # rerun PSM-related tables population
    RESTART_PSM_SN = args.restart_psm_sn #"HS" # species_sn for which start PSM-related tables population from last experiment
    DETECTPROT_RERUN = args.detectprot_rerun # rerun protein_ids mapping per PSM and detection_per_prot population
    PROTMOD_RERUN = args.protmod_rerun # rerun `protein_modification_summary` table
    COMSEARCHS_RERUN = args.comsearchs_rerun # rerun `compare_searches_psms` population
    
    logger.info(
        f"Scedualed runs: search={SEARCH_MODE}, "
        f"unimod db={UNIMOD_RERUN}, "
        f"`peptides` table={PEPTIDES_RERUN}, "
        f"PSM-related tsv={PSMS_RERUN}, "
        f"PSM-related tables={INSERTPSMS_RERUN}, "
        f"`detection_per_prot` tables={INSERTPSMS_RERUN}, "
        f"Launch PSM-related tables from last experiment={RESTART_PSM_SN}"
        f"`protein_modification_summary_DMO` table={PROTMOD_RERUN}, "
        f"`compare_searches_psms` table={COMSEARCHS_RERUN}"
    ) 

    # task filters for test runs
    # set all to None or empty if no filter wanted
    species_sn_filter = args.species_sn_filter # HS
    chunk_name_filter = args.chunk_name_filter # HS-s-BioPlex_1-1500
    experiment_filter = args.experiment_filter
    enzyme_filter = args.enzyme_filter

    logger.info(
        f"Filters: species={species_sn_filter}, "
        f"chunk={chunk_name_filter}, "
        f"experiment={experiment_filter}, "
        f"enzyme={enzyme_filter}"
    )

    # before iterating on experiments, populate unimod.db
    # TODO: put a final path
    unimod_db_file = "/openprot-pipelines-ssd/v3.0/ms/output/unimod.db"
    if UNIMOD_RERUN:
        logger.info(f"Populating Unimod database: {unimod_db_file}")
        populate_unimod_db(unimod_db_file)
        logger.info("Finished populating Unimod database")

    species_sn_list = sorted(set(work_chunk.species_sn for work_chunk in StudiesWorkChunk.all_work_chunks()))
    logger.info(f"Found {len(species_sn_list)} species: {sorted(species_sn_list)}")

    #@vvsbiocode temporal solution? best if taken from env?
    MS_MGF_DIR = "/home-vhost32/xroucou_group/no_backup/public_data"

    pg_pipeline_instance_dir='/openprot-pipelines-ssd/v3.0/pg/'

    enzyme_codes = {
        "T" : 0,
        "TnP" : 1,
        "TnPCT" : 2,
        "CT" : 3,
        "GC" : 4,
        "LC" : 5,
        "LCnP" : 6,
    }

    # select all N/C protein terminal modifications
    # '$__pipeline_code_dir/dmo_params/mods/modificationFactory-5.0.42.json'
    modFactory = '/project/def-xroucou/openprot-v3/valeria-openprot/src/openprot_pipelines/mass_spec/dmo_params/mods/modificationFactory-5.0.42.json'
    modf = json.load(open(modFactory, 'r'))
    uniid_prot_n=set([int(mod_d['shortName'].replace("U:","")) for mod_name, mod_d in modf['modificationMap'].items() if "protein N-term" in mod_name ])
    uniid_prot_c=set([int(mod_d['shortName'].replace("U:","")) for mod_name, mod_d in modf['modificationMap'].items() if "protein C-term" in mod_name ])
    # match unimod_id to modification_id
    modid_prot_n = [select_modid_from_unimoddb(unimod_id, "N-term", "protein", unimod_db_file) for unimod_id in uniid_prot_n]
    modid_prot_c = [select_modid_from_unimoddb(unimod_id, "C-term", "protein", unimod_db_file) for unimod_id in uniid_prot_c]   

    # Note, peptides are populated without I->L conversion, but protein ids are assigned concidering I->L.

    # TODO: we donts need peptides table anymore?
    # populate `peptides` table for each species and enzyme if not exist from kiwi results
    # during experiment itteration (below) uppend identified semi-tryptic peptides
    if PEPTIDES_RERUN: 
        logger.info("Starting peptides table population")
        species_sn_done = 0
        for species_sn  in species_sn_list:

            # test run
            if species_sn_filter and species_sn!=species_sn_filter: continue
            logger.info(f"Processing species: {species_sn}")

            # collect all enzymes in species, makesure to always follow same order of enzymes (important for continuity of peptide_id) - sort
            enzyme_species = [work_chunk.enzymes_combos_in_chunk() for work_chunk in StudiesWorkChunk.all_work_chunks() if work_chunk.species_sn == species_sn]
            enzyme_species = sorted(set( [s for l in enzyme_species for s in l]))
            logger.info(f"Found {len(enzyme_species)} enzyme(s)")

            ms_results_db = get_ms_results_db_path(species_sn)
            os.makedirs(os.path.dirname(ms_results_db), exist_ok=True)

            # check if the peptides table is complete for this species -> skipp
            is_compelete = check_default_peptides_table_completeness(ms_results_db, enzyme_species, species_sn)
            if is_compelete:
                logger.info(f"Skipp {species_sn}. The default `peptides` table is compelte.")
                continue
            else:
                logger.warning(f"Delete `peptides` table for {species_sn}, as it is incomplete. To gain semi-enzymatic peptides, rerun PSM population for this species.")
                with SqliteHelper(ms_results_db) as db:
                    regen_tables(["peptides"], db)
                

            #peptide_id should be contnious through enzymes
            peptide_id_gen = incremental_id()
            enzyme_species_done=0
            for enzyme in enzyme_species:
                
                # test run
                if enzyme_filter and enzyme != enzyme_filter: continue

                # construct path to kiwi output file
                kiwi = get_kiwi_results_path(species_sn, enzyme)

                enzyme_code = enzyme_codes[enzyme]

                logger.info(f"Processing enzyme / enzyme code: {enzyme} / {enzyme_code}")
                #populate_default_peptides_table(peptide_id_gen, enzyme_code, kiwi, ms_results_db, rerun=PEPTIDES_RERUN)
                peptides_path = os.path.join( os.path.dirname(ms_results_db), f"peptides_{species_sn}_enzc{enzyme_code}.tsv")
                quickly_populate_default_peptides_table(kiwi, peptides_path, enzyme_code, ms_results_db)
                os.remove(peptides_path) # free memory
                enzyme_species_done +=1
                logger.info(f"Finished peptides table for {enzyme}. Done {enzyme_species_done}/{len(enzyme_species)}")
            species_sn_done += 1
            logger.info(f"Finished peptides table population for {species_sn}. Done {species_sn_done}/{len(species_sn_list)}")
    else: 
        logger.info("Skipp peptides table population")

    # populate `peptide_spectrum_matches`, `psm_modifications` for either closed search or DMO tables
    if PSMS_RERUN: 
        logger.info("Starting psm-related tsv generation")
        species_sn_done = 0
        for species_sn  in species_sn_list:
            
            # test run
            if species_sn_filter and species_sn!=species_sn_filter: continue
            logger.info(f"Species: {species_sn}")            

            # pass all required work_chunks and experiments to population function (to ensure continuity of psm_id )
            good_psms_dict = select_psm_data(species_sn, chunk_name_filter, experiment_filter)
            n_experiments = sum([len(exps) for _, exps in good_psms_dict.items() ])
            logger.info(
                f"Check {len(good_psms_dict)} work chunks and {n_experiments} experiments: "+", ".join([f"{wch} (n={len(exps)})" for wch, exps in good_psms_dict.items()])
            )
            # a work-around disrupted population
            # start_from = {"psm_id_gen":0, "prot_psm_id_gen":0, "psm_mod_id":0, "restart_experiment_id":None, "restart_study_id":None}
            # restart switch
            # if RESTART_PSM_SN == species_sn:
            #     start_from = get_restart_from_point(species_sn, SEARCH_MODE, start_from)
            #     print(start_from)

            # TODO: drop `peptide_id` column from peptide_spectrum_matches - DONE
            # TODO: correct psm_id for both tables (it is per work chunk now, not by species)
            select_good_psms(
                good_psms_dict = good_psms_dict,
                species_sn = species_sn,
                unimod_db_file = unimod_db_file,
                search_mode=SEARCH_MODE,
                # start_from = start_from
            )            
            species_sn_done += 1
            logger.info(f"Finished psm-related tables population for {species_sn}. Done {species_sn_done}/{len(species_sn_list)}")
    else: 
        logger.info("Skipp psm-related tsv generation")

    if INSERTPSMS_RERUN:
        logger.info("Starting psm-related tables population")
        # TODO: correct psm_id for both tables (it is per work chunk now, not by species)
        ...
    else:
        logger.info("Skipp detection_per_prot table population")

    if DETECTPROT_RERUN:
        logger.info("Starting detection_per_prot table population")

        def I_to_L(pep):
            return pep.replace('I', 'L')

        def get_prot_list(results):
            # Prioritize Canonical Fully over Non canonical Fully
            can_prots = []
            can_semis = []
            non_enz = []
            nc_prots = []
            nc_semis = []
            for line in results:
                pep_seq, prot_id, fully, semi, n_term, c_term, canonical, pep_prot_id = line

                fully = fully == "True"
                semi = semi == "True"
                canonical = canonical == "True"
                
                if canonical and fully:             # Canonical Full enz
                    can_prots.append(int(prot_id))
                elif canonical and semi:            # Canonical semi enz
                    can_semis.append(int(prot_id))
                elif canonical and not fully and not semi:            # Canonical non enz will return None
                    non_enz.append(int(prot_id))
                elif fully:                         # Non-canonical Full enz
                    nc_prots.append(int(prot_id))
                elif semi:                          # Non-canonical semi enz
                    nc_semis.append(int(prot_id))
                else:
                    print(line)

            if len(can_prots)>0:
                return can_prots
            elif len(can_semis)>0:
                return can_semis
            elif len(non_enz)>0:
                return None
            elif len(nc_prots)>0:
                return nc_prots
            else:
                return nc_semis

        def get_semi_prot_list(results):
            # Prioritize Canonical Fully over Non canonical Fully
            can_semis = []
            non_enz = []
            nc_semis = []
            for line in results:
                pep_seq, prot_id, fully, semi, n_term, c_term, canonical, pep_prot_id = line

                fully = fully == "True"
                semi = semi == "True"
                canonical = canonical == "True"

                if canonical and (semi or fully):            # Canonical semi enz
                    can_semis.append(int(prot_id))
                elif canonical and not fully and not semi:   # Canonical non enz will return None
                    non_enz.append(int(prot_id))
                elif semi or fully:                          # Non-canonical semi enz
                    nc_semis.append(int(prot_id))
                else:
                    print(line)

            if len(can_semis)>0:
                return can_semis
            elif len(non_enz)>0:
                return None
            else:
                return nc_semis

        def get_pep_matchs(pep_seq):
            match_pep = []
            matches = re.finditer(pep_seq, huge_str)
            for i in matches:
                start, end = i.start(), i.end()
                n_term = huge_str[start - 1] == '|'
                c_term = end < len(huge_str) and huge_str[end] == '|'
                if not n_term and not c_term:
                    continue
                start = huge_str.rfind('|', 0, start) + 1
                end = huge_str.find('|', start)
                match_pep.append(huge_str[start:end])
            return match_pep if match_pep else None

        def assign_peptide(l):
            row = l.strip().split('\t')
            psm_id = row[0]
            flag = 0 # 1: Both terminus mod
            mod_seq = row[-1][:-2]
            if any(mod_seq.startswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_n) and any(mod_seq.endswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_c):
                flag += 1
                pep_type = 'all'
                print('WARNING', mod_seq)
            elif any(mod_seq.startswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_n):
                pep_type = 'n_term'
            elif any(mod_seq.endswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_c):
                pep_type = 'c_term'
            else:
                pep_type = 'all'

            pep_seq = I_to_L(get_pep(mod_seq))

            with sqlite3.connect("/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-HS-T/pep-to-prot.db") as db:
                cursor = db.cursor()

                if pep_type == 'all':
                    query = """ SELECT *
                                FROM prot_pep 
                                WHERE pep_seq = ?;
                            """
                    cursor.execute(query, (pep_seq,))
                    results = cursor.fetchall()
                    if len(results) != 0:
                        return psm_id, get_prot_list(results) # Here we ask for fully enzymatic
                    else:
                        pep_math_list = get_pep_matchs(pep_seq)
                        if pep_math_list == None:
                            return psm_id, None

                        placeholders = ",".join("?" for _ in pep_math_list)
                        query = f"""
                            SELECT *
                            FROM prot_pep
                            WHERE pep_seq IN ({placeholders})
                        """
                        cursor.execute(query, pep_math_list)
                        results = cursor.fetchall()
                        if len(results) != 0:
                            prot_list = get_semi_prot_list(results)
                            return psm_id, prot_list
                        else:
                            return psm_id, None
                        
                    
                elif pep_type == 'n_term':
                    if pep_seq in rescued_nterm:
                        print(psm_id, mod_seq)

                    query = """ SELECT *
                                FROM prot_pep 
                                WHERE pep_seq = ? AND n_term = TRUE;
                            """
                    cursor.execute(query, (pep_seq,))
                    results = cursor.fetchall()
                    if len(results) != 0:
                        return psm_id, get_prot_list(results) # Here we ask for fully enzymatic
                    else:
                        query = """
                                    SELECT *
                                    FROM prot_pep
                                    WHERE pep_seq LIKE ?
                                    AND n_term = 1;
                                """
                        cursor.execute(query,(f"{pep_seq}%",)) # Here there is a mod at the beginning so only startswith is valid
                        results = cursor.fetchall()
                        if len(results) != 0:
                            return psm_id, get_semi_prot_list(results)
                        else:
                            return psm_id, None

                elif pep_type == 'c_term':
                    print('C_term', psm_id)
                    query = """ SELECT *
                                FROM prot_pep 
                                WHERE pep_seq = ? AND c_term = TRUE;
                            """
                    cursor.execute(query, (pep_seq,))
                    results = cursor.fetchall()
                    if len(results) != 0:
                        return psm_id, get_prot_list(results) # Here we ask for fully enzymatic
                    else:
                        query = """
                                    SELECT *
                                    FROM prot_pep
                                    WHERE pep_seq LIKE ?
                                    AND c_term = 1;
                                """
                        cursor.execute(query,(f"%{pep_seq}",)) # Here there is a mod at the en so only endswith is valid
                        results = cursor.fetchall()
                        if len(results) != 0:
                            return psm_id, get_semi_prot_list(results)
                        else:
                            return psm_id, None
                    
                else:
                    return psm_id, None


        for species_sn  in species_sn_list:
            # test run
            if species_sn_filter and species_sn!=species_sn_filter: continue
            for work_chunk in StudiesWorkChunk.all_work_chunks():
                if work_chunk.species_sn != species_sn: continue
                work_chunk_name = work_chunk.name
                if chunk_name_filter and work_chunk_name != chunk_name_filter: continue
                search_mode=SEARCH_MODE
                ms_results_db = get_ms_results_db_path(species_sn)
                work_chunk_psm_tsv = os.path.join(os.path.dirname(ms_results_db), f"{work_chunk_name}_{search_mode}.psm.tsv")
                
                print('Load start')

                enzyme_species = [work_chunk.enzymes_combos_in_chunk() for work_chunk in StudiesWorkChunk.all_work_chunks() if work_chunk.species_sn == species_sn]
                i = 0 
                with sqlite3.connect("/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-HS-T/pep-to-prot.db") as db:
                    cursor = db.cursor()
                    query = """ SELECT pep_seq, prot_id
                                FROM prot_pep ;
                            """
                    cursor.execute(query) # Here there is a mod at the en so only endswith is valid
                    results = cursor.fetchall()

                print('tostring')
                match_dict = {x[0]:set([i[1] for i in x[1]]) for x in itt.groupby(sorted(results), lambda x: x[0])}
                huge_str = "|" + '|'.join(match_dict.keys()) + "|"
                print('done')

                rescued_nterm = pkl.load(open('/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-HS-T/rescued_n.pkl', 'rb'))

                pbar = tqdm(total=sum(1 for _ in open(work_chunk_psm_tsv)))

                def update(_):
                    pbar.update()

                with open(work_chunk_psm_tsv) as f:
                    with mp.get_context("fork").Pool(processes=40) as pool:
                        results_chunks = []
                        for res in pool.imap_unordered(assign_peptide, f, chunksize=1000):
                            results_chunks.append(res)
                            pbar.update(1)


                not_assigned = [psm_id for psm_id, prot_list in results_chunks if prot_list == None]
                print('lenght not_assigned', len(not_assigned))
                tsv_lines = [[psm_id, prot_id] for psm_id, prot_list in results_chunks if prot_list != None for prot_id in prot_list]


                with open(f"/openprot-pipelines-ssd/v3.0/ms/output/ms_results-db.{species_sn}/{work_chunk_name}-psm_prot.tsv", "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f, delimiter="\t")
                    writer.writerows([['psm_id', 'prot_id']])
                    writer.writerows(tsv_lines)

                        

                    # Look to have the sequence + term_mod  in the tsv So we don't have to read the report again or do it in the same time

                    # A) Sans terminal modification
                        # 1- Request to get all prot_id exactly right peptide + canonical + Fully
                        # 2- Request to get all prot_id for pep in peptide sequence + canonical
                            # Here we can have a line where we have non-enzymatique peptide (keep it unassigned)
                        # 3- Request to get all prot_id exactly rigth peptide + fully
                        # 4- Request to get all prot_id for pep in peptide sequence

                    # B) Avec terminal modification
                        # 1- Request to get all prot_id exactly right peptide + canonical + Fully + term_mod
                        # 2- Request to get all prot_id for pep startswith/endswith peptide sequence + canonical + term_mod
                            # Here we can have a line where we have non-enzymatique peptide (keep it unassigned)
                        # 3- Request to get all prot_id exactly right peptide + Fully + term_mod
                        # 4- Request to get all prot_id for pep startswith/endswith peptide sequence + term_mod
                        
                        

        #def get_psm_infos(psm):

        #    prot_nterm_mod = ['[UNI:1000]'] # To define
        #    prot_cterm_mod = ['[UNI:2000]'] # To define


        #    def get_prot_list(infos, set_name, json):
        #        prot_set = set()
        #        for pep_id in infos['pep_list']:
        #            prot_set = prot_set | json[pep_id][set_name]
        #        return prot_set

        #    psm_prots = {}

        #    if any(psm['mod_seq'].startswith(prot_term_mod) for prot_term_mod in prot_nterm_mod) and any(psm['mod_seq'].endswith(prot_term_mod) for prot_term_mod in prot_cterm_mod):
        #        print('WARNING BOTH prot term modifications') # Any warning or output we want to flag this
        #        set_name = 'all'
        #    elif any(psm['mod_seq'].startswith(prot_term_mod) for prot_term_mod in prot_nterm_mod):
        #        set_name = 'n_term'
        #    elif any(psm['mod_seq'].endswith(prot_term_mod) for prot_term_mod in prot_cterm_mod):
        #        set_name = 'c_term'
        #    else:
        #        set_name = 'all'

        #    prot_set = get_prot_list(psm, set_name, prots_json)
        #    if len(prot_set) == 0 and set_name != 'all':
        #        print('WARNING prot term modifications detected but peptide not terminal') # Any warning or output we want to flag this
        #        set_name = 'all'
        #        prot_set = get_prot_list(psm, set_name, prots_json)

        #    if len(prot_set) == 0:
        #        print('WARNING NO PROTEIN FOUND')


        #    psm_prots[psm] = prot_set

        
        # @felix
        ...
    else:
        logger.info("Skipp detection_per_prot table population")


    if COMSEARCHS_RERUN:
        logger.info("Start compare_searches_psms population")
        species_sn_done = 0
        for species_sn  in species_sn_list:

            # test run
            if species_sn_filter and species_sn!=species_sn_filter: continue
            logger.info(f"Species: {species_sn}")

            ms_results_db = get_ms_results_db_path(species_sn)

            populate_compare_searches_psms(ms_results_db)
            species_sn_done += 1
            logger.info(f"Finished species: {species_sn}. Done {species_sn_done}/{len(species_sn_list)}")
        logger.info("Finished compare_searches_psms population")

    if PROTMOD_RERUN:
        logger.info("Starting protein_modification_summary population")

        # populate by species
        ##if SEARCH_MODE == "cs": # for test its ok to use closed, but this table is for DMO only
        if SEARCH_MODE == "dmo":
            for species_sn in species_sn_list:
                # test run
                if species_sn_filter and species_sn != species_sn: continue
                logger.info(f"Processing species: {species_sn}")

                ms_results_db = get_ms_results_db_path(species_sn)

                print("Start populating protein_modification_summary table for PSMs of all studies")

                # from entrapment_analysis
                denormalized_enzyme_table = {
                    "" : "", # By default to trypsin
                    "CT" : "chymotrypsin",
                    "GC" : "gluc",
                    "LC" : "lysc",
                    "LCnP" : "lysc-p",
                    "T" : "trypsin",
                    "TnP" : "trypsin-p",
                    "TnPCT" : "try-p+chymo"
                }
                # from Kiwi, trancated
                kiwi_cleavage_site = {
                    "trypsin-p": "(?<=[RK](?!P))",  # Cleaves after arginine or lysine not followed by proline
                    "trypsin": "(?<=[RK])",  # Cleaves after arginine or lysine
                    "lysc-p": "(?<=K(?!P))",  # Cleaves after lysine not followed by proline
                    "lysc": "(?<=K)",  # Cleaves after lysine
                    "gluc": "(?<=E)",  # Cleaves after glutamic acid
                    "chymotrypsin": "(?<=[YWF])",  # Cleaves after tyrosine, tryptophane, phenylalanine
                    "try-p+chymo": "(?:(?<=[YWF])|(?<=[RK])(?!P))",  # Cleaves after tyrosine, tryptophane, phenylalanine
                }

                populate_protein_modification_summary(
                    species_sn=species_sn,
                    pg_pipeline_instance_dir=pg_pipeline_instance_dir,
                    ms_results_db=ms_results_db,
                    unimod_db_file=unimod_db_file
                )
                logger.info(f"Finished species: {species_sn}")
        logger.info("Finished protein_modification_summary population")
    else: 
        logger.info("Skipp protein_modification_summary population")

