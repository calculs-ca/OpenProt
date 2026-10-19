#!/usr/bin/env bash

export GENOMES_FOLDER=/home/maxl/dev/OpenProt/env-laptop-dev/genomes
# need to run autossh -N -L 7771:altprotdb02:5435 maxl@206.167.180.102
export SQLALCHEMY_DATABASE_URI=postgresql://saltorf:saltorf@127.0.0.1:7771/annotations

export OPENPROT_PIPELINES_HOME=/home/maxl/dev/altorf/env-laptop-dev/pipelines-dir

. ../venv/bin/activate
