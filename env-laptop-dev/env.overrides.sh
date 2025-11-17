#!/usr/bin/env bash

export GENOMES_FOLDER=/home/maxl/dev/altorf/env-laptop-dev/genomes-0
# need to run autossh -N -L 7772:altprotdb02:5435 maxl@206.167.180.102
export SQLALCHEMY_DATABASE_URI=postgresql://saltorf:saltorf@127.0.0.1:7772/annotations

export OPENPROT_PIPELINES_HOME=/home/maxl/dev/altorf/env-laptop-dev/pipelines-dir

. ../venv/bin/activate
