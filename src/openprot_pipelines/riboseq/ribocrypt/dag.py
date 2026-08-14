# This drypipe generate RiboSeq quality metric scores, Calculate TE and predict TE and populate de database
# Before running this please run in order
# 1. inputs_gen.py
# 2. RiboNN with the created .sh by inputs_gen.py
# 3. genes_count with the created .sh by inputs_gen.py
# 4. Merge RiboNN results with the command : 
# 5. Merge gc results with the command : 


import os

import logging
import sqlite3
from pathlib import Path
from ast import literal_eval
import numpy as np
import pandas as pd
import json


from dry_pipe import TaskConf, DryPipe


def dag(dsl, use_array=False):
    pg_dir = os.environ['PG_PIPELINE_DIR']
    op_ssd = os.environ['OP_SSD']
    rs_dir = os.environ['RS_PIPELINE_DIR']
    repo = os.environ['REPO']

    
    species = ['AT', 'CE', 'DM', 'DR', 'HS', 'MM', 'RN', 'SC'] # 'BT','OA', 'PT', 'XT' Not available 07/2026
    cell_lines = []
    long_sn = {'AT':'Arabidopsis_thaliana', 
               'BT':'Bos_taurus', #Not in RiboCrypt
               'CE':'Caenorhabditis_elegans', 
               'DM':'Drosophila_melanogaster', 
               'DR':'Danio_rerio', 
               'HS':'Homo_sapiens', 
               'MM':'Mus_musculus', 
               'OA':'Ovis_aries', #Not in RiboCrypt
               'PT':'Pan_troglodytes', #Data not received
               'RN':'Rattus_norvegicus', 
               'SC':'Saccharomyces_cerevisiae', 
               'XT':'Xenopus_tropicali'} #Not in RiboCrypt

    for sn in species + cell_lines:
        if sn in species:
            way = None
        elif sn in cell_lines: # We have cell lines only for human reset variables
            cl = sn
            sn = 'HS'
            way = "cell_lines"
        else:
            raise Exception(f'Species not in Lists')

        g_t_tt_database = Path(pg_dir, f"output/pg_gen-g-t-tt-db.{sn}", f"genes-transcripts-transcript-translations-{sn}.db") # This dosen't change/cell lines
        db_schema = Path(repo, "openprot_pipelines/riboseq/ribocrypt/rs_schema.sql")
        json_threshold = Path(op_ssd, "thresholds.json")

        if way != None:
            fbw = Path(op_ssd, f"ribocrypt_results.{sn}", way, f"ribocrypt_coverage-forward-{cl}.bigwig")
            rbw = Path(op_ssd, f"ribocrypt_results.{sn}", way, f"ribocrypt_coverage-reverse-{cl}.bigwig")
            genes_count = Path(rs_dir, f"{sn}-rs", "g-c", way, cl, "merged_gc.tsv")
            ribonn = Path(rs_dir, f"{sn}-rs", "RiboNN", way, cl, "merged_preds.tsv")
            rs_db = Path(rs_dir, f"{sn}-rs", way, f"ribocrypt-{cl}.sql")
            sn_cl = f'{sn}_{cl}'

        else:
            fbw = Path(op_ssd, f"ribocrypt_results.{sn}", f"ribocrypt_coverage-forward-{sn}.bigwig")
            rbw = Path(op_ssd, f"ribocrypt_results.{sn}", f"ribocrypt_coverage-reverse-{sn}.bigwig")
            genes_count = Path(rs_dir, f"{sn}-rs", "g-c/merged_gc.tsv")
            ribonn = Path(rs_dir, f"{sn}-rs", "RiboNN/merged_preds.tsv")
            rs_db = Path(rs_dir, f"{sn}-rs", f"ribocrypt-{sn}.sql")
            sn_cl = f'{sn}'
        
        if fbw.exists() == False:
            print(fbw)
            continue
            #raise Exception(f'Species not in RiboCrypt : {fbw}')
        if rbw.exists() == False:
            #raise Exception(f'Species not in RiboCrypt : {rbw}')
            continue

        riboseq_task = dsl.task(
            f"rs-{sn}",
            is_slurm_array_child=use_array,
            task_conf=TaskConf(
                python_bin=os.environ['VENV_PY']
                )
        ).inputs(
            g_t_tt_database=g_t_tt_database,
            fbw=fbw,
            rbw=rbw,
            genes_count=genes_count,
            ribonn=ribonn,
            db_schema=db_schema,
            sn_cl=sn_cl
        ).outputs(
            scores_tsv=dsl.file("rc_scores.tsv"),
            rs_db=rs_db,
            json_threshold=json_threshold
        ).calls(
            orfs_scores   
        ).calls(
            populate_db
        )()

        yield riboseq_task




def get_trans_coords(db):
    # Get the trans informations
    conn = sqlite3.connect(db)
    t_df = pd.read_sql_query("SELECT * FROM transcript", conn)
    trans_coords = {row['transcript_id']: {'chrom':row['contig_accession'], 'strand':row['strand'], 'exons':literal_eval(row['segments']), 'gene':row['gene_id']} for i, row in t_df.iterrows()}
    return trans_coords

def get_orf_infos(db):
    conn = sqlite3.connect(db)
    tt_df = pd.read_sql_query("SELECT * FROM transcript_translation", conn)
    orf_infos = {row['transcript_translation_id']: {'trans':row['transcript_id'], 'chrom':row['location_chr'], 'strand':row['strand'], 't_start':row['aug_start'], 't_stop':row['aug_stop'], 'type':row['type']} for i, row in tt_df.iterrows()}
    return orf_infos

def cov_for(bigwig, exons, chr):
    cov = []
    for coords in exons:
        start = coords[0]
        end = coords[1]
        cov += bigwig.values(chr, start, end+1) #Big Wig is 0 base but coordinates are 1 base
    return cov

def cov_rev(bigwig, exons, chr):
    cov = []
    for coords in exons:
        start = coords[0]
        end = coords[1]
        exon_cov = bigwig.values(chr, start, end+1)
        exon_cov.reverse()
        cov += exon_cov
    return cov

def get_trans_cov(trans_coords, fbw, rbw):
    trans_coverage = {}
    for trans, infos in trans_coords.items():
        
        exons = infos['exons']

        strand = infos['strand']
        chr = infos['chrom']

        if strand == 1:
            cov = cov_for(fbw, exons, chr)
        elif strand == -1:
            cov = cov_rev(rbw, exons, chr)
        else:
            print('WTF', strand)
        
        trans_coverage[trans] = cov
    return trans_coverage

def p_frame(values, start, end):
    frame_0 = range(start, end, 3)
    frame_1 = range(start+1, end, 3)
    frame_2 = range(start+2, end, 3)

    value_0 = sum([values[pos] for pos in frame_0])
    value_1 = sum([values[pos] for pos in frame_1])
    value_2 = sum([values[pos] for pos in frame_2])

    if (value_0 + value_1 + value_2) == 0:
        return 0

    pif = value_0 / (value_0 + value_1 + value_2)

    return pif

def uniformity(values, start, end):
    frame_0 = range(start, end, 3)
    frame_1 = range(start+1, end, 3)
    frame_2 = range(start+2, end, 3)

    value_0 = [values[pos] for pos in frame_0]
    value_1 = [values[pos] for pos in frame_1]
    value_2 = [values[pos] for pos in frame_2]

    if len(value_0) != len(value_1) or len(value_0) != len(value_2):
        print('WTF')

    uni = 0
    for cod_index in range(0,len(value_0)):
        val_0 = value_0[cod_index]
        val_1 = value_1[cod_index]
        val_2 = value_2[cod_index]

        if (val_0 + val_1 + val_2) == 0:
            continue

        pif = val_0 / (val_0 + val_1 + val_2)
        if pif > 1/3:
            uni+=1
        else:
            continue

    prop_uni = uni/len(value_0)

    return prop_uni

def drop_off(values, start, end):
    trans_end = len(values)

    if end + 30 >= trans_end:
        return np.nan
    if end - 30 < 0:
        return np.nan
    
    frame_0 = range(start, end, 3)
    prime3 = range(end-30, end+30, 3) # Window of 30 before/after. end-30 is in 0 frame

    frame_val = sum([values[pos] for pos in frame_0])
    window_val = sum([values[pos] for pos in prime3])

    if (frame_val+window_val) == 0:
        return 0

    return frame_val/(frame_val+window_val)

def RFP_count(cov, start, end):
    return sum(cov[start:end])


@DryPipe.python_call()
def orfs_scores(g_t_tt_database, fbw, rbw, scores_tsv):
    # Get orfs signal and scores, output a csv with the transcript_translation_id, 3 scores, RFP count (for TE)
    import pyBigWig
    # Open the bigWig file
    FBW = pyBigWig.open(fbw)
    RBW = pyBigWig.open(rbw)

    print('BigWig loaded')

    trans_coords = get_trans_coords(g_t_tt_database)
    orf_infos = get_orf_infos(g_t_tt_database)

    print("Starting lenght", len(orf_infos))

    trans_cov = get_trans_cov(trans_coords, FBW, RBW)
    
    orf_scores = {}

    print('Got Coverages')

    missing = 0

    for orf_id, infos in orf_infos.items():
        trans = infos['trans']
        if trans == None:
            print(f'Transcript is None ({trans}) for {orf_id} \n {infos}')
            missing +=1
            continue 
        if trans not in trans_cov:
            print(f'Unable to find transcript {trans} for {orf_id} \n {infos}')
            missing +=1
            continue
        cov = trans_cov[trans]
        start = infos['t_start']-1
        end = infos['t_stop']-1
        trans_id = infos['trans']
        gene_id = trans_coords[trans_id]['gene']

        if (start - end) % 3 !=0:
            orf_scores[orf_id] = {'PIF':'Triplicity error', 
                                  'UNI':'Triplicity error', 
                                  'DROP':'Triplicity error', 
                                  'RFP':RFP_count(cov, start, end), 
                                  'LEN':end-start,
                                  'CAT':infos['type'],
                                  'GENE':gene_id}
            continue

        orf_scores[orf_id] = {'PIF':p_frame(cov, start, end), 
                              'UNI':uniformity(cov, start, end), 
                              'DROP':drop_off(cov, start, end), 
                              'RFP':RFP_count(cov, start, end), 
                              'LEN':start-end,
                              'CAT':infos['type'],
                              'GENE':gene_id}

    print('Saving results --- Missing tt_id  ', missing)
    df = pd.DataFrame(orf_scores).T
    df.index.name = "transcript_translation_id"
    df.to_csv(scores_tsv, sep="\t")


def genes_RPK(count, length):
    if count == 0: # To address the issue of missing values, we followed the guidance from the ‘propr’ library, replacing zeros with the lowest observed read count (one). This approach ensures that these zeros are represented as a low proportion within the sample. (Ribobase article)
        count = 1
    RPK = int(count)/(length/1000)
    return RPK

def norm_rfp(rfp, length):
    return rfp/length

def ribo_rna_corr(gene_dict, orf_df):
    orfs_counts = {}
    all_rfp = []
    all_rpk = []
    for i, line in orf_df.iterrows():
        orf_id = line['transcript_translation_id']
        orf_rfp = float(line['RFP'])
        orf_len = float(line['LEN'])
        gene_id = line['GENE']

        g_count, g_length = gene_dict[gene_id]

        rfp = norm_rfp(orf_rfp, orf_len)
        rpk = genes_RPK(g_count, g_length)

        if rfp == 0:    # Here if we have non translated orf, we don't use it to do the linear regression
            orfs_counts[orf_id] = None
            continue

        all_rfp.append(rfp)
        all_rpk.append(rpk)
        orfs_counts[orf_id] = (rfp, rpk)

    log_RPK = np.log(all_rpk) # Here we dont have zero because we assume all transcript are transcribed
    log_RFP = np.log(all_rfp) # We keep zeros has is to represent non translating orfs
    all_rfp_arr = np.array(all_rfp, dtype=float)
    # show exactly which values trigger the warning
    problematic = all_rfp_arr[~(all_rfp_arr > 0) & ~np.isnan(all_rfp_arr)]
    print(f"Values that will trigger log warning (<=0, not nan): {np.unique(problematic)}")
    print(f"Count: {len(problematic)}")
    # Obtain m (slope) and b (intercept) of the linear regression line (degree=1)
    m, b = np.polyfit(log_RPK, log_RFP, 1)

    return orfs_counts, m, b

def get_TE(orf_df, gene_df):
    gene_dict = {line["gene_id"]:(line["read_count"], line["length"]) for i, line in gene_df.iterrows()}
        
    orfs_counts, m, b = ribo_rna_corr(gene_dict, orf_df)

    calculated_TE = {}

    for tt_id, counts in orfs_counts.items():
        if counts == None:
            calculated_TE[tt_id] = 'No RFP detected'
            continue
        rfp, rpk = counts
        log_rpk = np.log(rpk) # Here we dont have zero because we assume all transcript are transcribed (Assume 1 read count when calculating rpk)
        log_rfp = np.log(rfp) # We keep zeros has is to represent non translating orfs
        # Ici on calcul le RFP qu'on devrait observer à un tel RPF (RNAseq). On peut ensuite voir si on a plus RFP qu'on devrait donc orf plus efficace
        theo_rfp = m * log_rpk + b
        TE = log_rfp - theo_rfp # Positif = plus rfp qu'attendu vis versa
        calculated_TE[tt_id] = TE

    return calculated_TE

def scores_threshold(orf_df):
    thresholds = {}
    for score in ['PIF', 'UNI', 'DROP']:
        data = orf_df[orf_df['CAT']=='reference'][score]
        non_float = data[pd.to_numeric(data, errors='coerce').isna()] # Print all elements that are not float
        if len(non_float) > 0:
            print(f"Non-float values: {non_float.unique()}")
        data = pd.to_numeric(data, errors='coerce').dropna() # Here we exclude all the ones with 'Triplicity Error'
        # We want over the 5th percentile so the score is part of the reference distribution
        th = np.percentile(data, 5)
        thresholds[score] = th

        print(f"The 95th percentile for {score} is: {th}")

    return thresholds

def riboseq_score(line, thresholds):
    score = 0 
    if type(line['PIF']) != float:
        score += 0
    elif line['PIF'] >= thresholds['PIF']:
        score+=1
    if type(line['UNI']) != float:
        score += 0
    elif line['UNI'] >= thresholds['UNI']:
        score+=1
    if type(line['DROP']) != float:
        score += 0
    elif line['DROP'] >= thresholds['DROP']:
        score+=1
    return f'{score}/3'

def create_df(scores_df, calculated_TE, ribonn):
    

    ribonn_df = pd.read_csv(ribonn, sep='\t',usecols=['tt_id', 'mean_predicted_TE'])
    ribonn_df = ribonn_df.rename(columns={'tt_id': 'transcript_translation_id', 'mean_predicted_TE': 'RiboNN_TE'})

    print("duplicate ids in ribonn_df:", ribonn_df['transcript_translation_id'].duplicated().sum())
    print("rn tsv length", len(ribonn_df))

    scores_df = scores_df[['transcript_translation_id', 'quality_score', 'PIF', 'UNI', 'DROP']]
    scores_df = scores_df.rename(columns={'DROP': 'DROPOFF', 'mean_predicted_TE': 'RiboNN_TE'})

    print("score tsv length", len(scores_df))

    orfs_scores = scores_df.merge(ribonn_df, on="transcript_translation_id", how="left")

    print("merged tsv length", len(orfs_scores))

    orfs_scores["Measured_TE"] = (orfs_scores["transcript_translation_id"].map(calculated_TE))

    print("mapped tsv length", len(orfs_scores))

    return orfs_scores

    
@DryPipe.python_call()
def populate_db(scores_tsv, genes_count, ribonn, rs_db, db_schema, sn_cl, json_threshold):
    scores_df = pd.read_csv(scores_tsv, sep='\t')
    genes_df = pd.read_csv(genes_count, sep='\t')

    print("tsv length", len(scores_df))

    print('Calculating score thresholds')
    # 1. Get Scores and calculate threshold
    thresholds = scores_threshold(scores_df)
    scores_df["quality_score"] = scores_df.apply(riboseq_score, axis=1, thresholds=thresholds)

    print("tsv length", len(scores_df))

    print('Calculating TE')
    # 2. Calculate TE
    calculated_TE = get_TE(scores_df, genes_df)

    print('Creating final df for db')
    final_df = create_df(scores_df, calculated_TE, ribonn)

    print("tsv length", len(final_df))

    print(f'Populating {rs_db} table')
    # 3. Population
    conn = sqlite3.connect(rs_db)
    cur = conn.cursor()
    with open(db_schema) as f:
        cur.executescript(f.read())

        print('Populating orfs_scores table')
        cols = [
            "transcript_translation_id",
            "quality_score",
            "PIF",
            "UNI",
            "DROPOFF",
            "Measured_TE",
            "RiboNN_TE"
        ]

        cur.executemany("""
        INSERT OR REPLACE INTO orfs_scores (
            transcript_translation_id,
            quality_score,
            PIF,
            UNI,
            DROPOFF,
            Measured_TE,
            RiboNN_TE
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """, final_df[cols].itertuples(index=False, name=None))

        conn.commit()
        conn.close()

    print('Updating threshold json')

    json_threshold = Path(json_threshold)
    if json_threshold.exists():
        with open(json_threshold, "r") as file:
            th_json = json.load(file)

    else:
        th_json = {}

    th_json[sn_cl] = {'PIF':thresholds["PIF"],
                'UNI':thresholds["UNI"],
                'DROP':thresholds["DROP"],
                'RiboNN':ribonn}

    

    with open(json_threshold, "w") as file:
        json.dump(th_json, file, indent=4)