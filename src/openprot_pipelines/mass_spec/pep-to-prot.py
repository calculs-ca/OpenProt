from Bio.SeqIO.FastaIO import SimpleFastaParser
import json
from openprot_pipelines.utils import SqliteHelper
from pathlib import Path
import pickle as pkl
from collections import defaultdict
import re
import csv
import multiprocessing as mp
import pandas as pd
import sqlite3
import ast
from tqdm import tqdm

def I_to_L(pep):
    return pep.replace('I', 'L')

def load_pep_fata(pep_fasta):
    # Load the peptide Fasta
    seq_id = {}
    with open(pep_fasta) as f:
        for header, seq in SimpleFastaParser(f):
            if header.endswith('_REVERSED'):
                continue
            seq_id[header] = I_to_L(seq)
    return seq_id

# Load the digestion output from kiwi (link pep_seq to prot_id)
def load_digestion(kiwi_file):
    kiwi = defaultdict(list)
    with open(kiwi_file) as f:
        for line in f:
            l = line.strip().split(', ')
            kiwi[I_to_L(l[0])].append(l[1])
    return kiwi

# Load the proteins Fasta, to get N and C terminus peptides
def load_prots_fasta(prot_fasta):
    prots = {}
    with open(prot_fasta) as f:
        for header, seq in SimpleFastaParser(f):
            prots[header] = I_to_L(seq)
    return prots

def load_rescue_term(file):
    df = pd.read_csv(file, sep='\t')
    df_f = df[df['prot_seq_id_can'] == '[]']
    df_n = df_f[df['term'] == 'n']
    rescued_nterm = dict(zip(df_n['peptide'], df_n['prot_seq_id_nc'].apply(ast.literal_eval)))
    df_c = df_f[df['term'] == 'c']
    rescued_cterm = dict(zip(df_c['peptide'], df_c['prot_seq_id_nc'].apply(ast.literal_eval)))
    return rescued_nterm, rescued_cterm

def find_semi_tryptic(pep):
    prot_lines = []
    matches = re.finditer(pep, huge_str)

    for i in matches:
        start, end = i.start(), i.end()
        left_ok = huge_str[start - 1] in aa_cut and (not p_rule or huge_str[start] != "P")
        right_ok = huge_str[end - 1] in aa_cut and (not p_rule or huge_str[end] != "P")

        n_term = huge_str[start - 1] == '$'
        c_term = end < len(huge_str) and huge_str[end] == '|'
        if n_term:
            left_ok = True
        if c_term:
            right_ok = True

        if left_ok and right_ok:
            continue  # fully enzymatic, handled elsewhere - nothing to add here

        elif left_ok or right_ok:
            sub_text = huge_str[:start]
            end_idx = sub_text.rfind('$')
            start_idx = sub_text.rfind('|')
            if start_idx != -1 and end_idx != -1 and start_idx < end_idx:
                prot_id = sub_text[start_idx + 1: end_idx]
            else:
                prot_id = 0
            prot_lines.append([pep, prot_id, False, True, n_term, c_term, True])

        else:
            prot_lines.append([pep, 0, False, False, n_term, c_term, True])

    return prot_lines


# Iterate in everything to get the final dictionnary
def create_dict(pep_name, pep):
    prot_ids = kiwi[pep]
    peptides_tsv = []

    if pep_name.startswith('C'):
        full_prot_ids = can_ids & set(prot_ids)
        if full_prot_ids:
            for prot_id in full_prot_ids:
                prot_seq = prots[prot_id]
                n_term = prot_seq.startswith(pep)
                c_term = prot_seq.endswith(pep)
                peptides_tsv.append([pep, prot_id, True, False, n_term, c_term, True])
        else:
            peptides_tsv.extend(find_semi_tryptic(pep))

        if pep in rescued_cterm:
            cterm_prots = rescued_cterm[pep]
            for prot_id in cterm_prots:
                peptides_tsv.append([pep, prot_id, True, False, False, True, False]) # Here assignations are termainal but non canonical (rescued)

        if pep in rescued_nterm:
            nterm_prots = rescued_nterm[pep]
            for prot_id in nterm_prots:
                peptides_tsv.append([pep, prot_id, True, False, True, False, False]) # Here assignations are termainal but non canonical (rescued)
        
    elif pep_name.startswith('N'):
        for prot_id in prot_ids:
            prot_seq = prots[prot_id]
            n_term = prot_seq.startswith(pep)
            c_term = prot_seq.endswith(pep)
            peptides_tsv.append([pep, (prot_id), True, False, n_term, c_term, False])
    return peptides_tsv


DUOS = ['HS-GC',
 'CE-T',
 'HS-TnP',
 'OA-T',
 'DR-TnP',
 'CE-TnP',
 'PT-TnP',
 'SC-TnP',
 'RN-T',
 'AT-TnP',
 'XT-TnP',
 'OA-TnP',
 'HS-CT',
 'PT-T',
 'MM-LC',
 'DM-TnP',
 'MM-LCnP',
 'HS-LCnP',
 'HS-T',
 'BT-TnP',
 'RN-TnP',
 'BT-T',
 'MM-T',
 'SC-T',
 'MM-TnP',
 'HS-LC']

enz_cut = {
    "TnP": ["R","K"],  # Cleaves after arginine or lysine not followed by proline
    "T": ["R","K"],  # Cleaves after arginine or lysine
    "LCnP": ["K"],  # Cleaves after lysine not followed by proline
    "LC": ["K"],  # Cleaves after lysine
    "GC": ["E"],  # Cleaves after glutamic acid
    "CT": ["Y","W", "F"],  # Cleaves after tyrosine, tryptophane, phenylalanine
    "try-p+chymo": "(?:(?<=[YWF])|(?<=[RK])(?!P))",  # Cleaves after tyrosine, tryptophane, phenylalanine
}

DUOS = ['HS-TnP']

if __name__ == "__main__":
    for sn_enz in DUOS:
        print(sn_enz)
        sn = sn_enz.split('-')[0]
        enzyme = sn_enz.split('-')[1]
        p_rule = enzyme.endswith('nP')
        aa_cut = enz_cut[enzyme]

        prots = load_prots_fasta(f'/project/def-xroucou/openprot-v3/pg/output/pg_gen-prot-fasta-for-species.{sn}/proteome-{sn}.fasta')
        can_pkl = pkl.load(open(f'/project/def-xroucou/openprot-v3/ms/entrap/output/can-seq.{sn}/canonicals_seq.pkl', 'rb'))
        huge_str = "|" + "|".join(f"{name}${seq}" for name, seq in can_pkl.items()) + "|"
        seq_id = load_pep_fata(f'/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn_enz}/prots-{sn_enz}-s0.fasta')
        kiwi = load_digestion(f'/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn_enz}/digested_db.txt')
        rescued_nterm, rescued_cterm = load_rescue_term(f'/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn_enz}/term_nt_map_ct.tsv')


        
        print(sn_enz, 'LOADED')

        can_ids = set(can_pkl.keys())

        pbar = tqdm(total=len(seq_id))
        
        def update(_):
            pbar.update()

        #with mp.get_context("fork").Pool(processes=40) as pool:
        #    async_results = [
        #        pool.apply_async(create_dict, args=(k, v), callback=lambda _: pbar.update())
        #        for k, v in seq_id.items()
        #    ]
        #    results_chunks = [r.get() for r in async_results]

        #pbar.close()

        #results = [row for chunk in results_chunks for row in chunk]

        #df = pd.DataFrame(results, columns=['peptide', 'prot', 'Fully', 'Semi', 'n_term', 'c_term', 'canonical'])
        #df['prot_pep_id'] = df.index
        #df = df.rename(columns={'peptide': 'pep_seq', 'prot': 'prot_id'})
        #df.to_csv(f"/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn_enz}/pep-to-prot.tsv", sep="\t", index=False)

        print(sn_enz, 'Indexing done')

        df = pd.read_csv(f"/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn_enz}/pep-to-prot.tsv", sep="\t")
        conn = sqlite3.connect(f"/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-{sn_enz}/pep-to-prot.db")
        cur = conn.cursor()
        with open("/home/felix6/Repos/OpenProt/src/openprot_pipelines/mass_spec/pep_to_prot.sql") as f:
            cur.executescript(f.read())

            print('Populating prot_pep table')
            cols = [
                "pep_seq",
                "prot_id" ,
                "Fully",
                "Semi",
                "n_term",
                "c_term",
                "canonical",
                "prot_pep_id"
            ]

            cur.executemany("""
            INSERT OR REPLACE INTO prot_pep (
                "pep_seq",
                "prot_id" ,
                "Fully",
                "Semi",
                "n_term", 
                "c_term",
                "canonical",
                "prot_pep_id"
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, df[cols].itertuples(index=False, name=None))

            conn.commit()
            conn.close()

        print(sn_enz, 'to_db')