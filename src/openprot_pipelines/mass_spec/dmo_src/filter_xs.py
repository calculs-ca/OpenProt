import xml.etree.ElementTree as ET
import re

#input_file = snakemake.input.pepxml_fixed_ptm
#output_file = snakemake.output.pepxml_fixed_filtx

def filter_pepxml_text(input_file, output_file):
    with open(input_file, "r") as fin, open(output_file, "w") as fout:
        buffer = []
        inside_block = False
        skip_block = False

        for line in fin:
            if "<spectrum_query" in line:
                inside_block = True
                buffer = [line]
                skip_block = False
                continue

            if inside_block:
                buffer.append(line)

                if 'peptide="' in line:
                    peptide = line.split('peptide="')[1].split('"')[0]
                    if 'X' in peptide:
                        skip_block = True

                if "</spectrum_query>" in line:
                    if not skip_block:
                        fout.writelines(buffer)
                    inside_block = False
                    buffer = []
                continue

            # outside spectrum_query → write directly
            fout.write(line)


#filter_pepxml_text(input_file, output_file)
