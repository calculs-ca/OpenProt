import pandas as pd
import ast
import glob
import re
import numpy as np
import warnings
from pandas.errors import PerformanceWarning
warnings.simplefilter("ignore", PerformanceWarning)

term_nt_map_ct_tsv = "/project/def-xroucou/openprot-v3/ms/entrap/output/entrap-SC-TnP/term_nt_map_ct.tsv"

term_df = pd.read_csv(term_nt_map_ct_tsv, sep="\t")

# Convert string representations of lists to actual lists
for col in ["term", "prot_seq_id_nc", "prot_seq_id_can", "org_header"]:
    term_df[col] = term_df[col].apply(
        lambda x: ast.literal_eval(x)
        if isinstance(x, str) and x.startswith("[") and x.endswith("]")
        else x
    )

term_nt_map_ct = (term_df.set_index("peptide")[["term", "prot_seq_id_nc", "prot_seq_id_can", "org_header"]].T.to_dict("list"))

#print(term_nt_map_ct)

### ---- check non-canon filtered

print("checking all final-nc-detection")

nc_files = "/project/def-xroucou/openprot-v3/ms/SC-g-a-filter/output/*/final-nc-detection.tsv"
nc_files = glob.glob(nc_files)

print(len(nc_files))

df = pd.concat([pd.read_csv(f, sep="\t") for f in nc_files], ignore_index=True)

print(len(df))

#print(df.head())

def get_pep(peptidoform):
    return re.sub(r"[^A-Z]", "", peptidoform.replace('UNIMOD','')).split("/")[0] #same peptide may have diff charge, so we need to remove it


df['peptide'] = df['peptidoform'].apply(get_pep)
df["pep_remaped"] = df["peptide"].apply(lambda x: x in list(term_nt_map_ct.keys()))

print(df["pep_remaped"].value_counts())

print(df["rescue_term_nt"].value_counts())

### ---- check ms2rescore

print("checking all non-entr ms2r")

ms2r_files = "/project/def-xroucou/openprot-v3/ms/SC-g-a/output/*-s0/ms2out.psms.tsv"

ms2r_files = glob.glob(ms2r_files)
print(len(ms2r_files))

pep_remaped = []
psm = []
pep_seq_remap = []
ms2r_files_pep_remap = []
pep_remap_pep = []
pep_remap_anytermmod = []
for f in ms2r_files:
    df = pd.read_csv(f, sep="\t")
    psm.append(len(df))
    #print(len(df))

    df['peptide'] = df['peptidoform'].apply(get_pep)
    df["pep_remaped"] = df["peptide"].apply(lambda x: x in list(term_nt_map_ct.keys()))
    df["anytermmod"] = df["peptidoform"].apply(lambda x: "]-" in x or "-[" in x)

    pep_remaped.append(len(df[df.pep_remaped]))

    pep_seq_remap += df[df.pep_remaped].peptide.tolist()

    if len(df[df.pep_remaped]): ms2r_files_pep_remap.append(f)

    pep_remap_pep.append(df[df.pep_remaped].pep.tolist())

    pep_remap_anytermmod.append(len(df[(df.pep_remaped)&(df.anytermmod)]))

    # no TMT
    if len(df[(df.pep_remaped)&(df.anytermmod)&(~df.peptidoform.str.contains("[UNIMOD:737]"))])>0:
        print(f)
        print(df[(df.pep_remaped)&(df.anytermmod)&(~df.peptidoform.str.contains("[UNIMOD:737]"))].iloc[0])
        break


pep_seq_remap = set(pep_seq_remap)
pep_remap_peps = [pep for peps in pep_remap_pep for pep in peps]

print("number of psms", sum(psm))
print("number of psms with potential peptides to remap", sum(pep_remaped))
print("number of psms with any terminal modification AND potential peptides to remap", sum(pep_remap_anytermmod))
print("number of files with psms of potential peptides to remap", len(ms2r_files_pep_remap))
print("number of deduplicated peptides to remap", len(pep_seq_remap))
print("mean of PEP of psms of potential peptides to remap", np.mean(pep_remap_peps))
#print(ms2r_files_pep_remap)
#print(pep_seq_remap)