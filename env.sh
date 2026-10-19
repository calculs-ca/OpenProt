#!/usr/bin/env bash

SCRIPT_DIR=$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )

export GENOMES_FOLDER=/shared-genomes-folder
export OPENPROT_PIPELINES_HOME=/openprot-pipelines-ssd/v3.0
export SQLALCHEMY_DATABASE_URI=postgresql://saltorf:saltorf@altprotdb02:5435/annotations
export DRYPIPE_HOME=$SCRIPT_DIR/DryPipe

export COMPOMICS_HOME="/ms2-venv"
export MSFRAGGER_HOME=""
export MS2_VENV="/ms2-venv"
export UNIPROT_RELEASE_DATE=2025-10-15
export LOCAL_UNIMOD_TABLE=""

overrides_file="$PWD/env.overrides.sh"

if [ -f "$overrides_file" ]; then
  echo "========================================================="
  echo "==   Will override OpenProt vars with $overrides_file"
  echo "========================================================="
  . $overrides_file
fi

export PYTHONPATH=$SCRIPT_DIR/src:$DRYPIPE_HOME
export APPTAINER_BIND=$GENOMES_FOLDER,$OPENPROT_PIPELINES_HOME

opcli () {
   python3 $SCRIPT_DIR/src/openprot_pipelines/genomic_files_utlis_cli.py "$@";
}

drypipe () {
   python3 $DRYPIPE_HOME/dry_pipe/cli.py "$@";
}

echo "GENOMES_FOLDER: $GENOMES_FOLDER"
echo "DRYPIPE_PIPELINE_GENERATOR: $DRYPIPE_PIPELINE_GENERATOR"
