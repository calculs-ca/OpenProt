
import os
from pathlib import Path
from Bio import SeqIO
import pickle as pkl
from functools import partial
from multiprocessing import Pool
import numpy as np
from dry_pipe import DryPipe, TaskConf
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk
from openprot_pipelines.utils import SqliteHelper

denormalized_enzyme_table = {
    "" : "",
    "CT" : "chymotrypsin",
    "GC" : "gluc",
    "LC" : "lysc",
    "LCnP" : "lysc-p",
    "T" : "trypsin",
    "TnP" : "trypsin-p",
    "TnPCT" : ""
}


def dag(dsl, use_array=False):

    copy_compomics_home_cmd = "cp -R $COMPOMICS_HOME $__scratch_dir/"
    pg_dir = os.environ['PG_PIPELINE_DIR']
    fdrbench_jar = os.environ['FDR_BENCH_JAR']
    COMPOMICS_HOME = os.environ['COMPOMICS_HOME']
    compomics_dir_name = Path(COMPOMICS_HOME).name
    searchgui_jar_path = f'$__scratch_dir/{compomics_dir_name}/SearchGUI-4.3.15/SearchGUI-4.3.15.jar'
    peptideshaker_jar_path = f'$__scratch_dir/{compomics_dir_name}/PeptideShaker-3.0.11/PeptideShaker-3.0.11.jar'

    species = ['AT', 'BT', 'CE', 'DM', 'DR', 'HS', 'MM', 'OA', 'PT', 'RN', 'SC', 'XT']

    for sn in species:

        species_prots = Path(pg_dir, f"output/pg_gen-prot-fasta-for-species.{sn}", f"proteome-{sn}.fasta")
        g_t_tt_database = Path(pg_dir, f"output/pg_gen-g-t-tt-db.{sn}", f"genes-transcripts-transcript-translations-{sn}.db")
        dummy_mgf = Path("/home/felix6/Repos/OpenProt/src/openprot_pipelines/mass_spec/entrapment_db/dummy.mgf")

        can_seq = dsl.task(
            key=f"can-seq.{sn}"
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
                is_slurm_array_child=use_array
            ).inputs(
                species_prots=species_prots,
                min_l=8,
                max_l=30,
                misscut=2,
                enzyme=enzyme,
                enzyme_id=denormalized_enzyme_table[enzyme],
                fdrbench_jar=fdrbench_jar,
                canonicals_seq_pkl=can_seq.outputs.canonicals_seq_pkl,
                searchgui_jar_path=searchgui_jar_path,
                dummy_mgf=dummy_mgf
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
                fasta_index_0=dsl.file(f"prots-{sn}-{enzyme}-s0.fmi"),
                fasta_index_1=dsl.file(f"prots-{sn}-{enzyme}-s1.fmi"),
                fasta_index_2=dsl.file(f"prots-{sn}-{enzyme}-s2.fmi"),
                fasta_index_3=dsl.file(f"prots-{sn}-{enzyme}-s3.fmi"),
                JAVA_USER_HOME=dsl.file("java_user_home"),
                searchgui_id_param=dsl.file('id_params.par')
            ).calls(
                """
                #!/usr/bin/env bash            
                set -xe
                                
                kiwi $species_prots -l $min_l -L $max_l -M $misscut -u -e $enzyme_id -o $digested_db
                """
            ).calls(
                digest_fa
            ).calls("""                          
                #!/usr/bin/env bash            
                set -xe
                
                module add java

                fdr_cmd="java -Xmx50g -jar $fdrbench_jar -enzyme 8 -fix_nc c -level peptide -db $prots_seed_0_fasta -check -I2L -miss_c 2 -minLength 8 -maxLength 30"
                
                $fdr_cmd -seed 1 -o $prots_seed_1_txt
                $fdr_cmd -seed 2 -o $prots_seed_2_txt
                $fdr_cmd -seed 3 -o $prots_seed_3_txt
            """).calls(
            f"""
            #!/usr/bin/env bash            
            set -xe
            
            echo COMPOMICS_HOME=$COMPOMICS_HOME            
            {copy_compomics_home_cmd}
            ls -al {searchgui_jar_path}
            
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
            ).calls("""
            #!/bin/bash                    
            set -ex
            
            start=$SECONDS

            # sanity check: 
            ls $prots_decoys_0_fasta
            ls $prots_decoys_1_fasta
            ls $prots_decoys_2_fasta
            ls $prots_decoys_3_fasta
                   
            mkdir -p $JAVA_USER_HOME                        

            echo "dummy spectra file for fmi creation"

            tmp_dir=$__scratch_dir/tmp
            mkdir -p $tmp_dir
            {copy_compomics_home_cmd}
                                        
            dummy_spectra=$tmp_dir/dummy_spectra.mgf
                    
            cp $dummy_mgf $dummy_spectra
            
            module add java  

            path_cmd="java -Duser.home=$JAVA_USER_HOME -cp {searchgui_jar_path} eu.isas.searchgui.cmd.PathSettingsCLI \\
                -temp_folder $tmp_dir \\
                -use_log_folder 0" 
                    
            id_cmd="java -Duser.home=$JAVA_USER_HOME -cp {searchgui_jar_path} eu.isas.searchgui.cmd.IdentificationParametersCLI \\
                -out $searchgui_id_param"

            fmi_cmd="java -Duser.home=$JAVA_USER_HOME -Xmx30g -cp {searchgui_jar_path} eu.isas.searchgui.cmd.SearchCLI \\
                -spectrum_files $dummy_spectra \\
                -id_params $searchgui_id_param \\
                -comet 1 \\
                -omssa 0 \\
                -xtandem 1 \\
                -msgf 1"
                   
            mkdir -p $__task_output_dir/d0
            {copy_compomics_home_cmd}
            $path_cmd
            $id_cmd
            $fmi_cmd -fasta_file $prots_seed_0_final_fasta -output_folder $__task_output_dir/d0 
                    
            mkdir -p $__task_output_dir/d1
            {copy_compomics_home_cmd}
            $path_cmd
            $id_cmd
            $fmi_cmd -fasta_file $prots_seed_1_final_fasta -output_folder $__task_output_dir/d1
                    
            mkdir -p $__task_output_dir/d2
            {copy_compomics_home_cmd}
            $path_cmd
            $id_cmd
            $fmi_cmd -fasta_file $prots_seed_2_final_fasta -output_folder $__task_output_dir/d2
                    
            mkdir -p $__task_output_dir/d3
            {copy_compomics_home_cmd}
            $path_cmd
            $id_cmd
            $fmi_cmd -fasta_file $prots_seed_3_final_fasta -output_folder $__task_output_dir/d3
            
            duration=$(( SECONDS - start ))
            echo "----> : $duration"
        """.format(
            copy_compomics_home_cmd=copy_compomics_home_cmd,
            searchgui_jar_path=searchgui_jar_path,
                )).calls(f"""
            #!/bin/bash
            set -ex

            date

            echo "HOSTNAME: $HOSTNAME"
        
            tmp_dir=$__scratch_dir/tmp
            mkdir -p $tmp_dir        
            dummy_spectra=$tmp_dir/dummy_spectra.mgf
                    
            {copy_compomics_home_cmd}            
            
            if [ ! -f "$dummy_spectra" ]; then
                cp $dummy_mgf $dummy_spectra
            fi
            
            module add java
            
            path_cmd="java -Duser.home=$JAVA_USER_HOME -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PathSettingsCLI \\
                -temp_folder $tmp_dir \\
                -use_log_folder 0"

            date
            peptideshaker_out="peptideshaker_out.psdb.zip"
                
            pepcmd="java -Duser.home=$JAVA_USER_HOME -Xmx30g -cp {peptideshaker_jar_path} eu.isas.peptideshaker.cmd.PeptideShakerCLI \\
                -ptm_configuration $__pipeline_code_dir/closed_search_ptmfactory/modificationFactory-5.0.42.json \\
                -reference dummy \\
                -spectrum_files $dummy_spectra \\
                -use_log_folder 0 \\
                -zip $peptideshaker_out"

            $path_cmd
            $pepcmd -fasta_file $prots_seed_0_final_fasta -identification_files $__task_output_dir/d0/searchgui_out.zip -out $__task_output_dir/d0/peptideshaker_out.psdb
            $path_cmd
            $pepcmd -fasta_file $prots_seed_1_final_fasta -identification_files $__task_output_dir/d1/searchgui_out.zip -out $__task_output_dir/d1/peptideshaker_out.psdb
            $path_cmd
            $pepcmd -fasta_file $prots_seed_2_final_fasta -identification_files $__task_output_dir/d2/searchgui_out.zip -out $__task_output_dir/d2/peptideshaker_out.psdb
            $path_cmd
            $pepcmd -fasta_file $prots_seed_3_final_fasta -identification_files $__task_output_dir/d3/searchgui_out.zip -out $__task_output_dir/d3/peptideshaker_out.psdb

            echo "Sanity check PeptideShakerCLI with ls on outputs:  peptideshaker_out.psdb.zip and searchgui_out.zip"
            ls $fasta_index_0
            ls $fasta_index_1
            ls $fasta_index_2
            ls $fasta_index_3


            rm $__task_output_dir/*.canno
            rm $__task_output_dir/*.cnlcp
            rm $__task_output_dir/*.csarr
            rm $__task_output_dir/*.cseq
        
            echo "peptideshaker done."
        """)()

            yield entrap_task


def dag_array(dsl):

    yield from dag(dsl, use_array=True)

    for match in dsl.query_all_or_nothing(f"entrap-*", state="ready"):
        yield dsl.task(
            "entrap-array",
            task_conf=TaskConf(executer_type="slurm").with_sbatch_options(mem="16G", time="8:00:00", cpus_per_task=8)
        ).slurm_array_parent(
            children_tasks=match.tasks
        )()




@DryPipe.python_call()
def can_list(prots_fasta, g_t_tt_database, canonicals_seq_pkl):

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
def digest_fa(digested_db, canonicals_seq_pkl, prots_seed_0_fasta):
    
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
        cut_sites = {"" : [True, []], # Double check
                    "CT" : [True, ['Y','W','F']], #True means after the aa, False would mean before
                    "GC" : [True, ['E']],
                    "LC" : [True, ['K']],
                    "LCnP" : [True, ['K']],
                    "T" : [True, ['R','K']],
                    "TnP" : [True, ['R','K']],
                    "TnPCT" : [True, ['']]} # Double check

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
        print(for_fasta)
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

