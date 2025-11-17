

const altorfDNASeqenceFuncDef = `
CREATE or replace FUNCTION altorf_dna_seqence(
  sequences_path text, contig_accession text, strand int, segments json, apply_bioperl_fix boolean
) RETURNS text
AS '
from pyfaidx import Fasta
import os
import json

lsegments = json.loads(segments)

def match_record(name):
    if name.startswith("gi"):
        # ici on s''attend a ce format :
        # gi|330443543|ref|NC_001138.5|	270161	3518961	70	71

        parts = name.split("|")
        i = parts.index("gi")
        assert i != -1
        k = parts[3]
        return k

    # ici on s''attend a ce format :
    # 10	133797422	58	60	61

    parts = name.split(" ")
    k = parts[0]
    return k


genome_dir = os.path.abspath(os.path.join("/genomic-data/genomes", sequences_path))
complete_gennome_file_name = os.path.abspath(os.path.join(genome_dir, "complete-genome.fa"))
faidx_for_assembly = Fasta(complete_gennome_file_name, key_function=match_record,rebuild=False)
record = faidx_for_assembly[contig_accession]

def extract():
    for start, end in lsegments:

        if start is None or end is None:
          plpy.error("altorf_dna_seqence given a segment with null coordinate")

        # HACK POUR COMPATIBILITE AVEC BIOPERL:
        if apply_bioperl_fix:
          end = end + 1

        s = record[start:end]
        if strand == -1:
            yield s.reverse.complement.seq
        else:
            yield s.seq

res = "".join(extract())

if len(res) == 0:
    return None

return res
'
LANGUAGE plpython3u;

`;


const altorfDNASeqenceHashFuncDef = `
CREATE or replace FUNCTION altorf_dna_seqence_hash(
  sequences_path text, contig_accession text, strand int, segments json, apply_bioperl_fix boolean, prev_val text
) RETURNS text
AS '

if prev_val is not None:
  return prev_val

from pyfaidx import Fasta
import os
import json
import hashlib

lsegments = json.loads(segments)

def match_record(name):
    if name.startswith("gi"):
        # ici on s''attend a ce format :
        # gi|330443543|ref|NC_001138.5|	270161	3518961	70	71

        parts = name.split("|")
        i = parts.index("gi")
        assert i != -1
        k = parts[3]
        return k

    # ici on s''attend a ce format :
    # 10	133797422	58	60	61

    parts = name.split(" ")
    k = parts[0]
    return k


genome_dir = os.path.abspath(os.path.join("/genomic-data/genomes", sequences_path))
complete_gennome_file_name = os.path.abspath(os.path.join(genome_dir, "complete-genome.fa"))
faidx_for_assembly = Fasta(complete_gennome_file_name, key_function=match_record,rebuild=False)
record = faidx_for_assembly[contig_accession]

def extract():

    sha256 = hashlib.sha256()

    for start, end in lsegments:

        if start is None or end is None:
          plpy.error("altorf_dna_seqence given a segment with null coordinate")

        # HACK POUR COMPATIBILITE AVEC BIOPERL:
        if apply_bioperl_fix:
          end = end + 1

        s = record[start:end]
        if strand == -1:
            sha256.update(s.reverse.complement.seq.encode("utf-8"))
        else:
            sha256.update(s.seq.encode("utf-8"))

    return sha256.hexdigest()

res = extract()

if len(res) == 0:
    return None

return res
'
LANGUAGE plpython3u;
`;