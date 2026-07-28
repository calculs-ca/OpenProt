# This drypipe generate RiboSeq quality metric scores, Calculate TE and predict TE and populate de database

import os

import logging
import sqlite3
from pathlib import Path
from ast import literal_eval
import numpy as np
import pandas as pd

from dry_pipe import TaskConf, DryPipe


def dag(dsl, use_array=False):
    pg_dir = os.environ['PG_PIPELINE_DIR']
    rc_data = os.environ['RIBOCRYPT_DATA']
    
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
            way = "merged_per_species"
        elif sn in cell_lines:
            way = "Human_cell_lines"
        else:
            raise Exception(f'Species not in Lists')
        lsn = long_sn[sn]
        g_t_tt_database = Path(pg_dir, f"output/pg_gen-g-t-tt-db.{sn}", f"genes-transcripts-transcript-translations-{sn}.db")
        fbw = Path(rc_data, f"{way}", f"{lsn}_all_merged_forward.bigWig")
        rbw = Path(rc_data, f"{way}", f"{lsn}_all_merged_reverse.bigWig")
        rna = Path(rc_data, f"", f"RNA_all_merged.ofst") # TO CHANGE WHEN ALL RNA AVAILABLE
        
        if fbw.exists() == False:
            raise Exception(f'Species not in RiboCrypt : {fbw}')
        if rbw.exists() == False:
            raise Exception(f'Species not in RiboCrypt : {rbw}')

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
        ).outputs(
            scores_tsv=dsl.file("rc_scores.tsv"),

        ).calls(
            orfs_scores   
        ).calls(
            calculate_TE
        )()

        yield riboseq_task




def get_trans_coords(db):
    with sqlite3.connect('/project/def-xroucou/openprot-v3/pg/output/pg_gen-g-t-tt-db.HS/genes-transcripts-transcript-translations-HS.db') as connection:
        cursor = connection.cursor()

        cursor.execute("SELECT * FROM transcript")
        trans_coords = {}
        rows = cursor.fetchall()
        for row in rows:
            if row[0] in trans_coords:
                print(row[0])
            trans_coords[row[0]] = {'chrom':row[6],'strand':row[3], 'exons':row[11], 'name':row[2]}
    return trans_coords

def get_orf_infos(db):
    with sqlite3.connect('/project/def-xroucou/openprot-v3/pg/output/pg_gen-g-t-tt-db.HS/genes-transcripts-transcript-translations-HS.db') as connection:
        cursor = connection.cursor()

        cursor.execute("SELECT * FROM transcript_translation")
        orf_infos = {}
        rows = cursor.fetchall()
        for row in rows:
            orf_infos[row[0]] = {'trans':row[1], 'chrom':row[7], 'strand':row[6], 'g_start':row[9], 'g_stop':row[10], 't_start':row[11], 't_stop':row[12], 'type':row[4]}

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
        
        exons = literal_eval(infos['exons'])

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

def RPF_count(cov, start, end):
    return sum(cov[start:end])


@DryPipe.python_call()
def orfs_scores(g_t_tt_database, fbw, rbw, scores_tsv):
    # Get orfs signal and scores, output a csv with the transcript_translation_id, 3 scores, RPF count (for TE)

    import pyBigWig

    # Open the bigWig file
    FBW = pyBigWig.open(fbw)
    RBW = pyBigWig.open(rbw)

    print('BigWig loaded')

    trans_coords = get_trans_coords(g_t_tt_database)
    orf_infos = get_orf_infos(g_t_tt_database)

    trans_cov = get_trans_cov(trans_coords, FBW, RBW)
    
    orf_scores = {}

    print('Got Coverages')

    for orf_id, infos in orf_infos.items():
        trans = infos['trans']
        if trans == None:
            print(f'Transcript is None ({trans}) for {orf_id} \n {infos}')
            continue 
        if trans not in trans_cov:
            print(f'Unable to find transcript {trans} for {orf_id} \n {infos}')
            continue
        cov = trans_cov[trans]
        start = infos['t_start']-1
        end = infos['t_stop']-1

        if (start - end) % 3 !=0:
            orf_scores[orf_id] = {'PIF':'Triplicity error', 
                                  'UNI':'Triplicity error', 
                                  'DROP':'Triplicity error', 
                                  'RPF':'Triplicity error', 
                                  'CAT':infos['type']}
            continue

        orf_scores[orf_id] = {'PIF':p_frame(cov, start, end), 
                              'UNI':uniformity(cov, start, end), 
                              'DROP':drop_off(cov, start, end), 
                              'RPF':RPF_count(cov, start, end), 
                              'CAT':infos['type']}

    print('Saving results')
    df = pd.DataFrame(orf_scores).T
    df.index.name = "transcript_translation_id"
    df.to_csv(scores_tsv, sep="\t")


@DryPipe.python_call()
def calculate_TE(scores_tsv, fbw, rbw, scores_tsv):