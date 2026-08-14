import json
import os
from openprot_pipelines.mass_spec.dmo_src.dmo_utils import normalized_enzyme_list
from dry_pipe import DryPipe
from openprot_pipelines.mass_spec.dmo_src.mgf import check_and_fix_or_copy_spectra_file

#config_schema_default = snakemake.input.config_schema_default
#config_default = snakemake.input.config_default
#search_db = snakemake.input.search_db
#m2r_config = snakemake.output.m2r_config
#m2r_config_schema = snakemake.output.m2r_config_schema
#task_output_dir = snakemake.params.task_output_dir
#spectra_file = snakemake.params.spectra_file
#enzyme_list = snakemake.params.enzyme_list
#msgf_protocol = snakemake.params.msgf_protocol
#msgf_fragmentation = snakemake.params.msgf_fragmentation

def update_default_schema(config_schema_default, m2r_config_schema):
    # read json config_schema_default
    with open(config_schema_default, "r") as f:
        config_schema = json.load(f)
    # nothing to update
    # save to m2r_config_schema
    with open(m2r_config_schema, "w") as f:
        json.dump(config_schema, f, indent=4)


@DryPipe.python_call()
def make_ms2r_config(config_schema_default, 
                    config_default, 
                    m2r_config, 
                    m2r_config_schema, 
                    __task_output_dir,                     
                    search_db,                     
                    spectra_file,
                    __scratch_dir,
                    IS_DMO,
                    dataset_name,
                    enzyme_list,
                    msgf_protocol, 
                    msgf_fragmentation):


    local_spectra_file = check_and_fix_or_copy_spectra_file(__scratch_dir, spectra_file, dataset_name, IS_DMO)
    
    
    # remap mod to Felix notation and pull to needed enzym
    enzyme_list = normalized_enzyme_list(enzyme_list)

    # compatible with Percolator https://github.com/percolator/percolator/wiki/Command-line-options
    #Type of enzyme "no_enzyme","elastase","pepsin","proteinasek","thermolysin","trypsinp","chymotrypsin","lys-n","lys-c","arg-c","asp-n","glu-c","trypsin" default="trypsin"

    op_to_percolator_enzyme = {
        "" : "trypsin", # including P-rule
        "CT" : "chymotrypsin",
        "GC" : "glu-c",
        "LC" : "lys-c", # no P-rule
        "LCnP" : "lys-c", #?
        "T" : "trypsin", # including P-rule
        "TnP" : "trypsinp", #no P-rule
        "TnPCT" : "trypsinp" #?
    }
    
    update_default_schema(config_schema_default, m2r_config_schema)

    #-msgf_protocol            MS-GF+ protocol id option.
    #                          0: Automatic (Default)
    #                          1: Phosphorylation
    #                          2: iTRAQ
    #                          3: iTRAQPhospho
    #                          4: TMT
    #                          5: Standard

    #-msgf_fragmentation       MS-GF+ fragmentation id option, 
    #                          0: As written in the spectrum or CID if no info, 
    #                          1: CID, 2: ETD, 3: HCD, 4: UVPD.
    #                          Default is '3'.


    ms2pip_model = 'HCD' # default
    if msgf_protocol == 3:
        ms2pip_model = 'iTRAQphospho'
    elif msgf_protocol == 2:
        ms2pip_model = 'iTRAQ'
    elif msgf_protocol == 4 and msgf_fragmentation == 1:
        ms2pip_model = 'CID-TMT'
    elif msgf_protocol == 4:
        ms2pip_model = 'TMT'
    elif msgf_fragmentation == 1:
        ms2pip_model = 'CID'

    if enzyme_list not in op_to_percolator_enzyme:
        raise ValueError(
            f"Unsupported enzyme '{enzyme_list}'. "
            f"Supported enzymes: {', '.join(op_to_percolator_enzyme)}"
        )

    enzyme = op_to_percolator_enzyme[enzyme_list]

    with open(config_default, "r") as f:
        config = json.load(f)

    config["$schema"] = m2r_config_schema
    config["ms2rescore"]["feature_generators"]["ms2pip"]["model"] = ms2pip_model
    config["ms2rescore"]["rescoring_engine"]["percolator"]["protein-enzyme"] = enzyme
    config["ms2rescore"]["spectrum_path"] = str(local_spectra_file)
    config["ms2rescore"]["output_path"] = __task_output_dir

    config["ms2rescore"]["fasta_file"] = search_db
    config["ms2rescore"]["id_decoy_pattern"] = "_REVERSED"

    with open(m2r_config, 'w') as f:
        f.write(json.dumps(config, indent=4))

# run
# make_ms2r_config(config_schema_default, 
#                     config_default, 
#                     m2r_config, 
#                     m2r_config_schema, 
#                     __task_output_dir,
#                     spectra_file,
#                     search_db, 
#                     enzyme_list,
#                     msgf_protocol, 
#                     msgf_fragmentation)
