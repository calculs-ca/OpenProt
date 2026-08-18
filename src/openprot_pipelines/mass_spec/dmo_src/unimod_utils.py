import numpy as np
import pandas as pd
from pyteomics.mass.unimod import Unimod
from sqlalchemy import text
import json
from pyteomics import mass
from openprot_pipelines.mass_spec.dmo_src.dmo_utils import parce_yaml

import json

def db_execute_fetch(db, query):
        result = db.execute(text(query)).fetchall()
        return result

def update_ptmfactory_pipeline(ptmfactory_old_path, ptmfactory_new_path):

    def update_ptmfactory(data):
        "Form ~ptmFactory-4.12.14 to ~modificationFactory-5.0.42"
        map_keys={"ptmMap":"modificationMap", 
                    "type": "modificationType", 
                    "shortName":"shortName", "name":"name",
                    "atomChainAdded":"atomChainAdded", "atomChain":"atomChain", "atomSymbol":"atomSymbol", "isotope":"isotope", "mass1":"mass", "stringValue1":"stringValue",
                    "atomChainRemoved":"atomChainRemoved", "pattern":"pattern", "length":"length", "residueTargeted":"residueTargeted","residue":"residue", "cvTerm":"unimodCvTerm"
                    }
        # filterout unchanged keys
        tmp = map_keys.copy()
        for k1, k2 in tmp.items(): 
            if k1==k2: del map_keys[k1]
        del tmp
        # other actions per mod
        remove_keys = ["cvTerm"]
        add_keys_nested = {"unimodCvTerm":"value"} 
        add_keys = ["category", "psiModCvTerm", "ambiguityKey"]
        remap_key_values = {}
        remap_key_values = {"type":{ # _ replace with residue
            0:"modaa",#"_",
            1:"modn_protein",#"Protein N-terminus",
            2:"modnaa_protein",#"Protein N-terminus starting with _",
            3:"modc_protein",#"Protein C-terminus",
            4:"modcaa_protein",#"Protein C-terminus ending with _",
            5:"modn_peptide",#"Peptide N-terminus",
            6:"modnaa_peptide",#"Peptide N-terminus starting with _",
            7:"modc_peptide",#"Peptide C-terminus",
            8:"modcaa_peptide",#"Peptide C-terminus ending with _",
        }}

        
        # define renaming function
        def rename_keys(obj, rename_map):
            if isinstance(obj, dict):
                return {
                    rename_map.get(k, k): rename_keys(v, rename_map)
                    for k, v in obj.items()
                }
            elif isinstance(obj, list):
                return [rename_keys(i, rename_map) for i in obj]
            else:
                return obj
            
        # new
        ptmfactory={map_keys["ptmMap"]:{}}
        # modify
        for mod_name, mod_dict in data["ptmMap"].items():
            no_cv = False
            # rename
            new_mod_dict = rename_keys(mod_dict, map_keys)
            # remap
            if len(remap_key_values)!=0:
                for k, d in remap_key_values.items():
                    v = d[new_mod_dict[map_keys[k]]]
                    new_mod_dict[map_keys[k]] = v
            # add
            if len(add_keys_nested)!=0:
                for k, v in add_keys_nested.items():
                    if k=="unimodCvTerm" and v=="value":
                        if k in new_mod_dict:
                            new_mod_dict[k][v]=str(new_mod_dict["mass"]) # or can be null
                        else:
                            print(f"'{mod_name}' has no 'cvTerm' key!")
                            no_cv = True
                            continue
            if len(add_keys)!=0:
                for k in add_keys:
                    if k=="category":
                        new_mod_dict[k]="Common" #default to all, even if not true
                    if k=="ambiguityKey":
                        new_mod_dict[k]=str(new_mod_dict["mass"])
                    if k=="psiModCvTerm" and not no_cv:
                        new_mod_dict[k] = new_mod_dict["unimodCvTerm"].copy() # default to all is copy of unimod, but change to MOD
                        new_mod_dict[k]["ontology"] = "MOD"
                        new_mod_dict[k]["accession"] = new_mod_dict[k]["accession"].replace("UNIMOD:", "MOD:")
                    
            # remove
            if len(remove_keys)!=0: 
                for r in remove_keys: 
                    if r in new_mod_dict:
                        del new_mod_dict[r]
            # update
            ptmfactory[map_keys["ptmMap"]].update({mod_name: new_mod_dict})
        
        # global
        # "PsiModMap" - gather mod names of same psi - ignore, as mock values are in "psiModCvTerm"
        # append remaining
        for k, v in data.items():
            if k not in ["ptmMap"]:
                ptmfactory[k]=v
        return ptmfactory

    def skip_key(data, del_key, mod=True,  mod_root_key="modificationMap"):
        tmp = data.copy()
        if mod:
            for k, v in data[mod_root_key].items():
                if k==del_key:
                    del tmp[k]
        else:
            del tmp[del_key]
        return tmp

    # load
    with open(ptmfactory_old_path, 'r') as file:
        ptmfactory = json.load(file)

    # rename, remap, add or remove
    ptmfactory_updated = update_ptmfactory(ptmfactory)

    # quick fix of something causing bugs by 'userColors' key
    ptmfactory_updated_skip = skip_key(ptmfactory_updated, del_key='userColors', mod=False)

    # save
    with open(ptmfactory_new_path, "w") as f:
        json.dump(ptmfactory_updated_skip, f, indent=2)

    return ptmfactory_updated_skip

def remove_forbidden(s, repl="_"):
    # snakemake forbidden symbols in shell
    forbidden = ["(", ")", "'", '"', "$", "`", "*", "&", ",", "<", ">", "®"]
    for c in forbidden:
        s = s.replace(c, repl)
    return s

def get_position_maps(db):
    rows = db_execute_fetch(db, "SELECT * FROM Position")

    position_id_map = dict(rows)

    peptide_term_id = [i for i, txt in position_id_map.items() if "Any " in txt]
    protein_term_id = [i for i, txt in position_id_map.items() if "Protein" in txt]
    aa_term = ["N-term", "C-term"]

    return position_id_map, peptide_term_id, protein_term_id, aa_term


def compute_scope_and_prefix(
    aa,
    position,
    peptide_term_id,
    protein_term_id,
    aa_term,
    position_id_map
):
    scope = (
        "peptide" if position in peptide_term_id
        else "protein" if position in protein_term_id
        else "*"
    ) if aa in aa_term or (position in peptide_term_id or position in protein_term_id) else None

    if aa in aa_term:
        prefix = "modn" if aa == "N-term" else "modc" if aa == "C-term" else ""
    else:
        prefix = (
            "modnaa" if "N-term" in position_id_map.get(position, [])
            else "modcaa"
        ) if scope else "modaa"

    return scope, prefix


def build_atom_chains(composition):
    atomChainAdded = [
        {"atomSymbol": atom, "isotope": 0}
        for atom, n in composition.items() if n > 0 for _ in range(n)
    ]
    atomChainRemoved = [
        {"atomSymbol": atom, "isotope": 0}
        for atom, n in composition.items() if n < 0 for _ in range(-n)
    ]
    return atomChainAdded, atomChainRemoved

def build_unimod_ptm_factory(
    old_mods,
    user_mods,
    old_overwrite_unimod,
    unimodFactory
):
    db = Unimod()
    unimod_mods = np.array(db.mods)

    position_id_map, peptide_term_id, protein_term_id, aa_term = get_position_maps(db)
    
    # unimod data to ptmfactory
    # full_name + of residue = name
    # map specificity = modificationType
    # code_name (lowercase) = shortName
    # monoisotopic_mass = mass
    # - neutralLosses
    # - reporterIons
    # specificity (index 0=trypsin) = pattern
    # composition = atomChainAdded/atomChainRemoved
    # unimod id = unimodCvTerm/psiModCvTerm
    # <> = category
    # monoisotopic_mass str = ambiguityKey

    def build_ptm_dict(
        aa,
        position,
        peptide_term_id,
        protein_term_id,
        aa_term,
        position_id_map,
        mod_name,
        mod_mass,
        composition,
        modification_id
    ):
        
        # Determine the scope
        # AA can be on N-term acording to position but not be coded as aa_term. Correct for this
        # ecode such aa with scope corresponding to position, prefix as modcaa or modnaa (done) and specify aa in residueTargeted (done)
        # but leave name with only aa
        scope, prefix = compute_scope_and_prefix(
            aa, position,
            peptide_term_id,
            protein_term_id,
            aa_term,
            position_id_map
        )

        if scope:
            name = f"{mod_name} of {aa}" if prefix in ["modnaa", "modcaa"] or scope == "*" else f"{mod_name} of {scope} {aa}"
            scope = "peptide" if scope == "*" else scope
            modificationType = f"{prefix}_{scope}" if prefix else ""
        else:
            name = f"{mod_name} of {aa}"
            modificationType = prefix

        name = remove_forbidden(name)
        short_name = f'U:{modification_id}'

        atomChainAdded, atomChainRemoved = build_atom_chains(composition)

        ptm_dict = {
            "name": name,
            "modificationType": modificationType,
            "shortName": short_name,
            "mass": mod_mass,
            "neutralLosses": [],
            #"reporterIons": [],
            "pattern": {"length": 0},
            "ambiguityKey": str(mod_mass),
            "category": "Common",
            "atomChainAdded": {"atomChain": [], "mass": -1.0},
            "atomChainRemoved": {"atomChain": [], "mass": -1.0},
            "unimodCvTerm": {
                "ontology": "UNIMOD",
                "accession": f"UNIMOD:{modification_id}",
                "name": mod.code_name,
                "value": str(mod_mass)
            },
            "psimodCvTerm": {
                "ontology": "PSI-MOD",
                "accession": f"MOD:{modification_id}",
                "name": mod.code_name,
                "value": str(mod_mass)
            }
        }

        if aa not in aa_term:
            ptm_dict["pattern"]["residueTargeted"] = {"0": [aa]}

        if atomChainAdded:
            ptm_dict["atomChainAdded"] = {
                "atomChain": atomChainAdded,
                "mass": mass.calculate_mass(
                    formula="".join([f"{atom}{n}" for atom, n in composition.items()])
                ),
                "stringValue": "".join([f"{atom}({n})" for atom, n in composition.items()])
            }

        if atomChainRemoved:
            ptm_dict["atomChainRemoved"] = {
                "atomChain": atomChainRemoved,
                "mass": mass.calculate_mass(
                    formula="".join([f"{atom}{n}" for atom, n in composition.items()])
                ),
                "stringValue": "".join([f"{atom}({n})" for atom, n in composition.items()])
            }

        return name, ptm_dict

    ptmFactory = {"modificationMap": {}, "defaultModsSorted": False, "usersModsSorted": False}
    userMods = []

    for mod in unimod_mods:
        modification_id = mod.id
        mod_name = mod.full_name

        pos_query=f"SELECT s.position_id FROM specificity s WHERE s.modification_id = {modification_id}"
        positions = [_[0] for _ in db_execute_fetch(db, pos_query)]

        aa_query=f"SELECT s.amino_acid FROM specificity s WHERE s.modification_id = {modification_id}"
        amino_acids = [_[0] for _ in db_execute_fetch(db, aa_query)]

        mod_mass = mod.monoisotopic_mass
        composition = mod.composition

        for aa, position in zip(amino_acids, positions):
            name, ptm_dict = build_ptm_dict(
                aa, position,
                peptide_term_id,
                protein_term_id,
                aa_term,
                position_id_map,
                mod_name,
                mod_mass,
                composition,
                modification_id
            )
            ptmFactory["modificationMap"][name] = ptm_dict
            userMods.append(name)

    if user_mods:
        with open(user_mods, 'r') as file:
            user_mods_dict = json.load(file)

        for name, ptm_dict in user_mods_dict["modificationMap"].items():
            ptmFactory["modificationMap"][name] = ptm_dict
            userMods.append(name)

    defaultMods = []

    if old_mods:
        with open(old_mods, 'r') as file:
            old_mods_dict = json.load(file)

        for name, ptm_dict in old_mods_dict["modificationMap"].items():
            if name in ptmFactory["modificationMap"]:
                if old_overwrite_unimod:
                    ptmFactory["modificationMap"][name] = ptm_dict
                    del ptmFactory["modificationMap"][name]["reporterIons"]
            else:
                ptmFactory["modificationMap"][name] = ptm_dict
                del ptmFactory["modificationMap"][name]["reporterIons"]
                defaultMods.append(name)

        if len(old_mods_dict["userMods"]) > 0:
            userMods += old_mods_dict["userMods"]

    ptmFactory["defaultMods"] = defaultMods
    ptmFactory["userMods"] = userMods

    # fix ADP-ribo-H and ADP-ribo-Y missing from unimod
    adp_ref = ptmFactory["modificationMap"]["ADP-ribo-T"].copy()

    adp_ref_1 = adp_ref.copy()
    adp_ref_1["name"] = "ADP-ribo-H"
    adp_ref_1["pattern"]["residueTargeted"]["0"] = ["H"]
    ptmFactory["modificationMap"]["ADP-ribo-H"] = adp_ref_1

    adp_ref_2 = adp_ref.copy()
    adp_ref_2["name"] = "ADP-ribo-Y"
    adp_ref_2["pattern"]["residueTargeted"]["0"] = ["Y"]
    ptmFactory["modificationMap"]["ADP-ribo-Y"] = adp_ref_2

    with open(unimodFactory, "w") as f:
        json.dump(ptmFactory, f, indent=2)

def customize_unimod_table(
        unimod_mininfo,
        unimod_exclude,
        unimod_include,
        output_path
):
    # check if file path was passed
    if isinstance(unimod_mininfo, str):
            unimod_mininfo = pd.read_csv(unimod_mininfo, sep="\t")

    # filter unimod
    unimod_mininfo_filt = unimod_mininfo.copy()

    n_excl_exp = 0
    mask_exclude = pd.Series(False, index=unimod_mininfo.index)

    # assume exclusion lists do not overlap
    if unimod_exclude:
        for col, patterns in unimod_exclude.items():
            if patterns:
                regex = "|".join(patterns)  # combine patterns
                m = unimod_mininfo[col].str.contains(regex, na=False)
                mask_exclude |= m
                n_excl_exp += m.sum()

    unimod_mininfo_filt = unimod_mininfo.loc[~mask_exclude]

    n_excl = len(unimod_mininfo) - len(unimod_mininfo_filt)

    print(
        f"Before filter {len(unimod_mininfo)}, "
        f"asked to exclude {n_excl_exp}, actually excluded {n_excl}"
    )

    # add back mods from inclusion list
    if unimod_include:
        n_incl_exp = len(unimod_include)

        if n_incl_exp > 0:
            add = unimod_mininfo.loc[
                unimod_mininfo["unimodFactory_name"].isin(unimod_include)
            ]

            unimod_mininfo_filt = (
                pd.concat([unimod_mininfo_filt, add])
                .drop_duplicates()
                .reset_index(drop=True)
            )

            n_incl = len(add)
            n_final = len(unimod_mininfo_filt)

            print(
                f"Asked to add {n_incl_exp}, actually added {n_incl}, "
                f"full after deduplication {n_final}"
            )

        # get unimodFactory unimod incompatible names
        unimod_include_absent = [mod for mod in unimod_include if mod not in unimod_mininfo["unimodFactory_name"].tolist()]
        if len(unimod_include_absent)>0:
            raise ValueError(f"Mods absent from unimod names {unimod_include_absent}")

    unimod_mininfo_filt.to_csv(output_path, sep="\t", index=False)


def build_unimod_mininfo_table(
    output_path,
    unimod_exclude=None,
    unimod_include=None
):
    db = Unimod()
    unimod_mods = np.array(db.mods)

    position_id_map, peptide_term_id, protein_term_id, aa_term = get_position_maps(db)

    unimod_mininfo = []

    for mod in unimod_mods:
        modification_id = mod.id
        mod_name = mod.full_name
        short_name = f'U:{modification_id}'
        mass = mod.monoisotopic_mass

        pos_query=f"SELECT s.position_id FROM specificity s WHERE s.modification_id = {modification_id}"
        positions = [_[0] for _ in db_execute_fetch(db, pos_query)]

        aa_query=f"SELECT s.amino_acid FROM specificity s WHERE s.modification_id = {modification_id}"
        amino_acids = [_[0] for _ in db_execute_fetch(db, aa_query)]

        for aa, position in zip(amino_acids, positions):
            # correct for mods on terminy but specific aa
            # * - where specificity is C/N-term and position is Anywhere - same as n*, c*, [*, ]*
            scope, prefix = compute_scope_and_prefix(
                aa, position,
                peptide_term_id,
                protein_term_id,
                aa_term,
                position_id_map
            )

            if scope:
                #name = f"{mod_name} of {aa}"
                name = f"{mod_name} of {aa}" if prefix in ["modnaa", "modcaa"] or scope=="*" else f"{mod_name} of {scope} {aa}"
                scope = "peptide" if scope == "*" else scope
                modificationType = f"{prefix}_{scope}" if prefix else ""
            else:
                name = f"{mod_name} of {aa}"
                modificationType = prefix

            name = remove_forbidden(name)

            unimod_mininfo.append([
                mod_name, aa, scope, mass,
                modificationType, name,
                modification_id, short_name
            ])

    unimod_mininfo = pd.DataFrame(
        unimod_mininfo,
        columns=[
            "full_name","specificity","position_scope",
            "monoisotopic_mass","modificationType",
            "unimodFactory_name","modification_id","code_name"
        ]
    )
    # fix ADP-ribo-H and ADP-ribo-Y missing from unimod
    # take ADP-reibo-T as reference
    add_residues=['H','Y']
    # reference row
    ref_row = unimod_mininfo[
        unimod_mininfo['unimodFactory_name'] == 'ADP  Ribose addition of T'
    ].iloc[0]
    adp_rescue = pd.DataFrame([
        {
            col: (
                str(ref_row[col]).replace('T', aa)
                if col in ['specificity', 'unimodFactory_name']
                else ref_row[col]
            )
            for col in unimod_mininfo.columns
        }
        for aa in add_residues
    ])
    unimod_mininfo = pd.concat([unimod_mininfo, adp_rescue], ignore_index=True)

    customize_unimod_table(
        unimod_mininfo,
        unimod_exclude,
        unimod_include,
        output_path)
    
def custom_dmo_mods(unimod_mininfo,mod_excl_def, mod_include):
    unimod_mininfo = pd.read_csv(unimod_mininfo, sep='\t')
    unimod_exclude = parce_yaml(mod_excl_def)
    unimod_mininfo_filt = unimod_mininfo.copy()
    mask_exclude = pd.Series(False, index=unimod_mininfo.index)
    for col, patterns in unimod_exclude.items():
            if patterns:
                if patterns not in mod_include:
                    regex = "|".join(patterns)  # combine patterns
                    m = unimod_mininfo[col].str.contains(regex, na=False)
                    mask_exclude |= m
    unimod_mininfo_filt = unimod_mininfo.loc[~mask_exclude]
    return unimod_mininfo_filt
