import sys
import pickle as pkl
from multiprocessing import Pool
import os
import numpy as np
from functools import partial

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
        else :
            cat = non_tryptic(pep, can_list)
        

        new_name = '_'.join([cat, str(index), pep])
        new_headers[pep] = new_name

        x += 1
        if x == 100000:
            print('100 000 done')
            x=0

    return new_headers

def write(results, FINAL):
    with open(FINAL, 'w') as f:
        for result in results:
            for pep, header in result.items():
                f.writelines(['>', header, '\n', pep, '\n'])


if __name__ == '__main__':
    # Define the number of CPUs to use
    KIWI = sys.argv[1]
    PKL = sys.argv[2]
    FINAL = sys.argv[3]
    THREADS = sys.argv[4]
    LOG = sys.argv[5]

    sys.stdout = open(LOG, "w")
    sys.stderr = sys.stdout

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
                seq_dict[seq]=[prot]

    partial_function = partial(get_head, can_list=can_list, seq_dict=seq_dict)

    # Create a pool of processes
    with Pool(int(THREADS)) as pool:

        seq_array = np.array(list(seq_dict.keys()))
        result_arrays = np.array_split(seq_array, int(THREADS))
        result_lists = [list(arr) for arr in result_arrays]

        print(f"Split DONE")

        results = pool.map(partial_function, result_lists)
        
    

    write(results, FINAL)
