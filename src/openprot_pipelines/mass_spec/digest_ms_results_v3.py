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
    table = "detections_per_prot" if search_mode=="cs" else "detections_per_prot_DMO" if search_mode=="dmo" else "na"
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
        if modification_id is None:
            logger.warning(f"Unidentified modification with unimod_id={unimod_id}, specificity={specificity}, position_scope={position_scope}. None is writen.")
    return modification_id

def select_modid_from_unimoddb2(unimod_id, unimod_db_file):
    query = "select u.modification_id from unimod u where u.unimod_id = ?"
    with SqliteHelper(unimod_db_file) as unimod_db:
        modification_id = unimod_db.execute(
            query, (unimod_id,)
        ).fetchone()
        modification_id = modification_id[0] if modification_id else None
        if modification_id is None:
            logger.warning(f"Unidentified modification with unimod_id={unimod_id}. None is writen.")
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
        'peptidoform': str,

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
                #print(cols)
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
    from openprot_pipelines.mass_spec.dmo_src.mgf import needs_title_fixing, rewrite_titles_for_ms_fragger
    search_mode_task = "ms" if search_mode=="cs" else "msdmo" if search_mode=="dmo" else "na"

    
    mgf_path = os.path.join(MS_MGF_DIR, experiment.dataset_path)
    # check if mgf titles are not compatible with MSFragger. If yes - write fixed mgf in tmp dir and parse it. This was done during ms analysis and needed now to fing the spectra
    # the tmp_mgf_file will always be called tmp/local_spectra.mgf
    # the search_mode+chunk should not overlap with other tsks run in parallel, as search_mode+chunk are run consecutavely
    #mgf_fix_py = os.path.join(os.path.dirname(__file__), "dmo_src/mgf.py")
    #cmd = f"{mgf_fix_py} fix {mgf_path} {tmp_mgf_dir} {experiment.experiment_name}"
    if needs_title_fixing(mgf_path) and search_mode=="dmo":
        mgf_tmp_dir = os.path.join("/openprot-pipelines-ssd/v3.0", "ms", "output", f"ms_results-db.{experiment.species_sn}","fixed_mgf_tmp", search_mode, work_chunk_name)
        os.makedirs(mgf_tmp_dir, exist_ok=True)
        os.chown(mgf_tmp_dir, uid, gid); os.chmod(mgf_tmp_dir, os.stat(mgf_tmp_dir).st_mode | stat.S_IWGRP)
        mgf_tmp_path =  os.path.join(mgf_tmp_dir, f"{experiment.experiment_name}.mgf")
        logger.info(f"Spectra file had bad titles. Reference spectra from fixed mgf : {mgf_tmp_path}")
        rewrite_titles_for_ms_fragger(mgf_path, mgf_tmp_path, experiment.experiment_name)
        mgf_blocks = get_mgf_blocks(mgf_tmp_path)
        if os.path.exists(mgf_tmp_path): os.remove(mgf_tmp_path)
    else:
        mgf_blocks = get_mgf_blocks(mgf_path)

    seed="s0"
    task_key = f"{search_mode_task}-{experiment.species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{experiment.normalized_enzyme_list}-{seed}"
    report_suffix = "_Extended_PSM_Annotation_Report.txt"
    #report_path = os.path.join(study_out_tsv_dir, experiment.experiment_name + report_suffix)
    report_path = os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, work_chunk_name, "output", task_key , experiment.experiment_name + report_suffix)
    report_blocks , report_ptmprobs = get_ms_report_blocks_and_ptmprobs(report_path) # select modification localisation scores from report
    #print(len(mgf_blocks), len(report_blocks), len(report_ptmprobs))
    #if mgf_blocks and report_blocks:
    #    print("retrieved spec block successfully")
    #    #print(mgf_blocks)
    #    #print(report_blocks)

    #return 1

    ms2r_psm_basename = "ms2out.psms.tsv"
    ms2r_psm_path = os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, work_chunk_name, "output", task_key, ms2r_psm_basename)

    # read and concatinate nc and can filtered files from s0
    # select retained peptides
    basenames = ["final-c-detection.tsv", "final-nc-detection.tsv"]
    ms2r_pep_df = pd.concat([pd.read_csv(os.path.join(study_out_tsv_dir, f), sep="\t", low_memory=False) for f in basenames], ignore_index=True)
    ms2r_retained_peptides = set(ms2r_pep_df["peptide"].unique())
    
    fdr = 0.01
    def iterate_psms():
            logger.info(f"Parcing {ms2r_psm_path}")
            # filter out by q-value and peptide right away
            for psm in parse_ms2r(ms2r_psm_path, report_ptmprobs, unimod_db_file, fdr, ms2r_retained_peptides):
                sub = ms2r_pep_df[(ms2r_pep_df["peptide"]==psm["peptide"])] # expect 1 row per peptide
                rescued_ct_term_nt = sub["rescued_ct_term_nt"].any() if "rescued_ct_term_nt" in sub.columns.to_list() else False
                if rescued_ct_term_nt:
                    modifications_info_tuple = psm["modifications_info_tuple"]
                    prottermmods=[1 for mod_pep_pos, modification_id, _ in modifications_info_tuple if (mod_pep_pos==0 and (modification_id in modid_prot_n) ) or (mod_pep_pos==(len(psm["peptide"])+1) and (modification_id in modid_prot_c) )]
                    if len(prottermmods)==0:
                        rescued_ct_term_nt = False
                yield {
                    **psm,
                    **mgf_blocks[psm['spectrum_id']],
                    **report_blocks[psm['spectrum_id']],
                    'experiment_name': experiment.experiment_name,
                    'study_name': experiment.dataset_identifier, #study_name
                    "rescued_ct_term_nt" : int(rescued_ct_term_nt),

                }

    #if not parallelize_within_experiment:
    yield from iterate_psms()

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
        for path in [unimod_db_file]:
            os.chown(path, uid, gid) # assign group
            mode = os.stat(path).st_mode # let write
            os.chmod(path, mode | stat.S_IWGRP)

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
        'rescued_ct_term_nt',
        'peptidoform' # does not exist in sql, drop before inserting
        ]
    values = [psm[c] for c in psm_table_cols]
    tsv_writer.writerow(values)

def insert_mods_tsv(psm_mods, tsv_writer):
    # ['psm_id', 'psm_mod_id', 'mod_pep_pos', 'modification_id', 'mod_bestpos_score']
    tsv_writer.writerows(psm_mods)

def select_last_id(ms_results_db, column_index, search_mode, fextention):
    import mmap
    fpath = os.path.join(os.path.dirname(ms_results_db), f"*_{search_mode}{fextention}")
    files = glob.glob(fpath)
    if len(files)==0: return 0

    last_ids = []
    for file in files:
        # get last line, as ids are continious inside a file (largest at the bottom)
        with open(file, "rb") as f:
            mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            pos = mm.rfind(b"\n", 0, len(mm) - 1)
            last_line = mm[pos + 1:].decode().rstrip("\r\n")
            last_row = last_line.split("\t")
            last_row_id = int(last_row[column_index])
            last_ids.append(last_row_id)
    return max(last_ids)+1

def select_good_psms(good_psms_dict, species_sn, unimod_db_file, search_mode): #, start_from):

    ms_results_db = get_ms_results_db_path(species_sn)
    search_mode_task = "ms" if search_mode=="cs" else "msdmo" if search_mode=="dmo" else "na"

    # column_index is based on schema ms-schema-analysis-results.sql        
    psm_id_last = select_last_id(ms_results_db, 0, search_mode, ".psm.tsv")
    psm_mod_id_last = select_last_id(ms_results_db, 1, search_mode, ".psm.mod.tsv")
    logger.info(f"Start psm_id from {psm_id_last} and psm_mod_id from {psm_mod_id_last}")
    #return
    work_chunk_done = 0
    for work_chunk_name, experiments in good_psms_dict.items():
        import csv
        import sys
        csv.field_size_limit(sys.maxsize) # for long rows

        # write tsvs per chunk
        work_chunk_psm_tsv = os.path.join(os.path.dirname(ms_results_db), f"{work_chunk_name}_{search_mode}.psm.tsv")
        work_chunk_psm_mod_tsv = os.path.join(os.path.dirname(ms_results_db), f"{work_chunk_name}_{search_mode}.psm.mod.tsv")

        for _ in [work_chunk_psm_tsv, work_chunk_psm_tsv+".done", work_chunk_psm_mod_tsv, work_chunk_psm_mod_tsv+".done" ]:
            if os.path.exists(_): 
                os.remove(_)

        logger.info(f"Start writing peptide_spectrum_matches into {work_chunk_psm_tsv}")
        psm_f = open(work_chunk_psm_tsv, "w", newline="")
        psm_writer = csv.writer(psm_f, delimiter="\t")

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

            for psm in transform_filtered_ms2r(study_out_tsv_dir, work_chunk_name, experiment, unimod_db_file, search_mode): #kiwi_dict_il, term_nt_map_ct, term_nt_map_ct_il, prots_nc_il, search_mode):
                psm['psm_id'] = next(psm_id_gen)
                #print(psm)
                #insert_psm(psm, db, search_mode)
                insert_psm_tsv(psm, psm_writer)
                psm_id_last = psm["psm_id"]+1

                psm_mods = [[psm['psm_id'], next(psm_mod_id_gen), _3, _4, _5] for _3, _4, _5 in psm['modifications_info_tuple'] if any((_3, _4, _5))]
                #print(psm_mods)
                #insert_mods(psm_mods, db, search_mode)
                insert_mods_tsv(psm_mods, psm_mod_writer)
                if len(psm_mods)>0:
                    psm_mod_id_last = psm_mods[-1][1]+1

            experiment_done +=1
            logger.info(f"Finished experiment. Done {experiment_done}/{len(experiments)}")
        #psm_id_last = 0 #psm["psm_id"]+1
        #psm_mod_id_last = 0 #psm_mods[-1][1]+1
        work_chunk_done += 1
        logger.info(f"Finished work chunk. Done {work_chunk_done}/{len(good_psms_dict)}")
        psm_f.close()
        psm_mod_f.close()

        # handle permissions
        for path in [work_chunk_psm_tsv,work_chunk_psm_mod_tsv]:
            os.chown(path, uid, gid) # assign group
            mode = os.stat(path).st_mode # let write
            os.chmod(path, mode | stat.S_IWGRP)
            tracer = path+".done"; f = open(tracer, "w"); f.close(); os.chown(tracer, uid, gid); os.chmod(tracer, mode | stat.S_IWGRP)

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

def get_modenrich_experiments(species_sn, unimod_db_file):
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
            sub = unimod_mininfo[unimod_mininfo["unimodFactory_name"].isin(modsenrich)]#.drop_duplicates(['specificity','position_scope', 'monoisotopic_mass'])
            #modification_ids = sub.merge(unimod_mininfo, on=['specificity','position_scope', 'monoisotopic_mass'])["modification_id_y"].unique().tolist()
            # select mod_mass_spec_id from modification_id_y
            modification_ids = sub["modification_id"].unique().tolist()
            with SqliteHelper(unimod_db_file) as unimod_db:
                mod_mass_spec_ids = unimod_db.execute(f"select mod_mass_spec_id from unimod where modification_id IN ({', '.join('?' for _ in modification_ids)})", modification_ids).fetchall()
                mod_mass_spec_ids = [t[0] for t in mod_mass_spec_ids]
                #print(mod_mass_spec_ids)
            modenrich_experiments[experiment.experiment_name] = mod_mass_spec_ids #modification_ids
    return modenrich_experiments

def get_peptide_start_positions(protein_seq, peptide, cleavage_pattern, max_missed_cleavages=2, semi_enzymatic=False,):
    import re
    # Find all enzyme cleavage sites
    cleavage_sites = {0, len(protein_seq)}
    for match in re.finditer(cleavage_pattern, protein_seq):
        cleavage_sites.add(match.end())
    cleavage_sites = sorted(cleavage_sites)

    # Met-excision exception: if the protein starts with an initiator Met, the
    # mature N-terminus (position 1, i.e. right after the excised Met) is also
    # a valid enzymatic N-terminal boundary. This is NOT a protease cleavage
    # event, so it's tracked separately and excluded from missed_cleavages
    # counting and from c_term validity.
    nterm_valid_sites = set(cleavage_sites)
    if protein_seq.startswith('M'):
        nterm_valid_sites.add(1)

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
        n_term_enzymatic = start in nterm_valid_sites
        c_term_enzymatic = end in cleavage_sites

        if semi_enzymatic:
            # At least one terminus must be enzymatic
            valid = n_term_enzymatic or c_term_enzymatic
        else:
            valid = n_term_enzymatic and c_term_enzymatic

        if valid:
            valid_positions.append(start)

    return valid_positions

def populate_protein_modification_summary_sql(species_sn, pg_pipeline_instance_dir, ms_results_db, unimod_db_file):

    all_prots = os.path.join(pg_pipeline_instance_dir, "output","pg_gen-protein-seq-db.all", "protein-sequences.db")

    # select thresholds for assigning a modification on a protein position to either of categories: gold, silver, bronz
    # categories depend on number of same-species datasets modification was detected in
    n, m = get_modcategory_criteria(species_sn)

    # get a list of same-species experiments which were enriched on modification
    # currently such experiments are selected by presence of expected modifications in variable modifications column in sample sheets 
    # (Phospho, Ubiquitination, ADP-ribosilation etc.) + all modifications of same mass and specificity
    # Idealy, we would have all experiments marked (in sample sheets?) when they are PTM-enriched
    modenrich_experiments = get_modenrich_experiments(species_sn, unimod_db_file)

    with SqliteHelper(ms_results_db) as db:
        # rerun table population (delete table if exists) each time the function is invoked
        tables_to_rerun = ["protein_modification_summary", "modenrich_map"]
        regen_tables(tables_to_rerun, db)
        # create empty table
        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
        db.invoke_script(schema_file)

        db.execute("""
            CREATE TEMP TABLE modenrich_map (
                experiment_id     INTEGER,
                mod_mass_spec_id  INTEGER
            )
        """)
        # flatten dict -> list of (experiment_id, mod_mass_spec_id) tuples
        rows = [(experiment_id, mod_id) for experiment_id, mod_ids in modenrich_experiments.items() for mod_id in mod_ids]
        db.executemany("INSERT INTO modenrich_map (experiment_id, mod_mass_spec_id) VALUES (?, ?)", rows)
        db.execute(f"ATTACH DATABASE '{unimod_db_file}' AS unimod_db")
        db.execute(f"ATTACH DATABASE '{all_prots}' AS prots_db")

        # TODO: at the end it all has to be _DMO tables!!!
        mod_n_placeholders = ", ".join(f":mod_n_{i}" for i in range(len(modid_prot_n2)))
        mod_c_placeholders = ", ".join(f":mod_c_{i}" for i in range(len(modid_prot_c2)))
        big_query = f"""
        INSERT INTO protein_modification_summary_DMO
            (protein_seq_id, mod_mass_spec_id, mod_prot_pos, psm_count, mod_category)
        WITH mapped AS (
            SELECT
                pm.psm_id,
                psm.experiment_id,
                psm.study_id,
                u.mod_mass_spec_id  AS mod_mass_spec_id,
                pp.protein_seq_id   AS protein_seq_id,
                LENGTH(pep.sequence) AS pep_len,
                pp.pep_start     AS peptide_start,   
                pm.mod_pep_pos       AS mod_pep_pos
            FROM psm_modifications pm
            JOIN unimod_db.unimod u
                ON u.modification_id = pm.modification_id
            JOIN peptide_spectrum_matches psm
                ON psm.psm_id = pm.psm_id
            JOIN peptides pep
                ON pep.peptide_id = psm.peptide_id
            JOIN peptide_prot pp
                ON pp.peptide_id      = psm.peptide_id
            WHERE
                pp.rescued_nc = 0                                                    -- 'all': always valid
                OR (pp.rescued_nc = 1 AND pm.modification_id IN ({mod_n_placeholders}))  -- n_term rescue
                OR (pp.rescued_nc = 2 AND pm.modification_id IN ({mod_c_placeholders}))  -- c_term rescue
        ),
        positioned AS (
            SELECT
                psm_id, experiment_id, study_id, mod_mass_spec_id, protein_seq_id,
                peptide_start
                + CASE
                    WHEN mod_pep_pos = 0            THEN 0             -- N-term -> first residue
                    WHEN mod_pep_pos = pep_len + 1  THEN pep_len - 1   -- C-term -> last residue
                    ELSE mod_pep_pos - 1                                -- internal, move to 0-based
                END AS mod_prot_pos
            FROM mapped
            WHERE peptide_start > 0     -- safety guard
        ),
        enriched AS (
            SELECT
                p.*,
                CASE WHEN EXISTS (
                    SELECT 1 FROM modenrich_map me
                    WHERE me.experiment_id = p.experiment_id
                    AND me.mod_mass_spec_id = p.mod_mass_spec_id
                ) THEN 1 ELSE 0 END AS is_modenrich_row
            FROM positioned p
        ),
        grouped AS (
            SELECT
                protein_seq_id,
                mod_mass_spec_id,
                mod_prot_pos,
                COUNT(DISTINCT psm_id)      AS psm_count,
                COUNT(DISTINCT study_id)    AS n_studies,
                MAX(is_modenrich_row)       AS is_modenrich
            FROM enriched
            GROUP BY protein_seq_id, mod_mass_spec_id, mod_prot_pos
        )
        SELECT
            protein_seq_id,
            mod_mass_spec_id,
            mod_prot_pos,
            psm_count,
            CASE
                WHEN n_studies >= :n THEN 0   -- gold
                WHEN (n_studies >= :m AND n_studies < :n) OR is_modenrich = 1 THEN 1  -- silver
                ELSE 2                        -- bronze
            END AS mod_category
        FROM grouped;
        """

        params = {"n": n, "m": m}
        params.update({f"mod_n_{i}": v for i, v in enumerate(modid_prot_n2)})
        params.update({f"mod_c_{i}": v for i, v in enumerate(modid_prot_c2)})

        db.execute(big_query, params)

# def get_mod_prot_pos(l):
#     # parse psm.mod.tsv
#     ## grep first (and only) line in respective psm.tsv # grep -m 1 -E "^psm_id\t" file.tsv
#     # select peptide_id from psm table and check rescue_nc flag
#     # select pep_start for each protein and add them to all modifications of a psm
#     # save into psm_prot_mod tsv psm_id, protein_seq_id, modification_id/mod_mass_spec_id, mod_prot_pos

# def get_count_mod_prot(l):
#     # count psm_id per prot+mod+pos of all chunks
#     # count study_id for psm_id through psm table (drop experiment_id for enrichment criteria)
#     # save prot_mod tsv

# def insert_prot_mod_summary(l):

#     # put category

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
        # select proteins IDs of PSMs with `detections_per_prot` table
        # select peptide sequence form `peptide` table
        # select PSM modifications ID and in-peptide position from `psm_modifications` table
        # here expecting all value combinations to appear once (distinct) 
        rows = db.execute("""
            select distinct d.protein_seq_id, pep.sequence, psm.peptide_id, m.modification_id, m.mod_pep_pos
            from psm_modifications m
            join peptide_spectrum_matches psm on m.psm_id = psm.psm_id
            join peptides pep on pep.peptide_id = psm.peptide_id
            join detections_per_prot d on d.psm_id = psm.psm_id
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

        # changes
        # drop study, experiment, scan columns
        # compare peptides first
        # if same -> compare modifications

        # Step 1: match PSMs across the two searches by study/experiment/scan
        # SQLite has no FULL OUTER JOIN, so emulate it with LEFT JOIN + LEFT JOIN (reversed),
        # excluding rows already covered by the first LEFT JOIN

        #         CREATE INDEX IF NOT EXISTS idx_psm_study_exp_scan
        # ON peptide_spectrum_matches(study_id, experiment_id, scan_number);

        # fix titles - closed -
        # for SC + PT / AT
        closed_scan_fixed = """
        CREATE TEMP TABLE closed_scan_fixed AS
        SELECT
            *,
            CASE
                WHEN scan_number LIKE '%spectrum=%' THEN
                    CAST(
                        substr(scan_number, instr(scan_number, 'spectrum=') + length('spectrum='))
                        AS TEXT
                    )
                WHEN scan_number GLOB '*.*.*.*' THEN
                    CAST(
                        substr(
                            scan_number,
                            instr(scan_number, '.') + 1,
                            instr(substr(scan_number, instr(scan_number, '.') + 1), '.') - 1
                        ) AS TEXT
                    )
                ELSE
                    CAST(scan_number AS TEXT)
            END AS scan_number_clean
        FROM peptide_spectrum_matches;

        CREATE INDEX idx_closed_scan_fixed ON closed_scan_fixed(study_id, experiment_id, scan_number_clean);
        """

        # fix titles - dmo -
        # for SC / AO / PT / AT
        dmo_scan_fixed = """     
        CREATE TEMP TABLE dmo_scan_fixed AS
        SELECT
            *,
            CAST(
                substr(
                    scan_number,
                    instr(scan_number, '.') + 1,
                    instr(substr(scan_number, instr(scan_number, '.') + 1), '.') - 1
                ) AS TEXT
            ) AS scan_number_clean
        FROM peptide_spectrum_matches_DMO;
        
        CREATE INDEX idx_dmo_scan_fixed ON dmo_scan_fixed(study_id, experiment_id, scan_number_clean);
        """

        # Step 1a: closed-search PSMs, matched to DMO where possible (LEFT JOIN only)
        create_matched_from_closed = """
            CREATE TEMP TABLE matched_from_closed AS
            SELECT
                c.psm_id AS psm_id_closed,
                d.psm_id AS psm_id_dmo,
                c.peptide_id AS peptide_id_closed,
                d.peptide_id AS peptide_id_dmo
            FROM closed_scan_fixed c
            LEFT JOIN dmo_scan_fixed d
                ON  c.study_id = d.study_id
                AND c.experiment_id = d.experiment_id
                AND c.scan_number_clean = d.scan_number_clean;
        """

        # Step 1b: DMO-only PSMs that have no match in closed search (NOT EXISTS only)

        create_dmo_only = """
            CREATE TEMP TABLE dmo_only AS
            SELECT
                NULL AS psm_id_closed,
                d.psm_id AS psm_id_dmo,
                NULL AS peptide_id_closed,
                d.peptide_id AS peptide_id_dmo
            FROM dmo_scan_fixed d
            WHERE NOT EXISTS (
                SELECT 1 FROM closed_scan_fixed c
                WHERE c.study_id = d.study_id
                AND c.experiment_id = d.experiment_id
                AND c.scan_number_clean = d.scan_number_clean
            );
        """
        
        # Step 2a/2b: peptide compare, run once per table (lighter than one big union'd scan)
        create_peptide_compare = """
            CREATE TEMP TABLE peptide_compare AS
            SELECT * FROM (
                SELECT
                    psm_id_closed, psm_id_dmo, peptide_id_closed, peptide_id_dmo,
                    CASE
                        WHEN psm_id_closed IS NULL OR psm_id_dmo IS NULL THEN 2
                        WHEN peptide_id_closed != peptide_id_dmo THEN 1
                        ELSE NULL
                    END AS diff
                FROM matched_from_closed

                UNION ALL

                SELECT
                    psm_id_closed, psm_id_dmo, peptide_id_closed, peptide_id_dmo,
                    2 AS diff  -- dmo_only rows are always "only in one search"
                FROM dmo_only
            );
        """
        # Step 2: compare peptides first
        # diff = 2 -> PSM only exists in one of the two searches
        # diff = 1 -> both exist but peptide_id differs
        # diff = NULL (unresolved) -> peptides match, needs mod comparison next

        # Step 3: for rows where peptides matched (diff IS NULL), compare modifications
        # diff = 0 -> mods match exactly, diff = 1 -> mods differ
        create_mod_compare = """
            CREATE TEMP TABLE mod_compare AS
            SELECT
                p.psm_id_closed,
                p.psm_id_dmo,
                CASE
                    WHEN NOT EXISTS (
                            SELECT 1
                            FROM psm_modifications cm
                            WHERE cm.psm_id = p.psm_id_closed
                            AND NOT EXISTS (
                                SELECT 1
                                FROM psm_modifications_DMO dm
                                WHERE dm.psm_id = p.psm_id_dmo
                                    AND dm.mod_pep_pos = cm.mod_pep_pos
                                    AND dm.modification_id = cm.modification_id
                            )
                        )
                        AND NOT EXISTS (
                            SELECT 1
                            FROM psm_modifications_DMO dm
                            WHERE dm.psm_id = p.psm_id_dmo
                            AND NOT EXISTS (
                                SELECT 1
                                FROM psm_modifications cm
                                WHERE cm.psm_id = p.psm_id_closed
                                    AND cm.mod_pep_pos = dm.mod_pep_pos
                                    AND cm.modification_id = dm.modification_id
                            )
                        )
                    THEN 0
                    ELSE 1
                END AS diff
            FROM peptide_compare p
            WHERE p.diff IS NULL;
        """

        # Step 4: combine resolved peptide-level diffs with mod-level diffs, insert final result
        insert_final = """
            INSERT INTO compare_searches_psms (
                psm_id_closed,
                psm_id_dmo,
                diff
            )
            SELECT psm_id_closed, psm_id_dmo, diff
            FROM peptide_compare
            WHERE diff IS NOT NULL

            UNION ALL

            SELECT psm_id_closed, psm_id_dmo, diff
            FROM mod_compare;
        """

        drop_temp_tables = """
            DROP TABLE IF EXISTS matched_psms;
            DROP TABLE IF EXISTS peptide_compare;
            DROP TABLE IF EXISTS mod_compare;
        """

        for stmt in (closed_scan_fixed, dmo_scan_fixed, create_matched_from_closed, create_dmo_only, create_peptide_compare, create_mod_compare, insert_final, drop_temp_tables):
            logger.info(stmt)
            db.executescript(stmt)

        #db.execute(query)

def get_kiwi_results_path(species_sn, enzyme):
    return os.path.join("/project/def-xroucou/openprot-v3", "ms", "entrap", "output", f"entrap-{species_sn}-{enzyme}", "digested_db.txt")

def get_good_psms_tsv_dir(work_chunk_name, ms_or_msdmo, species_sn, experiment):
    return os.path.join("/project/def-xroucou/openprot-v3", ms_or_msdmo, f"{work_chunk_name}-filter", "output", f"{ms_or_msdmo}-filter-{species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}")

def get_ms_results_db_path(species_sn):
    return os.path.join("/openprot-pipelines-ssd/v3.0", "ms", "output", f"ms_results-db.{species_sn}", f"ms_results-{species_sn}-active.db")

def select_psm_data(species_sn, chunk_name_filter, experiment_filter):
    good_psms_dict = {}
    for work_chunk in StudiesWorkChunk.all_work_chunks():
        if work_chunk.species_sn != species_sn: continue
        work_chunk_name = work_chunk.name
        # test run
        if chunk_name_filter and work_chunk_name not in chunk_name_filter: continue
        good_psms_dict[work_chunk_name] = []
        experiments = work_chunk.experiments_as_list()
        for experiment in experiments:            
            # test run
            if experiment_filter and experiment.experiment_name not in experiment_filter: continue
            good_psms_dict[work_chunk_name].append(experiment)
    return good_psms_dict

def select_chunk_names(species_sn, chunk_name_filter):
    for work_chunk in StudiesWorkChunk.all_work_chunks():
        if work_chunk.species_sn != species_sn: continue
        work_chunk_name = work_chunk.name
        # test run
        if chunk_name_filter and work_chunk_name not in chunk_name_filter: continue
        yield work_chunk_name

def check_tabels_tsvs_ready(ms_results_db, search_mode_task, chunk_names, fextentions):
    filtered_chunk_names = chunk_names.copy()
    for chunk_name in chunk_names:
        tsv_abcent = False
        for fextention in fextentions:
            fpath = os.path.join(os.path.dirname(ms_results_db), f"{chunk_name}_{search_mode_task}{fextention}.done")
            if not os.path.exists(fpath):
                tsv_abcent = True
                logger.info(f"Table is not ready: {fpath}")
        if tsv_abcent: filtered_chunk_names.remove(chunk_name)
    return filtered_chunk_names

def check_insert_done(ms_results_db, search_mode_task, chunk_names):
    filtered_chunk_names = chunk_names.copy()
    for chunk_name in chunk_names:
        fpath = os.path.join(os.path.dirname(ms_results_db), f"{chunk_name}_{search_mode_task}.inserted")
        if os.path.exists(fpath):
            filtered_chunk_names.remove(chunk_name)
            logger.info(f"Tables have been already inserted: {fpath}")
    return filtered_chunk_names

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
        dp_table = "detections_per_prot" if search_mode=="cs" else "detections_per_prot_DMO" if search_mode=="dmo" else "na"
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

def check_psm_data(good_psms_dict, search_mode, species_sn):

    good_present_psms_dict = {}
    search_mode_task = "ms" if search_mode == "cs" else "msdmo" if search_mode == "dmo" else "na"

    for work_chunk_name, experiments in good_psms_dict.items():
        kept_experiments = []
        for experiment in experiments:          # iterate original list, untouched
            study_out_tsv_dir = get_good_psms_tsv_dir(work_chunk_name, search_mode_task, species_sn, experiment)
            seed = "s0"
            task_key = f"{search_mode_task}-{experiment.species_sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{experiment.normalized_enzyme_list}-{seed}"

            report_suffix = "_Extended_PSM_Annotation_Report.txt"
            report_path = os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, work_chunk_name, "output", task_key, experiment.experiment_name + report_suffix)

            ms2r_psm_basename = "ms2out.psms.tsv"
            ms2r_psm_path = os.path.join("/project/def-xroucou/openprot-v3", search_mode_task, work_chunk_name, "output", task_key, ms2r_psm_basename)

            ms2r_pep_c = os.path.join(study_out_tsv_dir, "final-c-detection.tsv")
            ms2r_pep_nc = os.path.join(study_out_tsv_dir, "final-nc-detection.tsv")

            check_files = [("PeptideShaker report", report_path),
                           ("MS2Rescore output", ms2r_psm_path),
                           ("Filtered peptides canonical", ms2r_pep_c),
                           ("Filtered peptides non-canonical", ms2r_pep_nc)]

            absent_ftype = [ftype for ftype, file in check_files if not os.path.exists(file)]

            if absent_ftype:
                logger.warning(f"Skipp experiment {work_chunk_name}: {experiment.experiment_name}, as {', '.join(absent_ftype)} file(s) are not found.")
            else:
                kept_experiments.append(experiment)

        if kept_experiments:
            good_present_psms_dict[work_chunk_name] = kept_experiments
        else:
            logger.warning(f"None of the experiments in {work_chunk_name} had all required outputs found. Skipp.")

    return good_present_psms_dict
def select_maspecid_from_unimoddb(unimod_id, specificity, position_scope, unimod_db_file):
    query = "select u.mod_mass_spec_id from unimod u where u.specificity = ? and u.position_scope = ? and u.unimod_id = ?"
    with SqliteHelper(unimod_db_file) as unimod_db:
        mod_mass_spec_id = unimod_db.execute(
            query, (specificity, position_scope, unimod_id)
        ).fetchone()
        mod_mass_spec_id = mod_mass_spec_id[0] if mod_mass_spec_id else None
        if mod_mass_spec_id is None:
            logger.warning(f"Unidentified modification with unimod_id={unimod_id}, specificity={specificity}, position_scope={position_scope}. None is writen.")
    return mod_mass_spec_id

def select_maspecid_from_unimoddb2(unimod_id, unimod_db_file):
    query = "select u.mod_mass_spec_id from unimod u where u.unimod_id = ?"
    with SqliteHelper(unimod_db_file) as unimod_db:
        mod_mass_spec_id = unimod_db.execute(
            query, (unimod_id,)
        ).fetchone()
        mod_mass_spec_id = mod_mass_spec_id[0] if mod_mass_spec_id else None
        if mod_mass_spec_id is None:
            logger.warning(f"Unidentified modification with unimod_id={unimod_id}. None is writen.")
    return mod_mass_spec_id

if __name__ == '__main__':

    from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
    #from pathlib import Path
    import json
    #import pandas as pd
    #from Bio import SeqIO
    #import pickle as pkl
    import subprocess

    import warnings

    warnings.filterwarnings("ignore", category=FutureWarning)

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
    parser.add_argument("--coverage-rerun", action="store_true")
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
    INSERT_PSMS_DETECTPROT_RERUN = args.insertpsms_rerun # TODO: create new argument
    RESTART_PSM_SN = args.restart_psm_sn #"HS" # species_sn for which start PSM-related tables population from last experiment
    DETECTPROT_RERUN = args.detectprot_rerun # rerun protein_ids mapping per PSM and detections_per_prot population
    PROTMOD_RERUN = args.protmod_rerun # rerun `protein_modification_summary` table
    COMSEARCHS_RERUN = args.comsearchs_rerun # rerun `compare_searches_psms` population
    COVERAGE_RERUN = args.coverage_rerun # rerun `coverage` pupulation
    
    logger.info(
        f"Scedualed runs: search={SEARCH_MODE}, "
        f"unimod db={UNIMOD_RERUN}, "
        f"`peptides` table={PEPTIDES_RERUN}, "
        f"PSM-related tsv={PSMS_RERUN}, "
        f"PSM-related tables={INSERTPSMS_RERUN}, "
        f"`detections_per_prot` tables={INSERTPSMS_RERUN}, "
        f"Launch PSM-related tables from last experiment={RESTART_PSM_SN}"
        f"`protein_modification_summary_DMO` table={PROTMOD_RERUN}, "
        f"`coverage` table={COVERAGE_RERUN}"
        f"`compare_searches_psms` table={COMSEARCHS_RERUN}"
    ) 

    # task filters for test runs
    # set all to None or empty if no filter wanted
    species_sn_filter = args.species_sn_filter # HS
    chunk_name_filter = args.chunk_name_filter # HS-s-BioPlex_1-1500 or a list
    chunk_name_filter = chunk_name_filter.split(",") if chunk_name_filter else chunk_name_filter #list
    experiment_filter = args.experiment_filter
    experiment_filter = experiment_filter.split(",") if experiment_filter else experiment_filter #list
    enzyme_filter = args.enzyme_filter

    logger.info(
        f"Filters: species={species_sn_filter}, "
        f"chunk={chunk_name_filter}, "
        f"experiment={experiment_filter}, "
        f"enzyme={enzyme_filter}"
    )
    
    # before iterating on experiments, populate unimod.db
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

    # select all N/C protein terminal modifications
    # '$__pipeline_code_dir/dmo_params/mods/modificationFactory-5.0.42.json'
    modFactory = '/project/def-xroucou/openprot-v3/valeria-openprot/src/openprot_pipelines/mass_spec/dmo_params/mods/modificationFactory-5.0.42.json'
    modf = json.load(open(modFactory, 'r'))
    prot_n=set([int(mod_d['shortName'].replace("U:","")) for mod_name, mod_d in modf['modificationMap'].items() if "protein N-term" in mod_name ])
    prot_c=set([int(mod_d['shortName'].replace("U:","")) for mod_name, mod_d in modf['modificationMap'].items() if "protein C-term" in mod_name ])
    # match unimod_id to modification_id
    modid_prot_n = [select_modid_from_unimoddb(unimod_id, "N-term", "protein", unimod_db_file) for unimod_id in prot_n]
    modid_prot_c = [select_modid_from_unimoddb(unimod_id, "C-term", "protein", unimod_db_file) for unimod_id in prot_c]   

    not_uniid_prot_n=set([int(mod_d['shortName'].replace("U:","")) for mod_name, mod_d in modf['modificationMap'].items() if "protein N-term" not in mod_name ])
    not_uniid_prot_c=set([int(mod_d['shortName'].replace("U:","")) for mod_name, mod_d in modf['modificationMap'].items() if "protein C-term" not in mod_name ])

    uniid_prot_n = list(set(prot_n) - set(not_uniid_prot_n))
    uniid_prot_c = list(set(prot_c) - set(not_uniid_prot_c))

    modid_prot_n2 = set([select_modid_from_unimoddb2(unimod_id,  unimod_db_file) for unimod_id in uniid_prot_n])
    modid_prot_c2 = set([select_modid_from_unimoddb2(unimod_id, unimod_db_file) for unimod_id in uniid_prot_c])

    #select_maspecid_from_unimoddb
    maspecid_prot_n = set([select_maspecid_from_unimoddb2(unimod_id,unimod_db_file) for unimod_id in uniid_prot_n])
    maspecid_prot_c = set([select_maspecid_from_unimoddb2(unimod_id, unimod_db_file) for unimod_id in uniid_prot_c])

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
        logger.warning("DO NOT GENERATE PSM-RELATED TSVS OF SAME SEARCH_MODE IN PARALELE.")
        logger.warning("OTHERWISE THE psm_id WILL START OVERLAPPING BETWEEN CHUNKS.")
        logger.warning("GENERATE PSM-RELATED TSVS OF SAMES SEARCH_MODE ONLY ONE-BY-ONE.")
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
            # check if some experiments were failed on search or filtering stages
            good_present_psms_dict = check_psm_data(good_psms_dict, SEARCH_MODE, species_sn)
            n_experiments = sum([len(exps) for _, exps in good_present_psms_dict.items() ])
            logger.info(
                f"Continue with {len(good_present_psms_dict)} work chunks and {n_experiments} experiments: "+", ".join([f"{wch} (n={len(exps)})" for wch, exps in good_present_psms_dict.items()])
            )
            #continue

            select_good_psms(
                good_psms_dict = good_present_psms_dict,
                species_sn = species_sn,
                unimod_db_file = unimod_db_file,
                search_mode=SEARCH_MODE,
            )            
            species_sn_done += 1
            logger.info(f"Finished psm-related tables generation for {species_sn}. Done {species_sn_done}/{len(species_sn_list)}")
    else: 
        logger.info("Skipp psm-related tsv generation")

    if DETECTPROT_RERUN:
        # TODO: check if psm-related tsvs were generated later than coresponding detect-per-prot - regenerate it
        logger.info("Starting detections_per_prot table generation")

        def I_to_L(pep):
            return pep.replace('I', 'L')

        def is_unique(l, can):
            if l==0:
                return None
            pref =  'common between ' if l>1 else 'unique '
            suf = 'canonical' if can else 'non-canonical'
            key = pref+suf
            is_unique_code = {'common between canonical':0,
                                'unique canonical':1,
                                'common between non-canonical':2,
                                'unique non-canonical':3,}
            return is_unique_code[key]
            
        def get_prot_list(results):
            # Prioritize Canonical Fully over Non canonical Fully
            can_prots = []
            can_semis = []
            non_enz = []
            nc_prots = []
            nc_semis = []
            for line in results:
                pep_seq, prot_id, fully, semi, n_term, c_term, canonical, pep_prot_id = line

                fully = fully == 1 if isinstance(fully,int) else fully=='True'
                semi = semi == 1 if isinstance(semi,int) else semi=='True'
                canonical = canonical == 1 if isinstance(canonical,int) else canonical=='True'
                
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
                    logger.warning(f'No list {line}')
           
            if len(can_prots)>0:
                return can_prots, is_unique(l=len(can_prots), can=True)
            elif len(can_semis)>0:
                return can_semis, is_unique(l=len(can_semis), can=True)
            elif len(non_enz)>0:
                return None, None
            elif len(nc_prots)>0:
                return nc_prots, is_unique(l=len(nc_prots), can=False)
            else:
                return nc_semis, is_unique(l=len(nc_semis), can=False)

        def get_semi_prot_list(results):
            # Prioritize Canonical Fully over Non canonical Fully
            can_semis = []
            non_enz = []
            nc_semis = []
            for line in results:
                pep_seq, prot_id, fully, semi, n_term, c_term, canonical, pep_prot_id = line

                fully = fully == 1 if isinstance(fully,int) else fully=='True'
                semi = semi == 1 if isinstance(semi,int) else semi=='True'
                canonical = canonical == 1 if isinstance(canonical,int) else canonical=='True'

                if canonical and (semi or fully):            # Canonical semi enz
                    can_semis.append(int(prot_id))
                elif canonical and not fully and not semi:   # Canonical non enz will return None
                    non_enz.append(int(prot_id))
                elif semi or fully:                          # Non-canonical semi enz
                    nc_semis.append(int(prot_id))
                else:
                    logger.warning(f'No assign {line}')

            if len(can_semis)>0:
                return can_semis, is_unique(l=len(can_semis), can=True)
            elif len(non_enz)>0:
                return None, None
            else:
                return nc_semis, is_unique(l=len(nc_semis), can=False)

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

        def matching_rows(f):
            for l in f:
                row = l.strip().split('\t')
                if row[1] in experiments_names:
                    yield l

        def get_peptide_id(ms_results_db_worker, org_pep_seq):
            query = f"select peptide_id from peptides p where p.sequence = '{org_pep_seq}';"
            res = ms_results_db_worker.execute(query).fetchone()
            res = res[0] if res else None
            return res

        def get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, peptide_il, enzyme, is_semi):
            allprot_positions = []
            for i, prot_seq_id in enumerate(prot_list):
                protein_seq_il = pg_db_worker.execute(f"select ps.sequence_il from protein_seq ps where ps.protein_seq_id = {prot_seq_id}").fetchone()
                if protein_seq_il is None:
                    logger.warning(f"Protein not found : protein_seq_id {prot_seq_id}. Peptide {peptide_il} is unassigned (e.g. atiually  enzymatic (non-canonical) but non-enzymatique (canonical)) -> discard.")
                    allprot_positions.append([])
                    continue
                protein_seq_il = protein_seq_il[0]
                protein_seq_il = protein_seq_il.replace('1','L')
                if pep_type=="n_term":
                    inprot_positions = [0]
                elif pep_type=="c_term":
                    inprot_positions = [len(protein_seq_il)-len(peptide_il)]
                elif pep_type == "all":
                    cleavage_pattern = kiwi_cleavage_site[denormalized_enzyme_table[enzyme]]
                    if isinstance(is_semi, list):
                        semi_enzymatic = bool(is_semi[i])
                    else: 
                        semi_enzymatic = is_semi
                    inprot_positions = get_peptide_start_positions(protein_seq_il, peptide_il, cleavage_pattern, max_missed_cleavages=2, semi_enzymatic=semi_enzymatic,)
                allprot_positions.append(inprot_positions)
                
            return allprot_positions
        
        def assign_peptide(l):
            row = l.strip().split('\t')
            psm_id = row[0]
            flag = 0 # 1: Both terminus mod
            mod_seq = row[-1][:-2]
            if any(mod_seq.startswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_n) and any(mod_seq.endswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_c):
                flag += 1
                pep_type = 'all'
                logger.warning('WARNING', mod_seq)
            elif any(mod_seq.startswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_n):
                pep_type = 'n_term'
            elif any(mod_seq.endswith(f"[UNIMOD:{prot_term_mod}]") for prot_term_mod in uniid_prot_c):
                pep_type = 'c_term'
            else:
                pep_type = 'all'

            pep_seq = I_to_L(get_pep(mod_seq))
            org_pep_seq = get_pep(mod_seq)
            peptide_id = get_peptide_id(ms_results_db_worker, org_pep_seq)
            if peptide_id is None:
                raise ValueError(f"Peptide not found in a `peptides` table: {org_pep_seq}. Likely, this chunks' psm.tsv was not inserted into ms-results.db")

            #with sqlite3.connect("/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-HS-TnP/pep-to-prot.db") as db:
            cursor = db.cursor()

            if pep_type == 'all':
                query = """ SELECT *
                            FROM prot_pep 
                            WHERE pep_seq = ?;
                        """
                cursor.execute(query, (pep_seq,))
                results = cursor.fetchall()
                if len(results) != 0:
                    prot_list, is_unique = get_prot_list(results) # Here we ask for fully enzymatic
                    is_semi_list = [line[3] for line in results] # select semienz flag
                    pep_prot_positions = get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, pep_seq, enzyme, is_semi=is_semi_list) if prot_list else None
                    if pep_prot_positions is not None:
                        if not any(pep_prot_positions): logger.warning(f"No peptide positions found for pep_seq {pep_seq} , pep_type {pep_type}, prot_list {prot_list}")
                    return psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions
                else:
                    pep_math_list = get_pep_matchs(pep_seq) # Match semi enz to fully enz ?
                    if pep_math_list == None: # non-reference peptide (e.g. with Xs?)
                        return psm_id, None, None, None, None, None

                    placeholders = ",".join("?" for _ in pep_math_list)
                    query = f"""
                        SELECT *
                        FROM prot_pep
                        WHERE pep_seq IN ({placeholders})
                    """
                    cursor.execute(query, pep_math_list)
                    results = cursor.fetchall()
                    if len(results) != 0:
                        prot_list, is_unique = get_semi_prot_list(results)
                        # here I should match fully-enz matches from pep_math_list... no, treat it better in position match function
                        pep_prot_positions = get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, pep_seq, enzyme, is_semi=True) if prot_list else None
                        if pep_prot_positions is not None:
                            if not any(pep_prot_positions): 
                                logger.warning(f"No peptide positions found for pep_seq {pep_seq} (matched to {pep_math_list}), pep_type {pep_type}, prot_list {prot_list}. Probably original peptide is non-enzimatic -> filter out.")
                                return psm_id, None, None, None, None, None
                        return psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions
                    else:
                        return psm_id, None, None, None, None, None
                    
                
            elif pep_type == 'n_term':
                #if pep_seq in rescued_nterm:
                #    print(psm_id, mod_seq)

                query = """ SELECT *
                            FROM prot_pep 
                            WHERE pep_seq = ? AND n_term = TRUE;
                        """
                cursor.execute(query, (pep_seq,))
                results = cursor.fetchall()
                if len(results) != 0:
                    prot_list, is_unique = get_prot_list(results) # Here we ask for fully enzymatic
                    is_semi_list = [line[3] for line in results] # select semienz flag
                    pep_prot_positions = get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, pep_seq, enzyme, is_semi=is_semi_list) if prot_list else None
                    if pep_prot_positions is not None:
                        if not any(pep_prot_positions): logger.warning(f"No peptide positions found for pep_seq {pep_seq} , pep_type {pep_type}, prot_list {prot_list}. Probably original peptide is non-enzimatic -> filter out.")
                    return psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions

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
                        prot_list, is_unique = get_semi_prot_list(results)
                        pep_prot_positions = get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, pep_seq, enzyme, is_semi=True) if prot_list else None
                        if pep_prot_positions is not None:
                            if not any(pep_prot_positions): logger.warning(f"No peptide positions found for pep_seq {pep_seq} , pep_type {pep_type}, prot_list {prot_list}. Probably original peptide is non-enzimatic -> filter out.")
                        return psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions
                    else:
                        return psm_id, None, None, None, None, None

            elif pep_type == 'c_term':
                #print('C_term', psm_id)
                query = """ SELECT *
                            FROM prot_pep 
                            WHERE pep_seq = ? AND c_term = TRUE;
                        """
                cursor.execute(query, (pep_seq,))
                results = cursor.fetchall()
                if len(results) != 0:
                    prot_list, is_unique = get_prot_list(results) # Here we ask for fully enzymatic
                    is_semi_list = [line[3] for line in results] # select semienz flag
                    pep_prot_positions = get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, pep_seq, enzyme, is_semi=is_semi_list) if prot_list else None
                    if pep_prot_positions is not None:
                        if not any(pep_prot_positions): logger.warning(f"No peptide positions found for pep_seq {pep_seq} , pep_type {pep_type}, prot_list {prot_list}. Probably original peptide is non-enzimatic -> filter out.")
                    return psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions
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
                        prot_list, is_unique = get_semi_prot_list(results)
                        pep_prot_positions = get_peptide_start_wmod(prot_list, pg_db_worker, pep_type, pep_seq, enzyme, is_semi=True) if prot_list else None
                        if pep_prot_positions is not None:
                            if not any(pep_prot_positions): logger.warning(f"No peptide positions found for pep_seq {pep_seq} , pep_type {pep_type}, prot_list {prot_list}. Probably original peptide is non-enzimatic -> filter out.")
                        return psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions
                    else:
                        return psm_id, None, None, None, None, None
                
            else:
                return psm_id, None, None, None, None, None

        # def init_worker(db_path):
        #     global db
        #     db = sqlite3.connect(db_path)

        def init_worker(pep_to_prot_db_file, ms_results_db, pg_db_file):
            global db
            global ms_results_db_worker
            global pg_db_worker

            db = sqlite3.connect(pep_to_prot_db_file)
            ms_results_db_worker = sqlite3.connect(
                f"file:{ms_results_db}?mode=ro",
                uri=True
            )
            ms_results_db_worker.execute("PRAGMA busy_timeout=60000;")
            pg_db_worker = sqlite3.connect(pg_db_file)

        def insert_results(cursor, results):
            pep_type_code = {'all':0,'n_term':1,'c_term':2}
            rows_to_insert = [
                (
                    next(pep_prot_id_gen),
                    peptide_id,
                    prot_id,
                    pep_type_code[pep_type],
                    is_unique,
                    pep_start
                )
                for psm_id, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions in results
                if prot_list is not None
                for prot_id, pep_poss in zip(prot_list, pep_prot_positions)
                for  pep_start in pep_poss
            ]

            cursor.executemany(
                """
                INSERT OR IGNORE INTO peptide_prot (
                    pep_prot_id,
                    peptide_id,
                    protein_seq_id,
                    rescued_nc,
                    is_unique,
                    pep_start
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows_to_insert
            )

            #conn.commit()


        logger.info(f"Unimod IDs characteristic only for protein N-terminus: {uniid_prot_n} and protein C-terminus: {uniid_prot_c}")

        for species_sn  in species_sn_list:
            # test run
            if species_sn_filter and species_sn!=species_sn_filter: continue
            logger.info(f"Processing species: {species_sn}")

            pg_db_file = os.path.join(pg_pipeline_instance_dir, "output","pg_gen-protein-seq-db.all", "protein-sequences.db")

            search_mode=SEARCH_MODE
            ms_results_db = get_ms_results_db_path(species_sn)
            # tmp
            #ms_results_db = ms_results_db.replace(".db","2.db")

            with SqliteHelper(ms_results_db) as db:

                schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
                db.invoke_script(schema_file)
            db = None

            with sqlite3.connect(ms_results_db) as ms_results_db_conn:
                ms_results_db_conn.execute("PRAGMA journal_mode=WAL;")
                ms_results_db_conn.execute("PRAGMA synchronous=NORMAL;")
                ms_results_db_conn.execute("PRAGMA busy_timeout=60000;")
                ms_results_db_cursor = ms_results_db_conn.cursor()

                #select last pep_prot_id in table
                pep_prot_id_last = ms_results_db_conn.execute("select MAX(pep_prot_id) from peptide_prot").fetchone()[0]
                pep_prot_id_start = 0 if pep_prot_id_last is None else  pep_prot_id_last + 1
                pep_prot_id_gen = incremental_id(num=pep_prot_id_start)

            work_chunk_done = 0
            for work_chunk in StudiesWorkChunk.all_work_chunks():

                if work_chunk.species_sn != species_sn: continue

                work_chunk_name = work_chunk.name
                if chunk_name_filter and work_chunk_name not in chunk_name_filter:continue

                logger.info(f"Processing inserting {work_chunk_name}")

                # TODO: check if chunk was already processed for psm_prot!!!!

                work_chunk_psm_tsv = os.path.join(os.path.dirname(ms_results_db), f"{work_chunk_name}_{search_mode}.psm.tsv") #.back
                
                #logger.info(f'Load start {work_chunk_psm_tsv}')

                work_chunk_psm_prot_tsv = f"/openprot-pipelines-ssd/v3.0/ms/output/ms_results-db.{species_sn}/{work_chunk_name}_{search_mode}.psm.prot.tsv"

                for _ in [work_chunk_psm_prot_tsv+".inserted"]:
                    if os.path.exists(_): 
                        os.remove(_)

                #logger.info(f"Start writing {work_chunk_psm_prot_tsv}")

                # check what experiments are present in a work_chunk. It is not same as in samplesheets due to fails or after-runs
                import subprocess
                experiments_available = subprocess.check_output(f"cut -f2 {work_chunk_psm_tsv} | sort -u", shell=True, text=True).splitlines()
                logger.info(f"Available experiments {work_chunk_name} : {len(experiments_available)}")

                good_psms_dict = select_psm_data(species_sn, work_chunk_name, experiments_available) # for current work_chunk
                # check if available experiments have more then 1 enzyme
                # if yes - devide the work_chunk_psm_tsv into subchunks of same enzyme (group experiments); no - process in full
                enzymes_experiments = {}
                for _, experiments in good_psms_dict.items():
                    for experiment in experiments:
                        enzyme = experiment.normalized_enzyme_list
                        if enzyme not in enzymes_experiments:
                            enzymes_experiments[enzyme]=[experiment]
                        else:
                            enzymes_experiments[enzyme].append(experiment)

                logging.info(f"Experiments with Enzyme in {work_chunk_name} : { ', '.join([f'{enzyme} (n={len(exps)})' for enzyme, exps in enzymes_experiments.items()])}")

                # TODO: deduplicate file by peptidoform (no charge) and experimet_id (second column)
                work_chunk_psm_tsv_tmp = work_chunk_psm_tsv+".dedup.tmp"
                if os.path.exists(work_chunk_psm_tsv_tmp): os.remove(work_chunk_psm_tsv_tmp)
                command = f"awk -F'\\t' '{{split($NF, a, \"/\"); if (!seen[a[1]]++) print}}' '{work_chunk_psm_tsv}' > {work_chunk_psm_tsv_tmp}"
                subprocess.run(command, shell=True, check=True)
                
                #break
                enzyme_done = 0
                pbar = tqdm(total=int(subprocess.check_output(["wc", "-l", work_chunk_psm_tsv_tmp], text=True).split()[0]))
                BATCH_SIZE = 100_000

                with sqlite3.connect(ms_results_db) as ms_results_db_conn:
                    ms_results_db_cursor = ms_results_db_conn.cursor()

                    for enzyme, experiments in enzymes_experiments.items():
                        logger.info(f"Start assigning proteins for {enzyme} experiments")
                        experiments_names = [experiment.experiment_name for experiment in experiments]
                        
                        #i = 0 
                        pep_to_prot_db_file = f"/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{species_sn}-{enzyme}/pep-to-prot.db"
                        logger.info(f"Select protein-peptides pairs for {enzyme} from {pep_to_prot_db_file}")
                        with sqlite3.connect(pep_to_prot_db_file) as db:
                            cursor = db.cursor()
                            query = """ SELECT pep_seq, prot_id
                                        FROM prot_pep ;
                                    """
                            cursor.execute(query) # Here there is a mod at the en so only endswith is valid
                            results = cursor.fetchall()

                            logger.info('Transform pairs into peptide:proteins set disctionary')
                            match_dict = {x[0]:set([i[1] for i in x[1]]) for x in itt.groupby(sorted(results), lambda x: x[0])}
                            huge_str = "|" + '|'.join(match_dict.keys()) + "|"

                            logger.info(f"Start assigning proteins to PSMs from {enzyme} experiments")
                            #pbar = tqdm(total=sum(1 for _ in open(work_chunk_psm_tsv)))
                            #db = None


                            with open(work_chunk_psm_tsv_tmp) as f:
                                with mp.get_context("fork").Pool(
                                    processes=40,
                                    initializer=init_worker,
                                    initargs=(pep_to_prot_db_file, ms_results_db, pg_db_file)
                                ) as pool:
                                    #results_chunks = []

                                    results_buffer = []
                                    not_assigned = []

                                    for res in pool.imap_unordered(assign_peptide, matching_rows(f), chunksize=1000):
                                        #results_chunks.append(res)

                                        results_buffer.append(res)
                                        pbar.update(1)

                                        # Insert every 1000 results
                                        if len(results_buffer) >= BATCH_SIZE:
                                            not_assigned.extend(
                                                        1
                                                        for _, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions in results_buffer
                                                        if prot_list is None or pep_prot_positions == []
                                                    )
                                            insert_results(ms_results_db_cursor, results_buffer)
                                            ms_results_db_conn.commit()
                                            results_buffer.clear()

                                    # final partial batch
                                    if results_buffer:
                                        not_assigned.extend(
                                            1
                                            for _, prot_list, is_unique, pep_type, peptide_id, pep_prot_positions in results_buffer
                                            if prot_list is None or pep_prot_positions == []
                                        )

                                        insert_results(ms_results_db_cursor, results_buffer)
                                        ms_results_db_conn.commit()

                            #not_assigned = [psm_id for psm_id, prot_list, is_unique, pep_type, peptide_id in results_chunks if prot_list == None]
                            logger.warning(f'Lenght PSMs with not_assigned protein {len(not_assigned)}')
                            #tsv_lines = [[next(pep_prot_id_gen), peptide_id, prot_id, pep_type!='all', is_unique, None] for psm_id, prot_list, is_unique, pep_type, peptide_id in results_chunks if prot_list != None for prot_id in prot_list]

                            
                            # with open(work_chunk_psm_prot_tsv, "w", newline="", encoding="utf-8") as f:
                            #     writer = csv.writer(f, delimiter="\t")
                            #     writer.writerows([['psm_id', 'prot_id']])
                            #     writer.writerows(tsv_lines)
                enzyme_done += 1
                logger.info(f"Finished {enzyme}. Done {enzyme_done}/{len(enzymes_experiments)}")

                # handle permissions
                tracer = work_chunk_psm_prot_tsv+".inserted"; f = open(tracer, "w"); f.close(); os.chown(tracer, uid, gid); os.chmod(tracer, os.stat(tracer).st_mode | stat.S_IWGRP)
                os.remove(work_chunk_psm_tsv_tmp)
                work_chunk_done += 1
                logger.info(f"Finished psm_prot table generation for {work_chunk_name}. Done {work_chunk_done}/{len(chunk_name_filter) if chunk_name_filter else len(StudiesWorkChunk.all_work_chunks())}")
                        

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
        logger.info("Skipp detections_per_prot table population")


    # if INSERT_PSMS_DETECTPROT_RERUN:
    #     logger.info("Starting psm-related & detections_per_prot tables population")
        
    #     species_sn_done = 0
    #     for species_sn  in species_sn_list:
            
    #         # test run
    #         if species_sn_filter and species_sn!=species_sn_filter: continue
    #         logger.info(f"Species: {species_sn}")            

    #         chunk_names = select_chunk_names(species_sn, chunk_name_filter)
    #         logger.info(
    #             f"Check {len(good_psms_dict)} work chunks: "+", ".join([f"{wch} (n={len(exps)})" for wch, exps in good_psms_dict.items()])
    #         )
    #         ms_results_db = get_ms_results_db_path(species_sn)

    #         # check if tsvs exist for all chunks
    #         # do not insert a work chunk if at least one of the tables tsvs does not exist
    #         table_ext_map = {
    #             "peptide_spectrum_matches": ".psm.tsv", 
    #             "psm_modifications": ".psm.mod.tsv", 
    #             "detections_per_prot": ".detectprot.tsv" # TODO: may change
    #         }
    #         fextentions = list(table_ext_map.values())
    #         filtered_chunk_names = check_tabels_tsvs_ready(ms_results_db, SEARCH_MODE, chunk_names, fextentions)
    #         if len(filtered_chunk_names)==0:
    #             logger.warning(f"None of the selected chunks are ready. Skipp {species_sn}")
    #             continue
    #         elif len(filtered_chunk_names)<len(chunk_names):
    #             logger.warning(f"Not all selected chunks are ready. Continue with {', '.join(filtered_chunk_names)}")
    #         else:
    #             logger.info("All chunks are ready to be inserted.")

    #         # check if selected chunks have been already inserted
    #         toinsert_chunk_names = check_insert_done(ms_results_db, SEARCH_MODE, filtered_chunk_names)
    #         if len(toinsert_chunk_names)==0:
    #             logger.warning(f"All chunks have been already inserted. Skipp {species_sn}")
    #             continue
    #         elif len(toinsert_chunk_names)<len(filtered_chunk_names):
    #             logger.warning(f"Some chunks have been already inserted - skipp them. Continue with {', '.join(toinsert_chunk_names)}")
    #         else:
    #             logger.info("None of the selected chunks have been already inserted. Continue...")

    #         # for chunk_name in toinsert_chunk_names:
    #         #     for table_basename , fextention in table_ext_map.items():
    #         #         table = table_basename if SEARCH_MODE=="cs" else f"{table_basename}_DMO" if SEARCH_MODE=="dmo" else "na"

    #         #         def insert_table(ms_results_db, chunk_name, SEARCH_MODE, fextention, table):
    #         #             if "peptide_spectrum_matches" in table:
    #         #                 # TODO: drop 'peptidoform' column (last one) from `peptide_spectrum_matches` table
    #         #                 ...

    #         #         path = os.path.join(os.path.dirname(ms_results_db), f"{chunk_name}_{SEARCH_MODE}.inserted")
    #         #         tracer = path+".done"; f = open(tracer, "w"); f.close(); os.chown(tracer, uid, gid); os.chmod(tracer, os.stat(tracer).st_mode | stat.S_IWGRP)
                        

    #         species_sn_done += 1
    #         logger.info(f"Finished psm-related & detections_per_prot tables population for {species_sn}. Done {species_sn_done}/{len(species_sn_list)}")
    # else:
    #     logger.info("Skipp psm-related & detections_per_prot tables population")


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
        if SEARCH_MODE :
            for species_sn in species_sn_list:
                # test run
                if species_sn_filter and species_sn_filter != species_sn: continue
                logger.info(f"Processing species: {species_sn}")

                ms_results_db = get_ms_results_db_path(species_sn)

                logger.info("Start populating protein_modification_summary table for PSMs of all studies")



                # populate_protein_modification_summary(
                #     species_sn=species_sn,
                #     pg_pipeline_instance_dir=pg_pipeline_instance_dir,
                #     ms_results_db=ms_results_db,
                #     unimod_db_file=unimod_db_file
                # )

                #populate_protein_modification_summary_sql(species_sn, pg_pipeline_instance_dir, ms_results_db, unimod_db_file)

                def populate_protein_modification_summary_sql_instages(species_sn, ms_results_db, unimod_db_file, search_mode):
                    # select thresholds for assigning a modification on a protein position to either of categories: gold, silver, bronz
                    # categories depend on number of same-species datasets modification was detected in
                    n, m = get_modcategory_criteria(species_sn)

                    table_protmod = "protein_modification_summary_DMO" if search_mode=="dmo" else "protein_modification_summary"
                    table_pepmod = "peptide_modification_summary_DMO" if search_mode=="dmo" else "peptide_modification_summary"
                    table_pepprotmod = "peptide_modification_summary_with_prot_DMO" if search_mode=="dmo" else "peptide_modification_summary_with_prot"
                    table_psm = "peptide_spectrum_matches_DMO" if search_mode=="dmo" else "peptide_spectrum_matches"
                    table_psmmod = "psm_modifications_DMO" if search_mode=="dmo" else "psm_modifications"

                    # use closed search tables only in case of a test!
                    #test_final =  "_DMO" if search_mode=="dmo" else "" if search_mode=="cs" else "none"

                    with SqliteHelper(ms_results_db) as db:
                        # rerun table population (delete table if exists) each time the function is invoked
                        tables_to_rerun = [table_protmod, table_pepmod, table_pepprotmod]
                        regen_tables(tables_to_rerun, db)
                        # create empty table
                        schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-analysis-results.sql")
                        db.invoke_script(schema_file)        

                        # sum-up psms and studies per peptide+mod+pos
                        # map mass+specificity id on modification_id
                        logger.info(f"Create {table_pepmod}")

                        query = f"""
                        ATTACH DATABASE '{unimod_db_file}' AS unimod_db;
                        """
                        db.execute(query)

                        query = f"""
                        CREATE TABLE {table_pepmod} AS
                        SELECT
                            psm.peptide_id,
                            u.mod_mass_spec_id,
                            pm.mod_pep_pos,
                            COUNT(DISTINCT psm.psm_id) AS n_psm,
                            COUNT(DISTINCT psm.study_id) AS n_study
                        FROM {table_psm} AS psm
                        JOIN {table_psmmod} AS pm
                            ON pm.psm_id = psm.psm_id
                        JOIN unimod_db.unimod AS u
                            ON pm.modification_id = u.modification_id
                        WHERE psm.peptide_id IS NOT NULL
                        GROUP BY
                            psm.peptide_id,
                            u.mod_mass_spec_id,
                            pm.mod_pep_pos;
                        """

                        db.execute(query)

                        mod_n_placeholders = ", ".join(f":mod_n_{i}" for i in range(len(maspecid_prot_n)))
                        mod_c_placeholders = ", ".join(f":mod_c_{i}" for i in range(len(maspecid_prot_c)))

                        # match peptide+rescue_nc (through modification) with protein id through shared column
                        logger.info(f"Create {table_pepprotmod}")
                        query = f"""
                        CREATE TABLE {table_pepprotmod} AS
                        SELECT
                            pms.peptide_id,
                            pms.mod_mass_spec_id,
                            pms.mod_pep_pos,
                            pms.n_psm,
                            pms.n_study,
                            pp.pep_prot_id,
                            pp.rescued_nc AS rescue_nc_flag
                        FROM {table_pepmod} AS pms
                        LEFT JOIN peptide_prot AS pp
                            ON pp.peptide_id = pms.peptide_id
                            AND (
                                pp.rescued_nc = 0                                                        -- 'all': always valid
                                OR (pp.rescued_nc = 1 AND pms.mod_mass_spec_id IN ({mod_n_placeholders}))  -- n_term rescue
                                OR (pp.rescued_nc = 2 AND pms.mod_mass_spec_id IN ({mod_c_placeholders}))  -- c_term rescue
                            );
                        """

                        params = {}
                        params.update({f"mod_n_{i}": v for i, v in enumerate(maspecid_prot_n)})
                        params.update({f"mod_c_{i}": v for i, v in enumerate(maspecid_prot_c)})
                        #print(maspecid_prot_n)
                        #print(maspecid_prot_c)

                        db.execute(query, params)

                        query = f"""
                        DROP TABLE {table_pepmod};
                        """
                        db.execute(query)

                        # map modificaiton position in peptide to pos in prot
                        # count terminal modifications on first or last residue
                        logger.info(f"Add column mod_prot_pos to {table_pepprotmod}")

                        query = f"""
                        ALTER TABLE {table_pepprotmod} ADD COLUMN mod_prot_pos INTEGER;
                        """
                        db.execute(query)

                        query = f"""
                        -- 1. Add the new column
                        -- ALTER TABLE peptide_modification_summary_with_prot_DMO ADD COLUMN mod_prot_pos INTEGER;

                        -- 2. Populate it using the CASE logic
                        UPDATE {table_pepprotmod}
                        SET mod_prot_pos = (
                            pp.pep_start
                            + CASE
                                WHEN mod_pep_pos = 0 THEN 0                                    -- N-term -> first residue
                                WHEN mod_pep_pos = LENGTH(pl.sequence) + 1 THEN LENGTH(pl.sequence) - 1  -- C-term -> last residue
                                ELSE mod_pep_pos - 1                                           -- internal, move to 0-based
                            END
                        )
                        FROM peptide_prot AS pp
                        JOIN peptides AS pl
                            ON pl.peptide_id = pp.peptide_id
                        WHERE {table_pepprotmod}.pep_prot_id = pp.pep_prot_id;
                        """
                        db.execute(query)

                        #  merge overlapping positions
                        logger.info(f"Create {table_protmod}")
                        query = f"""

                        INSERT INTO {table_protmod} (
                            protein_seq_id,
                            mod_mass_spec_id,
                            mod_prot_pos,
                            psm_count,
                            study_count
                        )
                        SELECT
                            pp.protein_seq_id,
                            pmsp.mod_mass_spec_id,
                            pmsp.mod_prot_pos,
                            SUM(pmsp.n_psm) AS psm_count,
                            MAX(pmsp.n_study) AS study_count
                        FROM {table_pepprotmod} AS pmsp
                        JOIN peptide_prot AS pp
                            ON pp.pep_prot_id = pmsp.pep_prot_id
                        GROUP BY
                            pp.protein_seq_id,
                            pmsp.mod_mass_spec_id,
                            pmsp.mod_prot_pos;
                        """

                        db.execute(query)

                        query = f"""
                        DROP TABLE {table_pepprotmod};
                        """
                        db.execute(query)

                        logger.info(f"Add column mod_category to {table_protmod}")
                        qury = f"""
                        UPDATE {table_protmod}
                        SET mod_category = CASE
                            WHEN study_count >= :n THEN 0       -- gold
                            WHEN study_count >= :m THEN 1       -- silver
                            ELSE 2                              -- bronze
                        END;
                        """
                        params = {"n": n, "m": m}
                        db.execute(qury, params)

                populate_protein_modification_summary_sql_instages(species_sn, ms_results_db, unimod_db_file, SEARCH_MODE)

                logger.info(f"Finished species: {species_sn}")
        logger.info("Finished protein_modification_summary population")
    else: 
        logger.info("Skipp protein_modification_summary population. Note, it works only for --search-mode dmo")

    if COVERAGE_RERUN:
        import numpy as np

        logger.info("Start populating coverege table")
        cov_table = "coverage" if SEARCH_MODE=="cs" else "coverage_dmo" if SEARCH_MODE=="dmo" else "none"
        psm_table = "peptide_spectrum_matches" if SEARCH_MODE=="cs" else "peptide_spectrum_matches_dmo" if SEARCH_MODE=="dmo" else "none"

        for species_sn  in species_sn_list:
            # test run
            if species_sn_filter and species_sn!=species_sn_filter: continue
            logger.info(f"Processing species: {species_sn}")

            pg_db_file = os.path.join(pg_pipeline_instance_dir, "output","pg_gen-protein-seq-db.all", "protein-sequences.db")
            ms_results_db = get_ms_results_db_path(species_sn)

            # connect
            with SqliteHelper(ms_results_db) as db:
                tables_to_rerun = [cov_table]
                regen_tables(tables_to_rerun, db)
                schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-coverage-stats.sql")
                db.invoke_script(schema_file)
            db = None

            with sqlite3.connect(ms_results_db) as ms_results_db_conn:
                ms_results_db_cursor = ms_results_db_conn.cursor()
                # # drop
                # tables_to_rerun = [cov_table]
                # regen_tables(tables_to_rerun, ms_results_db_cursor)
                # # create
                # schema_file = os.path.join(os.path.dirname(__file__), "ms-schema-coverage-stats.sql")
                # ms_results_db_conn.invoke_script(schema_file) 

                # get info for peptide coverage
                logger.info("Collect detected peptides info")
                ms_results_db_cursor.execute(
                f"""
                SELECT DISTINCT
                    pp.protein_seq_id,
                    pp.pep_start,
                    pp.pep_start + LENGTH(p.sequence) AS pep_end
                FROM peptide_prot AS pp
                JOIN peptides AS p
                    ON pp.peptide_id = p.peptide_id
                WHERE EXISTS (
                        SELECT 1
                        FROM {psm_table} AS psm
                        WHERE psm.peptide_id = pp.peptide_id
                    );
                """
                )

                pep_info = ms_results_db_cursor.fetchall()
                logger.info("Aggregate peptide intervals by protein")
                pep_prot_cov = {}
                for protein_seq_id, pep_start, pep_end in pep_info:
                    if protein_seq_id in pep_prot_cov:
                        pep_prot_cov[protein_seq_id].append([pep_start, pep_end])
                    else:
                        pep_prot_cov[protein_seq_id] = [[pep_start, pep_end]]

                # put in workers
                # connect pg_db_worker

                def init_worker_coverage(ms_results_db, pg_db_file):
                    global ms_results_db_worker
                    global pg_db_worker

                    ms_results_db_worker = sqlite3.connect(
                        f"file:{ms_results_db}?mode=ro",
                        uri=True
                    )
                    ms_results_db_worker.execute("PRAGMA busy_timeout=60000;")
                    pg_db_worker = sqlite3.connect(pg_db_file)

                # merge intervals
                def coverage_percent(l):
                    protein_seq_id, intervals = l
                    #print(l)
                    protein_seq_il = pg_db_worker.execute(f"select ps.sequence from protein_seq ps where ps.protein_seq_id = {protein_seq_id}").fetchone()[0]
                    seq_len = len(protein_seq_il)
                    covered = np.zeros(seq_len, dtype=bool)
                    for start, end in intervals:
                        covered[start:end+1] = True
                    return protein_seq_id, (100 * covered.sum() / seq_len)

                def insert_coverage(cursor, results, cov_table):
                    cursor.executemany(
                        f"""
                        INSERT OR IGNORE INTO {cov_table} (
                            protein_seq_id,
                            detected_coverage
                        )
                        VALUES (?, ?)
                        """,
                        results
                    )

                logger.info("Calculate coverage and insert into ms_results db")
                pbar = tqdm(total=len(pep_prot_cov))
                BATCH_SIZE = 10_000
                with mp.get_context("fork").Pool(
                                            processes=40,
                                            initializer=init_worker_coverage,
                                            initargs=(ms_results_db, pg_db_file)
                                        ) as pool:
                    results_buffer = []
                    for res in pool.imap_unordered(coverage_percent, pep_prot_cov.items(), chunksize=1000):
                        results_buffer.append(res)
                        pbar.update(1)

                        # Insert every 1000 results
                        if len(results_buffer) >= BATCH_SIZE:
                            insert_coverage(ms_results_db_cursor, results_buffer, cov_table)
                            ms_results_db_conn.commit()
                            results_buffer.clear()

                    # final partial batch
                    if results_buffer:
                        insert_coverage(ms_results_db_cursor, results_buffer, cov_table)
                        ms_results_db_conn.commit()

                # update with number of unique peptides and studies
                logger.info("Count number of detected unique peptides")
                ms_results_db_cursor.execute(
                f"""
                UPDATE {cov_table} SET n_detected_unique_peps = 0;
                """
                )
                ms_results_db_cursor.execute(
                    f"""
                    UPDATE {cov_table} AS cov
                    SET n_detected_unique_peps = sub.n_detected_unique_peps
                    FROM (
                        SELECT
                            pp.protein_seq_id,
                            COUNT(DISTINCT psm.peptide_id) AS n_detected_unique_peps
                        FROM {psm_table} AS psm
                        JOIN peptide_prot AS pp
                            ON pp.peptide_id = psm.peptide_id
                        WHERE pp.is_unique IN (1, 3)
                        GROUP BY pp.protein_seq_id
                    ) AS sub
                    WHERE cov.protein_seq_id = sub.protein_seq_id;
                    """
                )
                ms_results_db_conn.commit()
                logger.info("Count number of studies per all detected peptides of proteins")
                ms_results_db_cursor.execute(
                    f"""
                    UPDATE {cov_table} AS cov
                    SET n_studies = sub.n_studies
                    FROM (
                        SELECT
                            pp.protein_seq_id,
                            COUNT(DISTINCT psm.study_id) AS n_studies
                        FROM {psm_table} AS psm
                        JOIN peptide_prot AS pp
                            ON pp.peptide_id = psm.peptide_id
                        GROUP BY pp.protein_seq_id
                    ) AS sub
                    WHERE cov.protein_seq_id = sub.protein_seq_id;
                    """
                )
                ms_results_db_conn.commit()

            logger.info(f"Finished species: {species_sn}")
        logger.info("Finished coverege population")
    else:
        logger.info("Skipp populating coverege table")
    print(chunk_name_filter)

