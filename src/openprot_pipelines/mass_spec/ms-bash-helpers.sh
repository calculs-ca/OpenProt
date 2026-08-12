#!/bin/bash
set -ex


function prepareSearchGui {
    # works only in mspipe.sif container 
    COMPOMICS_HOME="/ms2-data/compomics-tools"
    compomics_dir_name=compomics-tools
    sgui="SearchGUI-4.3.15"

    export searchgui_jar_path="$__scratch_dir/compomics-tools/$sgui/${sgui}.jar"
    export JAVA_USER_HOME=$__scratch_dir/fake_home

    
    mkdir -p $__scratch_dir/compomics-tools
    mkdir -p $JAVA_USER_HOME

    unset JAVA_TOOL_OPTIONS
    unset _JAVA_OPTIONS

    if [ ! -f "searchgui_jar_path" ]; then       
       cp -R /ms2-data/compomics-tools/$sgui  $__scratch_dir/compomics-tools/
    fi
}

function prepareCompomicsTools {
  sgui="SearchGUI-4.3.15"
  pepshake="PeptideShaker-3.0.11"

  export searchgui_jar_path="$__scratch_dir/$compomics_dir_name/$sgui/${sgui}.jar"
  export peptideshaker_jar_path="$__scratch_dir/$compomics_dir_name/$pepshake/${pepshake}.jar"

  # module add java

  export JAVA_USER_HOME=$__scratch_dir/fake_home
  mkdir -p $JAVA_USER_HOME

  unset JAVA_TOOL_OPTIONS
  unset _JAVA_OPTIONS

  if [ ! -f "searchgui_jar_path" ]; then
      cp -R $COMPOMICS_HOME $__scratch_dir
  fi

  #  -XX:+UseStringDeduplication introduces non determinism, and problems !

  #export JAVA_TOOL_OPTIONS="-Xms128M -Xmx14G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"

  export JAVA_TOOL_OPTIONS=$OP_JAVA_TOOL_OPTIONS
}


function copyFastaAndSpectra {

    export tmp_dir=$__scratch_dir/tmp
    mkdir -p $tmp_dir
    export local_spectra=$tmp_dir/local_spectra.mgf
    export local_search_db=$tmp_dir/db.fasta


    if [ ! -f "$local_spectra" ]; then

        mgf_verdict=""

        if [[ ${IS_DMO:-} == "True" ]]; then
            echo "Will check if MGF needs fixing"
            mgf_verdict=$(python3 $__pipeline_code_dir/dmo_src/mgf.py peek $spectra_file)
        fi

        # write through a .tmp, a task that dies mid write must not leave a truncated
        # local_spectra.mgf behind, the test above would take it for a finished copy
        if [[ $mgf_verdict == "needs-fix" ]]; then
            echo "MGF titles need fixing"
            python3 $__pipeline_code_dir/dmo_src/mgf.py fix $spectra_file $local_spectra.tmp $dataset_name
            mv $local_spectra.tmp $local_spectra
            echo "$local_spectra is a fixed version of $spectra_file" 
        else
            echo "MGF is fine, no need for foxing"
            cp $spectra_file $local_spectra.tmp
            mv $local_spectra.tmp $local_spectra
        fi
    fi

    if [[ ${NO_FASTA_COPY:-} == "True" ]]; then
        return 0
    fi 

    if [ ! -f "$local_search_db" ]; then
        cp $search_db $local_search_db
    fi
    if [ -f "$search_fmi" ]; then
        echo "Will use cached fmi : $search_fmi"
        cp $search_fmi $tmp_dir/db.fmi
    fi
}

function prepareCompomicsToolsDMO {
  pepshake_dir="PeptideShaker-3.0.11-dmo"
  pepshake="PeptideShaker-3.0.11"

  export peptideshaker_jar_path="$__scratch_dir/$compomics_dir_name/$pepshake_dir/${pepshake}.jar"

  # module add java

  export JAVA_USER_HOME=$__scratch_dir/fake_home
  mkdir -p $JAVA_USER_HOME

  unset JAVA_TOOL_OPTIONS
  unset _JAVA_OPTIONS

  if [ ! -f "$peptideshaker_jar_path" ]; then
      cp -R $COMPOMICS_HOME $__scratch_dir
  fi

  #  -XX:+UseStringDeduplication introduces non determinism, and problems !

  export JAVA_TOOL_OPTIONS=$OP_JAVA_TOOL_OPTIONS
}

function copyOriginalPepXML {

    export tmp_dir=$__scratch_dir/tmp
    mkdir -p $tmp_dir

    export local_pepxml=$tmp_dir/local_spectra.pepXML

    if [ ! -f "$local_pepxml" ]; then
        cp $pepxml $local_pepxml
    fi
}

function copyFixedPepXML {

    export tmp_dir=$__scratch_dir/tmp
    mkdir -p $tmp_dir

    export local_pepxml=$tmp_dir/local_spectra_fixed_filtx.pep.xml

    if [ ! -f "$local_pepxml" ]; then
        cp $final_pepxml $local_pepxml
    fi
}

function prepareMsfraggerTools {

  # module add java
  # module load StdEnv/2023
  # module load gcc/12.3
  # module load python/3.11
  # module load scipy-stack/2026a
  
  export msfrg="MSFragger-4.2"

  mkdir -p $__scratch_dir/$msfrg

  export msfragger_jar_path="$__scratch_dir/$msfrg/${msfrg}.jar"
  export msfragger_py_path="$__scratch_dir/$msfrg/msfragger_pep_split.py"


  # module add java

  export JAVA_USER_HOME=$__scratch_dir/fake_home
  mkdir -p $JAVA_USER_HOME

  unset JAVA_TOOL_OPTIONS
  unset _JAVA_OPTIONS

  export LC_ALL=C

  if [ ! -f "msfragger_jar_path" ]; then
      cp -R $MSFRAGGER_HOME/* $__scratch_dir
  fi

  if [ ! -f "msfragger_py_path" ]; then
      cp $__pipeline_code_dir/msfragger_split/msfragger_pep_split.py $msfragger_py_path
  fi  

  #  -XX:+UseStringDeduplication introduces non determinism, and problems !

  #export JAVA_TOOL_OPTIONS="-Xms128M -Xmx14G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"
}


function pepshakeTrimAndFixVARS {
    export local_peptideshaker_out=$__scratch_dir/peptideshaker_out.psdb.zip
    export local_bundle_dir="$__scratch_dir/local_bundle_dir"
    export tmp_hide_dir="$__scratch_dir/tmp_hide_dir"
}

function pepshakeTrimAndFixTEST_clean {
    echo "clean up for test"
    rm -Rf $local_bundle_dir   
    rm -Rf $tmp_hide_dir
}

function pepshakeTrimAndFixTEST_VARS {

    test_data_dir=/home/maxl/dev/OpenProt/test-pepshake-zip-tweak

    export __scratch_dir=/home/maxl/dev/OpenProt/tmp2
    export search_db=$test_data_dir/db.fasta
    export search_fmi=$test_data_dir/db.fmi        
    export lean_peptideshaker_out=$test_data_dir/lean_peptideshaker_out.psdb.zip    
    export fat_pepshake_out=$test_data_dir/fat_peptideshaker_out.psdb.zip

    pepshakeTrimAndFixVARS        
}

function test_1_PepshakeTrimAndFix {

    pepshakeTrimAndFixTEST_VARS    
    pepshakeTrimAndFixTEST_clean

    find $__scratch_dir

    cp $fat_pepshake_out $local_peptideshaker_out

    trimPepShakeZip

    find $__scratch_dir

    echo "expect 'nothing to do'"
    fixPepShakeZip
}

function test_2_PepshakeTrimAndFix {

    pepshakeTrimAndFixTEST_VARS 
    pepshakeTrimAndFixTEST_clean   

    rm -Rf $local_bundle_dir

    echo "test 2"

    cp $fat_pepshake_out $local_peptideshaker_out    

    find $__scratch_dir

    trimPepShakeZip

    rm $local_peptideshaker_out        
    rm -Rf $local_bundle_dir

    echo "expect 'need to recreate pepshake out'"

    fixPepShakeZip
}

function trimPepShakeZip {

    pepshakeTrimAndFixVARS
    
    unzip "$local_peptideshaker_out" -d $local_bundle_dir    

    mkdir -p $tmp_hide_dir
        
    rm $local_bundle_dir/data/db.fasta
    rm $local_bundle_dir/data/db.fmi
    rm -f $local_bundle_dir/data/local_spectra.mgf

    (cd $local_bundle_dir && zip -9 -r $lean_peptideshaker_out .)
    echo "mv from $tmp_hide_dir/"    

    echo "lean_peptideshaker_out created: $lean_peptideshaker_out"
    unzip -l $lean_peptideshaker_out
}


function fixPepShakeZip {            

    pepshakeTrimAndFixVARS
    
    if [ -f "$local_peptideshaker_out" ]; then
        echo "'complete' local_peptideshaker_out still around: $local_peptideshaker_out"
        echo "nothing to do"
    else
        echo "must recreate 'full' local_peptideshaker_out : $local_peptideshaker_out, from $lean_peptideshaker_out"
        unzip "$lean_peptideshaker_out" -d "$local_bundle_dir"
        cp $search_db $local_bundle_dir/data/db.fasta
        cp $search_fmi $local_bundle_dir/data/db.fmi
        cp $spectra_file $local_bundle_dir/data/local_spectra.mgf

        (cd $local_bundle_dir && zip -o -0 -r $local_peptideshaker_out .)

        echo "local_peptideshaker_out ready: $local_peptideshaker_out"
        unzip -l $local_peptideshaker_out
    fi
}