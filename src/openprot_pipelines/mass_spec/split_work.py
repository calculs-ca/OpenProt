from itertools import groupby
from pathlib import Path

from openprot_pipelines.mass_spec.funcs import all_ms_sample_sheets, parse_samplesheet_rows, \
    species_sn_by_species_fragile_text
from openprot_pipelines.utils import SqliteHelper


def gen_initial_work_chunk_csv():

    with SqliteHelper("/home/maxl/dev/OpenProt/ms-studies-meta-data.db") as db:

        def g():
            def q(filter):
                yield from db.execute(f"""
                    select e.species_sn, s.dataset_identifier, count(*)
                    from experiments e
                    join studies s on e.study_id = s.id
                    where {filter}
                    group by 1, 2    
                """)

            for sn, study, experiment_count in q("e.species_sn = 'HS'"):
                if experiment_count < 100:
                    yield "hs-g-a", study, experiment_count
                elif experiment_count < 200:
                    yield "hs-g-b", study, experiment_count
                elif experiment_count < 300:
                    yield "hs-g-c", study, experiment_count
                elif experiment_count < 500:
                    yield "hs-g-d", study, experiment_count
                elif experiment_count < 875:
                    yield "hs-g-e", study, experiment_count
                else:
                    if experiment_count < 1500:
                        yield f"hs-{study}", study, experiment_count
                    else:
                        chunk_size = 1500
                        for b in range(1, int(round(experiment_count / chunk_size, 0))):
                            up_to = chunk_size * b
                            yield f"hs-s-{study}-{up_to}", study, experiment_count

                        yield f"hs-s-{study}-{experiment_count}", study, experiment_count

            for sn, study, experiment_count in q("e.species_sn = 'MM'"):
                yield f"mm-g-all", study, experiment_count
            for sn, study, experiment_count in q("e.species_sn = 'AT'"):
                yield f"at-g-all", study, experiment_count
            for sn, study, experiment_count in q("species_sn not in ('MM', 'HS', 'AT')"):
                yield f"o-g-all", study, experiment_count

        def k(t):
            return t[0]

        for study_group_id, tuples in groupby(sorted(g(), key=k), key=k):
            tuples = list(tuples)
            studies_in_group = [s for _, s, cnt in tuples]
            experiment_count_in_group = sum([cnt for _, s, cnt in tuples])
            print(f"{study_group_id}, {experiment_count_in_group}, {';'.join(studies_in_group)}")


def test_all_exp_in_a_chunk():
    """
    StudiesChunk.create_chunk_assigner()
     will raise an exception if an experiment matches more than one group, or if matches none

     this test completing without crash implies that

    """

    chunk_func = StudiesChunk.create_chunk_assigner()

    def g():
        for ss in all_ms_sample_sheets():
            for e in parse_samplesheet_rows(ss):
                idx = e['line_in_samplesheet']
                study = e['dataset_identifier']
                species = e['specie_name']

                species_sn = species_sn_by_species_fragile_text[species].lower()

                chunk = chunk_func(study, idx, species_sn)

                yield chunk, e

    def k(t):
        return t[0].name

    total = 0
    for name, gr in groupby(sorted(g(), key=k), key=k):
        gr = list(gr)
        total  += len(gr)
        print(f"{name}, {len(gr)}")

    print(f"total: {total}")

class StudiesChunk:

    def __init__(self, name, chunk_type, studies, range_if_split_chunk=None):
        self.species_sn = name[0:2]
        self.name = name
        self.chunk_type = chunk_type
        self.studies = studies
        self.range_if_split_chunk = range_if_split_chunk

    def __repr__(self):
        if self.chunk_type == "s":
            range_display = f", {self.range_if_split_chunk}"
        else:
            range_display = ""

        return f"StudiesChunk({self.name}, {self.studies}{range_display})"

    def contains(self, study, experiment_idx, species_sn):

        if self.species_sn != species_sn:
            return False

        if study not in self.studies:
            return False

        if self.range_if_split_chunk is None:
            return True

        mi, ma = self.range_if_split_chunk

        return experiment_idx >= mi and experiment_idx <= ma


    @staticmethod
    def parse():

        f =  Path(__file__).parent.joinpath("samplesheets").joinpath("work-chunks.csv").__str__()

        with open(f) as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or line == "":
                    continue

                chunk_name, count, studies = [s.strip() for s in line.split(",")]
                chunk_type = chunk_name[3:4]

                if chunk_type == "s":
                    try:
                        study, min_max = studies.split(":")
                        mi, ma = min_max.split("-")
                        yield StudiesChunk(chunk_name, chunk_type, studies, [int(mi), int(ma)])
                    except ValueError:
                        raise Exception(f"Invalid studies chunk: {chunk_name}")
                else:
                    studies = set([s.strip() for s in studies.split(";")])

                    if chunk_type == "g" or chunk_name == "o-g-all":
                        yield StudiesChunk(chunk_name, chunk_type, studies)
                    elif chunk_type == "1":
                        yield StudiesChunk(chunk_name, chunk_type, studies)
                    else:
                        raise Exception(f"Unknown chunk type {chunk_type}, {line}")


    @staticmethod
    def create_chunk_assigner():
        chunks = list(StudiesChunk.parse())

        def f(study, experiment_idx, species_sn):

            def g():
                for chunk in chunks:
                    if chunk.contains(study, experiment_idx, species_sn):
                        yield chunk

            matched_chunks = list(g())

            if len(matched_chunks) != 1:
                raise Exception(
                    f"experiment {experiment_idx} in {study} contained in {len(matched_chunks)} chunks, expected 1"+
                    f"{[c.name for c in matched_chunks]}"
                )

            return matched_chunks[0]

        return f

    @staticmethod
    def create_sub_pipeline_instance_dirs(base_dir):

        chunk_func = StudiesChunk.create_chunk_assigner()

        def g():
            for ss in all_ms_sample_sheets():
                for e in parse_samplesheet_rows(ss):
                    idx = e['line_in_samplesheet']
                    study = e['dataset_identifier']
                    species = e['specie_name']

                    species_sn = species_sn_by_species_fragile_text[species].lower()

                    chunk = chunk_func(study, idx, species_sn)

                    yield chunk, e

        def k(t):
            return t[0].name

        total = 0

        for name, experiments in groupby(sorted(g(), key=k), key=k):
            experiments = [e for _, e in experiments]
            total += len(experiments)

            pid = Path(base_dir, name)
            pid.mkdir(parents=True, exist_ok=True)

            with open(pid.joinpath("mgf-list.txt"), "w") as sync_list_file:
                for e in experiments:
                    sync_list_file.write(e['dataset_path'])
                    sync_list_file.write('\n')

            print(f"{name}, {len(experiments)}")


def gen_sub_pipelines():


    return


if __name__ == "__main__":

    StudiesChunk.create_sub_pipeline_instance_dirs("/home/maxl/dev/OpenProt/tmp")

    #test_all_exp_in_a_chunk()
    #for s in StudiesChunk.parse():
    #    print(s)
    #main_task_conf()