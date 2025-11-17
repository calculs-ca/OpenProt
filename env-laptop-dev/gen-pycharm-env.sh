#!/usr/bin/env bash

. ../env.sh

if [ "$#" -gt 0 ]; then
  env_script="$1.env"
  echo "will generate env script $env_script"
else
  env_script=".env"
fi

echo -e "#############################" > $env_script
echo -e "#  WARNING: generated file " >> $env_script
echo -e "#############################\n" >> $env_script

echo -e "SQLALCHEMY_DATABASE_URI=$SQLALCHEMY_DATABASE_URI\n" >> $env_script
echo -e "GENOMES_FOLDER=$GENOMES_FOLDER\n" >> $env_script
echo -e "PYTHONPATH=$PYTHONPATH\n" >> $env_script

if [ "$#" -gt 0 ]; then
  echo -e "DRYPIPE_PIPELINE_GENERATOR=openprot_pipeline.pipeline:$1\n" >> $env_script
  echo -e  "DRYPIPE_PIPELINE_INSTANCE_DIR=$OPENPROT_PIPELINES_HOME/$1\n" >> $env_script
fi
