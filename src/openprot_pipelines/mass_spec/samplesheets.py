import csv
import os
from fnmatch import fnmatch
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace


def has_too_many_mods(experiment):
    return (len(experiment.fixmods_list.split(", "))>1 and len(experiment.variable_mods_list.split(", "))>2)


def normalized_enzyme_list(enzyme):
    if "Trypsin" in enzyme:
        enz = 'T'
    elif "Chymotrypsin" in enzyme:
        enz = "CT"
    elif "Glu-C" in enzyme:
        enz = "GC"
    elif "Lys-C" in enzyme:
        enz = "LC"
    elif enzyme == '':
        enz = ''
    elif enzyme == 'Trypsin (no P rule), Chymotrypsin':
        enz = "TnP-CT"
    else:
        return 'NA'

    if '(no P rule)' in enzyme:
        enz += 'nP'
    return enz



class StudiesWorkChunk:
    """
    Class for parsing samplesheets and subdividing experiments into manageable chunk sizes
    """

    class GlobExperimentMatcher:
        def __init__(self, experiment_name_matcher):
            self.experiment_name_matcher = experiment_name_matcher

        def select(self, experiment):
            return fnmatch(experiment.experiment_name, self.experiment_name_matcher)

    class ExperimentWhiteList:
        def __init__(self, white_list_file):
            def g():
                with open(white_list_file, "r") as f:
                    for line in f:
                        if line.startswith("#") or line == "":
                            continue
                        yield line.strip()
            self.exp_names = set(g())

        def select(self, experiment):
            return experiment.experiment_name in self.exp_names


    def __init__(self, name, chunk_type, studies, range_if_split_chunk=None):
        self.species_sn = name[0:2]
        self.name = name
        self.chunk_type = chunk_type
        self.studies = studies
        self.range_if_split_chunk = range_if_split_chunk
        self.experiment_filter = None


    def set_experiment_glob_filter(self, experiment_glob_filter):
        self.experiment_filter = StudiesWorkChunk.GlobExperimentMatcher(experiment_glob_filter)

    def set_experiment_white_list(self, white_list_file):
        self.experiment_filter = StudiesWorkChunk.ExperimentWhiteList(white_list_file)


    def load_extra_filter_from_env_if_exists(self):
        wf = os.environ.get("MS_WHITE_LIST_EXPERIMENT_FILTER")
        gf = os.environ.get("MS_GLOB_EXPERIMENT_FILTER")
        if wf and gf:
            raise Exception(
                f"two conflicting filters defined in env: MS_WHITE_LIST_EXPERIMENT_FILTER MS_GLOB_EXPERIMENT_FILTER"
            )
        if wf is not None:
            self.set_experiment_white_list(wf)

        if gf is not None:
            self.set_experiment_glob_filter(gf)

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

    def experiments_as_list(self):
        return list(self.experiments())


    def exclude(self, experiment):
        if self.experiment_filter is None:
            return False
        else:
            return not self.experiment_filter.select(experiment)

    def experiments(self):
        for ss in self.all_ms_sample_sheets():
            for s in self.studies:
                if s.lower() in ss.name.lower():
                    for experiment in self.parse_samplesheet_rows(ss):

                        if experiment.species_sn != self.species_sn:
                            continue

                        if self.range_if_split_chunk is None:
                            if not self.exclude(experiment):
                                yield experiment
                        else:
                            line_in_samplesheet = experiment.line_in_samplesheet
                            r = range(self.range_if_split_chunk[0], self.range_if_split_chunk[1] + 1)
                            if line_in_samplesheet in r:
                                if not self.exclude(experiment):
                                    yield experiment

    def enzymes_combos_in_chunk(self):
        return {
            e.normalized_enzyme_list for e in self.experiments()
        }

    @staticmethod
    def all_ms_sample_sheets():
        return Path(__file__).parent.joinpath("samplesheets").glob("*.tsv")


    @staticmethod
    def all_normalized_enzymes_for_species(species_sn):
        def g():
            for ss in StudiesWorkChunk.all_ms_sample_sheets():
                for experiment in StudiesWorkChunk.parse_samplesheet_rows(ss):
                    if experiment.species_sn == species_sn:
                        yield experiment.normalized_enzyme_list
        return set(g())


    @staticmethod
    def parse_samplesheet_rows(file_path):
        class Experiment(SimpleNamespace):
            def __repr__(self):
                return f"Exp '{self.experiment_name}' at line {self.line_in_samplesheet} in {self.samplesheet_name}\n {self.__dict__}"

        species_sn_by_species_fragile_text = {
            'Homo sapiens': 'HS',
            'Homo Sapiens': 'HS',
            'human': 'HS',
            'Mus musculus': 'MM',
            'Rattus norvegicus': 'RN',
            'Caenorhabditis elegans': 'CE',
            'Zea mays': 'ZM',
            'Trypanosoma brucei': 'TB',
            'Xenopus tropicalis': 'XT',
            'Saccharomyces cerevisiae S288c': 'SC',
            'Danio rerio': 'DR',
            'Pan troglodytes': 'PT',
            'Drosophila melanogaster': 'DM',
            'Bos taurus': 'BT',
            'Ovis aries': 'OA',
            'Arabidopsis thaliana': 'AT'
        }

        with open(file_path, 'r') as samplesheet:
            reader = csv.reader(samplesheet, delimiter='\t')
            for n, row in enumerate(reader):
                if n == 0:
                    sample_sheet_fields = row
                    sample_sheet_fields[0] = sample_sheet_fields[0].strip('#')
                    continue

                o = dict(zip(sample_sheet_fields, row))
                o['line_in_samplesheet'] = n + 1
                o['species_sn'] = species_sn_by_species_fragile_text[o['specie_name']]          
                o['samplesheet_name'] = Path(file_path).name

                nel = normalized_enzyme_list(o['enzyme_list'])
                if not nel:
                    nel = "T"

                o['normalized_enzyme_list'] = nel


                if 'msgf_fragmentation' not in o:
                    raise Exception(f"samplesheet {file_path}, has no msgf_fragmentation column, cols are: {sample_sheet_fields}")

                yield Experiment(**o)

    @staticmethod
    def parse(name_for_single=None):

        f =  Path(__file__).parent.joinpath("samplesheets").joinpath("work-chunks.csv").__str__()

        with open(f) as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or line == "":
                    continue

                chunk_name, count, studies = [s.strip() for s in line.split(",")]

                if name_for_single is not None:
                    if chunk_name != name_for_single:
                        continue

                chunk_type = chunk_name[3:4]

                if chunk_type == "s":
                    try:
                        study, min_max = studies.split(":")
                        mi, ma = min_max.split("-")
                        yield StudiesWorkChunk(chunk_name, chunk_type, {study}, [int(mi), int(ma)])
                    except ValueError:
                        raise Exception(f"Invalid studies chunk: {chunk_name}")
                else:
                    studies = set([s.strip() for s in studies.split(";")])

                    if chunk_type == "g" or chunk_name == "o-g-all":
                        yield StudiesWorkChunk(chunk_name, chunk_type, studies)
                    elif chunk_type == "1":
                        yield StudiesWorkChunk(chunk_name, chunk_type, studies)
                    else:
                        raise Exception(f"Unknown chunk type {chunk_type}, {line}")

    @staticmethod
    def create_from_chunk_name(name):
        studies_chunk = list(StudiesWorkChunk.parse(name))
        if len(studies_chunk) != 1:
            raise Exception(f"expected exactly 1 chunk, got {len(studies_chunk)}, chunk name: {name}")

        return studies_chunk[0]

    @staticmethod
    def all_work_chunks():
        return list(StudiesWorkChunk.parse())

    @staticmethod
    def create_chunk_assigner():
        chunks = StudiesWorkChunk.all_work_chunks()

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


def experiment_grouped_by_chunk_name():
    chunk_func = StudiesWorkChunk.create_chunk_assigner()

    def g():
        for ss in StudiesWorkChunk.all_ms_sample_sheets():
            for e in StudiesWorkChunk.parse_samplesheet_rows(ss):
                idx = e.line_in_samplesheet
                study = e.dataset_identifier
                species = e.specie_name

                chunk = chunk_func(study, idx, e.species_sn)

                yield chunk, e

    def k(t):
        return t[0].name

    return {
        name: list(gr0)
        for name, gr0 in groupby(sorted(g(), key=k), key=k)
    }

def test_all_exp_in_a_chunk():

    total = 0

    for name, gr0 in experiment_grouped_by_chunk_name().items():

        studies_chunk_in_group = gr0

        chunk = list(StudiesWorkChunk.parse(name))[0]

        exps_in_studies_chunk_in_group = [
            c[1]
            for c in studies_chunk_in_group
            if chunk.species_sn == c[1].species_sn
        ]

        exp_from_chunk = StudiesWorkChunk.create_from_chunk_name(name).experiments_as_list()

        sps = set([e.species_sn for e in exp_from_chunk])
        sps_count = len(sps)

        c1 = len(exp_from_chunk)
        c2 = len(exps_in_studies_chunk_in_group)
        if c1 != c2:
            msg = f"Counts differ {name} {c1} != {c2}    ->{sps_count}"
            #raise Exception()
            print(msg)
            continue

        total  += len(studies_chunk_in_group)
        print(f"{name}, {len(studies_chunk_in_group)}      ->{sps_count}")

    print(f"total: {total}")


def check_diff():

    ex_g = [
        t[1]
        for t in experiment_grouped_by_chunk_name().get("hs-g-a")
    ]

    ex_c = list(StudiesWorkChunk.experiments("hs-g-a"))

    def p(e):
        print(f"{e.dataset_identifier} {e.line_in_samplesheet} {e.species_sn}")

    for e in ex_g:
        p(e)

    print(f"=====================")

    for e in ex_c:
        p(e)

    print(f"z")


if __name__ == "__main__":
    test_all_exp_in_a_chunk()
