#!/usr/bin/env python3

"""
Customize UniMod minimal information table using mapped modifications.
"""

import pandas as pd
import argparse

from dmo_utils import (
    parce_yaml,
    get_mapped_mods,
)

from unimod_utils import customize_unimod_table


def main():
    parser = argparse.ArgumentParser(
        description="Customize UniMod minimal info table."
    )
    
    parser.add_argument(
        "--sample-sheet",
        default=None,
        help='OpenProt sample sheet tsv'
    )

    parser.add_argument(
        "--dataset",
        required=True,
        help="Dataset wildcard value."
    )

    parser.add_argument(
        "--sample",
        required=True,
        help="Sample wildcard value."
    )

    parser.add_argument(
        "--mod-samp-unimod-map",
        default=None,
        help='yaml with sample sheets modifications mapped to unimod names'
    )

    parser.add_argument(
        "--unimod-mininfo",
        required=True,
        help="Input UniMod minimal info TSV."
    )

    parser.add_argument(
        "--output",
        required=True,
        help="Output customized UniMod TSV."
    )

    parser.add_argument(
        "--unimod-exclude",
        default=None,
        help='yaml with substrings and mass e.g. {"full_name":["TMT"], "monoisotopic_mass":[]}'
    )

    args = parser.parse_args()

    # Load sample sheet
    SAMPLES_DF = pd.read_csv(args.sample_sheet, sep="\t")

    # Parse default excluded UniMods
    unimod_exclude = parce_yaml(args.unimod_exclude)

    # Collect mapped modifications
    unimod_include = (
        get_mapped_mods(args.dataset, args.sample, "fixmods_list", SAMPLES_DF, args.mod_samp_unimod_map)
        + get_mapped_mods(args.dataset, args.sample, "variable_mods_list", SAMPLES_DF, args.mod_samp_unimod_map)
    )

    # Customize UniMod table
    customize_unimod_table(
        unimod_mininfo=args.unimod_mininfo,
        unimod_exclude=unimod_exclude,
        unimod_include=unimod_include,
        output_path=args.output
    )


if __name__ == "__main__":
    main()