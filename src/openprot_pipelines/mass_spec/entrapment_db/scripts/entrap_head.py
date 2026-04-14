import sys
import pickle as pkl
from multiprocessing import Pool
import os
import numpy as np
from functools import partial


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
                print('warning wrong name ', pep,'  ', old_head[2])

            new_name = '_'.join([old_head[0], entrapment, old_head[1], old_head[2]])
            new_headers[pep] = new_name

            x += 1
            if x == 100000:
                print('100 000 done')
                x=0

    return new_headers

def write(file, FINAL):
    with open(FINAL, 'w') as f:
        for pep, header in get_head(file).items():
            f.writelines(['>', header, '\n', pep, '\n'])


if __name__ == '__main__':
    TXT = sys.argv[1]
    FINAL = sys.argv[2]
    LOG = sys.argv[3]

    sys.stdout = open(LOG, "w")
    sys.stderr = sys.stdout
        
    write(TXT, FINAL)
