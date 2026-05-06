import base64
import decimal
import glob
import json
import os
import sqlite3
import sys
import zlib
from mmap import mmap

from dry_pipe import DryPipe
from openprot_pipelines.fasta_utils import read_fasta, split_table_for_fasta
from openprot_pipelines.utils import zip_string_to_base64, unzip_string_from_base64, batch_iterator, SqliteHelper, \
    TimeLogger


@DryPipe.python_call()
def merge_fastas_and_split(
    all_prot_fastas, all_species_proteome, all_species_proteome_split_tsv, protein_count_per_chunk
):

    writen_prots = set()

    with open(all_species_proteome, "w") as out_file:
        for f in glob.glob(all_prot_fastas):
            print(f"will read prots from {f}")
            for name, seq in read_fasta(f, concatenate_sequence_lines=False):
                if name not in writen_prots:
                    writen_prots.add(name)
                    out_file.write(f">{name}\n")
                    for s in seq:
                        out_file.write(s)
                        out_file.write("\n")

    split_table_for_fasta(
        all_species_proteome,
        all_species_proteome_split_tsv,
        block_size=protein_count_per_chunk
    )

@DryPipe.python_call()
def reformat_json_and_create_offsets_table(interpro_out_json, indexable_interpro_out_json, protein_to_offsets_tsv):

    import ijson

    def peek_version():
        with open(interpro_out_json) as f_to_peek_version:
            line_pos = 0
            for line in f_to_peek_version:
                if line_pos > 4:
                    raise Exception("version not found")
                # "interproscan-version": "5.26-65.0",
                if '"interproscan-version":' in line:
                    version = line.split(":")[1]
                    version = version.strip().replace(",", '').replace('"','')
                    return version
                line_pos += 1

    inteproscan_version = peek_version()

    with open(interpro_out_json) as _in:

        def iterate_protein_seq_id_and_json_items():
            for result_unit in ijson.items(_in, 'results.item'):

                match_count = len(result_unit["matches"])

                if match_count == 0:
                    continue

                protein_seq_id = result_unit["xref"][0]["id"]
                if ";" in protein_seq_id:
                    protein_seq_id = protein_seq_id.split(";")[0]
                protein_seq_id = int(protein_seq_id)

                del result_unit["xref"]
                del result_unit["sequence"]
                del result_unit["md5"]

                class DecimalEncoder(json.JSONEncoder):
                    def default(self, o):
                        if isinstance(o, decimal.Decimal):
                            return str(o)
                j = json.dumps(result_unit, separators=(',', ':'), cls=DecimalEncoder)

                yield protein_seq_id, match_count, j

        with open(indexable_interpro_out_json, "w") as _json_out:
            with open(protein_to_offsets_tsv, "w") as _tsv:

                bracket = "{"
                header = f'{bracket}"interproscan-version": "{inteproscan_version}","results": [\n'
                offset_start = len(header)
                _json_out.write(header)

                for protein_seq_id, match_count, json_line in iterate_protein_seq_id_and_json_items():

                    _json_out.write(f"{json_line},\n")

                    offset_end = offset_start + len(json_line)

                    _tsv.write('\t'.join([
                        str(s) for s in
                        [protein_seq_id, match_count, offset_start, offset_end]
                    ]))
                    _tsv.write("\n")

                    offset_start = offset_end + 2

                _json_out.write("]}")

"""    
{
 "interproscan-version": "5.26-65.0",
"results": [{
  "sequence" : "MSKIGKSIRLERIIDRKTRKTVIVPMDHGLTVGPIPGLIDLAAAVDKVAEGGANAVLGHMGLPLYGHRGYGKDVGLIIHLSASTSLGPDANHKVLVTRVEDAIRVGADGVSIHVNVGAEDEAEMLRDLGMVARRCDLWGMPLLAMMYPRGAKVRSEHSVEYVKHAARVGAELGVDIVKTNYTGSPETFREVVRGCPAPVVIAGGPKMDTEADLLQMVYDAMQAGAAGISIGRNIFQAENPTLLTRKLSKIVHEGYTPEEAARLKL",
  "md5" : "88d47cc807fe8e977130b0cc93e0bd61",
  "matches" : [ {
    "signature" : {
      "accession" : "PIRSF038992",
      "name" : "Aldolase_Ia",
      "description" : null,
      "type" : null,
      "signatureLibraryRelease" : {
        "library" : "PIRSF",
        "version" : "3.01"
      },
      "models" : {
        "PIRSF038992" : {
          "accession" : "PIRSF038992",
          "name" : "Aldolase_Ia",
          "description" : null,
          "key" : "PIRSF038992"
        }
      },
      "entry" : {
        "accession" : "IPR002915",
        "name" : "DeoC/FbaB/lacD_aldolase",
        "description" : "DeoC/FbaB/ lacD aldolase",
        "type" : "FAMILY",
        "goXRefs" : [ {
          "identifier" : "GO:0016829",
          "name" : "lyase activity",
          "databaseName" : "GO",
          "category" : "MOLECULAR_FUNCTION"
        } ],
        "pathwayXRefs" : [ {
          "identifier" : "R-HSA-71336",
          "name" : "Pentose phosphate pathway (hexose monophosphate shunt)",
          "databaseName" : "Reactome"
        }, {
          "identifier" : "R-HSA-6798695",
          "name" : "Neutrophil degranulation",
          "databaseName" : "Reactome"
        } ]
      }
    },
    "locations" : [ {
      "start" : 1,
      "end" : 265,
      "hmmStart" : 2,
      "hmmEnd" : 262,
      "hmmBounds" : "INCOMPLETE",
      "evalue" : 3.3E-94,
      "score" : 302.6,
      "envelopeStart" : 1,
      "envelopeEnd" : 265
    } ],
    "evalue" : 3.0E-94,
    "score" : 302.7
  }, {
  
    """

@DryPipe.python_call()
def migrate_results_to_sqlite_db(__pipeline_instance_dir, all_protein_to_offsets_tsv, domains_db):

    with TimeLogger("build domains db") as tl:
        with SqliteHelper(domains_db, delete_if_exists=True) as db:

            db.invoke_script(
                os.path.join(os.path.dirname(__file__), "dp-schema.sql")
            )

            def parse_block_number_from_file_path(protein_to_offsets_tsv):
                # ./output/dp_interpro.all-{block_number}/indexable_interpro_out.json
                producing_task_key = os.path.basename(os.path.dirname(protein_to_offsets_tsv))
                # dp_interpro.all-{block_number}
                ending = producing_task_key.split(".")[1]
                # all-{block_number}
                return int(ending.split("-")[1])

            def to_insert():
                for protein_to_offsets_tsv in glob.glob(
                    os.path.join(__pipeline_instance_dir, "output", all_protein_to_offsets_tsv)
                ):

                    print(f"will digest {protein_to_offsets_tsv}")
                    block_number = parse_block_number_from_file_path(protein_to_offsets_tsv)

                    with open(protein_to_offsets_tsv) as _tsv:
                        for line in _tsv:
                            line = line.strip()
                            if line == "":
                                continue

                            row = line.split("\t")
                            if len(row) != 4:
                                raise Exception(f"expected 4 cols, got {len(row)} in {protein_to_offsets_tsv}")
                            protein_seq_id, match_count, offset_start, offset_end = [
                                int(s) for s in row
                            ]
                            yield protein_seq_id, match_count, block_number, offset_start, offset_end

            for batch in batch_iterator(to_insert(), 10000):
                db.executemany(
                    """insert into domains 
                         (protein_seq_id, match_count, block_number, offset_start, offset_end) 
                       values (?, ?, ?, ?, ?)
                    """,
                    batch
                )
                tl.log_once_every("batch inserted", 1000)

            with TimeLogger("vacuum") as _:
                db.reopen()
                db.vacuum()


def decomp(db):
    con = sqlite3.connect(db)

    for i in [57222, 57225, 57226]:
        (j,) = con.execute("select json from domains where protein_seq_id = ?", (i,)).fetchone()
        j = json.dumps(json.loads(unzip_string_from_base64(j)), indent=2)
        print(j)

    pass

def get_file_block(fpath, start, end):
    with open(fpath, 'r+b') as f:
        mm = mmap(f.fileno(), 0)
        return mm[start:end]


def test():
    def f():
        yield "/home/maxou/dev/site-altorf/altorf/interpro_out.json"
    migrate_results_to_sqlite_db.func(f, "/home/maxou/dev/site-altorf/altorf/interpro.db")
    decomp("/home/maxou/dev/site-altorf/altorf/interpro.db")

"""
834271	9	50	87890
828699	10	87892	101319
831973	0	101321	101335
847035	3	101337	423260
828156	0	423262	423276
841387	0	423278	423292
827285	0	423294	423308
"""

if __name__ == '__main__':
    p = "/nfs3_ib/ip32-ib/openprot-pipelines"
    j = get_file_block(
        f"{p}/dp/output/dp_interpro.all-1/indexable_interpro_out.json",
        101337, 423260
    )

    print(json.dumps(json.loads(j), indent=4))