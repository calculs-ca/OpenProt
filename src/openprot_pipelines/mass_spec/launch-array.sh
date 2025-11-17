#!/bin/bash

__pid=/home/maxl/projects/def-xroucou/maxl/ms-$MS_BATCH
ARRAY_N=3

JOB_NAME="ms-$MS_BATCH-$ARRAY_N"

logz=$__pid/array-$ARRAY_N/out-%A_%a.log

sbatch \
    --array=1-1 \
    --time="$MS_HOURS:00:00" --mem=${MS_MEM}G --cpus-per-task=$MS_CPUS \
    --account=$SLURM_ACCOUNT \
    --job-name=$JOB_NAME \
    --export=ARRAY_N=$ARRAY_N,__pid=$__pid \
    --output=$logz \
    --error=$logz \
    --signal=B:USR1@50 \
    /home/maxl/projects/def-xroucou/maxl/altorf/python-lib/openprot_pipeline/mass_spec/array_script.sh
