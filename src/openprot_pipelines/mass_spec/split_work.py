import sys
from itertools import groupby
from pathlib import Path

from openprot_pipelines.mass_spec.funcs import all_ms_sample_sheets, parse_samplesheet_rows, \
    species_sn_by_species_fragile_text
from openprot_pipelines.utils import SqliteHelper


def experiment_set_for_perf_test():
    exp_list = """
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f23	6862
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f24	6524
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f13	6193
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f06	5747
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f15	5483
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f12	5091
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f23	4840
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f07	4645
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f05	4429
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f14	4344
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f06	4266
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f20	3703
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f04	3658
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f22	3304
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f21	3131
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f09	2838
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f19	2647
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f04	2456
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f05	2413
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f05	1951
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f11	1923
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f12	1888
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f03	1765
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f07	1457
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_fA	1302
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f24	1176
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f14	1050
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f16	887
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f10	871
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f21	857
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f22	803
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f08	748
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f10	700
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f08	658
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f09	560
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f07	546
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f06	516
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f15	505
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f03	417
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f02	408
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f18	402
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f04	395
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f03	385
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f11	351
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f22	325
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_fA	285
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f11	272
    TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_W_BI_20130412_H-PM_f01	245
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_fA	220
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f17	202
    TCGA_AR-A1AP_AN-A0FK_AO-A0J6_117C_W_BI_20130517_H-PM_f21	193
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f10	189
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f01	157
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f11	106
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f05	104
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f12	103
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_P_BI_20130702_H-PM_f02	102
    TCGA_AR-A1AW_AR-A1AV_C8-A135_117C_W_BI_20130628_H-PM_f13	97
    """.strip()

    def g():
        for e in exp_list.split("\n"):
            name, cnt = e.split("\t")
            yield name.strip()

    return set(g())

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

        print(f"will create sub pipelines in {base_dir}")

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

            with open(pid.joinpath(f"env-{name}.sh"), "w") as env_file:
                env_file.write("#!/bin/bash\n\n")
                env_file.write(f"export DRYPIPE_PIPELINE_INSTANCE_DIR={pid}\n")
                env_file.write(f". ../env.sh\n")


            if name == "hs-1-TCGA_BRCA":

                #s0 = set([e['experiment_name'] for e in experiments])
                s1 = experiment_set_for_perf_test()
                #z = s1 - s0
                with open(pid.joinpath("perf-set.tsv"), "w") as f:
                    f.write("\n".join(s1))


            print(f"{name}, {len(experiments)}")


def main():


    return


if __name__ == "__main__":

    StudiesChunk.create_sub_pipeline_instance_dirs(sys.argv[1])

    #test_all_exp_in_a_chunk()
    #for s in StudiesChunk.parse():
    #    print(s)
    #main_task_conf()