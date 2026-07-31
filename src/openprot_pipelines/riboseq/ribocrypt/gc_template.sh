#!/bin/bash

#SBATCH --time=1:00:00
#SBATCH --account=def-marie87
#SBATCH --mem=80G
#SBATCH --nodes=1
#SBATCH --cpus-per-task=8
#SBATCH --array=1-20

Rscript rna_coverage.r \
  OFST \
  OUTPATHall_gene_coords.tsv \
  ${SLURM_ARRAY_TASK_ID} \
  ${SLURM_ARRAY_TASK_COUNT} \
  OUTPATHresults/genes_count_

