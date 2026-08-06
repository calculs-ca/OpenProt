#!/bin/bash

#SBATCH --time=80:00:00
#SBATCH --account=def-marie87
#SBATCH --mem=50G
#SBATCH --cpus-per-task=1
#SBATCH --array=1-CHUNK
#SBATCH --output=slurm-%A_%a.out
#SBATCH --error=slurm-%A_%a.err

module load mlflow

cp -r /project/def-marie87/felix6/RiboNN/RiboNN/* $SLURM_TMPDIR/
cp -r OUTPATHinputs/tt_input${SLURM_ARRAY_TASK_ID}.txt $SLURM_TMPDIR/data/prediction_input1.txt

cd $SLURM_TMPDIR/

source ~/miniforge3/etc/profile.d/conda.sh
conda activate RiboNN

make COMMAND

cp $SLURM_TMPDIR/results/human/prediction_output.txt OUTPATHresults/prediction_${SLURM_ARRAY_TASK_ID}.txt