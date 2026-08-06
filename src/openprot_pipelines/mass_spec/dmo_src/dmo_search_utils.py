from dry_pipe import DryPipe
from openprot_pipelines.mass_spec.dmo_src.unimod_utils import custom_dmo_mods

@DryPipe.python_call()
def get_dmo_params(
    fp_params,
    mf_params_lines,
    msfrg_dmo_params_file,
    #custom_params,
    openprot_params_map,
    #unimod_table,
    unimod_mininfo,
    dmo_args_var_dmo,    
    num_threads,
    output_format,
    decoy_prefix,
    fixmods_list,
    variable_mods_list,
    ms_type,
    enzyme_msfr
):
    """
    Docstring for workflow.scripts.get_dmo_params
    1. Read FragPipe and MSFragger params.
    2. Map FragPipe params values to MSFragger params.
    3. Do nessesary corrections (split ranges, booleans format etc).
    4. Save new MSFragger params file.    
    """

    if fixmods_list == "":
        fixmods_list = []
    else:
        fixmods_list = fixmods_list.split(', ')

    custom_params = {# "database_name" : database_name,
                    "num_threads" : num_threads,
                    "output_format" : output_format,
                    "decoy_prefix" : decoy_prefix,
                     "fixmods_list" : fixmods_list,
                    "variable_mods_list" : variable_mods_list.split(', '),
                    "ms_type" : ms_type,
                    "enzyme_msfr" : enzyme_msfr 
                    }

    import pandas as pd
    import yaml

    # unimod_mininfo is passed in pre-parsed (loaded once in DmoParams); .copy() keeps the shared frame isolated from the in-place mutations below
    unimod_table = unimod_mininfo[unimod_mininfo['unimodFactory_name'].isin(dmo_args_var_dmo.split(', '))].copy()

    pd.options.mode.chained_assignment = None

    def map_custom_params(openprot_params_map, param_name, param_value, param_type="str"):
        """
        Get custom parameter value for MSFragger for given dataset and sample out of OpenProt pipeline default params list based on samples dataframe.
        param_type 'str' | 'list'
        """
        if param_type == "list":  # for now tailored only for variable mods
            #value_list = param_value.split(", ") ## not appliable any more, as these (fixed/variable) are lists now - recheck!

            def g0():
                for v in param_value:                    
                    if param_name not in openprot_params_map:
                        raise Exception(f"{param_name} has no value in dict {openprot_params_map}")
                    p = openprot_params_map.get(param_name)
                    if p is None:
                        raise Exception(f"{param_name} has None value in {openprot_params_map}")
                    if v not in p:
                        raise Exception(f"'{v}' not in {p}, param_name: {param_name}, param_value: '{param_value}'")

                    yield v, openprot_params_map[param_name][v]

    
            #mapped_value_dict = {v: openprot_params_map[param_name][v] for v in param_value}  # value_list

            mapped_value_dict = dict(g0())

            if all(v == "default" for v in mapped_value_dict.values()):
                return "default"
            else:
                return list(set(mapped_value_dict.values()))  # deduplicate variable mods            
        else:
            try:
                param_value=param_value.lower()
                mapped_value = openprot_params_map[param_name][param_value]
                return mapped_value
            except KeyError:
                raise ValueError(
                    f"Parameter name {param_name} or parameter value {param_value} not found in dmo_params/maps/smaplesheet_openprot_param_map.yaml."
                )

    def clean_default_params(value):
        """
        Recursively remove entries with value "default" from dictionaries and lists.
        """
        if value == "default":
            return None

        if isinstance(value, dict):
            cleaned = {
                k: v
                for k, v in ((k, clean_default_params(v)) for k, v in value.items())
                if v is not None
            }
            return cleaned or None

        if isinstance(value, list):
            cleaned = [v for v in (clean_default_params(v) for v in value) if v is not None]
            # Distinguish "was empty to begin with" (keep as []) from
            # "became empty because every entry was 'default'" (collapse to None)
            if not cleaned and value:
                return None
            return cleaned


        return value

    def parse_value(x):
        try:
            i = int(x)
            return i
        except ValueError:
            try:
                f = float(x)
                return f
            except ValueError:
                return x

    # Fill custome params
    #openprot_params_map = yaml.safe_load(open(openprot_params_map_file, "r"))
    list_params = ["fixmods_list", "variable_mods_list"]
    unmappable_params = [
        # "database_name",
        "num_threads",
        "output_format",
        "decoy_prefix"
    ]  # maybe later move database_name mapping into different file

    tmp = custom_params.copy()

    for param_name, param_value in tmp.items():
        if param_name in unmappable_params:  # params that are not defined by sample sheet
            continue
        else:
            #print(param_name)
            custom_params[param_name] = map_custom_params(
                openprot_params_map,
                param_name,
                param_value,
                param_type=("list" if param_name in list_params else "str")
            )

    del tmp

    # Filter out params that correspond to default values in DMO FragPipe workflow
    custom_params = clean_default_params(custom_params) or {}

    # Prepare variable modifications lines to insert into params file
    var_mods_list = []
    var_mod_template = "variable_mod_? = "

    if "variable_mods_list" in custom_params:
        var_mod_count = 1 # overwrite msfragger default variable mods
        # condence variable modifications with same mass, aa specificity (ignore protein terminal and n*/c*) and occurence
        vml = sorted(custom_params["variable_mods_list"])
        vml_df = pd.DataFrame([ _.split(" ") for _ in vml], columns=["mass","spec","occ"])
        #print(vml_df)
        vml_df_cond = []
        for (m,o) , group in vml_df.groupby(["mass","occ"]):
            group.reset_index(drop=True,inplace=True)
            mask_term = ((group["spec"].str.contains("[",regex=False))|(group["spec"].str.contains("]",regex=False))|(group["spec"].str.contains("n*",regex=False))|(group["spec"].str.contains("c*",regex=False)))
            group_aa = group[~mask_term]
            #print(group_aa)
            if len(group_aa)>1:
                aa_specs = "".join(list(group_aa["spec"].unique()))
                vml_df_cond += [group[mask_term], pd.DataFrame([[m,aa_specs,o]], columns=["mass","spec","occ"])]
            else:
                vml_df_cond += [group]
        vml_df_cond = pd.concat(vml_df_cond, ignore_index=True).drop_duplicates()
        vml_cond = [" ".join(row) for i, row in vml_df_cond.iterrows()]
        #print(vml_cond)

        for mod_value in vml_cond: #.split(","):
            var_mod_indx = f"0{var_mod_count}" if var_mod_count < 10 else str(var_mod_count)
            var_mods_list.append(
                var_mod_template.replace("?", var_mod_indx) + mod_value
            )
            var_mod_count += 1

    # Indicate parameters default to OpenProt pipeline (irrelevant params from OpenProt/blob/dev/src/openprot_pipelines/mass_spec/searchgui.py are deleted)
    # Put it in FragPipe format, later overrine in params_paired[fragpipe_value]

    openprot_mandatory_params = openprot_params_map["mandatory"]

    # Parce custom unimod_table into mass offsets string, if available
    #if unimod_table:
    unimod_df = unimod_table #pd.read_csv(unimod_table, sep="\t")
    unimod_df.sort_values("monoisotopic_mass", inplace=True, ascending=False)

    # maximum of 16 mods - amino acid codes, * for any amino acid, [ and ] specifies protein termini, n and c specifies peptide termini
    # [^ protein N-term regardless residue
    # [^K protein N-term but K is anywhere
    # how to see mos with specific aa on termini? - try to put like [K or]K (as with n and c)
    
    #############################
    # --- From FragPipe GUI --- #
    # * any amino acid          #
    # ^ terminus                #
    # [ protein N-term          #
    # ] protein C-term          #
    # n peptide N-term          #
    # c peptide C-term          #
    # ------- Examples -------- #
    # M on one aa               #
    # STY on several aa         #
    # nQnC peptide N-term two aa#
    # [^ protein N-term any aa  #
    # n^ peptide N-term any aa  #
    # cK peptide N-term one aa  #
    # ]K protein C-term one aa  #
    # ]^ protein C-term any aa  #
    # c^ peptide C-term any aa  #
    #############################
    
    # base - no offset
    mass_offsets_detailed = ["0.00000(aa=)"]

    # if modifications have different location type (protein term/peptide term/internal aa) - devide them. It is impossible to make universal position location for them
    # so also devide by position_scope

    #turn all values in str so position_scope NaN is not ignored
    unimod_df["position_scope"] = unimod_df["position_scope"].astype(str)

    for (mass, position_scope), mod_group in unimod_df.groupby(
        ["monoisotopic_mass", "position_scope"],
        sort=False
    ):

        specificity_type = list(
            mod_group[["specificity", "modificationType"]]
            .itertuples(name=None, index=False)
        )

        # I am not sure what is exactly the rule for offsets string (as if it was written somewhere...), but
        # set priority protein term>peptide term any aa> peptide term>aa
        # here we assume that mods are always either on protein n or c

        protein_Nterm = "[" if any(
            t == "modn_protein" or t == "modnaa_protein"
            for _, t in specificity_type
        ) else None

        protein_Cterm = "]" if any(
            t == "modc_protein" or t == "modcaa_protein"
            for _, t in specificity_type
        ) else None

        peptide_Nterm = "n" if any(
            t == "modn_peptide" or t == "modnaa_peptide"
            for _, t in specificity_type
        ) else None

        peptide_Cterm = "c" if any(
            t == "modc_peptide" or t == "modcaa_peptide"
            for _, t in specificity_type
        ) else None

        mod_group_aa = mod_group[
            (~mod_group["specificity"].str.contains("-term"))
        ]

        mod_group_aa.sort_values("modificationType", inplace=True)

        if protein_Nterm or protein_Cterm:
            aa = (protein_Nterm if protein_Nterm else protein_Cterm)

            # any aa specificity?
            if len(mod_group_aa) > 0:  # if several, repeat position for each
                aa = aa + f"{aa}".join(mod_group_aa["specificity"].unique())
            else:
                aa += "^"  # regardless residue

        #elif any_Nterm or any_Cterm:
        #    aa = (any_Nterm if any_Nterm else any_Cterm)

        elif peptide_Nterm or peptide_Cterm:
            aa = ""

            # any aa specificity?
            if len(mod_group_aa) > 0:
                for i, row in mod_group_aa.iterrows():
                    t = row["modificationType"]

                    aa += (
                        ("n" if t == "modn_peptide" or t == "modnaa_peptide"
                         else "c" if t == "modc_peptide" or t == "modcaa_peptide"
                         else "")
                        + row["specificity"]
                    )
            else:
                # assume Any amino acid
                aa = (peptide_Nterm if peptide_Nterm else peptide_Cterm) + "^"

        else:
            aa = "".join(mod_group_aa["specificity"].unique())

        offset = f"{mass}(aa={aa})"
        mass_offsets_detailed.append(offset)

    mass_offsets_detailed = ";".join(mass_offsets_detailed)

    # Extract param names from FragPipe equivalent to param names in MSFragger
    # chatGPT output + manual correction

    params_pairs = [
        ("precursor_mass_lower", "msfragger.precursor_mass_lower"),
    ("precursor_mass_upper", "msfragger.precursor_mass_upper"),
    ("precursor_mass_units", "msfragger.precursor_mass_units"),
    ("precursor_mass_mode", "msfragger.precursor_mass_mode"),
    ("precursor_true_tolerance", "msfragger.precursor_true_tolerance"),
    ("precursor_true_units", "msfragger.precursor_true_units"),

    ("fragment_mass_tolerance", "msfragger.fragment_mass_tolerance"),
    ("fragment_mass_units", "msfragger.fragment_mass_units"),

    ("calibrate_mass", "msfragger.calibrate_mass"),
    ("use_all_mods_in_first_search", "msfragger.use_all_mods_in_first_search"),

    ("deisotope", "msfragger.deisotope"),
    ("deneutralloss", "msfragger.deneutralloss"),
    ("isotope_error", "msfragger.isotope_error"),

    ("mass_offsets", "msfragger.mass_offsets"),
    ("mass_offsets_detailed", "msfragger.mass_offsets_detailed"),
    ("use_detailed_offsets", "msfragger.use_detailed_offsets"),

    ("remove_precursor_peak", "msfragger.remove_precursor_peak"),
    ("remove_precursor_range", "msfragger.misc.fragger.remove-precursor-range-hi"),  # split into hi/lo in FragPipe
    ("remove_precursor_range", "msfragger.misc.fragger.remove-precursor-range-lo"),  # split into hi/lo in FragPipe

    ("intensity_transform", "msfragger.intensity_transform"),
    ("activation_types", "msfragger.activation_types"),
    ("analyzer_types", "msfragger.analyzer_types"),

    ("group_variable", "msfragger.group_variable"),
    ("require_precursor", "msfragger.require_precursor"),
    ("reuse_dia_fragment_peaks", "msfragger.reuse_dia_fragment_peaks"),

    ("write_calibrated_mzml", "msfragger.write_calibrated_mzml"),
    ("write_uncalibrated_mzml", None),

    ("mass_diff_to_variable_mod", "msfragger.mass_diff_to_variable_mod"),
    ("localize_delta_mass", "msfragger.localize_delta_mass"),
    ("delta_mass_exclude_ranges", "msfragger.delta_mass_exclude_ranges"),

    ("fragment_ion_series", "msfragger.fragment_ion_series"),
    ("ion_series_definitions", "msfragger.ion_series_definitions"),

    ("labile_search_mode", "msfragger.labile_search_mode"),
    ("restrict_deltamass_to", "msfragger.restrict_deltamass_to"),
    ("diagnostic_intensity_filter", "msfragger.diagnostic_intensity_filter"),
    ("diagnostic_fragments", "msfragger.diagnostic_fragments"),
    ("Y_type_masses", "msfragger.Y_type_masses"),
    ("remainder_fragment_masses", "msfragger.remainder_fragment_masses"),

    ("search_enzyme_name_1", "msfragger.search_enzyme_name_1"),
    ("search_enzyme_cut_1", "msfragger.search_enzyme_cut_1"),
    ("search_enzyme_nocut_1", "msfragger.search_enzyme_nocut_1"),
    ("search_enzyme_sense_1", "msfragger.search_enzyme_sense_1"),
    ("allowed_missed_cleavage_1", "msfragger.allowed_missed_cleavage_1"),

    ("search_enzyme_name_2", "msfragger.search_enzyme_name_2"),
    ("search_enzyme_cut_2", "msfragger.search_enzyme_cut_2"),
    ("search_enzyme_nocut_2", "msfragger.search_enzyme_nocut_2"),
    ("search_enzyme_sense_2", "msfragger.search_enzyme_sense_2"),
    ("allowed_missed_cleavage_2", "msfragger.allowed_missed_cleavage_2"),

    ("num_enzyme_termini", "msfragger.num_enzyme_termini"),
    ("clip_nTerm_M", "msfragger.clip_nTerm_M"),

    ("max_variable_mods_per_peptide", "msfragger.max_variable_mods_per_peptide"),
    ("max_variable_mods_combinations", "msfragger.max_variable_mods_combinations"),

    ("output_format", "msfragger.output_format"),
    ("output_report_topN", "msfragger.output_report_topN"),
    ("output_max_expect", "msfragger.output_max_expect"),
    ("report_alternative_proteins", "msfragger.report_alternative_proteins"),

    ("precursor_charge", 'msfragger.misc.fragger.precursor-charge-hi'),  # split hi/lo in FragPipe
    ("precursor_charge", 'msfragger.misc.fragger.precursor-charge-lo'),  # split hi/lo in FragPipe
    ("override_charge", "msfragger.override_charge"),

    ("digest_min_length", "msfragger.digest_min_length"),
    ("digest_max_length", "msfragger.digest_max_length"),
    ("digest_mass_range", 'msfragger.misc.fragger.digest-mass-hi'),  # split hi/lo
    ("digest_mass_range", 'msfragger.misc.fragger.digest-mass-lo'),  # split hi/lo

    ("max_fragment_charge", "msfragger.max_fragment_charge"),

    ("track_zero_topN", "msfragger.track_zero_topN"),
    ("zero_bin_accept_expect", "msfragger.zero_bin_accept_expect"),
    ("zero_bin_mult_expect", "msfragger.zero_bin_mult_expect"),

    ("check_spectral_files", "msfragger.check_spectral_files"),
    ("minimum_peaks", "msfragger.minimum_peaks"),
    ("use_topN_peaks", "msfragger.use_topN_peaks"),
    ("min_fragments_modelling", "msfragger.min_fragments_modelling"),
    ("min_matched_fragments", "msfragger.min_matched_fragments"),
    ("min_sequence_matches", "msfragger.min_sequence_matches"),
    ("minimum_ratio", "msfragger.minimum_ratio"),
    ("clear_mz_range", "msfragger.misc.fragger.clear-mz-hi"),
    ("clear_mz_range", "msfragger.misc.fragger.clear-mz-lo"),
    ]

    params_pairs = pd.DataFrame(
        params_pairs,
        columns=["msfragger_param", "fragpipe_param"]
    )

    # Select MSFragger params from FragPipe workflow file, remove indicators
    fp_msfrg_params = [
        line.rstrip('\n')
        for line in fp_params
        if 'msfragger' in line and not line.startswith('#')
    ]

    # Convert to dictionary
    fp_msfrg_params = dict(param.split('=', 1) for param in fp_msfrg_params)

    # Read MSFragger params file
    #with open(msfrg_params_file, 'r') as file:
    #    mf_params = file.readlines()

    # Select lines with parameters and strip comments
    mf_params = [line.split('\t\t\t')[0] for line in mf_params_lines if '=' in line]

    # Convert to dictionary
    mf_params_dict = dict(param.split(' = ', 1) for param in mf_params)

    # Correct default values formatting
    mf_params_dict = {k: v.rstrip('\n') for k, v in mf_params_dict.items()}

    # Correct analyzer_types
    mf_params_dict['analyzer_types'] = 'all'

    # Fill in the params values
    params_pairs['msfragger_value'] = params_pairs['msfragger_param'].map(mf_params_dict)
    params_pairs['fragpipe_value'] = params_pairs['fragpipe_param'].map(fp_msfrg_params)

    # Replace some FragPipe default values with OpenProt pipeline defaults
    for k, v in openprot_mandatory_params.items():
        row_index = params_pairs.index[
            params_pairs['fragpipe_param'] == k
        ].tolist()

        params_pairs.loc[row_index, 'fragpipe_value'] = f"{v}"

    # Replace MS type related parameters based on custom_params
    if "ms_type" in custom_params:
        for k, v in custom_params["ms_type"].items():
            row_index = params_pairs.index[
                params_pairs['fragpipe_param'] == k
            ].tolist()

            params_pairs.loc[row_index, 'fragpipe_value'] = f"{v}"

    # Replace enzym related parameters based on custom_params
    for k, v in custom_params["enzyme_msfr"].items():
        row_index = params_pairs.index[
            params_pairs['fragpipe_param'] == k
        ].tolist()

        params_pairs.loc[row_index, 'fragpipe_value'] = f"{v}"

    # Convert ints and floats from strings
    params_pairs['msfragger_value'] = params_pairs['msfragger_value'].apply(parse_value)
    params_pairs['fragpipe_value'] = params_pairs['fragpipe_value'].apply(parse_value)

    # Replace FragPipe default mass offsets with custom unimod mass offsets from unimod_table
    #if unimod_table:
    params_pairs.loc[
        params_pairs['fragpipe_param'] == 'msfragger.mass_offsets_detailed',
        'fragpipe_value'
    ] = mass_offsets_detailed

    # Transfer FragPipe values to MSFragger where applicable
    # Concider when FragPipe has no matching param
    #print(params_pairs)
    params_to_insert = params_pairs.dropna(subset=['fragpipe_value'])

    params_to_insert['msfragger_value_mapped'] = params_to_insert['fragpipe_value']

    # Consider FragPipe params splits (-hi, -lo)
    for msfrg_param, group in params_to_insert.groupby('msfragger_param'):

        if len(group) > 1:

            # Handle split parameters
            if "remove_precursor_range" in msfrg_param:
                new_params = ','.join([
                    str(_) for _ in sorted(group['fragpipe_value'].tolist())
                ])
            else:
                new_params = ' '.join([
                    str(_) for _ in sorted(group['fragpipe_value'].tolist())
                ])

            for idx, row in group.iterrows():
                params_to_insert.at[idx, 'msfragger_value_mapped'] = new_params

        else:
            continue

    # Consider boolian values differences (true/false vs 1/0)
    bool_map = {'true': '1', 'false': '0'}

    params_to_insert['msfragger_value_mapped'] = (
        params_to_insert['msfragger_value_mapped']
        .replace(bool_map)
    )

    # Set mass_offsets
    params_to_insert.loc[
        params_to_insert['msfragger_param'] == 'mass_offsets',
        'msfragger_value_mapped'
    ] = '0.0'

    # Correct mass_offsets_detailed
    #print(params_to_insert)
    corrected = (
        params_to_insert.loc[
            params_to_insert['msfragger_param'] == 'mass_offsets_detailed',
            'msfragger_value_mapped'
        ]
        .str.replace('\\', '')
        .values[0]
    )

    params_to_insert.loc[
        params_to_insert['msfragger_param'] == 'mass_offsets_detailed',
        'msfragger_value_mapped'
    ] = corrected

    #debug
    #params_to_insert.to_csv("params/debug_params_map.csv", sep="\t", index=False)

    # Write mew MSFragger params file with param values mapped from FragPipe
    var_mods_added = False


    mapped_lookup = dict(zip(
        params_to_insert['msfragger_param'],
        params_to_insert['msfragger_value_mapped']
    ))

    with open(msfrg_dmo_params_file, 'w') as file:

        for line in mf_params_lines:

            if '=' in line:

                param_name = line.split(' = ')[0]

                # insert all custom variable modifications before a commented list of variable mods in params file
                # the default msfragger variable modifications ("15.9949 M 3" & "42.0106 [^ 1") were manually comented in the original file
                if (
                    param_name.startswith("# variable_mod_")
                    and len(var_mods_list) > 0
                    and not var_mods_added
                ):

                    for var_mod_line in var_mods_list:
                        file.write(f"{var_mod_line}\n")

                    var_mods_added = True

                # handle fixed mods - override default fix mod values if needed
                if (
                    param_name.startswith("add_")
                    and "fixmods_list" in custom_params
                ):
                    # silence the default Carbamidomethilation unless exists in fixmods_list
                    if param_name.startswith("add_C_cysteine") and all( "add_C_cysteine" not in x for x in custom_params["fixmods_list"] ):
                        file.write( "add_C_cysteine = 0.0\n" )
                        continue

                    for fixmod in custom_params["fixmods_list"]:#.split(","):

                        if param_name.startswith(fixmod.split(" = ")[0]):
                            file.write(
                                f"{param_name} = {fixmod.split(' = ')[-1]}\n"
                            )

                    continue

                if param_name in custom_params:  # think for parm_names in custom_params
                    custom_value = custom_params[param_name]
                    file.write(f"{param_name} = {custom_value}\n")

                elif param_name in mapped_lookup:

                    file.write(f"{param_name} = {mapped_lookup[param_name]}\n")

                else:
                    file.write(line)

            else:
                file.write(line)    