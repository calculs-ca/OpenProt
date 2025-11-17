#!/bin/bash
set -e

export __is_slurm=True

array_tsv="$__pid/array-$ARRAY_N.txt"

echo "array_tsv=$array_tsv"

sed_arg="${SLURM_ARRAY_TASK_ID}q;d"

echo "sed_arg=$sed_arg"

task_key=$(sed $sed_arg  $array_tsv)

echo "task_key=$task_key"

export __script_location=$__pid/.drypipe/$task_key

echo "__script_location=$__script_location"

$__script_location/task

echo "done with $task_key"