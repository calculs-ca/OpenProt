import os
import json
from pathlib import Path
import re
import ast
import pickle as pkl
from dry_pipe import DryPipe, TaskConf
from openprot_pipelines.mass_spec.dag import LOCAL_PROT_DBS
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk, has_too_many_mods
from openprot_pipelines.utils import TimeLogger
import math



def ms_filtration(dsl, ms_pipeline_instance_dir, experiment, ms_or_msdmo, task_conf_func):

    enzyme = experiment.normalized_enzyme_list
    sn = experiment.species_sn            

    entrap_instance_dir = os.environ.get("ENTRAP_INSTANCE_DIR", LOCAL_PROT_DBS)

    entrap_db_path = f"output/entrap-{sn}-{enzyme}"
    cannonical_seq_path = f"output/can-seq.{sn}"

    upstream_entrap_instance_dir = "ip40:/project/def-xroucou/openprot-v3/ms/entrap"



    ms_task_key_prefix = f"{ms_or_msdmo}-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}.{enzyme}"
    pg_dir = os.environ.get('PG_PIPELINE_DIR')

    if pg_dir is None:
        pg_dir = "/scratch/maxl/openprot-v3/prot-dbs"


    chunk_name = ms_pipeline_instance_dir.name


    psm_0 = f"output/{ms_task_key_prefix}-s0/ms2out.psms.tsv"
    psm_1 = f"output/{ms_task_key_prefix}-s1/ms2out.psms.tsv"
    psm_2 = f"output/{ms_task_key_prefix}-s2/ms2out.psms.tsv"
    psm_3 = f"output/{ms_task_key_prefix}-s3/ms2out.psms.tsv"
    

#    TASKS_MISSING_INPUTS_INCLUDED =  os.environ.get("TASKS_MISSING_INPUTS_INCLUDED")
#    if TASKS_MISSING_INPUTS_INCLUDED != "True":
#        for i_i in [psm_0, psm_1, psm_2, psm_3]:
#            if not os.path.exists(i_i):
#                return None

    upstream_ms_pipeline_instance_output = f"ip40:/project/def-xroucou/openprot-v3/{ms_or_msdmo}/{chunk_name}"

    return dsl.task(
        key=f"{ms_or_msdmo}-filter-{sn}-{experiment.dataset_identifier}-{experiment.experiment_name}",
        is_slurm_array_child=True,
        task_conf=task_conf_func()
    ).inputs(
        m2r_psms_0=dsl.file(psm_0).rsync(upstream_ms_pipeline_instance_output, into=f"/scratch/maxl/openprot-v3/{ms_or_msdmo}/{chunk_name}"),
        m2r_psms_1=dsl.file(psm_1).rsync(upstream_ms_pipeline_instance_output, into=f"/scratch/maxl/openprot-v3/{ms_or_msdmo}/{chunk_name}"),
        m2r_psms_2=dsl.file(psm_2).rsync(upstream_ms_pipeline_instance_output, into=f"/scratch/maxl/openprot-v3/{ms_or_msdmo}/{chunk_name}"),
        m2r_psms_3=dsl.file(psm_3).rsync(upstream_ms_pipeline_instance_output, into=f"/scratch/maxl/openprot-v3/{ms_or_msdmo}/{chunk_name}"),
        db_txt_1=dsl.file(f"{entrap_db_path}/prot_db_1.txt").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        db_txt_2=dsl.file(f"{entrap_db_path}/prot_db_2.txt").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        db_txt_3=dsl.file(f"{entrap_db_path}/prot_db_3.txt").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        fasta_1=dsl.file(f"{entrap_db_path}/prots-{sn}-{enzyme}-s1.fasta").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        fasta_2=dsl.file(f"{entrap_db_path}/prots-{sn}-{enzyme}-s2.fasta").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        fasta_3=dsl.file(f"{entrap_db_path}/prots-{sn}-{enzyme}-s3.fasta").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        kiwi=dsl.file(f"{entrap_db_path}/digested_db.txt").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        modFactory='$__pipeline_code_dir/dmo_params/mods/modificationFactory-5.0.42.json',
        term_nt_map_ct_tsv=dsl.file(f"{entrap_db_path}/term_nt_map_ct.tsv").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        canonicals_seq_pkl=dsl.file(f"{cannonical_seq_path}/canonicals_seq.pkl").rsync(upstream_entrap_instance_dir, into=entrap_instance_dir),
        prots_fasta=dsl.file(
            f"output/pg_gen-prot-fasta-for-species.{sn}/proteome-{sn}.fasta"
        ).rsync("ip40:/project/def-xroucou/openprot-v3/pg", into=pg_dir),
    ).outputs(
        c_tsv_1=dsl.file("c1.tsv"), 
        nc_tsv_1=dsl.file("nc1.tsv"),
        c_tsv_2=dsl.file("c2.tsv"), 
        nc_tsv_2=dsl.file("nc2.tsv"),
        c_tsv_3=dsl.file("c3.tsv"), 
        nc_tsv_3=dsl.file("nc3.tsv"),
        c_fdr_1=dsl.file("fdr_c1.tsv"), 
        nc_fdr_1=dsl.file("fdr_nc1.tsv"),
        c_fdr_2=dsl.file("fdr_c2.tsv"), 
        nc_fdr_2=dsl.file("fdr_nc2.tsv"),
        c_fdr_3=dsl.file("fdr_c3.tsv"), 
        nc_fdr_3=dsl.file("fdr_nc3.tsv"),
        can_final_id=dsl.file("final-c-detection.tsv", tags=['keep']),
        nc_final_id=dsl.file("final-nc-detection.tsv", tags=['keep']),
        intermediate_results=dsl.file("intermediates.tar.gz", tags=['keep'])
        
    ).calls(
        run_all_split
    ).calls(
        """
        #!/usr/bin/env bash            
        set -xe

        export JAVA_TOOL_OPTIONS=$OP_JAVA_TOOL_OPTIONS
                
        fdr_cmd="java -jar $FDR_BENCH_JAR_PATH -fold 1 -level peptide"

        $fdr_cmd -i $c_tsv_1 -pep $db_txt_1 -o $c_fdr_1
        $fdr_cmd -i $nc_tsv_1 -pep $db_txt_1 -o $nc_fdr_1

        $fdr_cmd -i $c_tsv_2 -pep $db_txt_2 -o $c_fdr_2
        $fdr_cmd -i $nc_tsv_2 -pep $db_txt_2 -o $nc_fdr_2

        $fdr_cmd -i $c_tsv_3 -pep $db_txt_3 -o $c_fdr_3
        $fdr_cmd -i $nc_tsv_3 -pep $db_txt_3 -o $nc_fdr_3
        """
    ).calls(
        filtration
    )()    


def dag(dsl):


    ms_or_msdmo = os.environ.get("MS_OR_MSDMO")
    if ms_or_msdmo is None:
        raise Exception("env var MS_OR_MSDMO must be defined, and set to 'ms' or 'msdmo'")
    
    task_env = {"PYTHONPATH": os.environ['PYTHONPATH']}

    task_env = {
        "PYTHONPATH": os.environ['PYTHONPATH'],
        "OP_JAVA_TOOL_OPTIONS": os.environ["OP_JAVA_TOOL_OPTIONS"],
        "MS2_VENV": "/ms2-venv",
        "APPTAINER_BIND": os.environ["APPTAINER_BIND"]
    }

    sbatch_options=os.environ["SBATCH_OPTIONS"].split(" ")
        
    def task_conf_func():
        if os.environ.get('MS_NO_SLURM') == "True":
            return TaskConf.default().override(extra_env=task_env)
        else:
            return TaskConf(
                executer_type="slurm",                
                extra_env=task_env,
                python_bin="/ms2-venv/bin/python3",
                container=os.environ.get("MS_CONTAINER"),
                command_before_task="module add apptainer" if os.environ.get("LOAD_APPTAINER_MODULE")=="True" else None,
                sbatch_options=sbatch_options
            )


    pipeline_instance_dir = Path(dsl.pipeline_instance_dir())    

    if not pipeline_instance_dir.name.endswith("-filter"):
        raise Exception(f"unexpected pipeline_instance_dir {pipeline_instance_dir}")

    chunk_name = pipeline_instance_dir.name[:-7]    

    # we assume the ms_pipeline_instancen_dir is a sibling, with name == chunk_name

    ms_pipeline_instance_dir = pipeline_instance_dir.parent.joinpath(chunk_name)

    studies_chunk = StudiesWorkChunk.create_from_chunk_name(chunk_name)

    studies_chunk.load_extra_filter_from_env_if_exists()

    experiments = studies_chunk.experiments_as_list()        

    dsl.logger.info("%s experiments in %s", len(experiments), pipeline_instance_dir.name)    

    def gen_all_tasks():        
        
        incomplete_inputs_count = 0
        
        for experiment in experiments:

            #if ms_or_msdmo == "msdmo" and has_too_many_mods(experiment):
            #    dsl.logger.debug(f'Skip {experiment.dataset_identifier} due to many modifications.')                
            #    continue            

            task =  ms_filtration(
                dsl, ms_pipeline_instance_dir, experiment, ms_or_msdmo, task_conf_func
            )

            if task is not None:                
                yield task
            else:
                incomplete_inputs_count += 1

        dsl.logger.info(f"INCOMPLETE_INPUTS: {incomplete_inputs_count} tasks with incomplete inputs")

    all_tasks = list(gen_all_tasks())

    yield from all_tasks

    yield dsl.task(
        key="filter-array",
        task_conf=task_conf_func()
    ).slurm_array_parent(
        children_tasks=all_tasks
    )()


def get_type(prots):
    if all(prot.endswith('_TM') for prot in prots):
        return 'NON CANONICAL'
    if any(prot.startswith('C') for prot in prots):
        return 'CANONICAL'
    elif any(prot.startswith('N') for prot in prots):
        return 'NON CANONICAL'
    else:
        print(prots)

def select_pep_head(lst, prefixes=['CT', 'NT', 'CE', 'NE']):
    for prefix in prefixes:
        match = next((item for item in lst if item.startswith(prefix) and item.endswith('_REVERSED') == False) , None)
        if match:
            return match
    
    print('WARNING NO HEAD FOUND', lst)

def strip_peptidoform(peptidoform):
    #return re.sub(r"[^A-Z]", "", peptidoform.replace('UNIMOD',''))
    return re.sub(r"[^A-Z]", "", peptidoform.replace('UNIMOD','')).split("/")[0] #same peptide may have diff charge, so we need to remove it

def clear_peptide(peptidoform, prot_list, seq_is_reversed, head_to_seq):
    pep = strip_peptidoform(peptidoform)

    # This part is added to still consider semi-tryptic peptides in FDRbench calculation (use the associated peptide in fdrbench db)

    if pep in seq_is_reversed:
        if seq_is_reversed[pep] == False:
            return pep
        else:
            good_head = select_pep_head(prot_list)
            return head_to_seq[good_head]
    else:
        good_head = select_pep_head(prot_list)
        return head_to_seq[good_head]

def scan_fasta_lookups(fasta, wanted_seqs, wanted_heads):
    """
    One sequential pass over the fasta, keeping only what the PSM table can ask about:

      seq_is_reversed: sequence -> its header ends with 'REVERSED', for sequences in wanted_seqs
      head_to_seq:     header -> sequence, for headers in wanted_heads

    The entrapment fastas hold ~39M peptide-sized records, so the whole-database
    seq->head / head->seq dicts (and the .fai pyfaidx needs for random access, which is
    as big as the fasta itself when records are this small) do not fit in the job's memory.
    A PSM table only ever asks about a few thousand keys.

    On duplicate sequences the last record wins, as the dict comprehensions this replaces did.
    """
    from Bio.SeqIO.FastaIO import SimpleFastaParser

    seq_is_reversed = {}
    head_to_seq = {}

    with open(fasta) as f:
        for header, seq in SimpleFastaParser(f):
            if seq in wanted_seqs:
                seq_is_reversed[seq] = header.endswith('REVERSED')
            if header in wanted_heads:
                # pyfaidx refused a fasta with duplicate headers, keep reporting them
                if header in head_to_seq:
                    raise Exception(f'duplicate header in {fasta}: {header}')
                head_to_seq[header] = seq

    return seq_is_reversed, head_to_seq

def clean_df(df, outfile):
    import pyteomics.auxiliary as aux
    
    df=df.sort_values('score', ascending=False) # bigger-better
    df.drop_duplicates('peptide', keep='first', inplace=True) # Keep best identification/peptide
    df=df.rename(columns={'qvalue': 'q_value'})


    df[['peptide','score','q_value']].to_csv(outfile, sep='\t', index=False)

def get_kiwi_dict(kiwi):
    kiwi_dict = {}
    with open(kiwi) as f:
        for line in f:
            parts = line.strip().split(', ')
            key = parts[0]
            value = parts[1]
            u = parts[3]
            if key not in kiwi_dict:
                kiwi_dict[key] = [[], None]
            kiwi_dict[key][0].append(value)
            kiwi_dict[key][1] = u
    return kiwi_dict


def check_term_mod(peptidoform, term, modf):
        
    if term=="n":
        is_n_term = ("]-" in peptidoform)
        if is_n_term:
            # select protein N-term modifications from factory/ptm table
            mod_prot_n=[f"[{mod_d['shortName']}]-".replace("U","UNIMOD") for mod_name, mod_d in modf['modificationMap'].items() if "protein N-term" in mod_name ]
            return any(mod in  peptidoform for mod in mod_prot_n)
        return 'None'
    if term=="c":
        is_c_term = ("-[" in peptidoform)
        if is_c_term:
            # select protein C-term modifications from factory/ptm table
            mod_prot_c=[f"-[{mod_d['shortName']}]".replace("U","UNIMOD") for mod_name, mod_d in modf['modificationMap'].items() if "protein C-term" in mod_name ]
            return any(mod in  peptidoform for mod in mod_prot_c)
        return 'None'
    return 'None'

def mark_header_ct_term_nt(df, term_nt_map_ct, kiwi_dict, prots_nc, modf):    

    def check_ct_term_nt_which_term(peptide):                

        #changed to tsv FAT
        #term_nt_map_ct = pkl.load(open(term_nt_map_ct_tsv, 'rb'))

        if peptide in term_nt_map_ct:
            return term_nt_map_ct[peptide][0] #n/c term
        # check semi-enzymatic
        is_semi_enz = peptide not in kiwi_dict
        if is_semi_enz:
            # check if semi-enz of peptides to rescue
            is_semi_enz_rescue = [pep for pep in term_nt_map_ct if peptide in pep]
            # check that always same term and does not become internal
            is_semi_enz_rescue_term = ["n" if pep.startswith(peptide) else "c" if pep.endswith(peptide) else "internal" for pep in is_semi_enz_rescue]
            if is_semi_enz_rescue and "internal" not in is_semi_enz_rescue_term and len(set(is_semi_enz_rescue_term))==1:
                # if nc marked as can is semi-enz, it now can map to many more proteins and thus may loos its potential "rescue" due to prot-term-mod
                # I assume that if full pep did not map to prot-term canonical peptides, than semi-enz form will not too...
                # to know if it is not mapping to internal non-canonical peptides, itterate through protein database on accessions abscent from can_list (list of canonical proteins accessions)
                # if matches are found only on either terminus - proceed                                
                term = is_semi_enz_rescue_term[0]
                pep_nonterm_match = any(((peptide in prot_seq) and not (prot_seq.startswith(peptide) if term=="n" else prot_seq.endswith(peptide))) 
                                        for prot_id, prot_seq in prots_nc.items())
                if not pep_nonterm_match:
                    return term
                
        return 'None'

    df['ct_term_nt_terminus'] = df['peptide'].apply(check_ct_term_nt_which_term)

    df['ct_term_nt'] = df['ct_term_nt_terminus']!='None'
    # protein N-term modification is expected only on N-term peptide
    # protein C-term modification is expected only on C-term peptide
    df['term_mod'] = df[['peptidoform', 'ct_term_nt_terminus']].apply(lambda x: check_term_mod(x['peptidoform'], x['ct_term_nt_terminus'], modf), axis=1)
    #df['correct_term'] = df['ct_term_nt_terminus'] == df['term_mod']
    df['correct_term'] = df['term_mod']!='None'
    df['rescue_term_nt'] = (df['ct_term_nt']) & (df['correct_term'])
    # mark rescued identifications by adding suffix to headers - this will be accounted in get_type()
    df['protein_list'] = df.apply(lambda x: [prot+"_TM" for prot in x['protein_list']] if x['rescue_term_nt'] else x['protein_list'], axis=1)
    return df
    
def split_results(rescored_peptides, c_tsv, nc_tsv, fasta, modf, term_nt_map_ct, kiwi_dict, prots_nc):

    import pandas as pd

    df = pd.read_csv(rescored_peptides, sep='\t')

    df = df[~df['is_decoy']] #Remove decoys

    df['protein_list'] = df['protein_list'].apply(ast.literal_eval)

    # the fasta is scanned for these keys only, they are all clear_peptide can look up
    wanted_seqs = {strip_peptidoform(peptidoform) for peptidoform in df['peptidoform']}
    wanted_heads = {prot for prot_list in df['protein_list'] for prot in prot_list}
    seq_is_reversed, head_to_seq = scan_fasta_lookups(fasta, wanted_seqs, wanted_heads)

    df['peptide'] = df.apply(
        lambda row: clear_peptide(row['peptidoform'], row['protein_list'], seq_is_reversed, head_to_seq),
        axis=1
        )

    del wanted_seqs, wanted_heads, seq_is_reversed, head_to_seq


    # Check if CT canbe reassigned to NT, in case it is a protein terminus full-enz-NT substing of non-terminal-CT ("semi-enzym CT") but has a terminal modification (best PSM)
    df = mark_header_ct_term_nt(df, term_nt_map_ct, kiwi_dict, prots_nc, modf) 

    # The categories are defined in modify_header
    # Iterate through all identifications and update type column
    df['TYPE'] = 'None'
    df['TYPE'] = df['protein_list'].apply(get_type)

    all_type = df['TYPE'].unique()
    if 'None' in all_type:
        print(f'WARNING some peptides do not have assigned type: {len(df[df["TYPE"] == "None"])}')

    canonicals = df[df['TYPE'] == 'CANONICAL']
    non_canonicals = df[df['TYPE'] == 'NON CANONICAL']
    print(f"All peptides n={len(df)}, canonical+non-canonical n={len(canonicals)+len(non_canonicals)}")

    clean_df(canonicals, c_tsv)
    clean_df(non_canonicals, nc_tsv)

@DryPipe.python_call()
def run_all_split(m2r_psms_1, c_tsv_1, nc_tsv_1, fasta_1,
                  m2r_psms_2, c_tsv_2, nc_tsv_2, fasta_2,
                  m2r_psms_3, c_tsv_3, nc_tsv_3, fasta_3, modFactory, term_nt_map_ct_tsv, kiwi, canonicals_seq_pkl, prots_fasta):
    
    print(f"will run all splits")
    
    from Bio import SeqIO
    import pandas as pd

    kiwi_dict = get_kiwi_dict(kiwi)

    canonicals_seq = pkl.load(open(canonicals_seq_pkl, 'rb'))
    prots_nc = {record.id: str(record.seq) for record in SeqIO.parse(prots_fasta, "fasta") if record.id not in canonicals_seq}

    modf = json.load(open(modFactory, 'r'))

    term_df = pd.read_csv(term_nt_map_ct_tsv, sep="\t")
    term_nt_map_ct = (term_df.set_index("peptide")[["term", "prot_seq_id_nc", "prot_seq_id_can", "org_header"]].T.to_dict("list"))


    with TimeLogger("split1") as tl:
        split_results(m2r_psms_1, c_tsv_1, nc_tsv_1, fasta_1, modf, term_nt_map_ct, kiwi_dict, prots_nc)
    with TimeLogger("split2") as tl:
        split_results(m2r_psms_2, c_tsv_2, nc_tsv_2, fasta_2, modf, term_nt_map_ct, kiwi_dict, prots_nc)
    with TimeLogger("split3") as tl:
        split_results(m2r_psms_3, c_tsv_3, nc_tsv_3, fasta_3, modf, term_nt_map_ct, kiwi_dict, prots_nc)


def get_entrapment_peptides(FILE):

    ent_pep = {}

    with open(FILE) as f:
        header = next(f).rstrip("\n").split("\t")
        i_sequence = header.index("sequence")
        i_peptide_type = header.index("peptide_type")

        for line in f:
            if not line.strip():
                continue
            fields = line.rstrip("\n").split("\t")
            sequence = fields[i_sequence]
            peptide_type = fields[i_peptide_type]

            if peptide_type == 'p_target':
                ent_pep[sequence] = True
            elif peptide_type == 'target':
                ent_pep[sequence] = False
            else:
                print(sequence, ' : Not Target NOR Entrapment')

    return ent_pep

# To remove entrapment peptide for the ranking
def remove_entrapment(df, ent_pep):
    df['is_entrapment'] = None
    for i, line in df.iterrows():
        peptide=line['peptide']
        if ent_pep[peptide] == True:
            df.at[i,'is_entrapment'] = True
        elif ent_pep[peptide] == False:
            df.at[i,'is_entrapment'] = False
    return df

def get_max_rank(FDR_df):
    sorted_df = FDR_df.sort_values(by='score', ascending=False)
    sorted_df['Rank'] = sorted_df['score'].rank(method='dense',ascending=False)
    sorted_df.reset_index(drop=True, inplace=True)
    first_index = sorted_df[sorted_df["paired_fdp"] > 0.01].index[0]  # Here we want to select the first rank where FDP is higher than 1%
    fdp_df = sorted_df[:first_index]                                    # We don't want to keep the higher rank if FDP goes back to <1%
    if len(fdp_df) == 0:
        return 0
    max_rank = max(fdp_df['Rank'])
    return max_rank


def get_proteins_ids(peptide, kiwi_dict, rescue_ct_term_nt, ct_term_nt_terminus, term_nt_map_ct, prots_nc):

    # term_nt_map_ct and prots_nc are built once by filtration() and passed down through get_final_df(),
    # this is called once per row so rebuilding them here re-read the tsv and the whole proteome every time

    if peptide in kiwi_dict:
        # check if peptide assigment to proteins have to be corrected to only-non-canonical
        # in case it was detected with protein terminal modification characteristic only to non-canonical proteins in list
        if (peptide in term_nt_map_ct) and rescue_ct_term_nt:
            return str(term_nt_map_ct[peptide][1]), 'enzymatic', kiwi_dict[peptide][1]
        
        return str(kiwi_dict[peptide][0]), 'enzymatic', kiwi_dict[peptide][1]
    else:
        # check if rescue needed - already accounted for semi-enz
        if rescue_ct_term_nt:
            # select only non-canonical acessions from prots list that start/end with this peptide
            term = ct_term_nt_terminus
            prots = [prot_id for prot_id, prot_seq in prots_nc.items() if (not (peptide in prot_seq) and (prot_seq.startswith(peptide) if term=="n" else prot_seq.endswith(peptide)))]
        else: 
            prots = []
            for pep, l in kiwi_dict.items():
                if peptide in pep:
                    prots+=l[0]

        if len(prots) == 0:
            print(f'WARNING NOTHING FOUND {peptide}')
        if len(prots) > 1:
            return str(prots), 'semi-enzymatic', 'non-unique'
        else:
            return str(prots), 'semi-enzymatic', 'unique'


def get_final_df(m2r_no_ent, max_rank, kiwi_dict, term_nt_map_ct, prots_nc):
    import pandas as pd
    m2r_no_ent = m2r_no_ent.copy()
    m2r_no_ent['peptide'] = m2r_no_ent['peptidoform'].apply(strip_peptidoform)
    sorted_df = m2r_no_ent.sort_values(by='score', ascending=False).copy()
    df_no_duplicates = sorted_df.drop_duplicates(subset=['peptide'], keep='first').copy()
    df_no_duplicates['Rank'] = df_no_duplicates['score'].rank(method='dense', ascending=False)
    filtered_df = df_no_duplicates[df_no_duplicates['Rank'] <= max_rank].copy()

    if filtered_df.empty:
        filtered_df[['prot_ids', 'pep_type', 'unique']] = None
        print('No Confident Identifications')
        return filtered_df

    # one Series per row was being built just to spread a 3 tuple over 3 columns
    prot_ids = [
        get_proteins_ids(peptide, kiwi_dict, rescue_term_nt, ct_term_nt_terminus, term_nt_map_ct, prots_nc)
        for peptide, rescue_term_nt, ct_term_nt_terminus
        in zip(filtered_df['peptide'], filtered_df['rescue_term_nt'], filtered_df['ct_term_nt_terminus'])
    ]

    filtered_df[['prot_ids', 'pep_type', 'unique']] = pd.DataFrame(
        prot_ids, columns=['prot_ids', 'pep_type', 'unique'], index=filtered_df.index
    )

    return filtered_df

def archive_intermediate_outputs(output_dir, archive_name="intermediates.tar.gz"):
    import tarfile

    output_dir = Path(output_dir)
    archive = output_dir.joinpath(archive_name)

    to_archive = sorted(
        f for f in output_dir.iterdir()
        if f.is_file() and not f.name.startswith("final") and not f.name.startswith(".")
        and f.name != archive_name
    )

    if len(to_archive) == 0:
        return

    # build under a temp name, so an interrupted run can't leave a partial archive
    # that looks like a complete one
    tmp_archive = output_dir.joinpath(f".{archive_name}.tmp")

    with tarfile.open(tmp_archive, "w:gz") as tar:
        for f in to_archive:
            tar.add(f, arcname=f.name)

    tmp_archive.rename(archive)

    for f in to_archive:
        f.unlink()

    print(f"archived {len(to_archive)} intermediate files into {archive}")


@DryPipe.python_call()
def filtration(m2r_psms_0, kiwi,
                c_fdr_1, nc_fdr_1, db_txt_1,
                c_fdr_2, nc_fdr_2, db_txt_2,
                c_fdr_3, nc_fdr_3, db_txt_3,
                can_final_id, nc_final_id, 
                modFactory, term_nt_map_ct_tsv,
                canonicals_seq_pkl, prots_fasta, __task_output_dir):

    
    import pandas as pd

    ranks = {'CAN':[], 'NC':[]}
    for (FDR_C, FDR_NC, DB_TXTs) in [(c_fdr_1, nc_fdr_1, db_txt_1), (c_fdr_2, nc_fdr_2, db_txt_2), (c_fdr_3, nc_fdr_3, db_txt_3)]:

        print(FDR_C)
        print(FDR_NC)
        print(DB_TXTs)

        entrapment_pep = get_entrapment_peptides(DB_TXTs)

        can_FDR_df = pd.read_csv(FDR_C, sep=',')
        nc_FDR_df = pd.read_csv(FDR_NC, sep=',')

        ent_can_FDR = remove_entrapment(can_FDR_df, entrapment_pep)
        ent_nc_FDR = remove_entrapment(nc_FDR_df, entrapment_pep)

        del entrapment_pep

        clean_can_FDR = ent_can_FDR[ent_can_FDR['is_entrapment'] == False]
        clean_nc_FDR = ent_nc_FDR[ent_nc_FDR['is_entrapment'] == False]

        clean_can_FDR.reset_index(drop=True, inplace=True)
        clean_nc_FDR.reset_index(drop=True, inplace=True)

        can_max_rank = get_max_rank(clean_can_FDR)
        nc_max_rank = get_max_rank(clean_nc_FDR)
        ranks['CAN'].append(can_max_rank)
        ranks['NC'].append(nc_max_rank)

    print('CALCULATING THE MEAN')

    CAN_RANK = int(math.floor(sum(ranks['CAN'])/len(ranks['CAN'])))
    NC_RANK = int(math.floor(sum(ranks['NC'])/len(ranks['NC'])))

    print(CAN_RANK, NC_RANK)

    print("No Entrapment Filtration")

    m2r_no_ent = pd.read_csv(m2r_psms_0, sep='\t')

    m2r_no_ent['protein_list'] = m2r_no_ent['protein_list'].apply(ast.literal_eval)


    #Add peptide column
    m2r_no_ent["peptide"] = (
        m2r_no_ent["peptidoform"]
        .str.replace("UNIMOD", "", regex=False)
        .str.replace(r"[^A-Z]", "", regex=True)
    )

    #Remove Decoys
    b = len(m2r_no_ent)
    m2r_no_ent = m2r_no_ent[~m2r_no_ent['is_decoy']]
    print(f'{b-len(m2r_no_ent)} decoys identified')

    kiwi_dict = get_kiwi_dict(kiwi)

    from Bio import SeqIO

    canonicals_seq = pkl.load(open(canonicals_seq_pkl, 'rb'))
    prots_nc = {record.id: str(record.seq) for record in SeqIO.parse(prots_fasta, "fasta") if record.id not in canonicals_seq}

    
    modf = json.load(open(modFactory, 'r'))
    term_df = pd.read_csv(term_nt_map_ct_tsv, sep="\t")
    term_nt_map_ct = (term_df.set_index("peptide")[["term", "prot_seq_id_nc", "prot_seq_id_can", "org_header"]].T.to_dict("list"))

    # Check if CT can be reassigned to NT, in case it is a protein terminus full-enz-NT substing of non-terminal-CT ("semi-enzym CT") but has a terminal modification (best PSM)
    m2r_no_ent = mark_header_ct_term_nt(m2r_no_ent, term_nt_map_ct, kiwi_dict, prots_nc, modf) # adds _TM to all headers of peptide

    m2r_no_ent['TYPE'] = None
    for i, line in m2r_no_ent.iterrows():
        #pep_list = ast.literal_eval(line['protein_list'])
        pep_list = line['protein_list']
        if all(item.endswith('_TM') for item in pep_list):
           m2r_no_ent.at[i,'TYPE'] = 'non-canonical'
        elif any(item.startswith('C') and item.endswith('_REVERSED')==False for item in pep_list):
            m2r_no_ent.at[i,'TYPE'] = 'canonical'
        elif any(item.startswith('N') and item.endswith('_REVERSED')==False for item in pep_list):
            m2r_no_ent.at[i,'TYPE'] = 'non-canonical'
        elif any(item.endswith('_REVERSED') for item in pep_list):
            m2r_no_ent.at[i,'TYPE'] = 'decoy'
        else:
            print(line['peptide'], ' : WARNING NO ASSIGNED PROTEIN')

    decoy_df = m2r_no_ent[m2r_no_ent["TYPE"] == 'decoy']
    can_df = m2r_no_ent[m2r_no_ent["TYPE"] == 'canonical']
    no_can_df = m2r_no_ent[m2r_no_ent["TYPE"] == 'non-canonical']

    missing_pep = len(m2r_no_ent) - (len(decoy_df) + len(can_df) + len(no_can_df))

    print(f"{missing_pep} missing peptides | {m2r_psms_0}")
    print(f"{len(decoy_df)} decoy peptides | {m2r_psms_0}")
    if missing_pep > 0:
        print('WARNING WARNING WARNING')

    get_final_df(can_df, CAN_RANK, kiwi_dict, term_nt_map_ct, prots_nc).to_csv(can_final_id, sep='\t', index=False)
    get_final_df(no_can_df, NC_RANK, kiwi_dict, term_nt_map_ct, prots_nc).to_csv(nc_final_id, sep='\t', index=False)

    archive_intermediate_outputs(__task_output_dir)
