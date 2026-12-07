"""
Predicts the number of modified peptides MSFragger generates for a params file and a pre-digested fasta
(one peptide per entry, searched with nocleavage), without running MSFragger.

    python3 msfragger_peptide_count.py <frag.params> <prots-*.fasta>
"""
import argparse
import re
from collections import defaultdict
from functools import cache
from itertools import product
from math import factorial, perm

import numpy as np


def parse_params(params_file):
    return dict(
        (k.strip(), v.strip())
        for k, v in (
            re.sub(r"#.*", "", line).split("=", 1)
            for line in open(params_file)
            if "=" in re.sub(r"#.*", "", line)
        )
    )


def count_relevant_params(params):
    """the params that determine the count: two params files with the same value give the same count on a fasta"""
    return ";".join(
        f"{k}={v}"
        for k, v in sorted(params.items())
        if re.match(r"(digest_|max_variable_mods_|variable_mod_\d+$|search_enzyme_name_1$)", k)
    )


def modified_peptide_count(params, fasta):
    """returns (peptides, modified_peptides)"""

    if params.get("search_enzyme_name_1") != "nocleavage":
        raise Exception(f"expected a pre-digested fasta searched with nocleavage, got {params.get('search_enzyme_name_1')}")

    min_len, max_len = (int(params[k]) for k in ["digest_min_length", "digest_max_length"])
    min_mass, max_mass = (float(m) for m in params["digest_mass_range"].split())
    max_mods_per_peptide = int(params["max_variable_mods_per_peptide"])
    max_combinations = int(params["max_variable_mods_combinations"])

    # the mass range applies to the bare residue sum: no water, no fixed or variable mods
    residue_mass = {
        "G": 57.02146, "A": 71.03711, "S": 87.03203, "P": 97.05276, "V": 99.06841, "T": 101.04768,
        "C": 103.00919, "L": 113.08406, "I": 113.08406, "N": 114.04293, "D": 115.02694, "Q": 128.05858,
        "K": 128.09496, "E": 129.04259, "M": 131.04049, "H": 137.05891, "F": 147.06841, "R": 156.10111,
        "Y": 163.06333, "W": 186.07931, "U": 150.95364, "O": 237.14773
    }

    def parse_variable_mod(value):
        mass, sites, max_count = value.split()[:3]
        residues, n_any, c_any, n_res, c_res = set(), False, False, set(), set()
        i = 0
        while i < len(sites):
            ch = sites[i]
            if ch in "n[c]":
                nxt = sites[i + 1]
                is_n = ch in "n["
                if nxt in "^*":
                    n_any, c_any = (True, c_any) if is_n else (n_any, True)
                else:
                    (n_res if is_n else c_res).add(nxt)
                i += 2
            else:
                residues.add(ch)
                i += 1
        return float(mass), int(max_count), residues, n_any, c_any, n_res, c_res

    mods = [
        parse_variable_mod(v)
        for k, v in sorted(params.items())
        if re.fullmatch(r"variable_mod_\d+", k) and v.split() and float(v.split()[0]) != 0
    ]

    # position kinds: 0 first residue, 1 middle residue, 2 last residue
    # a terminal mod sits on the terminal residue: it excludes any other mod on it
    def applicable_mods(aa, kind):
        for i, (_, _, residues, n_any, c_any, n_res, c_res) in enumerate(mods):
            if aa in residues or (kind == 0 and (n_any or aa in n_res)) or (kind == 2 and (c_any or aa in c_res)):
                yield i

    def site_classes():
        for aa, kind in product(residue_mass, range(3)):
            s = frozenset(applicable_mods(aa, kind))
            if s:
                yield s

    classes = sorted(set(site_classes()), key=sorted)
    class_index = {c: i for i, c in enumerate(classes)}

    def lookup_table(kind):
        t = np.full(256, -1, dtype=np.int16)
        for aa in residue_mass:
            s = frozenset(applicable_mods(aa, kind))
            if s:
                t[ord(aa)] = class_index[s]
        return t

    # msfragger drops peptides with unknown residues (X), and does not distinguish I from L
    def unique_peptides():
        known_residues = re.compile(f"[{''.join(residue_mass)}]+".encode())
        with open(fasta, "rb") as f:
            seqs = (line.strip().replace(b"I", b"L") for line in f if not line.startswith(b">"))
            return np.unique(np.array(
                [s for s in seqs if min_len <= len(s) <= max_len and known_residues.fullmatch(s)],
                dtype=f"S{max_len}"
            ))

    peptides = unique_peptides()
    residues = np.frombuffer(peptides.tobytes(), dtype=np.uint8).reshape(len(peptides), max_len)
    lengths = (residues != 0).sum(axis=1)
    rows = np.arange(len(peptides))

    mass_table = np.zeros(256)
    for aa, m in residue_mass.items():
        mass_table[ord(aa)] = m
    base_mass = mass_table[residues].sum(axis=1)

    position_class = lookup_table(1)[residues]
    position_class[:, 0] = lookup_table(0)[residues[:, 0]]
    position_class[rows, lengths - 1] = lookup_table(2)[residues[rows, lengths - 1]]

    class_counts = np.stack(
        [(position_class == i).sum(axis=1) for i in range(len(classes))] or [np.zeros(len(peptides), dtype=int)],
        axis=1
    )
    signatures, signature_of_peptide = np.unique(class_counts, axis=0, return_inverse=True)
    signature_of_peptide = signature_of_peptide.reshape(-1)

    def is_allowed(mod_counts):
        return sum(mod_counts) <= max_mods_per_peptide and all(c <= m[1] for c, m in zip(mod_counts, mods))

    @cache
    def placements(class_i, n):
        """(mod count vector, number of ways) to put mods of class class_i on n distinct positions"""
        members = sorted(classes[class_i])

        def g():
            for sub in product(*(range(mods[i][1] + 1) for i in members)):
                s = sum(sub)
                if s <= min(n, max_mods_per_peptide):
                    ways = perm(n, s)
                    for c in sub:
                        ways //= factorial(c)
                    vector = [0] * len(mods)
                    for i, c in zip(members, sub):
                        vector[i] = c
                    yield tuple(vector), ways
        return list(g())

    def patterns(signature):
        """modification patterns (unmodified included) of a peptide having signature[i] positions of site class i"""
        ways_per_mod_counts = {tuple([0] * len(mods)): 1}
        for class_i, n in enumerate(signature):
            if n == 0:
                continue
            nxt = defaultdict(int)
            for mod_counts, w in ways_per_mod_counts.items():
                for sub, ways in placements(class_i, int(n)):
                    k = tuple(a + b for a, b in zip(mod_counts, sub))
                    if is_allowed(k):
                        nxt[k] += w * ways
            ways_per_mod_counts = nxt
        return sum(ways_per_mod_counts.values())

    # msfragger stops enumerating a peptide's patterns one past the limit, and adds the unmodified peptide
    def capped(modified_patterns):
        return np.minimum(modified_patterns, max_combinations + 1) + 1

    patterns_per_signature = capped(np.array([patterns(s) - 1 for s in signatures]))

    in_mass_range = (base_mass >= min_mass) & (base_mass <= max_mass)

    return len(peptides), int(patterns_per_signature[signature_of_peptide][in_mass_range].sum())


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("params")
    parser.add_argument("fasta")
    args = parser.parse_args()

    peptides, modified_peptides = modified_peptide_count(parse_params(args.params), args.fasta)

    print(f"peptides\t{peptides}")
    print(f"modified_peptides\t{modified_peptides}")


if __name__ == '__main__':
    main()
