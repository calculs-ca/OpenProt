#!/bin/bash
. ./env.sh
export MS_MGF_DIR=dummy
export MS_PROT_DBS=dummy
export OP_JAVA_TOOL_OPTIONS=dummy
export SBATCH_OPTIONS=dummy

opcli site-status -g=ms
