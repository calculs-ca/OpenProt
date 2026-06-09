#!/usr/bin/env python3

import argparse

from fix_term_ptm import process_file
from remove_nondmo_massdiff import clean_nondmo_massdiff_from_mods_info
from filter_xs import filter_pepxml_text


def main():
    parser = argparse.ArgumentParser(
        description="Run pepXML post-processing pipeline."
    )

    parser.add_argument(
        "--pepxml-fixed",
        required=True,
        help="Input pepXML file after spectrumNativeID step for tailoring N/C-term PTM notations to PeptideShaker."
    )
    parser.add_argument(
        "--pepxml-fixed-ptm",
        required=True,
        help="Output pepXML file after N/C-term PTM fixing."
    )
    parser.add_argument(
        "--filtered-pepxml",
        required=True,
        help="Output pepXML file after removing non-DMO massdiff entries from modifications_info feild."
    )
    parser.add_argument(
        "--final-pepxml",
        required=True,
        help="Final filtered pepXML output without identifications with X residue (memory-intensive for PeptideShaker)."
    )
    parser.add_argument(
        "--unimod-table",
        required=True,
        help="mininfo"
    )

    args = parser.parse_args()

    # fix_term_ptm
    process_file(
        args.pepxml_fixed,
        args.pepxml_fixed_ptm,
        args.unimod_table
    )

    clean_nondmo_massdiff_from_mods_info(
        args.pepxml_fixed_ptm,
        args.filtered_pepxml
    )

    filter_pepxml_text(
        args.filtered_pepxml,
        args.final_pepxml
    )


if __name__ == "__main__":
    main()