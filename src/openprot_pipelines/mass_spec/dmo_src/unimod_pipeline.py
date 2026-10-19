#!/usr/bin/env python3

"""
Create UniMod modificationFactory (starting from old scheme) and full table.
"""

from pathlib import Path
import argparse

#from workflow.scripts.
from unimod_utils import (
    build_unimod_ptm_factory,
    build_unimod_mininfo_table,
    update_ptmfactory_pipeline,
    parce_yaml,
)


def parse_bool(value):
    if isinstance(value, bool):
        return value

    value = value.lower()

    if value in {"true", "1", "yes", "y"}:
        return True
    if value in {"false", "0", "no", "n"}:
        return False

    raise argparse.ArgumentTypeError(f"Invalid boolean value: {value}")


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Create UniMod modificationFactory from old ptmFactory "
            "and generate UniMod minimal info table."
        )
    )

    # Inputs
    parser.add_argument(
        "--ptmfactory-template",
        required=True,
        help="Path to old ptmFactory template JSON."
    )

    # Outputs
    parser.add_argument(
        "--unimod-factory",
        required=True,
        help="Output path for updated modificationFactory JSON."
    )

    parser.add_argument(
        "--unimod-table",
        required=True,
        help="Output path for unimod minimal info TSV."
    )

    # Optional params
    parser.add_argument(
        "--user-mods",
        default=None,
        help="Optional user modifications JSON."
    )

    parser.add_argument(
        "--old-overwrite-unimod",
        type=parse_bool,
        default=False,
        help="Whether old mods overwrite UniMod entries."
    )

    args = parser.parse_args()

    # Correct ptmFactory structure from old version to latest.
    update_ptmfactory_pipeline(
        ptmfactory_old_path=args.ptmfactory_template,
        ptmfactory_new_path=args.unimod_factory
    )

    # Convert unimod modifications info into ptmFactory,
    # add PeptideShaker modifications defined in transformed old ptmFactory.
    # Optionally, add more modifications with user_mods json
    # (same structure as modificationMap passed to PeptideShaker).
    # As ptmFactory is used for PTM interpretation and not search,
    # it is okay to include full unimod and not only.
    build_unimod_ptm_factory(
        old_mods= None, #args.unimod_factory,
        user_mods=args.user_mods,
        old_overwrite_unimod=args.old_overwrite_unimod,
        unimodFactory=args.unimod_factory
    )

    # Convert full unimod into table with minimal information per modification.
    build_unimod_mininfo_table(
        output_path=args.unimod_table,
    )


if __name__ == "__main__":
    main()