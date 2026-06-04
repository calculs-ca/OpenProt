#!/usr/bin/env python3

import argparse
import subprocess
import tempfile
import os
from collections import Counter, defaultdict
import re
import logging
import sys

# from Kiwi https://github.com/Labo-MAB/Kiwi/blob/main/src/kiwi/enzyme.py

cleavage_site = {
    "trypsin-p": r"(?<=[RK](?!P))",
    "trypsin": r"(?<=[RK])",
    "lysc-p": r"(?<=K(?!P))",
    "lysc": r"(?<=K)",
    "lysn": r"(?=K)",
    "argc": r"(?<=R)",
    "aspc": r"(?<=D)",
    "aspn": r"(?=D)",
    "gluc": r"(?<=E)",
    "glun": r"(?=E)",
    "chymotrypsin+": r"(?<=[YWFLM])",
    "chymotrypsin": r"(?<=[YWF])",
    "try-p+chymo": r"(?:(?<=[YWF])|(?<=[RK])(?!P))",
}

def run_command(cmd):
    """Execute bash command and return stdout."""
    result = subprocess.run(
        cmd,
        shell=True,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        executable="/bin/bash",
    )
    return result.stdout.strip()


def read_fasta(fasta_path):
    headers = []
    sequences = []

    header = None
    seq_chunks = []

    with open(fasta_path) as f:
        for line in f:
            line = line.strip()

            if not line:
                continue

            if line.startswith(">"):
                if header is not None:
                    headers.append(header)
                    sequences.append("".join(seq_chunks))

                header = line[1:]
                seq_chunks = []
            else:
                seq_chunks.append(line)

        if header is not None:
            headers.append(header)
            sequences.append("".join(seq_chunks))

    return dict(zip(headers, sequences))


def count_header_patterns(headers, ent_db):
    if ent_db == True:
        groups = {"CE":['CE', False], 
                  "CT":['CT', False], 
                  "CE_REVERSED":['CE', True], 
                  "CT_REVERSED":['CT', True], 
                  "NE":['NE', False], 
                  "NT":['NT', False], 
                  "NE_REVERSED":['NE', True], 
                  "NT_REVERSED":['NT', True]}
    elif ent_db == False:
        groups = {"C":['C', False], 
                  "C_REVERSED":['C', True], 
                  "N":['N', False], 
                  "N_REVERSED":['N', True]}

    counts = {}

    # Individual patterns
    for g, infos in groups.items():
        counts[g] = len([h for h in headers if h.startswith(infos[0]) and h.endswith("_REVERSED")==infos[1]])

    if "CE" in groups:
        if counts["CE"] != counts["CT"]:
            logging.error("Difference canonical target-entrapment")
            sys.exit(1)
        if counts["NE"] != counts["NT"]:
            logging.error("Difference non-canonical target-entrapment")
            sys.exit(1)

    return counts


def expected_decoys(counts):
    n_decoy = sum([c for g, c in counts.items() if '_REVERSED' in g])
    n_no_decoy = sum([c for g, c in counts.items() if '_REVERSED' not in g])
    tot = sum([c for g, c in counts.items()])
    print(f"Recieved: {n_decoy}")
    print(f"Expected: {n_no_decoy}")
    if n_decoy!=n_no_decoy:
        print("Number of decoys is unequal number of target/entrapments.")
        print(f"{('More' if n_decoy>n_no_decoy else 'Less')} decoys than targets/entrapment : {abs(n_decoy-n_no_decoy)}")
        diff_perc = (n_decoy-n_no_decoy)/tot * 100
        print(f"% of difference {diff_perc}")

        if abs(diff_perc) > 0.1:
            logging.error("High Decoy-Target difference")
            sys.exit(1)
        elif abs(diff_perc) > 0:
            logging.warning("Acceptable Decoy-Target difference")



def count_duplicate_headers(headers):
    c = Counter(headers)
    duplicates = {k: v for k, v in c.items() if v > 1}
    return duplicates

def count_duplicate_peptides(peptides):
    """
    Count duplicated peptide sequences.
    """

    peptide_counts = Counter(peptides)

    duplicated = {
        pep: count
        for pep, count in peptide_counts.items()
        if count > 1
    }

    return duplicated

#def count_miscleavages(peptides, enzyme="trypsin"):
#    mc_counter = Counter()
#
#    for pep in peptides:
#        mc = 0
#
#        if enzyme.lower() == "trypsin":
#            # Count internal K/R not followed by P
#            for i in range(len(pep) - 1):
#                aa = pep[i]
#                nxt = pep[i + 1]
#
#                if aa in ["K", "R"] and nxt != "P":
#                    mc += 1
#
#        mc_counter[mc] += 1
#
#    return mc_counter

def count_miscleavages(peptides, enzyme="trypsin", mc_max=5):
    """
    Count internal cleavage sites inside peptides.
    Internal cleavage sites correspond to missed cleavages.
    """

    if enzyme not in cleavage_site:
        raise ValueError(f"Unsupported enzyme: {enzyme}")

    pattern = cleavage_site[enzyme]
    mc_counter = Counter()
    examples_mc_overflow = []

    for pep in peptides:

        # cleavage positions
        cuts = [
            m.end()
            for m in re.finditer(pattern, pep)
        ]

        # terminal cleavage does not count as MC
        internal_cuts = [
            c for c in cuts
            if c != len(pep)
        ]

        mc = len(internal_cuts)

        mc_counter[mc] += 1

        if mc>=mc_max:
            examples_mc_overflow.append(pep)

    return mc_counter, examples_mc_overflow


#def check_enzymatic(peptides, enzyme="trypsin"):
#    non_enzymatic = []
#
#    for pep in peptides:
#        valid = True
#
#        if enzyme.lower() == "trypsin":
#            # Simple heuristic:
#            # peptide should end with K/R unless terminal peptide
#            if pep[-1] not in ["K", "R"]:
#                valid = False
#
#        if not valid:
#            non_enzymatic.append(pep)
#
#    return non_enzymatic

def check_enzymatic(peptides, enzyme="trypsin"):
    """
    Check whether peptide termini obey enzyme cleavage rule.
    """

    if enzyme not in cleavage_site:
        raise ValueError(f"Unsupported enzyme: {enzyme}")

    pattern = cleavage_site[enzyme]

    non_enzymatic = []

    for pep in peptides:

        # valid if cleavage occurs at peptide terminus
        valid_c_term = False
        valid_n_term = False

        # C-terminal cleavage enzymes
        if enzyme in [
            "trypsin-p",
            "trypsin",
            "lysc-p",
            "lysc",
            "argc",
            "aspc",
            "gluc",
            "chymotrypsin+",
            "chymotrypsin",
            "try-p+chymo"
        ]:
            matches = list(re.finditer(pattern, pep))

            for m in matches:
                if m.end() == len(pep):
                    valid_c_term = True
                    break

            valid = valid_c_term

        # N-terminal cleavage enzymes
        elif enzyme in [
            "lysn",
            "aspn",
            "glun",
        ]:

            matches = list(re.finditer(pattern, pep))

            for m in matches:
                if m.start() == 0:
                    valid_n_term = True
                    break

            valid = valid_n_term

        else:
            valid = False

        if not valid:
            non_enzymatic.append(pep)

    return non_enzymatic

def check_peptide_length(
    peptides,
    min_length=7,
    max_length=50
):
    """
    Check peptide lengths against allowed range.
    """

    too_short = []
    too_long = []

    length_counter = Counter()

    for pep in peptides:

        l = len(pep)

        length_counter[l] += 1

        if l < min_length:
            too_short.append(pep)

        if l > max_length:
            too_long.append(pep)

    return length_counter, too_short, too_long

def bash_sequence_count(fasta_path):
    """
    Example bash subprocess usage:
    Count number of FASTA entries using grep.
    """
    cmd = f"grep -c '^>' {fasta_path}"
    return int(run_command(cmd))

def db_type(path):
    if path.endswith('-s0.fasta'):
        return False
    else:
        return True


def main():
    parser = argparse.ArgumentParser(
        description="FASTA peptide QC and statistics"
    )

    parser.add_argument(
        "-i",
        "--input",
        required=True,
        help="Path to peptide FASTA file"
    )

    #parser.add_argument(
    #    "--enzyme",
    #    default="trypsin",
    #    help="Digestion enzyme (default: trypsin)"
    #)

    parser.add_argument(
        "--enzyme",
        default="trypsin",
        choices=cleavage_site.keys(),
        help="Digestion enzyme"
    )

    parser.add_argument(
        "--max-miscleavages",
        type=int,
        default=5,
        help="Maximum MC category to report"
    )

    parser.add_argument(
        "--min-length",
        type=int,
        default=7,
        help="Minimum allowed peptide length"
    )

    parser.add_argument(
        "--max-length",
        type=int,
        default=50,
        help="Maximum allowed peptide length"
    )

    args = parser.parse_args()

    fasta_path = args.input

    ent_db = db_type(fasta_path)

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s")

    print("=== FASTA QC ===")
    print(f"Input FASTA: {fasta_path}")
    print()

    # Example subprocess bash command
    n_entries = bash_sequence_count(fasta_path)

    print(f"Total FASTA entries (bash grep): {n_entries}")
    print()

    fasta = read_fasta(fasta_path)
    headers = list(fasta.keys())
    all_peptides = list(fasta.values())
    
    if ent_db == False:
        real_tgt_pep = [seq for h, seq in fasta.items() if h.endswith('_REVERSED')==False]
    elif ent_db == True:
        real_tgt_pep = [seq for h, seq in fasta.items() if h[1] == 'T' and h.endswith('_REVERSED')==False]

    # Header pattern counts
    print("=== Header pattern counts ===")

    counts = count_header_patterns(headers, ent_db)

    for k, v in counts.items():
        print(f"{k}: {v}")


    print()

    # Expected decoys
    print("=== Decoys number ===")

    expected_decoys(counts)

    print()

    # Duplicate headers
    print("=== Duplicate headers ===")

    duplicates = count_duplicate_headers(headers)

    if duplicates:
        print(f"Duplicated headers: {len(duplicates)}")

        for h, c in duplicates.items():
            print(f"{c}x\t{h}")

        logging.error("Duplicate Header")
        sys.exit(1)
    else:
        print("No duplicated headers found")

    print()

    print("=== Duplicate peptides ===")

    duplicated_peptides = count_duplicate_peptides(all_peptides)

    print(
        f"Number of duplicated peptide sequences: "
        f"{len(duplicated_peptides)}"
    )

    if duplicated_peptides:

        total_duplicate_entries = sum(
            c - 1
            for c in duplicated_peptides.values()
        )

        print(
            f"Total duplicate peptide entries: "
            f"{total_duplicate_entries}"
        )

        print("\nExamples:")

        for pep, count in list(
            sorted(
                duplicated_peptides.items(),
                key=lambda x: x[1],
                reverse=True
            )
        )[:20]:

            print(f"{count}x\t{pep}")
        
        logging.error("Duplicate peptide sequence")
        sys.exit(1)

    print()

    # Miscleavages
    print("=== Miscleavage counts ===")

    #mc_counts = count_miscleavages(peptides, args.enzyme)
    mc_counts , examples_mc_overflow = count_miscleavages(
        real_tgt_pep,
        enzyme=args.enzyme,
        mc_max = args.max_miscleavages
    )

    for mc in range(args.max_miscleavages + 1):
        print(f"{mc} miscleavages: {mc_counts.get(mc, 0)}")

    overflow = sum(
        v for k, v in mc_counts.items()
        if k > args.max_miscleavages
    )

    if overflow:
        print(f">{args.max_miscleavages} miscleavages: {overflow}")
        print("\nExamples:")
        for pep in examples_mc_overflow[:20]:
            print(pep)

        logging.error("Misscleaved peptides")
        sys.exit(1)

    print()

    # Enzymatic validity
    print("=== Enzymatic pattern check ===")

    #non_enzymatic = check_enzymatic(peptides, args.enzyme)
    non_enzymatic = check_enzymatic(
        real_tgt_pep,
        enzyme=args.enzyme
    )

    print(f"Non-enzymatic peptides: {len(non_enzymatic)}")

    if non_enzymatic:
        print("Note, this peptides may be on the terminus of peptides (they are expected to be enzymatic).")
        print("\nExamples:")
        for pep in non_enzymatic[:20]:
            print(pep)

        logging.warning("Non enzymatic peptides (Could be N-term)")

    print()
    
    print("=== Peptide length check ===")

    length_counter, too_short, too_long = check_peptide_length(
        all_peptides,
        min_length=args.min_length,
        max_length=args.max_length
    )

    print(
        f"Peptides shorter than {args.min_length}: "
        f"{len(too_short)}"
    )

    print(
        f"Peptides longer than {args.max_length}: "
        f"{len(too_long)}"
    )


    print("\nLength distribution:")

    for l in sorted(length_counter):
        print(f"{l}\t{length_counter[l]}")

    if too_short:
        print("\nExamples of short peptides:")
        for pep in too_short[:10]:
            print(pep)
        logging.error("Too Short peptides")
        sys.exit(1)

    if too_long:
        print("\nExamples of long peptides:")
        for pep in too_long[:10]:
            print(pep)
        logging.error("Too Long peptides")
        sys.exit(1)

    print()
    logging.error("Test")
    sys.exit(1)


if __name__ == "__main__":
    main()