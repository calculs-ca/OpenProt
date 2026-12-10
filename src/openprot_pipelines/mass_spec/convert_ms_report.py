from dry_pipe import DryPipe


@DryPipe.python_call()
def convert_report(filtered_peptideshaker_report, converted_peptideshaker_report, modFactory):
    
    import pandas as pd
    import pyteomics.auxiliary as aux
    import json

    def _cleanup_protein_ids(prot_ids):

        return [pid for pid in prot_ids.split(',')]

    def _is_decoy(value):
        return True if value==1 else False if value==0 else 'wtf'
    
    def _replace_term(mod_seq):
        parts = mod_seq.split('-')

        nterm = None
        cterm = None

        # detect N-term
        if len(parts) > 1 and parts[0].startswith("U:"):
            nterm = parts.pop(0)

        # detect C-term
        if len(parts) > 1 and parts[-1].startswith("U:"):
            cterm = parts.pop(-1)

        core = "-".join(parts)

        result = []

        if nterm:
            result.append(f"[{nterm}]-")

        result.append(core)

        if cterm:
            result.append(f"-[{cterm}]")

        return "".join(result)

    cols_tsv = ["spectrum_id","peptidoform", "score","protein_list","is_decoy", "charge", "sequence", "retention_time", "precursor_mz", "probabilistic_ptm_score"]    
    cols_report = ["Spectrum Title", "Modified Sequence", "Confidence [%]", "Protein(s)", "Decoy", "Identification Charge", "Sequence", "RT", "m/z", "Probabilistic PTM score"] #@ take Confidence [%] as score according to Seb code
    cols_report_tsv = dict(zip(cols_report, cols_tsv))

    psm_attrs = pd.read_csv(filtered_peptideshaker_report, sep="\t")
    #@ select columns for tsv and rename
    df = psm_attrs[list(cols_report_tsv.keys())].rename(columns=cols_report_tsv)
    #@ correct formating and types
    df["spectrum_id"] = df["spectrum_id"].astype(str)  #apply(lambda x: re.search(r"\.(\d+)\.", x).group(1) )
    #df["spectrum_id"] = df["spectrum_id"].astype(int)
    df["score"] = df["score"].astype(float)
    df["protein_list"] = df["protein_list"].apply(_cleanup_protein_ids)
    # select most likely match header
    #df["protein_list"] = df.apply(lambda x: _get_true_header(x['protein_list'], x['sequence']), axis=1)
    df["is_decoy"] = df["is_decoy"].apply(_is_decoy)
    df["charge"] = df["charge"].astype(int)
    df["retention_time"] = df["retention_time"].astype(float)
    df["precursor_mz"] = df["precursor_mz"].astype(float)
    #df["probabilistic_ptm_score"] = df["probabilistic_ptm_score"].astype(float)
 
    # replace breakets
    df["peptidoform"] = df["peptidoform"].str.replace(r'^NH2-', '', regex=True).str.replace(r'-COOH.*$', '', regex=True).str.replace(r'<([^<>]+)>', r'[\1]', regex=True)
    # rename n/c-term modifications
    df["peptidoform"] = df["peptidoform"].apply(lambda x: _replace_term(x) if "-" in x else x)

    # --- patch probable, but not nesseseraly, a bug ---
    notu_shortnames={'[dimeth]':"U:330", '[cm]':"U:5"}
    for notu, ush in notu_shortnames.items():
        df["peptidoform"] = df["peptidoform"].str.replace(notu, ush)

    # flag modifications that could be FP for internal peptides - filter them out after
    modf = json.load(open(modFactory, 'r'))
    # select protein terminal
    mod_map={mod_name: f"[{mod_d['shortName']}]" for mod_name, mod_d in modf['modificationMap'].items() if "protein N-term" in mod_name or "protein C-term" in mod_name }
    mod_term_u = list(mod_map.values())
    df["prot_term_mod"] = df["peptidoform"].apply(lambda x: any(mod in x for mod in mod_term_u))
    print(f"Number of protein-term-modified peptides: {df['prot_term_mod'].value_counts()}")
        
    # add charge
    df["peptidoform"] = df["peptidoform"] + "/" + df["charge"].astype(str)
    # calculate qval
    df = aux.target_decoy.qvalues(df,
                                key="score",
                                reverse=True,
                                is_decoy=(df.is_decoy),
                                q_label='qvalue',
                                formula=1,
                                full_output=True)
    # save
    df.to_csv(converted_peptideshaker_report, sep="\t", index = False)
