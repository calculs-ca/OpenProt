#!/bin/bash

set -eEx
trap '__error_handing__ $?' ERR

function __error_handing__(){
    local last_status_code=$1;
    rm -f ${__pipeline_instance_dir}/.throttle/throttle.start.${ann_name}.${sample}.txt
    rm -f ${__pipeline_instance_dir}/.throttle/throttle.end.${ann_name}.${sample}.txt
    exit $1
}

#sleep $[ ( $RANDOM % 180 ) + 1 ]s
echo $PWD


# initialisation
ann_oml=$(basename ${ann_oml_file})
ann_genomic_index=$( \
cat ${ann_oml_file} | \
grep -e 'bowtie-genomic' | \
perl -ne '
my($bt) = $_ =~ /info\=\"(.*)\" \/\>/;
print $bt;
'
)

ann_transcript_index=$( \
cat ${ann_oml_file} | \
grep -e 'bowtie-transcriptomic' | \
perl -ne '
my($bt) = $_ =~ /info\=\"(.*)\" \/\>/;
print $bt;
'
)

echo "${rrna_oml_file}"
rrna_oml=$(basename ${rrna_oml_file})
rrna_genomic_index=$( \
cat ${rrna_oml_file} | \
grep -e 'bowtie-genomic' | \
perl -ne '
my($bt) = $_ =~ /info\=\"(.*)\" \/\>/;
print $bt;
'
)

ann_name=${ann_oml%.oml}
rrna_name=${rrna_oml%.oml}

tmp=$__scratch_dir
out=$__task_output_dir

echo "## PRICE sample process parameters:"
echo "## FASTQ path: $fastq"
echo "## Ouptut path: $out"
echo "## Temp folder: $tmp"
echo "## Sample name: $sample"
echo "## Annotation name: $ann_name"
echo "## Annotation genomic bowtie index: $ann_genomic_index"
echo "## Annotation transcriptomic bowtie index: $ann_transcript_index"
echo "## RRNA name: $rrna_name"
echo "## RRNA genomic bowtie index: $rrna_genomic_index"
echo "## Number of threads: $threads"
echo "## Memory: $mem"

mkdir -p $tmp/$sample
cd $tmp/$sample

mkdir $tmp/${sample}/tmp

## throttling local scratch copy!!
mkdir -p $__pipeline_instance_dir/.throttle

# to prevent starting of multiple download bacause of simultanneneous ls
sleep $[ ( $RANDOM % 30 ) + 1 ]s

l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.start.*.txt 2> /dev/null | wc -l )
while [ "$l_nbr" -ge 5 ]
do
  echo "${sample}: compute node copy reached max of 5 parralel copy, will wait 15 sec..."
  sleep 15
  l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.start.*.txt 2> /dev/null | wc -l )
done

# add to throttle list
touch ${__pipeline_instance_dir}/.throttle/throttle.start.${ann_name}.${sample}.txt

echo "copying genome"
mkdir $tmp/${sample}/genome

rsync -ah --progress ${rrna_genomic_index}* $tmp/${sample}/genome/
rsync -ah --progress ${ann_transcript_index}* $tmp/${sample}/genome/
rsync -ah --progress ${ann_genomic_index}* $tmp/${sample}/genome/

echo "copying fastq ${sample}.fastq to $tmp/${sample}/"
rsync -ah --progress ${fastq} $tmp/${sample}/

# remove from throttle list
rm ${__pipeline_instance_dir}/.throttle/throttle.start.${ann_name}.${sample}.txt

tmp_fq="${tmp}/${sample}/$(basename ${fastq})"
tmp_read_report="${tmp}/${sample}/${sample}.reads.tsv"

echo "Counting all reads"
echo -e "Category\tCount" > $tmp_read_report
echo -ne "All\t" >> $tmp_read_report
L=$(wc -l $tmp_fq | cut -f1 -d' ')
leftreads=$((L / 4))
echo $leftreads >> $tmp_read_report

echo "find adaptor sequence using minion"
head -n 4000000 $tmp_fq > ${tmp_fq}.tmp.fastq
minion search-adapter -i ${tmp_fq}.tmp.fastq -show 1 -write-fasta $tmp/${sample}/adapter.fasta

#rm $tmp/${sample}/$sample.head.fastq
ADAPT=`head -n2 $tmp/${sample}/adapter.fasta | tail -n1`

echo "cleaning and filtering reads using reaper"
reaper --nozip --noqc -3p-prefix 1/1/0/0 -swp 1/4/4 -geom no-bc \
-i $tmp_fq -basename $tmp/${sample}/$sample  -3pa $ADAPT

#export PATH=/nfs3_ib/ip29-ib/ip29/jflucier/service/externe/roucou/price/program/R:$PATH
echo "gedi fastqfilter step"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp/${sample}/tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.FastqFilter \
-D -overwrite -min 18 \
-ld $tmp/${sample}/$sample.readlengths.tsv \
$tmp/${sample}/$sample.lane.clean

#gedi \
#-t $tmp/${sample}/tmp \
#-e -Duser.home=$__task_output_dir FastqFilter \
#-D -overwrite -min 18 \
#-ld $tmp/${sample}/$sample.readlengths.tsv \
#$tmp/${sample}/$sample.lane.clean

#rm $tmp/${sample}/$sample.lint
mv $tmp/${sample}/$sample.lane.clean $tmp/${sample}/$sample.lane.clean.fastq

echo "adding trimmed reads stat to report"
echo -ne "Trimmed\t" >> $tmp_read_report
L=`wc -l $tmp/${sample}/$sample.lane.clean.fastq | cut -f1 -d' '`
leftreads=$((L / 4))
echo $leftreads >> $tmp_read_report

echo "aligning using bowtie on rrna"
bt_name=$(basename ${rrna_genomic_index})
bowtie --threads $threads -a -m 100 -v 3 --best --strata --norc --sam \
--un $tmp/${sample}/${sample}_unmapped.fastq \
-x $tmp/${sample}/genome/$bt_name \
$tmp/${sample}/$sample.lane.clean.fastq /dev/null

echo "adding rrna removal stat to report"
mv $tmp/${sample}/${sample}_unmapped.fastq $tmp/${sample}/$sample.lane.clean.fastq
echo -ne "rRNA removal\t" >> $tmp_read_report
L=`wc -l $tmp/${sample}/$sample.lane.clean.fastq | cut -f1 -d' '`
leftreads=$((L / 4))
echo $leftreads >> $tmp_read_report

echo "genomic alignment using bowtie on reference"
bt_name=$(basename ${ann_genomic_index})
bowtie --threads $threads -a -m 100 -v 3 --best --strata --sam \
-x $tmp/${sample}/genome/$bt_name \
$tmp/${sample}/$sample.lane.clean.fastq $tmp/${sample}/${sample}.Genomic.sam

echo "samtool sort on genomic alignment"
samtools_threads=$((threads / 4))
samtools sort -n -@ $samtools_threads -m 1G \
-o $tmp/${sample}/${sample}.Genomic.sort.sam \
-T $tmp/${sample}/sort \
$tmp/${sample}/${sample}.Genomic.sam

echo "adding genomic aligned reads stat to report"
mv $tmp/${sample}/${sample}.Genomic.sort.sam $tmp/${sample}/${sample}.Genomic.sam
unali=$( grep -v @ $tmp/${sample}/${sample}.Genomic.sam | cut -f2 | grep -c "^4$" )
echo -ne "${sample}(Genomic)\t" >> $tmp_read_report
echo $((leftreads-unali)) >> $tmp_read_report

echo "transcriptomic alignment using bowtie on reference"
bt_name=$(basename ${ann_transcript_index})
bowtie --threads $threads -a -m 100 -v 3 --best --strata --norc --sam \
-x $tmp/${sample}/genome/$bt_name \
$tmp/${sample}/$sample.lane.clean.fastq $tmp/${sample}/${sample}.Transcriptomic.sam

echo "samtool sort on transcriptomic alignment"
samtools_threads=$((threads / 4))
samtools sort -n -@ $samtools_threads -m 1G \
-o $tmp/${sample}/${sample}.Transcriptomic.sort.sam \
-T $tmp/${sample}/sort  \
$tmp/${sample}/${sample}.Transcriptomic.sam

mv $tmp/${sample}/${sample}.Transcriptomic.sort.sam $tmp/${sample}/${sample}.Transcriptomic.sam
echo "adding transcriptomic aligned reads stat to report"
unali=$( grep -v @ $tmp/${sample}/${sample}.Transcriptomic.sam | cut -f2 | grep -c "^4$" )
echo -ne "${sample}(Transcriptomic)\t" >> $tmp_read_report
echo $((leftreads-unali)) >> $tmp_read_report

echo "generate $tmp/${sample}/${sample}.prio.csv"
echo -e "File\tGenome\tTranscriptomic\tPriority" > $tmp/${sample}/${sample}.prio.csv
echo -e "${sample}.Genomic.sam\t$ann_name\tfalse\t3" >> $tmp/${sample}/${sample}.prio.csv
echo -e "${sample}.Transcriptomic.sam\t$ann_name\ttrue\t2" >> $tmp/${sample}/${sample}.prio.csv

echo "generate $tmp/${sample}/${sample}.prio.oml"
echo '
<GenomicRegionFeaturePipeline>
  <FeatureMapping id="Transcript Type">
    <AnnotationFeature data="true" >
      <Transcripts g="genomic"/>
      <Field p="transcriptId" />
    </AnnotationFeature>
    <Transcripts g="genomic" to="biotype" />
  </FeatureMapping>
  <FeatureMapping id="Priority" input="Transcript Type"  >
    <ChainMode c="FirstForAny" />
    <ContainsMapping from="rRNA" to="1" />
    <Default to="" />
  </FeatureMapping>
</GenomicRegionFeaturePipeline>
' > $tmp/${sample}/${sample}.prio.oml

#mkdir -p $out/report
echo "gedi mergesam step"
mkdir -p $__task_output_dir/.gedi/genomic
cp ${ann_oml_file} $__task_output_dir/.gedi/genomic
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp/${sample}/tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.MergeSam \
-p -D -genomic $ann_name \
-t $tmp/${sample}/${sample}.prio.csv \
-prio $tmp/${sample}/${sample}.prio.oml \
-chrM -o $tmp/${sample}/${sample}.cit

#gedi -e MergeSam -p -D \
#-genomic $ann_name \
#-t $tmp/${sample}/${sample}.prio.csv \
#-prio $tmp/${sample}/${sample}.prio.oml \
#-chrM -o $tmp/${sample}/${sample}.cit

echo -ne "Merged\t" >> $tmp_read_report

echo "gedi Nashorn step"
java -Xmx${mem}g -Xms4g \
-Djava.io.tmpdir=$tmp/${sample}/tmp \
-Duser.home=$__task_output_dir \
-cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* Nashorn -e "
println(
  EI.wrap(
    DynamicObject.parseJson(
      FileUtils.readAllText(
        new File('${sample}.cit.metadata.json')
      )
    ).getEntry('conditions').asArray()
  ).mapToDouble(
    function(d)
      d.getEntry('total').asDouble()
  ).sum()
)" >> $tmp_read_report


#gedi Nashorn -e "
#println(
#  EI.wrap(
#    DynamicObject.parseJson(
#      FileUtils.readAllText(
#        new File('${sample}.cit.metadata.json')
#      )
#    ).getEntry('conditions').asArray()
#  ).mapToDouble(
#    function(d)
#      d.getEntry('total').asDouble()
#  ).sum()
#)" >> $tmp_read_report


#if [ -f "$tmp/${sample}/${sample}.cit" ]
#then
#   cp $tmp/${sample}/${sample}.cit* $out
#else
#   echo "There were some errors, will copy temp directory to $out"
#   cp -r $tmp/${sample}/* $out
#fi

echo "gen R script"
echo '#!/usr/bin/env Rscript' > $tmp/${sample}/${sample}.reads.R
echo "
suppressMessages(library(ggplot2))
suppressMessages(library(reshape2))
t<-read.delim('${tmp}/${sample}/${sample}.reads.tsv',check.names=F)
t\$Category<-factor(t\$Category,levels=t\$Category)
g<-ggplot(t,aes(Category,Count))+geom_bar(stat=\"identity\")+theme(axis.text.x=element_text(angle=90,hjust=1,vjust=0.5))
ggsave('${tmp}/${sample}/${sample}.reads.png',width=7,height=7)

" >> $tmp/${sample}/${sample}.reads.R

echo "output R plots"
Rscript $tmp/${sample}/${sample}.reads.R

echo '
{
  "plots":[
    {
      "section":"Mapping statistics",
      "id":"mapping'$sample'",
      "title":"'$sample'",
      "description":"How many reads are removed by adapter trimming and rRNA mapping, how many are mapped to which reference and retained overall.",
      "img":"'$sample'.reads.png",
      "script":"'$sample'.reads.R",
      "csv":"'$sample'.reads.tsv"
    }
  ]
}' > ${tmp}/${sample}/${sample}.reads.report.json


echo "copying results to $out with throttling"

l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.end.*.txt 2> /dev/null | wc -l )
while [ "$l_nbr" -ge 50 ]
do
  echo "${sample}: compute node copy reached max of 5 parralel copy, will wait 15 sec..."
  sleep 15
  l_nbr=$(ls ${__pipeline_instance_dir}/.throttle/throttle.end.*.txt 2> /dev/null | wc -l )
done

# add to throttle list
touch ${__pipeline_instance_dir}/.throttle/throttle.end.${ann_name}.${sample}.txt

cp $tmp_read_report $read_report
cp ${tmp}/${sample}/${sample}.reads.png $reads_png
cp ${tmp}/${sample}/${sample}.reads.report.json $reads_json

cp $tmp/${sample}/${sample}.readlengths.png $readlen_png
cp $tmp/${sample}/${sample}.readlengths.report.json $readlen_json
cp $tmp/${sample}/${sample}.readlengths.tsv $readlen_tsv

cp $tmp/${sample}/${sample}.cit $cit_file
cp $tmp/${sample}/${sample}.cit.metadata.json $sample_metadata_json

# cp done remove from list
rm ${__pipeline_instance_dir}/.throttle/throttle.end.${ann_name}.${sample}.txt

echo "done pipeline for $sample"




