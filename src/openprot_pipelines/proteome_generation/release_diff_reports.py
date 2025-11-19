import csv
import os
import sys, getopt

from openprot_pipelines.mass_spec.digest_ms_results import psm_fields


def tsv_to_dict(filepath, openprot_release):
    count = 0
    with open(filepath) as f:
        reader1 = csv.DictReader(f, delimiter='\t')

        result1 = {}
        for row in reader1:
            protseq = row[f"r{openprot_release}_protseq"]
            prottype = row[f"r{openprot_release}_type"]
            key = protseq + '_' + prottype
            if key in result1:
                # implement your duplicate row handling here
                sys.stderr.write("testing duplicates")
                pass
            result1[key] = row
            count += 1

    if count == 0:
        raise Exception(f"empty report: {filepath}")

    return result1


def output_release_info(r_prev_res, r0_res, output):

    prev_release_id = os.environ['PREV_OPENPROT_RELID']

    print(f"PREV_OPENPROT_RELID: {prev_release_id}")

    all_keys = set(list(r0_res.keys()) + list(r_prev_res.keys()))
    with open(output, "w") as fout:
        header = dict(r0_res[list(r0_res.keys())[0]], **r_prev_res[list(r_prev_res.keys())[0]])

        print(f"fields: {header.keys()}")

        writer = csv.DictWriter(fout, header.keys(), delimiter='\t')
        writer.writeheader()
        for key in all_keys:
            if key in r0_res and key in r_prev_res:
                new_dict = dict(r0_res[key], **r_prev_res[key])
                writer.writerow(new_dict)
            else:
                if key in r0_res:
                    new_dict = dict(r0_res[key], **{
                        f'r_{prev_release_id}_protseq': '',
                        f'r_{prev_release_id}_type': '',
                        f'r_{prev_release_id}_sp': '',
                        f'r_{prev_release_id}_ann': ''
                    })
                    writer.writerow(new_dict)
                else:
                    new_dict = dict({'r0_protseq': '', 'r0_type': '', 'r0_sp': '', 'r0_ann': ''}, **r_prev_res[key])
                    writer.writerow(new_dict)


if __name__ == "__main__":
    r0_release_tsv = ''
    prev_release_tsv = ''
    prev_release_nbr = -1
    output = ''

    try:
        opts, args = getopt.getopt(sys.argv[1:], "hr:p:n:o:", ["prev_nbr=", "prev_rep=", "new_rep=", "out="])
    except getopt.GetoptError:
        print(
            'release_diff_reports.py -r <prev_openprot_release_nbr> -p <prev_openprot_release_path> -n '
            '<openprot_release_path> -o <output>')
        sys.exit(2)
    for opt, arg in opts:
        if opt == '-h':
            print(
                'release_diff_reports.py -r <prev_openprot_release_nbr> -p <prev_openprot_release_path> -n '
                '<openprot_release_path> -o <output>')
            sys.exit()
        elif opt in ("-r", "--prev_nbr"):
            prev_release_nbr = arg
        elif opt in ("-p", "--prev_rep"):
            prev_release_tsv = arg
        elif opt in ("-n", "--new_rep"):
            r0_release_tsv = arg
        elif opt in ("-o", "--out"):
            output = arg

    sys.stderr.write("loopin through new release prots\n")
    r0_res = tsv_to_dict(r0_release_tsv, 0)

    sys.stderr.write("loopin through prev release prots\n")
    r_prev_res = tsv_to_dict(prev_release_tsv, prev_release_nbr)

    sys.stderr.write("outputting prots in " + output + "\n")
    output_release_info(r_prev_res, r0_res, output)

    sys.stderr.write("done\n")
