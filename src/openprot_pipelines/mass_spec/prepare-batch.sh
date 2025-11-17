#!/bin/bash

#. select-pipeline-ms-b.sh

set -x

export WORK_DIR=/scratch/maxl
export CODE_DIR=/home/maxl/altorf

#unzip ms-template.zip
mv ms-template $WORK_DIR/ms-$b
mkdir $WORK_DIR/ms-$b/mgf-$MS_BATCH


python3 $CODE_DIR/python-lib/openprot_pipeline/mass_spec/gen_mgf_list_for_rsync.py mgf




