import itertools
import unittest
from pathlib import Path

from dry_pipe import DryPipe
from openprot_pipelines.utils import SqliteHelper


@DryPipe.python_call()
def prepare_protein_batches(
    protein_sequences_db, proteins_per_batch, existing_structures_db, __task_output_dir, group_lengths, test_iterable=None
):

    def iterate_over_all_alt_proteins():
        if test_iterable is not None:
            yield from test_iterable
        else:
            with SqliteHelper(protein_sequences_db) as db:

                db.attach(es=existing_structures_db)

                for protein_seq_id, sequence in db.execute("""
                    select 
                        t.protein_seq_id, t.sequence
                    from protein_seq t
                    join protein_types_2 t2 on t2.protein_seq_id = t.protein_seq_id
                    where                 
                        (t2.i > 0 or t2.c > 0) and 
                        t.protein_seq_id not in (select s.id from es.existing_structures_seq_ids s)
                    order by length(t.sequence)
                """):
                    yield protein_seq_id, sequence

    group_lengths = [int(l) for l in group_lengths.split(",")]

    def group_by_protein_length(t):
        protein_sequence = t[1]
        protein_length = len(protein_sequence)
        group_idx = 0
        for max_length in group_lengths:
            if max_length >= protein_length:
                return group_idx
            else:
                group_idx += 1

        return group_idx


    for protein_group_idx, prot_group_iterator in itertools.groupby(iterate_over_all_alt_proteins(), key=group_by_protein_length):

        batch_number = 0
        c = 0
        for prot_group_chunk in itertools.batched(prot_group_iterator, proteins_per_batch):
            with open(Path(__task_output_dir, f"batch_{protein_group_idx}-{batch_number}.fasta"), "w") as f:
                for protein_seq_id, sequence in prot_group_chunk:
                    f.write(f">{protein_seq_id}\n{sequence}\n")
                    c += 1
            batch_number += 1

        print(f"{c} proteins in group {protein_group_idx}")



class TestCase1(unittest.TestCase):

    def test_1(self):
        __task_output_dir = Path("/home/maxl/dev/OpenProt/tmp"),

        test_set = [
            (121, '11A'),
            (122, '11B'),
            (123, '111C'),

            (124, '11111D'),
            (125, '11111111E'),

            (126, '111111111111F'),
            (127, '1111111111111111G'),
            (128, '1111111111111111H'),
            (129, '1111111111111111I'),
            (130, '11111111111111111J')
        ]

        __task_output_dir = Path("/home/maxl/dev/OpenProt/tmp")

        prepare_protein_batches.func(
            protein_sequences_db=None,
            proteins_per_batch=2,
            existing_structures_db=None,
            __task_output_dir=__task_output_dir,
            group_lengths="4,10",
            test_iterable=test_set
        )

        def load_prots(fasta_filename):
            def r():
                with open(__task_output_dir.joinpath(fasta_filename)) as f:
                    i = iter(f.readlines())
                    while True:
                        try:
                            line = next(i)
                            if line.startswith(">"):
                                yield int(line[1:].strip()), next(i).strip()
                        except StopIteration:
                            break

            return list(r())

        self.assertEqual([
            load_prots("batch_0-0.fasta"),
            load_prots("batch_0-1.fasta")
        ], [
            [(121, '11A'),
             (122, '11B')],
            [(123, '111C')]
        ])

        self.assertEqual([
            load_prots("batch_1-0.fasta")
        ], [
            [(124, '11111D'), (125, '11111111E')]
        ])

        self.assertEqual([
            load_prots("batch_2-0.fasta"),
            load_prots("batch_2-1.fasta"),
            load_prots("batch_2-2.fasta")
        ], [
            [(126, '111111111111F'),
             (127, '1111111111111111G')],

            [(128, '1111111111111111H'),
             (129, '1111111111111111I')],

            [(130, '11111111111111111J')]
        ])


if __name__ == "__main__":

    TestCase1().test_1()
