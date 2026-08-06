# This script prepare the input format needed to run RiboNN and genes_counts for TE calculation
# It also prepare the .sh file per species to run the both jobs

# Run with OpenProt conda env and command : python inputs_gen.py > input.log 2>&1
print('IMPORTING', flush=True)

import numpy
import pandas as pd
import sqlite3
from ast import literal_eval
from Bio import SeqIO
from pathlib import Path
from multiprocessing import Pool
import os

print('IMPORTED', flush=True)

OUTPATH = '/project/def-xroucou/openprot-v3/rs'
RNN_TEMPLATE = '/home/felix6/Repos/OpenProt/src/openprot_pipelines/riboseq/ribocrypt/RiboNN_template.sh'
GC_TEMPLATE = '/home/felix6/Repos/OpenProt/src/openprot_pipelines/riboseq/ribocrypt/gc_template.sh'

def db_orfs(SPECIE):
    TT_DB = f'/project/def-xroucou/openprot-v3/pg/output/pg_gen-g-t-tt-db.{SPECIE}/genes-transcripts-transcript-translations-{SPECIE}.db'

    # Get the orf informations
    conn = sqlite3.connect(TT_DB)
    tt_df = pd.read_sql_query("SELECT * FROM transcript_translation", conn)

    orfs_coords = {row['transcript_translation_id']: (row['aug_start'], row['aug_stop']) for i, row in tt_df.iterrows()}
    tt_t_dict = dict(zip(tt_df['transcript_translation_id'], tt_df['transcript_id']))

    return orfs_coords, tt_t_dict


def db_trans(SPECIE):
    TT_DB = f'/project/def-xroucou/openprot-v3/pg/output/pg_gen-g-t-tt-db.{SPECIE}/genes-transcripts-transcript-translations-{SPECIE}.db'
    # Get the trans informations
    conn = sqlite3.connect(TT_DB)
    t_df = pd.read_sql_query("SELECT * FROM transcript", conn)

    t_coords = {row['transcript_id']: (row['contig_accession'], row['location_start'], row['location_end'], row['strand'], literal_eval(row['segments'])) for i, row in t_df.iterrows()}
    t_infos = {row['transcript_id']: (row['accession'], row['gene_id']) for i, row in t_df.iterrows()}

    return t_coords, t_infos

# Input for RiboNN

def reverse_complement(dna_sequence):
    # Map each base to its opposite (complement)
    complement = str.maketrans('ATCGatcg', 'TAGCtagc')
    # Translate the bases and reverse the string
    return dna_sequence.translate(complement)[::-1]

def get_trans_seq(fasta, coords):
    chr, start, end, strand, exons = coords
    chr_seq = str(fasta[chr])
    seq = ""
    if strand == 1:
        for exon in exons:
            ex_s = exon[0]
            ex_e = exon[1] + 1
            seq += chr_seq[ex_s:ex_e] 
        return seq
    elif strand == -1:
        for exon in exons:
            ex_s = exon[0]
            ex_e = exon[1] + 1
            seq += reverse_complement(chr_seq[ex_s:ex_e])
        return seq # Last reverse to have good seq
    
# global so workers can access without pickling each call
_shared = {}

def _init_worker(tt_t_dict, t_coords, fasta):
    _shared['tt_t_dict'] = tt_t_dict
    _shared['t_coords']  = t_coords
    _shared['fasta']     = fasta

def _process_orf(item):
    tt_t_dict = _shared['tt_t_dict']
    t_coords  = _shared['t_coords']
    fasta     = _shared['fasta']

    tt_id, orf_coords = item
    start = int(float(orf_coords[0])) - 1
    stop  = int(float(orf_coords[1])) - 1

    if tt_id not in tt_t_dict:
        return tt_id, None, 'no_trans'

    trans = tt_t_dict[tt_id]

    if trans not in t_coords:
        return tt_id, None, 'no_trans_coords'

    trans_coords = t_coords[trans]
    trans_seq    = get_trans_seq(fasta, trans_coords)

    utr5 = str(trans_seq[0:start])
    cds  = str(trans_seq[start:stop])
    utr3 = str(trans_seq[stop:])

    if utr5 == '':
        return tt_id, None, 'no_5utr'
    if utr3 == '':
        return tt_id, None, 'no_3utr'
    if len(cds) % 3 != 0:
        return tt_id, None, 'cds_uncodon'
    if cds[-3:] not in ['TAA', 'TGA', 'TAG']:
        return tt_id, None, 'no_stop'
    if 'N' in str(trans_seq):
        return tt_id, None, 'N in seq'

    return tt_id, [tt_id, utr5, cds, utr3], None


def ribonn_input(COMPLETE_GENOME, OUTPATH, CHUNK, orfs_coords, tt_t_dict, t_coords):
    fasta = {}
    with open(COMPLETE_GENOME, "r") as handle:
        for record in SeqIO.parse(handle, "fasta"):
            fasta[record.id] = record.seq

    print(f'PARSING orfs_coords : {len(orfs_coords)}', flush=True)

    n_cores = min(32, os.cpu_count())

    with Pool(
        processes=n_cores,
        initializer=_init_worker,
        initargs=(tt_t_dict, t_coords, fasta)
    ) as pool:
        results = pool.map(_process_orf, orfs_coords.items(), chunksize=500)

    for_df      = []
    not_include = {}

    for tt_id, row, reason in results:
        if reason:
            not_include[tt_id] = reason
        else:
            for_df.append(row)

    print('Creating df', flush=True)
    dir_path = Path(f"{OUTPATH}/inputs")
    dir_path.mkdir(parents=True, exist_ok=True)
    
    input_df = pd.DataFrame(for_df, columns=["tt_id","utr5_sequence","cds_sequence","utr3_sequence"])
    no_ribonn = pd.DataFrame(list(not_include.items()), columns=['tt_id', 'reason'])
    no_ribonn.to_csv(f'{OUTPATH}/no_ribonn.tsv', index=False, sep="\t")

    # Splitting input_df

    df_list = []
    chunk_size = int(len(input_df)/CHUNK) +1

    for i in range(0, len(input_df), chunk_size):
        df_list.append(input_df.iloc[i:i + chunk_size])

    
    for i, chunk in enumerate(df_list):
        i = i+1
        chunk.to_csv(f'{OUTPATH}/inputs/tt_input{i}.txt', index=False, sep="\t")


# Input for genes_counts.sh
def trans_length(exons):
    l = 0
    for exon in exons:
        start = exon[0]
        end = exon[1] + 1
        l += end - start
    return l

def g_count_input(t_infos, t_coords, outpath):
    gene_coords = {}
    # This loop make sure to get the whole gene coords
    for trans, infos in t_infos.items():
        _, gene = infos
        chrom, start, end, strand, exons = t_coords[trans]
        length = trans_length(exons)
        if gene not in gene_coords:
            gene_coords[gene] = {'chrom':chrom, 'start':start, 'end':end, 'strand':strand, 'length':length}
        else:
            if gene_coords[gene]['chrom'] != chrom:
                print(f'{gene} on multiple chrom', flush=True)
            if gene_coords[gene]['strand'] != strand:
                print(f'{gene} on multiple strand', flush=True)
            if start < gene_coords[gene]['start']: # Checked even one strand -1 start is the lower coord for transcript coords
                gene_coords[gene]['start'] = start
            if end > gene_coords[gene]['end']:
                gene_coords[gene]['end'] = end
            if length > gene_coords[gene]['length']:
                gene_coords[gene]['length'] = length

    gene_df = []
    for gene, coords in gene_coords.items():
        gene_df.append([gene, coords['chrom'], coords['strand'], coords['start'], coords['end'], coords['length']])

    dir_path = Path(f"{outpath}")
    dir_path.mkdir(parents=True, exist_ok=True)

    input_df = pd.DataFrame(gene_df, columns=["gene_id","seqname","strand","start","end", "length"])
    input_df.to_csv(f'{outpath}all_genes_coords.tsv', sep='\t', index=False)

# Write .sh from a template

def create_sh(template, sh_file, CHUNK='', COMMAND='', OUTPATH='', OFST=''):
    dir_path = Path(f"{OUTPATH}/results")
    dir_path.mkdir(parents=True, exist_ok=True)

    with open(template, "r") as infile, open(sh_file, "w") as outfile:
        for line in infile:
            # Check for a specific phrase or condition
            if "CHUNK" in line:
                line = line.replace("CHUNK", str(CHUNK))
            if "COMMAND" in line:
                line = line.replace("COMMAND", COMMAND)
            if "OUTPATH" in line:
                line = line.replace("OUTPATH", OUTPATH)
            if "OFST" in line:
                line = line.replace("OFST", OFST)
            
            # Write the line (modified or unmodified) to the new file
            outfile.write(line)

rc_species = {'AT':'Arabidopsis_thaliana', # TO BE UPDATE WHEN ALL THE DATA IS HERE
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
               'XT':'Xenopus_tropicali'}
  
rnn_species = {"HS":"predict_human", "MM":"predict_mouse"}
fasta_used = {"HS":"/shared-genomes-folder/human/GRCh38.p14/complete-genome.fa", 
              "MM":"/shared-genomes-folder/mouse/GRCm39/complete-genome.fa"}

to_run = ['HS']


for s in to_run:
    t_coords, t_infos = db_trans(s)
    print(f'DB trans {s} parsed', flush=True)

    if s in rnn_species: # Run RiboNN only on human and mouse
        orfs_coords, tt_t_dict = db_orfs(s)
        print(f'DB orf {s} parsed', flush=True)

        rn_outpath = f'{OUTPATH}/{s}-rs/RiboNN/'
        COMPLETE_GENOME = f''
        #ribonn_input(fasta_used[s], rn_outpath, 40, orfs_coords, tt_t_dict, t_coords)
        print(f'RiboNN inputs {s} created', flush=True)

        #create_sh(RNN_TEMPLATE, f'{rn_outpath}run_ribonn.sh', CHUNK=40, COMMAND=rnn_species[s], OUTPATH=rn_outpath)
        print(f'RiboNN sh {s} created', flush=True)

    g_count_out = f'{OUTPATH}/{s}-rs/g-c/'
    #g_count_input(t_infos, t_coords, g_count_out)
    print(f'g-c input {s} created', flush=True)

    OFST = f"/project/def-xroucou/openprot-v3/rs/ribocrypt_data/ofst/{s}/RNA_all_merged.ofst"

    if Path(OFST).is_file() == False:
        print(f"OFST for {s} missing", flush=True)
        continue

    create_sh(GC_TEMPLATE, f'{g_count_out}run_gc.sh', OUTPATH=g_count_out, OFST=OFST)
    print(f'RiboNN sh {s} created', flush=True)