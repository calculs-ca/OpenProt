from pyteomics.mass import Unimod
from datetime import datetime
from pathlib import Path
import json
import os
import pandas as pd
from glob import glob


def parce_yaml(file):
    import yaml
    return yaml.safe_load(open(file, "r"))

def get_custom_params(samples_df, dataset, sample, param_name):
    """
    Get custom parameter value for MSFragger for given dataset and sample from samples dataframe.
    """
    value = samples_df.loc[((samples_df["#dataset_identifier"] == dataset)&(samples_df["experiment_name"] == sample)) , param_name]
    if len(value) == 0:
        raise ValueError(f"Dataset {dataset} not found in samples dataframe.") # or sample {sample} 
    else:
        return value.values[0]

def map_mods_to_unimod(mods_list, MODS_MAP):
    mods_list = [s.strip() for s in mods_list]# strip tailing spaces
    map_mods = parce_yaml(MODS_MAP)
    return [map_mods[mod] for mod in mods_list]

def get_mapped_mods(dataset, sample, param_name, SAMPLES_DF, MODS_MAP):
    mods_str = get_custom_params(SAMPLES_DF, dataset, sample, param_name)
    mods_list = mods_str.split(", ")
    return map_mods_to_unimod(mods_list, MODS_MAP)

def get_massoffsets_names(ptm_table): #, name_col="full_name", scope_col = "position_scope", residues_col="specificity"):
    # names has to correspond to "full_name of position_scope (if any) specificity" per residue
    df = pd.read_csv(ptm_table,sep="\t")
    return df["unimodFactory_name"].tolist()

def get_max_abs_offset(ptm_table, mass_col="monoisotopic_mass", mass_tol=1000):
    # make sure import mass filter sets to number much higher than max mass offset (basicaly, disable filter)
    df = pd.read_csv(ptm_table,sep="\t")
    return (abs(df[mass_col])).max()+mass_tol

def normalized_enzyme_list(enzyme):
    # copied on 29-05-26 from  https://github.com/calculs-ca/OpenProt/blob/dev/src/openprot_pipelines/mass_spec/samplesheets.py#L9
    if "Trypsin" in enzyme:
        enz = 'T'
    elif "Chymotrypsin" in enzyme:
        enz = "CT"
    elif "Glu-C" in enzyme:
        enz = "GC"
    elif "Lys-C" in enzyme:
        enz = "LC"
    elif enzyme == '':
        enz = ''
    elif enzyme == 'Trypsin (no P rule), Chymotrypsin':
        enz = "TnP-CT"
    else:
        return 'NA'

    if '(no P rule)' in enzyme:
        enz += 'nP'
    return enz

def filter_deeplc_unsupported_mods(mods_file):
    import json
    import pandas as pd

    # atoms supported by DeepLC
    # https://www.nature.com/articles/s41592-021-01301-5#Sec7
    supported_atoms = ['C', 'H', 'N', 'O', 'P', 'S']

    with open(mods_file, 'r') as file:
        data = json.load(file)

    unsupported_mods = {}

    for mod_name, mod_info in data['modificationMap'].items():

        for atom_info in mod_info['atomChainAdded']['atomChain']:
            atom = atom_info['atomSymbol'].split('[')[0]

            if atom not in supported_atoms:
                unsupported_mods[mod_name] = mod_info['shortName']
                break

        for atom_info in mod_info['atomChainRemoved']['atomChain']:
            atom = atom_info['atomSymbol'].split('[')[0]

            if atom not in supported_atoms:
                unsupported_mods[mod_name] = mod_info['shortName']
                break
    return unsupported_mods