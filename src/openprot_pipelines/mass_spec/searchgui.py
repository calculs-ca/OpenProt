
def gen_searchgui_args_from_samplesheet_row(experiment):

    has_phospho = [False]
            
    def fix_ptm_name(m):
        if m.strip().lower() == "carbamidomethylation" :
            return "Carbamidomethylation of C"
        
        if "phospho" in m:
            has_phospho[0] = True
            return m.replace("phospho", "Phospho")
        else:
            if "Phospho" in m:
                has_phospho[0] = True
            return m

    def gen_variable_mods():
        variable_mods_list = experiment.variable_mods_list
        if variable_mods_list is None or variable_mods_list == "":
            yield "Oxidation of M"
            yield "Acetylation of protein N-term"
        else:
            for m in variable_mods_list.split(","):
                yield fix_ptm_name(m)

    def gen_fixed_mods():
        fixmods_list = experiment.fixmods_list
        if fixmods_list is not None and fixmods_list != "":
            for m in fixmods_list.split(","):
                yield fix_ptm_name(m)

    variable_mods = "'" + ",".join(gen_variable_mods()) + "'"
    fixed_mods = "'" + ",".join(gen_fixed_mods()) + "'"

    def use_comet():
        if has_phospho[0]:
            return "0"
        else:
            return "1"

    def level_settings():
        ms_type = experiment.ms_type.lower()
        if ms_type == 'low':
            return {
                'frag_tol': 0.5,
                'frag_ppm': 0,
                'prec_tol': 0.5,
                'prec_ppm': 0,
                'msgf_instrument': 1
            }
        elif ms_type == 'inter':
            return {
                'frag_tol': 0.1,
                'frag_ppm': 0,
                'prec_tol': 0.006,
                'prec_ppm': 0,
                'msgf_instrument': 2
            }
        elif ms_type == 'high':
            return {
                'frag_tol': 35,
                'frag_ppm': 1,
                'prec_tol': 70,
                'prec_ppm': 1,
                'msgf_instrument': 3
            }
        else:
            raise Exception(f"unknown ms_type {ms_type}")
        

    def fix_enzyme_list(enzyme_list):

        if not enzyme_list:
            return "Trypsin"

        if enzyme_list == "Trypsin (no P rule) (no P rule)":
            return "Trypsin (no P rule)"
        else:
            return enzyme_list


    return {
        'ms_low_mem_mode': "0",
        'max_charge': "5",
        'xtandem_min_frag_mz': "50",
        'msgf_num_ptms': "5",  # overide
        'myrimatch_num_ptms': "5",
        'ms_amanda_instrument': "b,y,-H2O,-NH3",
        'comet_num_ptms': "5",
        'comet_remove_meth': "1",
        'tide_num_ptms': "1",
        'tide_use_neutral_losses': "1",
        'enzyme': fix_enzyme_list(experiment.enzyme_list), #"Trypsin",  # overide
        'variable_mods': variable_mods,
        'fixed_mods': fixed_mods,
        'use_commet': use_comet(),
        'msgf_protocol': str(experiment.msgf_protocol),
        'msgf_fragmentation': str(experiment.msgf_fragmentation),
        ** level_settings()
    }


