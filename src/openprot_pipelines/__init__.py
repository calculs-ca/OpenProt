import json
import os
from pathlib import Path
from types import SimpleNamespace

SPECIES_ID_BY_SN = {
    "SC": 1,
    "HS": 2,
    "XT": 5,
    "DR": 6,
    "MM": 11,
    "RN": 13,
    "DM": 14,
    "CE": 15,
    "BT": 16,
    "PT": 18,
    "OA": 20,
#    "ZM": 21,
#    "TB": 22,
    "AT": 29,
}


class OpenProtEnv:

    @classmethod
    def skip_species(cls, species_sn):
        ossl = os.environ.get('OPENPROT_SELECTED_SPECIES_LIST')
        if ossl is None:
            return False
        l = ossl.split(",")
        for sn in l:
            if sn.lower() == species_sn.lower():
                return False

        return True

    @classmethod
    def _mandatory_var(cls, name):
        if name not in os.environ:
            raise Exception(f"missing {name} environment variable")

        v = os.environ[name]

        if v is None or v == "":
            raise Exception(f"environment variable {name} not set or empty")

        return v

    @classmethod
    def genomes_folder(cls):
        return cls._mandatory_var("GENOMES_FOLDER")

    @classmethod
    def species_tree(cls):
        f = Path(__file__).parent.joinpath("proteome_pipeline_seed.json")
        with open(f, "r") as infile:
            return json.load(infile)

    @classmethod
    def resolved_species_tree(cls):

        genomes_folder = Path(cls.genomes_folder())

        def lower_keys(dic):
            return {
                k.lower(): v
                for k, v in dic.items()
            }

        def g():
            for s in cls.species_tree():
                s = lower_keys(s)
                assembly_path = s["assembly_path"]
                assembly_path = genomes_folder.joinpath(assembly_path)
                s["resolved_assembly_path"] = assembly_path
                for annot_key in ["ensembl", "refseq"]:
                    annot_meta = lower_keys(s[annot_key])
                    annot_name = annot_meta["annotation_name"]
                    if annot_key == "refseq":
                        annot_path = assembly_path.joinpath(f"{annot_name}.{annot_meta['dir_suffix']}")
                    else:
                        annot_path = assembly_path.joinpath(annot_name)

                    annot_meta = {
                        **annot_meta,
                        **lower_keys(annot_meta),
                        "resolved_path": annot_path
                    }
                    s[annot_key] = SimpleNamespace(**annot_meta)

                yield s["specie_sn"], SimpleNamespace(**s)

        return dict(g())
    @classmethod
    def uniprot_release_date(cls):
        return cls._mandatory_var("UNIPROT_RELEASE_DATE")

    @classmethod
    def uniprot_download_folder(cls):
        return Path(cls.genomes_folder(), "UNIPROT", f"release_{cls.uniprot_release_date()}".replace("-","_"))



class OpenProtPipelineConf:

    """
{
   "exclude_species_not_in": "HS,SC",
   "exclude_chunks_greater_than": None,
   "pg": {
      "status": "on"
   },
   "co": {
      "status": "on"
   },
   "do": {
      "status": "off",
      "exclude_chunks_greater_than": 1,
   },
   "ms": {
      "status": "off"
   }
}
    """

    def __init__(self, pipeline_instance_dir):
        self.conf_file = os.path.join(pipeline_instance_dir, "pipeline-conf.json")
        with open(self.conf_file) as f:
            self._switch_conf = json.loads(f.read())

        d = self._switch_conf.get("exclude_species_not_in")
        if d is not None:
            self._switch_conf["exclude_species_not_in"] = {
                s.strip() for s in d.split(",")
            }

    def include_species(self, species_sn):
        d = self._switch_conf.get("exclude_species_not_in")
        if d is None:
            return True
        else:
            return species_sn in d

    def include_rs_studies(self):
        return self._switch_conf["include_study_only"]

    def include_sub_pipeline(self, task_prefix):
        sub_pipeline_conf = self._switch_conf[task_prefix]
        status = sub_pipeline_conf["status"]
        if status not in ["on", "off"]:
            raise Exception(f"status must be wither 'on' or 'off'")
        return status == "on"

    def include_chunk(self, chunk_number, task_prefix):
        if task_prefix is None:
            raise Exception(f"task_prefix can't be None")

        if task_prefix not in self._switch_conf:
            raise Exception(f"no conf for sub pipeline {task_prefix} in {self.conf_file}")

        sub_pipeline_conf = self._switch_conf[task_prefix]
        if "exclude_chunks_greater_than" in sub_pipeline_conf:
            exclude_chunks_greater_than = sub_pipeline_conf["exclude_chunks_greater_than"]
        else:
            exclude_chunks_greater_than = self._switch_conf["exclude_chunks_greater_than"]

        if exclude_chunks_greater_than is None:
            return True

        return not chunk_number > exclude_chunks_greater_than

    def all_species_sns(self):
        return [
            sn for sn in SPECIES_ID_BY_SN.keys()
            if self.include_species(sn)
        ]

    def all_study_acc(self):
        return [
            sn for sn in SPECIES_ID_BY_SN.keys()
            if self.include_rs_studies(sn)
        ]

    def get_property(self, name):
        return self._switch_conf[name]