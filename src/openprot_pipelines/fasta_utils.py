import os


FASTA_SEQUENCE_LINE_WIDTH = 120

def split_into_fasta_sequence_lines(sequence):
    for i in range(0, len(sequence), FASTA_SEQUENCE_LINE_WIDTH):
        yield sequence[i : i + FASTA_SEQUENCE_LINE_WIDTH]
        yield "\n"

def split_table_for_fasta(fasta_file, split_table_file, block_size=None, block_count=None):

    if block_count is None and block_size is None:
        raise Exception(f"must specify either block_count or block_size")

    if block_count is not None and block_size is not None:
        raise Exception(f"must specify either block_count or block_size, not both")

    if block_count == 0:
        raise Exception(f"block_count must be greater than zero or None")

    def read_lines():
        with open(fasta_file) as fa:
            for line in fa.readlines():
                yield line

    if block_size is None:
        seq_count = 0
        for line in read_lines():
            if line.startswith(">"):
                seq_count += 1

        if seq_count == 0:
            raise Exception(f"{fasta_file} does not appear to be a fasta file")

        block_size = round(seq_count / block_count)

    def gen():
        seq_count_in_current_block = 0
        line_number = 1
        block_start = 1
        block_count_so_far = 0

        for line in read_lines():
            if line.startswith(">"):
                if block_count is not None and block_count_so_far == block_count - 1:
                    line_number += 1
                    continue
                if seq_count_in_current_block >= block_size:
                    seq_count_in_current_block = 0
                    yield block_start, line_number - 1
                    block_count_so_far += 1
                    block_start = line_number

                seq_count_in_current_block += 1
            line_number += 1

        yield block_start, line_number - 1

    with open(split_table_file, "w") as f:
        for block_start, block_end in gen():
            f.write(f"{block_start}\t{block_end}\n")


def test_split_table_for_fasta(fasta):

    for n in [None, 1, 2, 10, 50, 100, 10000]:
        split_file_tsv = f"{fasta}.split{n}"
        block_count = 10 if n is None else None
        split_table_for_fasta(fasta, split_file_tsv, block_size=n, block_count=block_count)
        split_file_conc = f"{fasta}.concat{n}"
        if os.path.exists(split_file_conc):
            os.remove(split_file_conc)
        with open(split_file_tsv) as t:
            for l in t.readlines():
                start, end = l.strip().split("\t")
                os.system(f"sed -n {start},{end}p {fasta} >> {split_file_conc}")
            res = os.system(f"diff {fasta} {split_file_conc} ")
            if res == 0:
                continue
            else:
                raise Exception(f"diff {res}")


def read_fasta(file, concatenate_sequence_lines=True):

    if concatenate_sequence_lines:
        conc = lambda lines: ''.join(lines)
    else:
        conc = lambda lines: lines

    with open(file) as fp:
        name, seq = None, []
        for line in fp:
            line = line.strip()
            if line.startswith(">"):
                if name:
                    yield name[1:], conc(seq)
                name, seq = line, []
            else:
                seq.append(line)
        if name:
            yield name[1:], conc(seq)
