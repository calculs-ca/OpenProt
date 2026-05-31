from pyteomics.mass import Unimod
from datetime import datetime
from pathlib import Path
import json
import os
import pandas as pd
from glob import glob
import yaml

def parce_yaml(file):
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