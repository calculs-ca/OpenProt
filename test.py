from pathlib import Path

from Bio import SeqIO


def t1():
    genebank_file = "/home/maxl/dev/OpenProt/env-laptop-dev/genomes/yeast/R64-1-1/R64-1-1.115/Saccharomyces_cerevisiae.R64-1-1.115.chromosome.I.dat"

    genebank_file = "/home/maxl/dev/OpenProt/tmp/Caenorhabditis_elegans.WBcel235.115.chromosome.I.dat"

    a = list(SeqIO.parse(genebank_file, "genbank"))

    print("")


def t2():
    f = "/home/maxl/dev/OpenProt/env-laptop-dev/genomes/pan_troglodyte/Pan_tro_3.0/Pan_tro_3.0.2024-03-13/GCF_000001515.7_Pan_tro_3.0_genomic.gbff"


    for record in SeqIO.parse(f, "genbank"):

        for z in record.features:
            g = z.qualifiers.get("gene")
            if g is not None:
                g0 = None if len(g) == 0 else g[0]
                if g0 == "MIR200A":
                    print("!!!")
                print("..")

        out = Path(f).parent.joinpath(f"{record.id}.gb")
        with open(out, "w") as out_handle:
            SeqIO.write(record, out_handle, "genbank")

        return


def t3():

    def z(s):
        yield f"pg_blast_alts_vs_refs.{s}-*"
        yield f"pg_digest_blasts_and_flip.{s}"
        yield f"pg_end-report.{s}*"
        yield f"pg_gen_beds_t_tt-*.{s}"
        yield f"pg_gen-gtf-for.{s}-*"
        yield f"pg_gen-g-t-tt-db.{s}"
        yield f"pg_gen-prot-fasta-for-species.{s}"
        yield f"pg_gen_prots_for_blast.{s}"

    q = ["CE", "DR", "MM", "OA", "XT", "AT"]

    cmd = "rm -Rf"

    for qq in q:
        for x in z(qq):
            print(f"{cmd} pg/.drypipe/{x}")
            print(f"{cmd} pg/output/{x}")


def t4():

    with open("/home/maxl/dev/OpenProt/existing-structures.tsv") as f:
        with open("existing-structures-ids.tsv", "w") as f2:
            for l in f.readlines():
                prot_seq_id = l.strip()[:-4]
                f2.write(f"{prot_seq_id}\n")

if __name__ == "__main__":
    t4()