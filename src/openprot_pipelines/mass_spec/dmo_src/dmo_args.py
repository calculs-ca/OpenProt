from openprot_pipelines.mass_spec.dmo_src.dmo_utils import (map_mods_to_unimod, parce_yaml)
from openprot_pipelines.mass_spec.dmo_src.unimod_utils import custom_dmo_mods

def gen_dmo_args_from_searchgui_args(experiment, searchgui_args, mod_map, mod_excl_def, unimod_mininfo, unimod_table, prot_fasta):
    dmo_args = searchgui_args.copy()
    # map sample sheet ptm names to dmo
    variable_mods_maped = map_mods_to_unimod(dmo_args['variable_mods'].split(','), mod_map)
    fixed_mods_maped = map_mods_to_unimod(dmo_args['fixed_mods'].split(','), mod_map)
    dmo_args['variable_mods_maped'] = ', '.join(variable_mods_maped)
    dmo_args['fixed_mods_maped'] = ', '.join(fixed_mods_maped)
    # add
    dmo_args['normalized_enzyme_list'] = experiment.normalized_enzyme_list
    # get customized DMO mods
    # exclude mod_excl_def
    # include variable_mods_maped & fixed_mods_maped
    mod_include = variable_mods_maped + fixed_mods_maped
    unimod_mininfo_filtered = custom_dmo_mods(unimod_mininfo, mod_excl_def, mod_include)
    # save 
    unimod_mininfo_filtered.to_csv(unimod_table, sep='\t')
    var_dmo = ', '.join(unimod_mininfo_filtered['unimodFactory_name'].tolist())
    # add DMO mods, which will be read as variable by MSFragger and PeptideShaker
    dmo_args['var_dmo'] = var_dmo
    # add args for generating MSFragger params
    dmo_args['database_name'] = prot_fasta
    dmo_args['num_threads'] = 0
    dmo_args['output_format'] = "pepXML"
    dmo_args['decoy_prefix'] = "_REVERSED"
    dmo_args['fixmods_list'] = fixed_mods_maped
    dmo_args['variable_mods_list'] = variable_mods_maped
    dmo_args['ms_type'] = experiment.ms_type
    dmo_args['enzyme_msfr']="no_cut"
    return dmo_args