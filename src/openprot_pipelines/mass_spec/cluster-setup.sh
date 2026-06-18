#!/bin/bash


git clone git@github.com:calculs-ca/OpenProt.git 

cp ./OpenProt/src/openprot_pipelines/mass_spec/cluster-env.sh ./env.sh
cp ./OpenProt/src/openprot_pipelines/mass_spec/report.sh .

git clone git@github.com:calculs-ca/DryPipe.git

mkdir -p ./ms

echo "scp ip40.ccs.usherbrooke.ca:/project/def-xroucou/openprot-v3/mspipe6.sif ."
