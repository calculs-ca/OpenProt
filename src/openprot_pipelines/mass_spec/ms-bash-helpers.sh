#!/bin/bash
set -exu

function prepareCompomicsTools {
  sgui="SearchGUI-4.3.15"
  pepshake="PeptideShaker-3.0.11"

  export searchgui_jar_path="$__scratch_dir/$compomics_dir_name/$sgui/${sgui}.jar"
  export peptideshaker_jar_path="$__scratch_dir/$compomics_dir_name/$pepshake/${pepshake}.jar"

  module add java

  export JAVA_USER_HOME=$__scratch_dir/fake_home
  mkdir -p $JAVA_USER_HOME

  unset JAVA_TOOL_OPTIONS
  unset _JAVA_OPTIONS

  if [ ! -f "searchgui_jar_path" ]; then
      cp -R $COMPOMICS_HOME $__scratch_dir
  fi

  #  -XX:+UseStringDeduplication introduces non determinism, and problems !

  export JAVA_TOOL_OPTIONS="-Xms128M -Xmx14G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"
}


function copyFastaAndSpectra {

    export tmp_dir=$__scratch_dir/tmp
    mkdir -p $tmp_dir
    export local_spectra=$tmp_dir/local_spectra.mgf
    export local_search_db=$tmp_dir/db.fasta

    if [ ! -f "$local_spectra" ]; then
        cp $spectra_file $local_spectra
    fi
    if [ ! -f "$local_search_db" ]; then
        cp $search_db $local_search_db
    fi
    #if [ -f "$search_fmi" ]; then
    #    echo "Will use cached fmi : $search_fmi"
    #    cp $search_fmi $tmp_dir/db.fmi
    #fi
}

function prepareCompomicsToolsDMO {
  pepshake_dir="PeptideShaker-3.0.11-dmo"
  pepshake="PeptideShaker-3.0.11"

  export peptideshaker_jar_path="$__scratch_dir/$compomics_dir_name/$pepshake_dir/${pepshake}.jar"

  module add java

  export JAVA_USER_HOME=$__scratch_dir/fake_home
  mkdir -p $JAVA_USER_HOME

  unset JAVA_TOOL_OPTIONS
  unset _JAVA_OPTIONS

  if [ ! -f "$peptideshaker_jar_path" ]; then
      cp -R $COMPOMICS_HOME $__scratch_dir
  fi

  #  -XX:+UseStringDeduplication introduces non determinism, and problems !

  export JAVA_TOOL_OPTIONS="-Xss1G -Xms16G -Xmx32G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"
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

  module add java
  module load StdEnv/2023
  module load gcc/12.3
  module load python/3.11
  module load scipy-stack/2026a
  
  msfrg="MSFragger-4.2"

  export msfragger_jar_path="$__scratch_dir/$msfragger_dir_name/$msfrg/${msfrg}.jar"
  export msfragger_py_path="$__scratch_dir/$msfragger_dir_name/msfragger_pep_split.py"

  module add java

  export JAVA_USER_HOME=$__scratch_dir/fake_home
  mkdir -p $JAVA_USER_HOME

  unset JAVA_TOOL_OPTIONS
  unset _JAVA_OPTIONS

  if [ ! -f "msfragger_jar_path" ]; then
      cp -R $MSFRAGGER_HOME $__scratch_dir
  fi

  if [ ! -f "msfragger_py_path" ]; then
      cp $__pipeline_code_dir/msfragger_split/msfragger_pep_split.py $msfragger_py_path
  fi

  #  -XX:+UseStringDeduplication introduces non determinism, and problems !

  #export JAVA_TOOL_OPTIONS="-Xms128M -Xmx14G -XX:+UseG1GC -XX:ParallelGCThreads=4 -XX:ConcGCThreads=1"
}
