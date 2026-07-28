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


def t5():
    a = [
        "-c /home/maxl/dev/OpenProt/ms2-test/config_default.json -t tsv -l info -p /home/maxl/dev/OpenProt/ms2-test/TCGA_AO-A0JE_A2-A0T2_AN-A0AJ_117C_P_BI_20130901_H-PM_fA.mgf -o ms2out"
    ]

def t6():
    with open("/home/maxl/dev/OpenProt/filtered-pepshake.tsv") as _f:
        for l in _f.readlines():

            row = l.split("\t")
            z = row[17]
            if not z or z == "":
                print("zaz")
            else:
                print(f"-->{z} {row}")

if __name__ == "__main__":

    t6()
    #t5()
    # '/home/maxl/dev/OpenProt/venv/lib/python3.12/site-packages/psims/controlled_vocabulary/vendor/unimod_tables.xml.gz'

    #  /home/maxl/dev/OpenProt/venv/bin/python /home/maxl/dev/OpenProt/ms2rescore-dmo-op/ms2rescore/__main__.py -c /home/maxl/dev/OpenProt/ms2-test/config_default.json -t tsv -l info -p /home/maxl/dev/OpenProt/ms2-test/converted-pepshake.tsv -s /home/maxl/dev/OpenProt/ms2-test/TCGA_AO-A0JE_A2-A0T2_AN-A0AJ_117C_P_BI_20130901_H-PM_fA.mgf -o ms2out

    #from psims.controlled_vocabulary import unimod
    #u = unimod.Unimod()


    #from psm_utils import Peptidoform
    #p = Peptidoform('[UNIMOD:214]-AC[UNIMOD:21]SRC[UNIMOD:21]ILTT[UNIMOD:21]VDPDTGVMSRK[UNIMOD:2136]/3')    
    #p.sequential_composition
