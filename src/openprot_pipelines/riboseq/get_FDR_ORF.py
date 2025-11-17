#!/usr/bin/python3
"""
Description: script made to get FDR ORF with a list of their ID and a .tsv containing all the ORF
"""

import sys


def main(ID_list_file, all_ORF_file, FDR_ORF_file):
    ORF = {}
    l_ORF = []

    # Add a newline at the end of ID_list_file if not present
    # ID_list_file.seek(-1, 2)  # go at the end of the file
    # if ID_list_file.read(1) != '\n':
    #     # add missing newline if not already present
    #     ID_list_file.write('\n')
    #     ID_list_file.flush()
    # ID_list_file.seek(0)

    # Get the FDR ORF ID
    print("reading ID list file")
    while True:
        line = ID_list_file.readline()
        if line == '':
            break
        ID = line[:-1]
        if ID not in l_ORF:
            l_ORF.append(ID)

    # Write FDR_ORF_file header
    header = all_ORF_file.readline()
    FDR_ORF_file.write(header)
    # Get the FDR ORF
    print("filtering orf file with IDs")
    while True:
        line = all_ORF_file.readline()
        if line == '':
            break

        columns = line.split("\t")
        ID = columns[1]

        if ID in l_ORF:
            FDR_ORF_file.write(line)

    ID_list_file.close()
    all_ORF_file.close()
    FDR_ORF_file.close()


if __name__ == '__main__':
    if len(sys.argv) < 3:
    	sys.exit('Not enough parameters.\nUsage: python program.py ID_list.txt all_ORF.tsv')

    ID_list_file = open(sys.argv[1],'r')
    all_ORF_file = open(sys.argv[2],'r')
    FDR_ORF_file = open('FDR_ORF.tsv','w')

    # ID_list_file = open(
    #     "/storage/Documents/service/externe/roucou/analysis/tis_analysis/analysis_2.0/fdr/cit_orf_id_list", 'r')
    # all_ORF_file = open(
    #     "/storage/Documents/service/externe/roucou/analysis/tis_analysis/analysis_2.0/fdr/GSE61012.orfs.tsv", 'r')
    # FDR_ORF_file = open(
    #     '/storage/Documents/service/externe/roucou/analysis/tis_analysis/analysis_2.0/fdr/FDR_ORF.tsv',
    #     'w'
    # )

    main(ID_list_file, all_ORF_file, FDR_ORF_file)
