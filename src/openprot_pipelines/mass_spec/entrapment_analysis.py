
import os
from pathlib import Path
from Bio import SeqIO
import pickle as pkl
from functools import partial
from multiprocessing import Pool
import numpy as np
from dry_pipe import DryPipe, TaskConf
from openprot_pipelines.mass_spec.samplesheets import StudiesWorkChunk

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

    pg_dir = os.environ['PG_PIPELINE_DIR']
    fdrbench_jar = os.environ['FDR_BENCH_JAR']

    species = ['AT', 'BT', 'CE', 'DM', 'DR', 'HS', 'MM', 'OA', 'PT', 'RN', 'SC', 'XT']

    for sn in species:

        species_prots = Path(pg_dir, f"output/pg_gen-prot-fasta-for-species.{sn}", f"proteome-{sn}.fasta")

        can_seq = dsl.task(
            key=f"can-seq.{sn}"
        ).inputs(
            prots_fasta=species_prots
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
                enzyme_id=denormalized_enzyme_table[enzyme],
                fdrbench_jar=fdrbench_jar,
                canonicals_seq_pkl=can_seq.outputs.canonicals_seq_pkl
            ).outputs(
                digested_db=dsl.file("digested_db.txt"),
                prots_seed_1_txt=dsl.file("prot_db_1.txt"),
                prots_seed_2_txt=dsl.file("prot_db_2.txt"),
                prots_seed_3_txt=dsl.file("prot_db_3.txt"),
                prots_seed_0_fasta=dsl.file(f"prots-{sn}-{enzyme}-s0.fasta"),
                prots_seed_1_fasta=dsl.file(f"prots-{sn}-{enzyme}-s1.fasta"),
                prots_seed_2_fasta=dsl.file(f"prots-{sn}-{enzyme}-s2.fasta"),
                prots_seed_3_fasta=dsl.file(f"prots-{sn}-{enzyme}-s3.fasta")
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

                fdr_cmd="java -Xmx50g -jar $fdrbench_jar -enzyme 8 -fix_nc c -level peptide -db $prots_seed_0_fasta -check -miss_c 2 -minLength 8 -maxLength 30"
                
                $fdr_cmd -seed 1 -o $prots_seed_1_txt
                $fdr_cmd -seed 2 -o $prots_seed_2_txt
                $fdr_cmd -seed 3 -o $prots_seed_3_txt
            """).calls(
                modify_headers
            )()

            yield entrap_task


def dag_array(dsl):

    yield from dag(dsl, use_array=True)

    for match in dsl.query_all_or_nothing(f"entrap-*", state="ready"):
        yield dsl.task(
            "entrap-array",
            task_conf=TaskConf(executer_type="slurm").with_sbatch_options(mem="16G", time="2:00:00", cpu_per_task=8)
        ).slurm_array_parent(
            children_tasks=match.tasks
        )()




@DryPipe.python_call()
def can_list(prots_fasta, canonicals_seq_pkl):
    can_list = []

    with open(prots_fasta, "r") as f:
        for record in SeqIO.parse(f, "fasta"):
            if record.id.startswith(('IP_', 'II_')) == False:
                can_list.append(str(record.seq))

    with open(canonicals_seq_pkl, 'wb') as f:
        pkl.dump(can_list, f)


def I_to_L(seq):
    return seq.replace('I', 'L')

def non_tryptic(pep, can_list):
    for can in can_list:
        if I_to_L(pep) in I_to_L(can):
            return 'CAN'
    return 'NC'

def get_head(seq_list, can_list, seq_dict):
    new_headers = {}
    x = 0
    for index, pep in enumerate(seq_list):
        prots = seq_dict[pep]

        if any(prot.startswith(('IP_', 'II_')) == False for prot in prots):
            cat = 'CAN'
        else:
            cat = non_tryptic(pep, can_list)

        new_name = '_'.join([cat, str(index), pep])
        new_headers[pep] = new_name

        x += 1
        if x == 100000:
            print('100 000 done')
            x = 0

    return new_headers

@DryPipe.python_call()
def digest_fa(digested_db, canonicals_seq_pkl, prots_seed_0_fasta):


    def write(results, FINAL):
        with open(FINAL, 'w') as f:
            for result in results:
                for pep, header in result.items():
                    f.writelines(['>', header, '\n', pep, '\n'])

    KIWI = digested_db
    PKL = canonicals_seq_pkl
    FINAL = prots_seed_0_fasta
    THREADS = 8

    can_list = pkl.load(open(PKL, 'rb'))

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

    partial_function = partial(get_head, can_list=can_list, seq_dict=seq_dict)

    # Create a pool of processes
    with Pool(int(THREADS)) as pool:

        seq_array = np.array(list(seq_dict.keys()))
        result_arrays = np.array_split(seq_array, int(THREADS))
        result_lists = [list(arr) for arr in result_arrays]

        print(f"Split DONE")

        results = pool.map(partial_function, result_lists)

    write(results, FINAL)


@DryPipe.python_call()
def modify_headers(
    prots_seed_1_txt,
    prots_seed_2_txt,
    prots_seed_3_txt,
    prots_seed_1_fasta,
    prots_seed_2_fasta,
    prots_seed_3_fasta
):

    def get_head(file):
        new_headers = {}
        x = 0
        with open(file, 'r') as f:
            for line in f:
                if line.startswith('sequence'):
                    continue

                line = line.strip().split('\t')
                pep = line[0]
                prots = line[2].split(';')
                pep_type = line[3]
                index = line[4]

                old_head = prots[0].strip('_p_target').split('_')
                if len(old_head) != 3:
                    print("weird old head", old_head)

                if str(pep_type) == 'p_target':
                    entrapment = "ENT"
                elif str(pep_type) == 'target':
                    entrapment = "TGT"

                if (old_head[2] != pep) and (pep_type == "TGT"):
                    print('warning wrong name ', pep, '  ', old_head[2])

                new_name = '_'.join([old_head[0], entrapment, old_head[1], old_head[2]])
                new_headers[pep] = new_name

                x += 1
                if x == 100000:
                    print('100 000 done')
                    x = 0

        return new_headers

    def write(txt_file, fasta_out):
        with open(fasta_out, 'w') as f:
            for pep, header in get_head(txt_file).items():
                f.writelines(['>', header, '\n', pep, '\n'])


    write(prots_seed_1_txt, prots_seed_1_fasta)
    write(prots_seed_2_txt, prots_seed_2_fasta)
    write(prots_seed_3_txt, prots_seed_3_fasta)




"""
# Pour exécuter, voici un exemple d'initialisation des variables d'env nécessaires :  

# ============================  entrap-env.sh ================================= 
#!/bin/bash
. /project/def-xroucou/openprot-v3/code/venv/bin/activate

c=/project/def-xroucou/openprot-v3/code


export PYTHONPATH=$c/OpenProt/src:$c/DryPipe

export DRYPIPE_PIPELINE_INSTANCE_DIR=/project/def-xroucou/openprot-v3/ms/entrap
export DRYPIPE_PIPELINE_GENERATOR=openprot_pipelines.mass_spec.entrapment_analysis:dag

export PG_PIPELINE_DIR=/project/def-xroucou/openprot-v3/pg

export FDR_BENCH_JAR=$c/tools-and-libs/fdrbench-0.0.4/fdrbench-0.0.4.jar

=================================================================================


python -m dry_pipe.cli run 

python -m dry_pipe.cli restart -k entrap-HS-TnP

python -m dry_pipe.cli task -k entrap-HS-TnP --wait --tail 

"""