#!/usr/bin/env python3

"""
Wrapper script for get_dmo_params.
"""

import argparse
import pandas as pd

from dmo_search_utils import get_dmo_params
from dmo_utils import (
    get_mapped_mods,
    get_custom_params,
)


def main():
    parser = argparse.ArgumentParser(
        description="Generate DMO MSFragger params file."
    )

    parser.add_argument(
        "--fp-workflow-file",
        required=True,
        help="FragPipe workflow file."
    )

    parser.add_argument(
        "--msfrg-params-file",
        required=True,
        help="MSFragger params template file."
    )

    parser.add_argument(
        "--unimod-table",
        default=None,
        help="Customized UniMod table TSV."
    )

    parser.add_argument(
        "--msfrg-dmo-params-file",
        required=True,
        help="Output DMO MSFragger params file."
    )

    parser.add_argument(
        "--target-fasta-decoy",
        required=True,
        help="Fasta path"
    )

    parser.add_argument(
        "--openprot-params-map-file",
        required=True,
        help="OpenProt params mapping YAML."
    )

    parser.add_argument(
        "--msfrg-threads",
        required=True,
        help="Fasta"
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

    args = parser.parse_args()

    # Load sample sheet
    SAMPLES_DF = pd.read_csv(args.sample_sheet, sep="\t")

    # Load custom params dict
    custom_params = {"database_name" : args.target_fasta_decoy, #WD + "/data/database/decoy_" + get_specie_name(SAMPLES_DF, wildcards.dataset) + ".fasta",
                    "num_threads" : args.msfrg_threads,
                    "output_format" : "pepXML",
                    "decoy_prefix" : "_REVERSED",
                     "fixmods_list" : get_mapped_mods(args.dataset, args.sample, "fixmods_list", SAMPLES_DF, args.mod_samp_unimod_map),
                    "variable_mods_list" : get_mapped_mods(args.dataset, args.sample, "variable_mods_list", SAMPLES_DF, args.mod_samp_unimod_map),
                    "ms_type" : get_custom_params(SAMPLES_DF, args.dataset, args.sample, "ms_type"),
                    "enzyme_list" : "no_cut" # always no cut as databases are already digested #normalized_enzyme_list(get_custom_params(SAMPLES_DF, args.dataset, args.sample, "enzyme_list"))
                    }

    get_dmo_params(
        fp_workflow_file=args.fp_workflow_file,
        msfrg_params_file=args.msfrg_params_file,
        msfrg_dmo_params_file=args.msfrg_dmo_params_file,
        custom_params=custom_params,
        openprot_params_map_file=args.openprot_params_map_file,
        unimod_table=args.unimod_table
    )


if __name__ == "__main__":
    main()