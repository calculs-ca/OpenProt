#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PYTHONPATH=$SCRIPT_DIR/OpenProt/src:$SCRIPT_DIR/DryPipe


# MS2PIP_MODELS_DIR is the model folder,
# ms2rescore must run with export HOME=$LOCAL_DATA (the parent dir of .ms2pip)
# in order for it to find the models

# apptainer exec mspipe4.sif bash -c "cat \$APPTAINER_ENVIRONMENT" 

# SET ME :
# export MS_CONTAINER=$SCRIPT_DIR/mspipe6.sif
# export CLUSTER_NAME=


: "${MS_CONTAINER:?Error: MS_CONTAINER must be set}"
: "${CLUSTER_NAME:?Error: CLUSTER_NAME must be set}"

if [ ! -f "$MS_CONTAINER" ]; then
    echo "container file doesn't exist: $MS_CONTAINER"
fi                     



export APPTAINER_BIND="/scratch/maxl/openprot-v3,/cvmfs"

export LOCAL_DATA="/ms2-data"
export LOCAL_UNIMOD_TABLE="/ms2-data/unimod_tables.xml.gz"
export MS2PIP_MODELS_DIR="/ms2-data/.ms2pip"
export COMPOMICS_HOME="/ms2-data/compomics-tools"
export MPLCONFIGDIR="/ms2-data/.mplconf"
export MSFRAGGER_HOME="/ms2-data/msfragger"

function drypipe {
  python3 -m dry_pipe.cli "$@"
}

function opcli {
  python3 -m  openprot_pipelines.mass_spec.cli "$@"
}
