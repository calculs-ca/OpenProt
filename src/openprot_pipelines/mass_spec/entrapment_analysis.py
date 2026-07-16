
from collections import defaultdict
import os
from pathlib import Path
import pickle as pkl
from dry_pipe import DryPipe, TaskConf
from openprot_pipelines.kmer import create_kmer_matcher
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
from openprot_pipelines.utils import SqliteHelper, TimeLogger

denormalized_enzyme_table = {
    "" : "", # By default to trypsin
    "CT" : "chymotrypsin",
    "GC" : "gluc",
    "LC" : "lysc",
    "LCnP" : "lysc-p",
    "T" : "trypsin",
    "TnP" : "trypsin-p",
    "TnPCT" : "try-p+chymo"
}

parent_dir = Path(__file__).parent.parent.parent.parent

def entrap_task_conf_func(pid):

    pg_dir = os.environ['PG_PIPELINE_DIR']

    task_env = {
        "PYTHONPATH": os.environ['PYTHONPATH'],        
        "VENV": "/ms2-venv",
        "APPTAINER_BIND": f"{pid},{parent_dir},{pg_dir},/project/def-xroucou/openprot-v3/"
    }

    #if 'APPTAINER_BIND' in os.environ:
    #    task_env["APPTAINER_BIND"] = os.environ["APPTAINER_BIND"]

    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou",
        sbatch_options=[
            "--mem=16G", 
            "--time=8:00:00", 
            "--cpus-per-task=8",
            "--nodelist=cp41"
        ],
        container=os.environ.get("MS_CONTAINER"),
        python_bin="/ms2-venv/bin/python",
        extra_env=task_env,
        use_squeue=True
    )

def dag(dsl, use_array=False):

    pg_dir = os.environ['PG_PIPELINE_DIR']            

    species = ['AT', 'BT', 'CE', 'DM', 'DR', 'HS', 'MM', 'OA', 'PT', 'RN', 'SC', 'XT']

    for sn in species:

        species_prots = Path(pg_dir, f"output/pg_gen-prot-fasta-for-species.{sn}", f"proteome-{sn}.fasta")
        g_t_tt_database = Path(pg_dir, f"output/pg_gen-g-t-tt-db.{sn}", f"genes-transcripts-transcript-translations-{sn}.db")        

        can_seq = dsl.task(
            key=f"can-seq.{sn}",
            task_conf=entrap_task_conf_func(dsl.pipeline_instance_dir())
        ).inputs(
            prots_fasta=species_prots,
            g_t_tt_database=g_t_tt_database
        ).outputs(
            canonicals_seq_pkl=dsl.file("canonicals_seq.pkl")
        ).calls(
            can_list
        )()

        yield can_seq

        all_enzymes = StudiesWorkChunk.all_normalized_enzymes_for_species(sn)
        #all_enzymes = ['TnP', 'LCnP', ...]

        for enzyme in all_enzymes:

            entrap_task = dsl.task(
                f"entrap-{sn}-{enzyme}",
                is_slurm_array_child=use_array,
                task_conf=entrap_task_conf_func(dsl.pipeline_instance_dir())
            ).inputs(
                species_prots=species_prots,
                min_l=8,
                max_l=30,
                misscut=2,
                enzyme=enzyme,
                enzyme_id=denormalized_enzyme_table[enzyme],                
                canonicals_seq_pkl=can_seq.outputs.canonicals_seq_pkl,
                prots_fasta=species_prots
            ).outputs(
                digested_db=dsl.file("digested_db.txt"),
                prots_seed_1_txt=dsl.file("prot_db_1.txt"),
                prots_seed_2_txt=dsl.file("prot_db_2.txt"),
                prots_seed_3_txt=dsl.file("prot_db_3.txt"),
                prots_seed_0_fasta=dsl.file("prot_db_0.fasta"),
                prots_seed_1_fasta=dsl.file("prot_db_1.fasta"),
                prots_seed_2_fasta=dsl.file("prot_db_2.fasta"),
                prots_seed_3_fasta=dsl.file("prot_db_3.fasta"),
                prots_decoys_0_fasta=dsl.file(f"prot_db_0_decoys.fasta"),
                prots_decoys_1_fasta=dsl.file(f"prot_db_1_decoys.fasta"),
                prots_decoys_2_fasta=dsl.file(f"prot_db_2_decoys.fasta"),
                prots_decoys_3_fasta=dsl.file(f"prot_db_3_decoys.fasta"),
                prots_seed_0_final_fasta=dsl.file(f"prots-{sn}-{enzyme}-s0.fasta"),
                prots_seed_1_final_fasta=dsl.file(f"prots-{sn}-{enzyme}-s1.fasta"),
                prots_seed_2_final_fasta=dsl.file(f"prots-{sn}-{enzyme}-s2.fasta"),
                prots_seed_3_final_fasta=dsl.file(f"prots-{sn}-{enzyme}-s3.fasta"),
                db_qc_0=dsl.file(f"db-qc-{sn}-{enzyme}-s0.log"),
                db_qc_1=dsl.file(f"db-qc-{sn}-{enzyme}-s1.log"),
                db_qc_2=dsl.file(f"db-qc-{sn}-{enzyme}-s2.log"),
                db_qc_3=dsl.file(f"db-qc-{sn}-{enzyme}-s3.log"),
                term_nt_map_ct_tsv=dsl.file("term_nt_map_ct.tsv"),
            ).calls(
                """
                #!/usr/bin/env bash            
                set -xe

                source $VENV/bin/activate
                                
                kiwi $species_prots -l $min_l -L $max_l -M $misscut -u -e $enzyme_id --clip_nterm_m -o $digested_db
                """
            ).calls(
                digest_fa
            ).calls("""                          
                #!/usr/bin/env bash            
                set -xe
                    
                source $VENV/bin/activate
                                

                fdr_cmd="java -Xmx50g -jar $FDR_BENCH_JAR_PATH -enzyme 8 -fix_nc c -level peptide -db $prots_seed_0_fasta -check -I2L -miss_c 2 -minLength 8 -maxLength 30"
                
                $fdr_cmd -seed 1 -o $prots_seed_1_txt
                $fdr_cmd -seed 2 -o $prots_seed_2_txt
                $fdr_cmd -seed 3 -o $prots_seed_3_txt
            """).calls(
            f"""
            #!/usr/bin/env bash            
            set -xe
            
            source $VENV/bin/activate

            source $__pipeline_code_dir/ms-bash-helpers.sh
            
            prepareSearchGui
            
            tmp_0_fasta=$__scratch_dir/tmp_0.fasta
            cp $prots_seed_0_fasta $tmp_0_fasta
            expected_output_file_0=$__scratch_dir/tmp_0_concatenated_target_decoy.fasta

            tmp_1_fasta=$__scratch_dir/tmp_1.fasta
            cp $prots_seed_1_fasta $tmp_1_fasta
            expected_output_file_1=$__scratch_dir/tmp_1_concatenated_target_decoy.fasta 

            tmp_2_fasta=$__scratch_dir/tmp_2.fasta
            cp $prots_seed_2_fasta $tmp_2_fasta
            expected_output_file_2=$__scratch_dir/tmp_2_concatenated_target_decoy.fasta 

            tmp_3_fasta=$__scratch_dir/tmp_3.fasta
            cp $prots_seed_3_fasta $tmp_3_fasta 
            expected_output_file_3=$__scratch_dir/tmp_3_concatenated_target_decoy.fasta 

            module add java
                            
            decoy_cmd="java -Xmx50G -cp $searchgui_jar_path eu.isas.searchgui.cmd.FastaCLI -use_log_folder 0 -decoy -temp_folder $__scratch_dir"                
            
            $decoy_cmd -in $tmp_0_fasta                                       
            $decoy_cmd -in $tmp_1_fasta 
            $decoy_cmd -in $tmp_2_fasta 
            $decoy_cmd -in $tmp_3_fasta                                    
            
            ls -al $expected_output_file_0
            mv $expected_output_file_0 $prots_decoys_0_fasta
            rm $tmp_0_fasta  

            ls -al $expected_output_file_1
            mv $expected_output_file_1 $prots_decoys_1_fasta
            rm $tmp_1_fasta  

            ls -al $expected_output_file_2
            mv $expected_output_file_2 $prots_decoys_2_fasta
            rm $tmp_2_fasta  

            ls -al $expected_output_file_3
            mv $expected_output_file_3 $prots_decoys_3_fasta
            rm $tmp_3_fasta  

            """
            ).calls(
                rework_fasta
            ).calls(
            """
            #!/usr/bin/env bash            
            set -xe

            source $__pipeline_code_dir/ms-bash-helpers.sh
            
            prepareSearchGui            

            echo "Will generate .fmi indexes for fastas"

            pepmap="java -Xmx20G -cp $searchgui_jar_path com.compomics.cli.peptide_mapper.PeptideMapperCLI "

            echo "PEPTIDE" > $__scratch_dir/dummy.txt
            
            $pepmap -p $prots_seed_0_final_fasta $__scratch_dir/dummy.txt $__scratch_dir/dummy.csv
            $pepmap -p $prots_seed_1_final_fasta $__scratch_dir/dummy.txt $__scratch_dir/dummy.csv
            $pepmap -p $prots_seed_2_final_fasta $__scratch_dir/dummy.txt $__scratch_dir/dummy.csv
            $pepmap -p $prots_seed_3_final_fasta $__scratch_dir/dummy.txt $__scratch_dir/dummy.csv

            
            """).calls(
            """
            #!/usr/bin/env bash            
            set -xe

            source $VENV/bin/activate

            qc_script=$__pipeline_code_dir/entrapment_db/scripts/db_qc.py

            qc_cmd="python $qc_script --enzym $enzyme_id --max-miscleavages $misscut --min-length $min_l --max-length $max_l" 
            failed=0

            $qc_cmd -i $prots_seed_0_final_fasta > $db_qc_0 2> >(tee -a $db_qc_0 >&2) || failed=1
            $qc_cmd -i $prots_seed_1_final_fasta > $db_qc_1 2> >(tee -a $db_qc_1 >&2) || failed=1
            $qc_cmd -i $prots_seed_2_final_fasta > $db_qc_2 2> >(tee -a $db_qc_2 >&2) || failed=1
            $qc_cmd -i $prots_seed_3_final_fasta > $db_qc_3 2> >(tee -a $db_qc_3 >&2) || failed=1

            if [ "$failed" -ne 0 ]; then
                echo "One or more QC checks failed."
                exit 1
            fi
            """
            ).calls(
                get_term_nt_map_ct
            )()

            yield entrap_task


def dag_array(dsl):

    yield from dag(dsl, use_array=True)

    for match in dsl.query_all_or_nothing(f"entrap-*", state="ready"):
        yield dsl.task(
            "entrap-array",
            task_conf=entrap_task_conf_func(dsl.pipeline_instance_dir())
        ).slurm_array_parent(
            children_tasks=match.tasks
        )()




@DryPipe.python_call()
def can_list(prots_fasta, g_t_tt_database, canonicals_seq_pkl):
    from Bio import SeqIO

    with SqliteHelper(g_t_tt_database) as db:

        def is_ref(protein_seq_id):
            for accession in db.execute(
                    "select accession from transcript_translation tt where tt.protein_seq_id = ? ", (protein_seq_id,)
            ).fetchall():
                if any(acc.startswith(('IP_', 'II_')) == False for acc in accession):
                    return True
            return False


        def is_reference(protein_seq_id):
            return db.execute(
                "select count(*) from transcript_translation tt where tt.protein_seq_id = ? and type = 'reference'",
                (protein_seq_id,)
            ).fetchone() == 1

        can_infos = {}

        with open(prots_fasta, "r") as f:
            for record in SeqIO.parse(f, "fasta"):
                if is_ref(record.id):
                    can_infos[record.id] = str(record.seq)

        with open(canonicals_seq_pkl, 'wb') as f:
            pkl.dump(can_infos, f)


def I_to_L(seq):
    return seq.replace('I', 'L')

def non_tryptic(pep, can_list):
    for can in can_list:
        if I_to_L(pep) in I_to_L(can):
            return 'CAN'
    return 'NC'

def get_head(seq_list, can_infos, seq_dict):
    new_headers = {}
    x = 0
    for index, pep in enumerate(seq_list):
        prots = seq_dict[pep]

        if any(prot in list(can_infos.keys()) for prot in prots):
            cat = 'CAN'
        else:
            cat = non_tryptic(pep, list(can_infos.values()))

        new_name = '_'.join([cat, str(index), pep])
        new_headers[pep] = new_name

    return new_headers

def write_fasta(results, FINAL):
    with open(FINAL, 'w') as f:
        for result in results:
            for pep, header in result.items():
                f.writelines(['>', header, '\n', pep, '\n'])

@DryPipe.python_call()
def digest_fa_old(digested_db, canonicals_seq_pkl, prots_seed_0_fasta):
    
    KIWI = digested_db
    PKL = canonicals_seq_pkl
    FINAL = prots_seed_0_fasta
    THREADS = 16

    can_infos = pkl.load(open(PKL, 'rb'))

    print(f" Using {THREADS} cores.")

    seq_dict = {}
    with open(KIWI, 'r') as f:
        for l in f:
            line = l.split(", ")
            prot = line[1]
            seq = line[0]
            if seq in seq_dict:
                seq_dict[seq].append(prot)
            else:
                seq_dict[seq] = [prot]

    partial_function = partial(get_head, can_infos=can_infos, seq_dict=seq_dict)

    # Create a pool of processes
    with Pool(int(THREADS)) as pool:

        seq_array = np.array(list(seq_dict.keys()))
        result_arrays = np.array_split(seq_array, int(THREADS))
        result_lists = [list(arr) for arr in result_arrays]

        print(f"Split DONE")

        results = pool.map(partial_function, result_lists)

    write_fasta(results, FINAL)


@DryPipe.python_call()
def digest_fa(digested_db, canonicals_seq_pkl, prots_seed_0_fasta):            
  
    min_pep_length = 7

    print(f"will load {canonicals_seq_pkl}")

    with open(canonicals_seq_pkl, 'rb') as _f:
        can_infos = pkl.load(_f)


    can_infos_keys = set([int(i) for i in can_infos.keys()])

    is_can = create_kmer_matcher([I_to_L(s) for s in can_infos.values()], min_pep_length)

    def is_can_i_to_l(pep):
        return is_can(I_to_L(pep))
    
    print(f"loaded {len(can_infos)} entries from {canonicals_seq_pkl}")

    can_infos = None    

    seq_dict = defaultdict(set)
    
    limit = None
    print(f"will parse {digested_db}")
    with open(digested_db, 'r') as f:
        c = 0
        for l in f:
            line = l.split(",")
            prot = line[1].strip()
            seq = line[0].strip()
            seq_dict[seq].add(int(prot))
            c += 1

            if limit is not None and c > limit:
                break
        print(f"read {c} fows from {digested_db}")

    print(f"loaded {digested_db}")


    def get_head(seq_dict):

        can_count = 0 
        nc_count = 0
        
        index = 0
        for pep, prots in seq_dict.items():

            if any(prot in can_infos_keys for prot in prots):
                cat = 'CAN'
                can_count += 1
            else:
                if is_can_i_to_l(pep):
                    cat = 'CAN'
                    can_count += 1
                else:
                    cat = 'NC'    
                    nc_count += 1            

            new_name = '_'.join([cat, str(index), pep])

            yield pep, new_name

            index += 1

        print(f"can: {can_count}, nc: {nc_count}")
    
    print(f"will write {len(seq_dict)} prots")

    with open(prots_seed_0_fasta, 'w') as f:        
        with TimeLogger("write fasta") as tl:
            for pep, header in get_head(seq_dict):
                f.writelines(['>', header, '\n', pep, '\n'])                
                tl.log_once_every("prots written", 1000000)


@DryPipe.python_call()
def get_term_nt_map_ct(prots_seed_0_fasta, digested_db, prots_fasta, canonicals_seq_pkl, term_nt_map_ct_tsv):
    """Select peptides protein terminus full-enzimatic non-canonical that are substinga of non-terminal canonical peptide ("semi-enzym CT") but may hae a terminal modification, indicating its right to be to non-canon"""

    from Bio import SeqIO
    import pandas as pd
    
    # select only peptides mapped to canonical
    can0 = {record.id: str(record.seq) for record in SeqIO.parse(prots_seed_0_fasta, "fasta") if record.id.startswith("CAN") and not record.id.endswith("_REVERSED")}
    can0_rev = {v:k for k,v in can0.items()} # peptide to header

    print("Number of CAN peptides from prots_seed_0_fasta : ", len(can0))
    
    # read kiwi - get protein ids of each peptide
    # from entrapment_filtration.py
    print("Reading Kiwi output")
    
    import subprocess
    import tempfile

    with tempfile.NamedTemporaryFile(mode="w", delete=False) as pat_file:
        for peptide in can0.values():
            pat_file.write(peptide + ",\n")
        pattern_file = pat_file.name

    result = subprocess.run(
        ["grep", "-Ff", pattern_file, digested_db],
        capture_output=True,
        text=True,
        check=True,
    )

    kiwi_can0_dict = {}

    for line in result.stdout.splitlines():
        parts = line.split(", ")
        key = parts[0]
        if key not in can0_rev:      # guard against substring false-positives
            continue
        protein_seq_id = parts[1]
        kiwi_can0_dict.setdefault(key, []).append(protein_seq_id)

    print("Length of kiwi_can0_dict:", len(kiwi_can0_dict))

    from collections import defaultdict

    # First: collect merged protein IDs for each IL peptide
    merged = defaultdict(set)

    for peptide, protein_seq_ids in kiwi_can0_dict.items():
        merged[I_to_L(peptide)].update(protein_seq_ids)

    # Second: assign the merged IDs back to each original peptide
    kiwi_can0_il_dict = {
        peptide: list(merged[I_to_L(peptide)])
        for peptide in kiwi_can0_dict
    }

    print("Length of kiwi_can0_il_dict:", len(kiwi_can0_il_dict))

    # read protein fasta, select relevant prot ids
    can0_protids = set([pid for _ , protein_seq_id in kiwi_can0_il_dict.items() for pid in protein_seq_id])
    prots_can0 = {record.id: str(record.seq) for record in SeqIO.parse(prots_fasta, "fasta") if record.id in can0_protids}

    print("Length of prots_can0 : ", len(prots_can0))

    # check if peptide is terminal or internal for each protein id, filter out those that are always internal
    can0_term_df = []
    for peptide, protein_seq_ids in kiwi_can0_il_dict.items():
        n_term , c_term = [] , []
        for pid in protein_seq_ids:
            n_term.append(prots_can0[pid].startswith(peptide))
            c_term.append(prots_can0[pid].endswith(peptide))
        if ( not all(n_term) ) and ( not all(c_term) ):
            continue
        can0_term_df.extend(zip([peptide]*len(protein_seq_ids), protein_seq_ids, n_term, c_term))
    can0_term_df = pd.DataFrame(can0_term_df, columns = ["peptide", "protein_seq_id", "n_term", "c_term"])
    can0_term_df["either_term"] = (can0_term_df["n_term"]) | (can0_term_df["c_term"])
    can0_term_df["both_term"] = (can0_term_df["n_term"]) & (can0_term_df["c_term"])
    can0_term_df["neither_term"] = (can0_term_df["n_term"]==False) & (can0_term_df["c_term"]==False)

    print("Number of peptides from can0_term_df : ", len(can0_term_df.peptide.unique()))

    # check class of protein_seq_id
    canonicals_seq = pkl.load(open(canonicals_seq_pkl, 'rb'))
    can0_term_df["is_NC"] = can0_term_df['protein_seq_id'].apply(lambda x: x not in canonicals_seq)

    # remove peptides that do not map to non-canonical
    can0_term_mix_df = can0_term_df.groupby("peptide").filter(lambda x: x[x["is_NC"]==True].__len__()>0)
    
    print("Length mix : ", can0_term_mix_df["peptide"].nunique())
    #can0_term_mix_df.to_pickle("./can0_term_mix_df.pkl")

    # select peptides that map to only protein terminus of non-canonical and only to internal canon
    can0_term_mix_df = can0_term_mix_df.groupby("peptide").filter(lambda x: (x[(x["is_NC"])&(x["either_term"])].__len__() + x[(x["is_NC"]==False)&(x["neither_term"])].__len__())==len(x) )
    print("Length rescue_mb : ", can0_term_mix_df["peptide"].nunique())

    # select peptides that, when mapping to non-canonical protein terminus, maps either to N or C but not both
    can0_term_mix_df = can0_term_mix_df.groupby("peptide").filter(lambda x: x[(((x["is_NC"])&(~x["both_term"])) )].__len__()==len(x[x["is_NC"]]) )
    print("Length rescue : ", can0_term_mix_df["peptide"].nunique())

    # save peptide headers and protein ids of peptides for potential rescue, indicate the non-canon terminus
    term_nt_map_ct = {}
    for peptide, group in can0_term_mix_df.groupby("peptide"):
        term = "n" if group[group["is_NC"]]["n_term"].all() else "c" if group[group["is_NC"]]["c_term"].all() else "wtf"
        protein_seq_id_nc = group[group["is_NC"]]["protein_seq_id"].to_list()
        protein_seq_id_can = group[~group["is_NC"]]["protein_seq_id"].to_list() # if any
        org_header = can0_rev[peptide]
        term_nt_map_ct[peptide] = [term, protein_seq_id_nc, protein_seq_id_can, org_header]

    # Conversion to dataframe for tsv (added by FAT for Max)
    term_df = pd.DataFrame(
        [[k, v[0], v[1], v[2], v[3]] for k, v in term_nt_map_ct.items()],
        columns=["peptide", "term", "prot_seq_id_nc", "prot_seq_id_can", "org_header"],
        )

    term_df.to_csv(term_nt_map_ct_tsv, sep='\t', index=False)

    #Remove by FAT
    #with open(term_nt_map_ct_tsv, 'wb') as f:
    #        pkl.dump(term_nt_map_ct, f)

@DryPipe.python_call()
def rework_fasta(
    enzyme, # Here is the short name of the enzyme 
    prots_decoys_0_fasta,
    prots_seed_1_txt,
    prots_decoys_1_fasta,
    prots_seed_2_txt,
    prots_decoys_2_fasta,
    prots_seed_3_txt,
    prots_decoys_3_fasta,
    prots_seed_0_final_fasta,
    prots_seed_1_final_fasta,
    prots_seed_2_final_fasta,
    prots_seed_3_final_fasta
):
    def fix_decoy_seq(seq, enzyme):
        cut_sites = {"" : [True, []], # By default change to trypsin
                    "CT" : [True, ['Y','W','F']], #True means after the aa, False would mean before
                    "GC" : [True, ['E']],
                    "LC" : [True, ['K']],
                    "LCnP" : [True, ['K']],
                    "T" : [True, ['R','K']],
                    "TnP" : [True, ['R','K']],
                    "TnPCT" : [True, ['Y','W','F','R','K']]}

        sens, aas = cut_sites[enzyme]
        if sens == True:
            if seq.startswith(tuple(aas)):
                return seq[1:] + seq[0]
            else:
                return seq
        if sens == False:
            if seq.endswith(tuple(aas)):
                return seq[-1] + seq[:-1]
            else:
                return seq
    
    def head_dict(txt):
        non_decoys = {}
        with open(txt, 'r') as f:
            for line in f:
                if line.startswith('sequence'):
                    continue

                line = line.strip().split('\t')
                pep = line[0]
                prots = line[2].split(';')
                pep_type = line[3]
                index = line[4]

                if all(prot.startswith('CAN_') for prot in prots):
                    cat = 'C'
                elif all(prot.startswith('NC_') for prot in prots):
                    cat = 'N'
                else:
                    print(f'WARNING WEIRD LINE : {prots}')

                if str(pep_type) == 'p_target':
                    entrapment = "E"
                elif str(pep_type) == 'target':
                    entrapment = "T"
                
                new_name = ''.join([cat, entrapment, index])
                if pep in non_decoys:#QC
                    print(f'WARNING DOUBLE SEQ {pep}')
                non_decoys[pep] = new_name
        return non_decoys

    def check_valid(valid_head):
        if len(valid_head) == 1:
            return True
        elif len(valid_head) > 1:
             # Two headers of the same type. Don't matter which we select
            return True
        else:
            return False

    def mirror_ent(head_1,head_2):
        valid_head = [header for header in [head_1, head_2] if header[1] == 'T' and header.endswith('_REVERSED')==False]
        if check_valid(valid_head) == True:
            return valid_head[0]
        valid_head = [header for header in [head_1, head_2] if header[1] == 'E' in header and header.endswith('_REVERSED')==False]
        if check_valid(valid_head) == True:
            return valid_head[0]
        valid_head = [header for header in [head_1, head_2] if header[1] == 'T' in header and header.endswith('_REVERSED')==True]
        if check_valid(valid_head) == True:
            return valid_head[0]
        valid_head = [header for header in [head_1, head_2] if header[1] == 'E' and header.endswith('_REVERSED')==True]
        if check_valid(valid_head) == True:
            return valid_head[0]
        else:
            print(head_1, head_2)
    
    def mirror_pep(head_1,head_2):
        valid_head = [header for header in [head_1, head_2] if header.endswith('_REVERSED')==False]
        if check_valid(valid_head) == True:
            return valid_head[0]
        else:
            return head_1 #Here we have 2 decoys head so no matter which want we select
        
    def fix_entrapment(txt,decoys,enzyme):
        for_fasta = {}
        new_head = head_dict(txt)
        with open(decoys, 'r') as f:
            for line in f:
                if line.strip() == '':
                    continue
                if line.startswith('>'):
                    current_head = line.strip().replace('>', '')
                else:
                    current_seq = line.strip()
                    if current_head.endswith("_REVERSED"):
                        seq = fix_decoy_seq(current_seq, enzyme)
                        source_pep = current_head.split('_')[0] # fdrbench fasta has only seq as header
                        header = '_'.join([new_head[source_pep],'REVERSED']) # Here we lost the _REVERSED by passing through the dict
                    else:
                        seq = current_seq
                        header = new_head[seq]
                    if seq in for_fasta:
                        for_fasta[seq] = mirror_ent(for_fasta[seq],header)
                    else:
                        for_fasta[seq]=header # Add in dict after each sequence
        return for_fasta

    def change_head(head):
        if 'CAN_' in head:
            return 'C'
        elif 'NC_' in head:
            return 'N'
        else:
            print('weird', head)

    def fix_non_ent(decoys,enzyme):
        for_fasta = {}
        i = 0
        with open(decoys, 'r') as f:
            for line in f:
                if line.strip() == '':
                    continue
                if line.startswith('>'):
                    current_head = line.strip().replace('>', '')
                else:
                    current_seq = line.strip()
                    if current_head.endswith("_REVERSED"):
                        seq = fix_decoy_seq(current_seq, enzyme)
                        source_pep = current_head.split('_')[2]  # headers in format CAN_INDEX_PEPSEQ
                        n_head = change_head(current_head)
                        header = f'{change_head(current_head)}{i}_REVERSED' # Here we will have the _REVERSED from current_head
                        i+=1 # index change after the decoy
                    else:
                        seq = current_seq
                        header = f'{change_head(current_head)}{i}'
                    if seq in for_fasta:
                        for_fasta[seq] = mirror_pep(for_fasta[seq],header)
                    else:
                        for_fasta[seq]=header # Add in dict after each sequence
        #print(for_fasta)
        return for_fasta
        

    def write_ent(txt_file, decoys_fasta, fasta_out, enzyme):
        with open(fasta_out, 'w') as f:
            for pep, header in fix_entrapment(txt_file, decoys_fasta,enzyme).items():
                f.writelines(['>', header, '\n', pep, '\n'])

    def write_non_ent(decoys_fasta, fasta_out, enzyme):
        with open(fasta_out, 'w') as f:
            for pep, header in fix_non_ent(decoys_fasta, enzyme).items():
                f.writelines(['>', header, '\n', pep, '\n'])


    write_non_ent(prots_decoys_0_fasta, prots_seed_0_final_fasta, enzyme)
    
    write_ent(prots_seed_1_txt, prots_decoys_1_fasta, prots_seed_1_final_fasta, enzyme)
    write_ent(prots_seed_2_txt, prots_decoys_2_fasta, prots_seed_2_final_fasta, enzyme)
    write_ent(prots_seed_3_txt, prots_decoys_3_fasta, prots_seed_3_final_fasta, enzyme)



def diff_fastas(base_dir):    

    def fasta_into_dict(f):
        c = 0
        def g():
            nonlocal c
            with open(f, "r") as _f:
                for line in _f:
                    line = line.strip()
                    if line.startswith(">"):
                        header = line[1:]  # Strip the '>' character                    
                        sequence = next(_f).strip()
                        c += 1
                        yield sequence, header
        return dict(g()), c

    def dump(fname, keys, dic):
        with open(base_dir.joinpath(fname), "w") as _f:
            for s in keys:
                header = dic.get(s)
                _f.write(f">{header}\n")
                _f.write(s)
                _f.write("\n")

    def load_set_of_digested():        
        with open(base_dir.joinpath("digested_db.txt"), 'r') as f:        
            for l in f:
                line = l.split(",")
                prot = line[1].strip()
                seq = line[0].strip()
                yield seq


    #set_of_digested = set(load_set_of_digested())

    f1 = base_dir.joinpath("prot_db_0.fasta")    
    f2 = base_dir.joinpath("ng3-prot_db_0.fasta")

    d1, c1 = fasta_into_dict(f1)
    d2, c2 = fasta_into_dict(f2)

    k1 = set(d1.keys())
    k2 = set(d2.keys())

    print(f"k1: {len(k1)} fasta: {c1}")
    print(f"k2: {len(k2)} fasta: {c2}")

    print(f"k1 + k2 -> {len(k2.union(k1))}")

    only_in_k1 = k1 - k2
    only_in_k2 = k2 - k1

    print(f"k1 excl -> {len(only_in_k1)}")
    print(f"k2 excl -> {len(only_in_k2)}")

    #k1_not_in_digest = only_in_k1 - set_of_digested
    #k1_in_digest_with_m_prefix = set([f"M{s}" for s in only_in_k1]) - set_of_digested

    #print(f"k1-excl not in digest: {len(k1_not_in_digest)}")
    #print(f"k1-excl in digest with M prefix: {len(k1_in_digest_with_m_prefix)}")

    dump("k1-excl.fasta", only_in_k1, d1)
    dump("k2-excl.fasta", only_in_k2, d2)


def dump_pkl(base_dir):
    with open(base_dir.joinpath("canonicals_seq.pkl"), 'rb') as _f:
        can_infos = pkl.load(_f)
        with open(base_dir.joinpath("canonicals_seq.tsv"), "w") as z:
            for k, v in can_infos.items():
                z.write(f"{k}\t{v}\n")


if __name__ == '__main__':

    base_dir = Path("/home/maxl/dev/OpenProt/tmp-entr/pak-HS")    

    #digest_fa.func(base_dir.joinpath("digested_db.txt"),base_dir.joinpath("canonicals_seq.pkl"), base_dir.joinpath("ng2-prot_db_0.fasta"))

    diff_fastas(base_dir)

    