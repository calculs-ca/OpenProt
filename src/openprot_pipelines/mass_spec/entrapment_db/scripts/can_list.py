from Bio import SeqIO
import pickle as pkl

FASTA = snakemake.input["fasta"]
PKL = snakemake.output["pkl"]


can_list = []

with open(FASTA, "r") as f:
    for record in SeqIO.parse(f, "fasta"):
        if record.id.startswith(('IP_', 'II_')) == False :
            can_list.append(str(record.seq))

pkl.dump(can_list, open(PKL, 'wb'))
