#!/bin/bash

set -ex

b_ann_oml_file=$(basename $ann_oml_file)
ann_name=${b_ann_oml_file%.oml}

b_rrna_oml_file=$(basename $rrna_oml_file)
rrna_name=${b_rrna_oml_file%.oml}

tmp=$__scratch_dir
out=$__task_output_dir


# gen cit list from db
export cit_out_paths=$__pipeline_instance_dir/output/$cit_paths/*.cit

echo "running $study_acc"
echo "output path is $out"
echo "annotation ref is $ann_name"
echo "## Number of threads: $nthreads"
echo "## Memory: $mem"

# to prevent starting of multiple download bacause of simultanneneous ls
sleep $[ ( $RANDOM % 30 ) + 1 ]s

echo "copying cit with throttling"
## throttling local scratch copy!!
mkdir -p $__pipeline_instance_dir/.throttle

l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.price.start.*.txt 2> /dev/null | wc -l )
while [ "$l_nbr" -ge 5 ]
do
  echo "${sample}: compute node copy reached max of 5 parralel copy, will wait 15 sec..."
  sleep 15
  l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.price.start.*.txt 2> /dev/null | wc -l )
done

# add to throttle list
touch ${__pipeline_instance_dir}/.throttle/throttle.price.start.${ann_name}.${study_acc}.txt

mkdir $tmp/cit
TMP_CIT_LIST=""
for cit in $cit_out_paths
do

  if [ ! -f "$cit" ]; then
    echo "$cit doesnt exists. "
    exit 1
  fi

  rsync -ah --progress $cit $tmp/cit/
  rsync -ah --progress ${cit}.metadata.json $tmp/cit/
  b=$(basename -- $cit)
  TMP_CIT_LIST="$tmp/cit/${b} $TMP_CIT_LIST"
done

echo "copying oml files to $__task_output_dir/.gedi/genomic"
mkdir -p $__task_output_dir/.gedi/genomic
cp ${ann_oml_file} $__task_output_dir/.gedi/genomic
cp ${rrna_oml_file} $__task_output_dir/.gedi/genomic

# remove from throttle list
rm ${__pipeline_instance_dir}/.throttle/throttle.price.start.${ann_name}.${study_acc}.txt

#echo "Will generate $tmp/${study_acc}.cit.metadata.json"
#perl $__pipeline_code_dir/python-lib/openprot_pipeline/riboseq/price_combine_metadata.pl $TMP_CIT_LIST > $tmp/${study_acc}.cit.metadata.json

export cit_nbr=$(ls $cit_out_paths | wc -l)
if [ $cit_nbr -gt 1 ]; then
    echo "Will merge cit..."
    java -Xmx${mem}g -Xms4g \
    -Djava.io.tmpdir=$tmp \
    -Duser.home=$__task_output_dir \
    -cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.MergeCIT \
    -p $tmp/${study_acc}.cit $TMP_CIT_LIST

#    gedi -t $tmp \
#    -e MergeCIT \
#    -p $tmp/${study_acc}.cit $TMP_CIT_LIST
else
    echo "Only 1 cit file. No merge necessary."
    cp $TMP_CIT_LIST $tmp/${study_acc}.cit
fi

echo "resolving ambiguities"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.ResolveAmbiguities \
-r $tmp/${study_acc}.cit \
-s $tmp/${study_acc}.rescue.csv \
-o $tmp/${study_acc}.cit \
-g $rrna_name $ann_name -D

#gedi -t $tmp \
#-e ResolveAmbiguities \
#-r $tmp/${study_acc}.cit \
#-s $tmp/${study_acc}.rescue.csv \
#-o $tmp/${study_acc}.cit \
#-g $rrna_name $ann_name -D

echo "running stats"
export PATH=/nfs3_ib/ip32-ib/home/xroucou_group/apps/R:$PATH
mkdir $tmp/report/
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.Stats \
-nthreads $nthreads \
-prefix $tmp/report/${study_acc}. \
-g $rrna_name $ann_name $tmp/${study_acc}.cit

#gedi -t $tmp \
#-e Stats \
#-nthreads $nthreads \
#-prefix $tmp/report/${study_acc}. \
#-g $rrna_name $ann_name $tmp/${study_acc}.cit

echo "running count stats"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.Stats \
-nthreads $nthreads \
-prefix $tmp/report/${study_acc}. \
-g $rrna_name $ann_name \
-count $tmp/${study_acc}.cit

#gedi -t $tmp \
#-e Stats \
#-nthreads $nthreads \
#-prefix $tmp/report/${study_acc}. \
#-g $rrna_name $ann_name \
#-count $tmp/${study_acc}.cit

echo "running price fdr 1%"
mkdir $tmp/price_fdr_1per/
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.Price \
-nthreads $nthreads \
-reads $tmp/${study_acc}.cit \
-genomic $ann_name $rrna_name \
-prefix $tmp/price_fdr_1per/${study_acc} \
-plot -percond -D -fdr 0.01

#gedi -t $tmp \
#-e Price \
#-nthreads $nthreads \
#-reads $tmp/${study_acc}.cit \
#-genomic $ann_name $rrna_name \
#-prefix $tmp/price_fdr_1per/${study_acc} \
#-plot -percond -D -fdr 0.01

echo "output fdr 1% orfs to $tmp/temp_1"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.ViewCIT \
$tmp/price_fdr_1per/${study_acc}.orfs.cit | awk '{print $2}' > $tmp/temp_1

#gedi -t $tmp \
#-e ViewCIT $tmp/price_fdr_1per/${study_acc}.orfs.cit | awk '{print $2}' > $tmp/temp_1

echo "gen temp type file $tmp/temp_2"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.ViewCIT \
-name 'd.getType()' $tmp/price_fdr_1per/${study_acc}.orfs.cit | awk '{print $2}' > $tmp/temp_2

#gedi -t $tmp \
#-e ViewCIT -name 'd.getType()' $tmp/price_fdr_1per/${study_acc}.orfs.cit | awk '{print $2}' > $tmp/temp_2

echo "gen temp transcript file $tmp/temp_3"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.ViewCIT \
-name 'd.getTranscript()' $tmp/price_fdr_1per/${study_acc}.orfs.cit | awk '{print $2}' > $tmp/temp_3

#gedi -t $tmp \
#-e ViewCIT -name 'd.getTranscript()' $tmp/price_fdr_1per/${study_acc}.orfs.cit | awk '{print $2}' > $tmp/temp_3

echo "combine temp files to $tmp/cit_orf_id_list"
paste $tmp/temp_1 $tmp/temp_2 $tmp/temp_3 | awk '{print $3"_"$2"_"$1}' | sed 's/id=//' > $tmp/cit_orf_id_list

# add empty line to end of file
echo "" >> $tmp/cit_orf_id_list

#module add python/2.7.14
cd $tmp/price_fdr_1per/
#cp $tmp/cit_orf_id_list $__task_output_dir/
#cp $tmp/price_fdr_1per/${study_acc}.orfs.tsv $__task_output_dir/
python3 $__pipeline_code_dir/python-lib/openprot_pipeline/riboseq/get_FDR_ORF.py $tmp/cit_orf_id_list $tmp/price_fdr_1per/${study_acc}.orfs.tsv

cd $tmp/

echo "copying results with throttling"
l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.price.end.*.txt 2> /dev/null | wc -l )
while [ "$l_nbr" -ge 5 ]
do
  echo "${sample}: compute node copy reached max of 5 parralel copy, will wait 15 sec..."
  sleep 15
  l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.price.end.*.txt 2> /dev/null | wc -l )
done

# add to throttle list
touch ${__pipeline_instance_dir}/.throttle/throttle.price.end.${ann_name}.${study_acc}.txt

cp $tmp/${study_acc}.cit $study_cit
#cp $tmp/${study_acc}.cit.metadata.json $study_metadata_json
cp -fr $tmp/price_fdr_1per $price_fdr_1per
cp -fr $tmp/report $report
cp $tmp/${study_acc}.rescue.csv $rescue_csv

# remove from throttle list
rm ${__pipeline_instance_dir}/.throttle/throttle.price.end.${ann_name}.${study_acc}.txt

echo "done price pipeline"
