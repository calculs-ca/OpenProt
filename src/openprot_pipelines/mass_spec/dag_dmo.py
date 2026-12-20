import os

import logging
from pathlib import Path

from dry_pipe import TaskConf, DryPipe
from openprot_pipelines.mass_spec.convert_ms_report import convert_report
from openprot_pipelines.mass_spec.dag import LOCAL_PROT_DBS
from openprot_pipelines.mass_spec.searchgui import gen_searchgui_args_from_samplesheet_row
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk, has_too_many_mods
from openprot_pipelines.mass_spec.dmo_src.dmo_utils import get_max_abs_offset , filter_deeplc_unsupported_mods
from openprot_pipelines.mass_spec.dmo_src.make_ms2r_config import make_ms2r_config

logger = logging.getLogger(__name__)




class DmoParams:

    def __init__(self):
        import yaml
        import pandas as pd
        
        dmo_params_src =  Path(__file__).parent.joinpath("dmo_params")
        dmo_params_mods = dmo_params_src.joinpath("mods")        
        self.unimod_mininfo_file = dmo_params_mods.joinpath("unimod_mininfo.tsv")        
        self.unimod_mininfo = pd.read_csv(self.unimod_mininfo_file, sep='\t')

        self.max_abs_offset=get_max_abs_offset(self.unimod_mininfo_file)

        with open(dmo_params_src.joinpath("maps").joinpath("mods_sample_sheet_to_unimodfactory.yaml"), "r") as _f:
            self.parsed_mod_map = yaml.safe_load(_f)        

        with open(dmo_params_mods.joinpath("default_unimod_exclude.yaml")) as _f:
            self.unimod_exclude = yaml.safe_load(_f)

                    
    def gen_dmo_args_from_searchgui_args(self, experiment, searchgui_args):
        import pandas as pd
                
        def map_mods_to_unimod(mods_list_str):

            if mods_list_str == "''":
                return []

            mods_list = mods_list_str.split(",")

            def g():
                for s in mods_list:
                    mod = s.strip()
                    if mod == '':
                        raise Exception(f"invalid mod '{mod}' in {experiment}, mod list : {mods_list_str}")
                    
                    mod = mod.rstrip("'")
                    mod = mod.lstrip("'")

                    
                    m = self.parsed_mod_map.get(mod)

                    if m is None:
                        one_of = self.parsed_mod_map.keys()
                        raise Exception(f"unknown mod: '{mod}', should be one of: {one_of}\n list: {mods_list_str}")

                    yield  m
            
            return list(g())
        
        def custom_dmo_mods(mod_include):                                    
            unimod_mininfo_filt = self.unimod_mininfo.copy()
            mask_exclude = pd.Series(False, index=self.unimod_mininfo.index)
            for col, patterns in self.unimod_exclude.items():
                    if patterns:
                        if patterns not in mod_include:
                            regex = "|".join(patterns)  # combine patterns
                            m = self.unimod_mininfo[col].str.contains(regex, na=False)
                            mask_exclude |= m
            unimod_mininfo_filt = self.unimod_mininfo.loc[~mask_exclude]
            return unimod_mininfo_filt        

        dmo_args = searchgui_args.copy()
        # map sample sheet ptm names to dmo        

        variable_mods_maped = map_mods_to_unimod(searchgui_args['variable_mods'])
        fixed_mods_maped = map_mods_to_unimod(searchgui_args['fixed_mods'])
        dmo_args['variable_mods_maped'] = ', '.join(variable_mods_maped)
        dmo_args['fixed_mods_maped'] = ', '.join(fixed_mods_maped)
        # add
        dmo_args['normalized_enzyme_list'] = experiment.normalized_enzyme_list
        # get customized DMO mods
        # exclude mod_excl_def
        # include variable_mods_maped & fixed_mods_maped
        mod_include = variable_mods_maped + fixed_mods_maped
        unimod_mininfo_filtered = custom_dmo_mods(mod_include)
        var_dmo = ', '.join(unimod_mininfo_filtered['unimodFactory_name'].tolist())
        # add DMO mods, which will be read as variable by MSFragger and PeptideShaker
        dmo_args['var_dmo'] = var_dmo
        # add args for generating MSFragger params        
        dmo_args['num_threads'] = 0
        dmo_args['output_format'] = "pepXML"
        dmo_args['decoy_prefix'] = "_REVERSED"
        dmo_args['fixmods_list'] = fixed_mods_maped
        dmo_args['variable_mods_list'] = variable_mods_maped
        dmo_args['ms_type'] = experiment.ms_type
        dmo_args['enzyme_msfr']="no_cut"
        return dmo_args


def msfragger_walltime_hours(mgf_path, modified_peptides, cpus):
    """
    Step 0 (MSFragger DMO search) wall time on rorqual, with margin.
    Fit on ~580 rorqual step-0 runs (Dec 2026); modified_peptides is the main search's "Generated N modified peptides".
    """
    import math

    def mgf_stats():
        spectra = uncharged = peaks = 0
        mz_sum = 0.0
        with open(mgf_path, errors="replace") as f:
            for line in f:
                if line[:1].isdigit():
                    peaks += 1
                elif line.startswith("BEGIN IONS"):
                    spectra += 1
                    has_charge = False
                elif line.startswith("CHARGE="):
                    has_charge = True
                elif line.startswith("PEPMASS="):
                    mz_sum += float(line[8:].split()[0])
                elif line.startswith("END IONS") and not has_charge:
                    uncharged += 1
        return spectra, peaks / spectra, mz_sum / spectra, uncharged / spectra

    spectra, peaks_per_spectrum, mean_mz, uncharged_fraction = mgf_stats()

    def main_search_cpu_minutes():
        # (max peaks per spectrum, margin, log-linear coefs: const, modified peptides, spectra, peaks per spectrum, mean m/z, uncharged fraction)
        regimes = [
            (150, 2.8, (-30.778, 0.766, 0.790, 0.973, 1.484, 1.218)),
            (350, 2.0, (-32.087, 0.708, 0.894, 0.825, 1.803, 0.528)),
            (600, 4.0, (-33.220, 1.290, 1.688, 0.268, -0.531, 1.876)),
            (math.inf, 1.7, (-4.981, 0.521, 0.457, -0.415, 0.051, 1.212)),
        ]
        _, margin, c = next(r for r in regimes if peaks_per_spectrum < r[0])
        log_minutes = (
            c[0] + c[1] * math.log(modified_peptides) + c[2] * math.log(spectra) +
            c[3] * math.log(peaks_per_spectrum) + c[4] * math.log(mean_mz) + c[5] * uncharged_fraction
        )
        return math.exp(log_minutes), margin

    def first_search_and_calibration_minutes():
        return math.exp(-5.191 + 0.136 * math.log(spectra + 1) + 0.295 * math.log(modified_peptides))

    main_cpu_minutes, margin = main_search_cpu_minutes()
    minutes = main_cpu_minutes * cpus ** -0.9 + first_search_and_calibration_minutes() + 2

    return minutes * margin / 60


def ms_anaysis_task(dsl, task_key, experiment, prot_fasta, prot_fmi, spectra_file, task_conf_func, dmo_params, enzyme, mgf_dir):

    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name    
    experiment_name = experiment.experiment_name

    try:
        searchgui_args = gen_searchgui_args_from_samplesheet_row(experiment)
    except Exception as ex:
        msg = f"bad samplesheet line in study %s, experiment %s ", experiment.dataset_identifier, experiment.experiment_name
        logger.error(msg)
        raise ex
    
    # remap params from samplesheets to dmo-compatible
    # customised DMO modifications list, save it to table

    dmo_args = dmo_params.gen_dmo_args_from_searchgui_args(experiment, searchgui_args)    

    frag_params_file = f"$__pipeline_instance_dir/msfragger-args/frag-{experiment.dataset_identifier}-{experiment.experiment_name}-{enzyme}.params"

    MSFRAGGER_MEM='85'

    ms_fragger_mem_override = os.environ.get("MSFRAGGER_MEM")
    if ms_fragger_mem_override is not None:
        MSFRAGGER_MEM = int(ms_fragger_mem_override)

    return dsl.task(
        key=task_key,
        task_conf=task_conf_func,
        is_slurm_array_child=True
    ).inputs(
        frag_params_file=frag_params_file,
        unimod_mininfo = dmo_params.unimod_mininfo_file,
        MSFRAGGER_MEM = MSFRAGGER_MEM,
        max_abs_offset=dmo_params.max_abs_offset,
        dataset_name=experiment_name,                        

        search_db=dsl.file(
            prot_fasta
        ).rsync(
            "ip40:/project/def-xroucou/openprot-v3/ms/entrap/", into=LOCAL_PROT_DBS
        ),
        search_fmi=dsl.file(
            prot_fmi
        ).rsync(
            "ip40:/project/def-xroucou/openprot-v3/ms/entrap/", into=LOCAL_PROT_DBS
        ),
        spectra_file=dsl.file(
            spectra_file
        ).rsync(
            "ip40:/home-vhost32/xroucou_group/no_backup/public_data/", 
            into=mgf_dir
        ),
        COMPOMICS_HOME=COMPOMICS_HOME,
        config_schema_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_schema.json',
        config_default= '$__pipeline_code_dir/dmo_params/ms2rescore/config_default.json',
        enzyme_list=experiment.enzyme_list,
        msgf_protocol=experiment.msgf_protocol,
        msgf_fragmentation=experiment.msgf_fragmentation,
        modFactory='$__pipeline_code_dir/dmo_params/mods/modificationFactory-5.0.42.json',
        compomics_dir_name=compomics_dir_name,
        LOCAL_UNIMOD_TABLE=os.environ['LOCAL_UNIMOD_TABLE'],
        IS_DMO="True"
    ).outputs(
        unimod_table=dsl.file('unimod_table.tsv'),
        msfrg_dmo_params_file=dsl.file('msfragger_dmo.params'),
        pepxml=dsl.file('local_spectra.pepXML', tags=['costly']),
        pepxml_fixed=dsl.file('local_spectra_fixed.pep.xml'),
        pepxml_fixed_ptm=dsl.file('local_spectra_fixed_ptm.pep.xml'),
        filtered_pepxml=dsl.file('local_spectra_fixed_fmd.pep.xml'),
        final_pepxml=dsl.file('local_spectra_fixed_filtx.pep.xml'),
        peptideshaker_id_param=dsl.file('id_params.par'),
        lean_peptideshaker_out=dsl.file('lean_peptideshaker_out.psdb.zip'),
        peptideshaker_report=dsl.file(f"{experiment_name}_Extended_PSM_Annotation_Report.txt", tags=['keep']),
        certificate_of_analysis=dsl.file(f'{experiment_name}_Certificate_of_Analysis.txt', tags=['keep']),        
        ms2_psms_out_tsv=dsl.file('ms2out.psms.tsv', tags=['keep', 'filtration-input']),
        converted_peptideshaker_report=dsl.file("converted-pepshake.tsv"),
        filtered_peptideshaker_report=dsl.file("filtered-pepshake.tsv"),
        m2r_config_schema=dsl.file("config_schema.json"),
        m2r_config=dsl.file("config_default.json")
    ).calls(
        """
        #!/bin/bash                    
        set -exu

        echo "Init DMO search variables"
        date

        echo "$USER"        
        id 
        source $__pipeline_code_dir/ms-bash-helpers.sh

        copyFastaAndSpectra
        prepareMsfraggerTools
        
        local_frag_params_file=$__scratch_dir/frag.params


        echo "# MSFragger-4.2" > $local_frag_params_file
        echo "database_name = $local_search_db" >> $local_frag_params_file
        cat $frag_params_file >> $local_frag_params_file

        echo "========      $frag_params_file      ================"
        echo "======== BEGIN params file"
        cat $local_frag_params_file
        echo "======== END params file"

        echo "Analyzing $local_spectra with $local_search_db"
        date

        java -Xmx${MSFRAGGER_MEM}G -jar $msfragger_jar_path "$local_frag_params_file" "$local_spectra"

        local_pepxml=$__scratch_dir/tmp/local_spectra.pepXML

        echo "Copy pepXML to destination dir"
        date
        cp $local_pepxml $pepxml

        echo "Sanity check for MSFragger step"
        date
        ls $pepxml

        echo "Copy essential files to the __task_output_dir: parameters, pepxml"
        date

        """
    ).calls(
        """
        #!/bin/bash                    
        set -exu

        source $__pipeline_code_dir/ms-bash-helpers.sh

        copyOriginalPepXML

        echo "Remove spectrumNativeID from pepXML and rename into .pep.xml"
        date

        cp $local_pepxml $pepxml_fixed
        sed -E -i 's/[[:space:]]*spectrumNativeID="[^"]*"//g' $pepxml_fixed

        echo "Correct .pep.xml for terminal PTMs notation, non-dmo massdiff and X-containing peptides"
        date

        #module load scipy-stack/2026a
        # tmp, delte this!
        # ad missing packages
        #python3 -m venv venv
        #. ./venv/bin/activate
        #pip install pyteomics lxml pandas

        python $__pipeline_code_dir/dmo_src/correct_pepxml_pipeline.py \\
            --pepxml-fixed $pepxml_fixed \\
            --pepxml-fixed-ptm $pepxml_fixed_ptm \\
            --filtered-pepxml $filtered_pepxml \\
            --final-pepxml $final_pepxml \\
            --unimod-table $unimod_mininfo

        echo "Sanity check for pepXML correction step"
        date
        ls $pepxml_fixed_ptm
        ls $filtered_pepxml
        ls $final_pepxml

        #echo "Stop dag"
        #ls psm.tsv

        #echo "Copy essential files to the __task_output_dir: final pepxml"
        #date

        #cp $final_pepxml $__task_output_dir/
        """
    ).calls("""
        #!/bin/bash                    
        set -exu         

        echo "Configure PeptideShaker run workspace"  
        date                              
        
        source $__pipeline_code_dir/ms-bash-helpers.sh                             

        prepareCompomicsToolsDMO
        copyFastaAndSpectra
        copyFixedPepXML
            
        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER
        cp $modFactory $MOD_FACT_FOLDER                          

        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI \\
            -temp_folder $tmp_dir \\
            -use_log_folder 0 \\
            -ptm_configuration $MOD_FACT_FOLDER

        echo "Create id_params.par"
        date

        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.IdentificationParametersCLI \\
            -fixed_mods '{fixed_mods_maped}' \\
            -max_charge {max_charge} \\
            -variable_mods '{var_dmo}' \\
            -enzyme '{enzyme}' \\
            -enzyme '{enzyme}' \\
            -frag_tol {frag_tol} \\
            -frag_ppm {frag_ppm} \\
            -prec_tol {prec_tol} \\
            -prec_ppm {prec_ppm} \\
            -out $peptideshaker_id_param \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -use_log_folder 0 \\
            -fasta_decoy_tag "_REVERSED" \\
            -import_precursor_mz $max_abs_offset \\
            -import_precursor_mz_ppm 0 \\
            -useGeneMapping 0 \\
            -updateGeneMapping 0 
        
        echo "Run PeptideShakerCLI"
        date
            
        local_peptideshaker_out=$__scratch_dir/peptideshaker_out.psdb.zip

        java -Duser.home="$JAVA_USER_HOME" -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
            -project_type 0 \\
            -threads 1 \\
            -id_params $peptideshaker_id_param \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -reference $dataset_name \\
            -fasta_file $local_search_db \\
            -identification_files "$local_pepxml" \\
            -spectrum_files "$local_spectra" \\
            -out $__task_output_dir/peptideshaker_out.psdb \\
            -use_log_folder 0 \\
            -zip $local_peptideshaker_out \\
            -useGeneMapping 0         

        date

        echo "Sanity check PeptideShakerCLI with ls on outputs:  peptideshaker_out.psdb.zip and searchgui_out.zip"
        ls $local_peptideshaker_out        
             
        # will create $lean_peptideshaker_out, by removing db.fasta and db.fmi from $local_peptideshaker_out
        trimPepShakeZip

        echo "created trimmed pepshake output: $lean_peptideshaker_out"
        ls $lean_peptideshaker_out            
    
        echo "peptideshaker done."
        date

    """.format(
        **dmo_args
        )
    ).calls(
        """                    
        #!/bin/bash
        set -exu
        
        source $__pipeline_code_dir/ms-bash-helpers.sh
        
        prepareCompomicsToolsDMO
        export tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir                

        # will recreate $local_peptideshaker_out, by adding db.fasta and fmi.fasta to lean_peptideshaker_out :
        # unless $local_peptideshaker_out already exists (the normal case, when no crash between this and the previous step)
        fixPepShakeZip

            
        java -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.PathSettingsCLI -temp_folder $tmp_dir
                
        JAVA_USER_HOME=$__scratch_dir/compomics
                
        mkdir -p $JAVA_USER_HOME/.peptideshaker
        cp $__pipeline_code_dir/exportFactory.json $JAVA_USER_HOME/.peptideshaker

        MOD_FACT_FOLDER=$JAVA_USER_HOME/.compomics/
        mkdir -p $MOD_FACT_FOLDER
        cp $modFactory $MOD_FACT_FOLDER  
            
        java -Duser.home=$JAVA_USER_HOME -cp $peptideshaker_jar_path eu.isas.peptideshaker.cmd.ReportCLI \\
            -in $local_peptideshaker_out \\
            -out_reports $__task_output_dir \\
            -ptm_configuration $MOD_FACT_FOLDER \\
            -use_log_folder 0 \\
            -reports "0,13"
            
        echo "ensure a fail if $peptideshaker_report doesn't exist"
        date
        ls $peptideshaker_report
        
        echo "Extract PSM rows from PeptideShaker report"
        date
        awk 'NR==1 || /^[0-9]+\\t/' $peptideshaker_report > $filtered_peptideshaker_report
            
    """).calls(
        convert_report
    ).calls(
        remove_metal_mods_ids
    ).calls(
        make_ms2r_config
    ).calls("""
        #!/bin/bash
        set -xe                        

        source $MS2_VENV/bin/activate
        source $__pipeline_code_dir/ms-bash-helpers.sh
            
        tmp_dir=$__scratch_dir/tmp
        mkdir -p $tmp_dir        
        
        
        if [ ! -f "$local_spectra" ]; then
            export NO_FASTA_COPY=True
            copyFastaAndSpectra
        fi     
        
        export HOME=/ms2-data
        export MPLCONFIGDIR=$__scratch_dir/mplconfdir
        export XDG_CACHE_HOME=$__scratch_dir/xdg_cache

                         
        echo "Run MS2Rescore"
        date
        
        ms2rescore \\
            -c $m2r_config \\
            -n 7 \\
            -t tsv \\
            -l debug \\
            --disable-update-check \\
            -p $converted_peptideshaker_report \\
            -s $local_spectra \\
            -o $__task_output_dir/ms2out 

        echo "Sanity check of MS2Rescore and Percolator"
        date
        ls $__task_output_dir/ms2out.psms.tsv
        ls $__task_output_dir/*percolator*
                          
    """)()


def dag_v3(dsl):

    ignored_keys = os.environ.get("MS_IGNORED_TASKS")

    if ignored_keys:
        with open(ignored_keys) as ita:
            ignored_keys = set([
                k.strip() 
                for k in ita.readlines()
            ])
    else:
        ignored_keys = set([])

    task_env = {
        "PYTHONPATH": os.environ['PYTHONPATH'],
        "OP_JAVA_TOOL_OPTIONS": os.environ["OP_JAVA_TOOL_OPTIONS"],
        "MS2_VENV": "/ms2-venv",
        "APPTAINER_BIND": os.environ["APPTAINER_BIND"]
    }

    sbatch_options=os.environ["SBATCH_OPTIONS"].split(" ")


    def task_conf_func(task_key):
        if os.environ.get('MS_NO_SLURM') == "True":
            return TaskConf.default().override(extra_env=task_env)
        else:
            return TaskConf(
                executer_type="slurm",                                         
                extra_env=task_env,
                python_bin="/ms2-venv/bin/python3",
                container=os.environ.get("MS_CONTAINER"),
                command_before_task="module add apptainer",                
                sbatch_options=sbatch_options
            )

    pipeline_instance_dir = Path(dsl.pipeline_instance_dir())

    studies_chunk = StudiesWorkChunk.create_from_chunk_name(pipeline_instance_dir.name)

    studies_chunk.load_extra_filter_from_env_if_exists()

    experiments = studies_chunk.experiments_as_list()

    dsl.logger.info("%s experiments in %s", len(experiments), pipeline_instance_dir.name)

    mgf_dir = Path(f"/scratch/maxl/openprot-v3/ms/{pipeline_instance_dir.name}/mgfs")

    mgf_dir.mkdir(exist_ok=True, parents=True)

    dmo_params = DmoParams()

    def gen_all_tasks():

        skipped_count = 0

        for experiment in experiments:            
            #if has_too_many_mods(experiment): 
            #    dsl.logger.debug(f'Skip {experiment.dataset_identifier} due to many modifications.')
            #    skipped_count += 1
            #    continue

            enzyme = experiment.normalized_enzyme_list

            dsl.logger.debug("experiment %s", experiment.experiment_name)

            for seed in ["s0", "s1", "s2", "s3"]:

                sn = experiment.species_sn

                task_key = f"msdmo-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}-{seed}"

                if task_key in ignored_keys:
                    continue                

                entrap_db = f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fasta"
                entrap_db_fmi = f"output/entrap-{sn}-{enzyme}/prots-{sn}-{enzyme}-{seed}.fmi"
                spectra_file = experiment.dataset_path

                yield ms_anaysis_task(
                    dsl,
                    task_key,
                    experiment,
                    entrap_db,
                    entrap_db_fmi,
                    spectra_file,
                    task_conf_func,                    
                    dmo_params,
                    enzyme,
                    mgf_dir
                )

        dsl.logger.info(f"{skipped_count} experiments had too many mods and were skipped")

    all_tasks = list(gen_all_tasks())

    yield from all_tasks

    yield dsl.task(
        key="msdmo-array",
        task_conf=TaskConf(
            executer_type="slurm",
            extra_env=task_env,
            sbatch_options=sbatch_options
        )
    ).slurm_array_parent(
        children_tasks=all_tasks
    )()


@DryPipe.python_call()
def remove_metal_mods_ids(converted_peptideshaker_report, modFactory):
    import pandas as pd

    unsupported_mods=filter_deeplc_unsupported_mods(modFactory)

    df = pd.read_csv(converted_peptideshaker_report, sep="\t")

    df["ptm_unsupported_deeplc"] = df["peptidoform"].apply(
        lambda x: any(f'[{s}]' in x for s in unsupported_mods.values())
    )
    if df["ptm_unsupported_deeplc"].any():
        stats = round(((df["ptm_unsupported_deeplc"].value_counts()[True] / len(df)) * 100), 2)
        print(f'{stats} % PSMs filtered out due to unsupported atoms by DeepLC in modifications from {converted_peptideshaker_report}.')
    else:
        print("No metal-containing modifications were found.")

    df[~df["ptm_unsupported_deeplc"]].to_csv(converted_peptideshaker_report, sep="\t", index=False)

if __name__ == '__main__':
    pass


