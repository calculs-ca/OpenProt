import json
import os

from dry_pipe import DryPipe

standard_enzyme_names = {
    'Trypsin (no P rule)': 'Trypsin',
    'Lys-C': 'lys-c',
    'Lys-C (no P rule)': 'lys-c'
}

def _default_schema():
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "MS²ReScore configuration",
        "description": "MS²ReScore JSON configuration file.",
        "type": "object",
        "required": ["general", "ms2pip", "percolator"],
        "properties": {
            "general": {
                "description": "General MS²ReScore settings.",
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "pipeline": {
                        "description": "Pipeline to use, depending on input format",
                        "type": "string",
                        "enum": ["infer", "pin", "tandem", "maxquant", "msgfplus", "peptideshaker"],
                        "default": "infer"
                    },
                    "feature_sets": {
                        "description": "Feature sets for which to generate PIN files and optionally run Percolator.",
                        "type": "array",
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "string",
                                "enum": ["searchengine", "rt", "ms2pip"]
                            },
                            "minitems": 1
                        },
                        "minItems": 1,
                        "uniqueItems": True,
                        "default": ["searchengine", "rt", "ms2pip"]
                    },
                    "id_decoy_pattern": {
                        "description": "Pattern used to identify the decoy PSMs in identification file. Passed to `--pattern` option of Percolator converters.",
                        "oneOf": [{"type": "string"}, {"type": "null"}],
                        "default": None
                    },
                    "run_percolator": {
                        "description": "Run Percolator within MS²ReScore",
                        "type": "boolean",
                        "default": False
                    },
                    "num_cpu": {
                        "description": "Number of parallel processes to use; -1 for all available",
                        "type": "number",
                        "multipleOf": 1,
                        "minimum": -1,
                        "default": -1
                    },
                    "config_file": {
                        "description": "Path to configuration file",
                        "oneOf": [{"type": "string"}, {"type": "null"}]
                    },
                    "identification_file": {
                        "description": "Path to identification file",
                        "type": "string"
                    },
                    "mgf_path": {
                        "description": "Path to MGF file or directory with MGF files",
                        "oneOf": [{"type": "string"}, {"type": "null"}]
                    },
                    "tmp_path": {
                        "description": "Path to directory to place temporary files",
                        "oneOf": [{"type": "string"}, {"type": "null"}]
                    },
                    "output_filename": {
                        "description": "Path and root name for output files",
                        "oneOf": [{"type": "string"}, {"type": "null"}]
                    },
                    "log_level": {
                        "description": "Logging level",
                        "type": "string",
                        "enum": ["debug", "info", "warning", "error", "critical"]
                    },
                    "plotting": {
                        "description": "Output PDF with additional Rescore plots",
                        "type": "boolean",
                        "default": False
                    }
                },
                "ms2pip": {
                    "description": "MS²PIP settings.",
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "model": {
                            "description": "MS²PIP model to use (see MS²PIP documentation)",
                            "type": "string",
                            "default": "HCD"
                        },
                        "frag_error": {
                            "description": "MS2 error tolerance in Da",
                            "type": "number",
                            "minimum": 0,
                            "default": 0.02
                        },
                        "modifications": {
                            "description": "Array of peptide mass modifications",
                            "type": "array",
                            "items": {
                                "$ref": "#/definitions/modifications"
                            }
                        }
                    }
                },
                "percolator": {
                    "description": "Command line options directly passed to Percolator (see the Percolator wiki)",
                    "type": "object"
                },
                "maxquant_to_rescore": {
                    "description": "Settings specific to the MaxQuant pipeline",
                    "type": "object",
                    "required": ["mgf_dir", "modification_mapping", "fixed_modifications"],
                    "additionalProperties": False,
                    "properties": {
                        "mgf_dir": {
                            "description": "Path to directory with MGF files",
                            "type": "string"
                        },
                        "modification_mapping": {
                            "description": "Mapping of MaxQuant modification labels to modifications names for MS²PIP",
                            "type": "object",
                            "default": {}
                        },
                        "fixed_modifications": {
                            "description": "Mapping of amino acids with fixed modifications to the modification name",
                            "type": "object",
                            "default": {}
                        }
                    }
                }
            },
            "definitions": {
                "modifications": {
                    "description": "Peptide mass modifications, per amino acid",
                    "type": "object",
                    "required": ["name", "unimod_accession", "mass_shift", "amino_acid", "n_term", "c_term"],
                    "additionalProperties": False,
                    "properties": {
                        "name": {
                            "description": "Unique name for modification",
                            "type": "string"
                        },
                        "unimod_accession": {
                            "description": "Unimod accession of modification",
                            "type": "number",
                            "multipleOf": 1
                        },
                        "mass_shift": {
                            "description": "Mono-isotopic mass shift",
                            "type": "number"
                        },
                        "amino_acid": {
                            "description": "Amino acid one-letter code, or null if amino acid-agnostic (e.g. N-term acetylation)",
                            "oneOf": [
                                {"type": "string", "minLength": 1, "maxLength": 1},
                                {"type": "null"}
                            ]
                        },
                        "n_term": {
                            "description": "Modification is N-terminal",
                            "type": "boolean"
                        },
                        "c_term": {
                            "description": "Modification is C-terminal (only implemented for MSGF+ mzid and Percolator PIN input formats)",
                            "type": "boolean"
                        }
                    }
                }
            }
        }
    }


@DryPipe.python_call()
def make_m2r_config(m2r_config, m2r_config_schema, __scratch_dir, __task_output_dir, peptideshaker_report,
                    spectra_file, enzyme, m2r_proteins, m2r_proteins_decoys, search_db, enzyme_list,
                    msgf_protocol, msgf_fragmentation, dataset_name):
    
    with open(m2r_config_schema, "w") as f:
        f.write(json.dumps(_default_schema(), indent=4))

#-msgf_protocol            MS-GF+ protocol id option.
#                          0: Automatic (Default)
#                          1: Phosphorylation
#                          2: iTRAQ
#                          3: iTRAQPhospho
#                          4: TMT
#                          5: Standard

#-msgf_fragmentation       MS-GF+ fragmentation id option, 
#                          0: As written in the spectrum or CID if no info, 
#                          1: CID, 2: ETD, 3: HCD, 4: UVPD.
#                          Default is '3'.


    ms2pip_model = 'HCD' # default
    if msgf_protocol == 3:
        ms2pip_model = 'iTRAQphospho'
    elif msgf_protocol == 2:
        ms2pip_model = 'iTRAQ'
    elif msgf_protocol == 4 and msgf_fragmentation == 1:
        ms2pip_model = 'CID-TMT'
    elif msgf_protocol == 4:
        ms2pip_model = 'TMT'
    elif msgf_fragmentation == 1:
        ms2pip_model = 'CID'

    enzyme = enzyme_list if enzyme_list not in standard_enzyme_names else standard_enzyme_names[enzyme_list]

    config = {
        "$schema": m2r_config_schema,
        "general": {
            "pipeline": "peptideshaker",
            "feature_sets": [
                [
                    "searchengine",
                    "ms2pip",
                    "rt"
                ]
            ],
            "run_percolator": True,
            "id_decoy_pattern": "_REVERSED",
            #"num_cpu": 4,
            #"config_file": m2r_config,
            #"tmp_path": f"{__scratch_dir}/tmp/",
            #"identification_file": peptideshaker_report,
            "mgf_path": spectra_file,
            "output_filename": f"{__task_output_dir}/{dataset_name}"
        },
        "ms2pip": {
            "model": ms2pip_model,
            "frag_error": 0.02,
            "modifications": [
            {"name":"Acetyl", "unimod_accession":1, "mass_shift":42.010565, "amino_acid":None, "n_term":True, "c_term": False},
            {"name":"Carbamidomethyl", "unimod_accession":4, "mass_shift":57.021464, "amino_acid":"C", "n_term":False, "c_term": False},
            {"name":"Deamidated", "unimod_accession":7, "mass_shift":0.984016, "amino_acid":"N", "n_term":False, "c_term": False},
            {"name":"PhosphoS", "unimod_accession":21, "mass_shift":79.966331, "amino_acid":"S", "n_term":False, "c_term": False},
            {"name":"PhosphoT", "unimod_accession":21, "mass_shift":79.966331, "amino_acid":"T", "n_term":False, "c_term": False},
            {"name":"PhosphoY", "unimod_accession":21, "mass_shift":79.966331, "amino_acid":"Y", "n_term":False, "c_term": False},
            {"name":"Pyro-carbamidomethyl", "unimod_accession":26, "mass_shift":39.994915, "amino_acid":"C", "n_term":False, "c_term": False},
            {"name":"Glu->pyro-Glu", "unimod_accession":27, "mass_shift":-18.010565, "amino_acid":"E", "n_term":True, "c_term": False},
            {"name":"Gln->pyro-Glu", "unimod_accession":28, "mass_shift":-17.026549, "amino_acid":"Q", "n_term":True, "c_term": False},
            {"name":"Oxidation", "unimod_accession":35, "mass_shift":15.994915, "amino_acid":"M", "n_term":False, "c_term": False},
            {"name":"iTRAQ", "unimod_accession":214, "mass_shift":144.102063, "amino_acid":None, "n_term":True, "c_term": False},
            {"name":"Ammonia-loss", "unimod_accession":385, "mass_shift":-17.026549, "amino_acid":"C", "n_term":True, "c_term": False},
            {"name":"TMT6plexN", "unimod_accession":737, "mass_shift":229.162932, "amino_acid":"N", "n_term":False, "c_term": False},
            {"name":"TMT6plex", "unimod_accession":737, "mass_shift":229.162932, "amino_acid":None, "n_term":True, "c_term": False},
            {"name":"Amidated", "unimod_accession": 2, "mass_shift": -0.984016, "amino_acid":None, "n_term": False, "c_term": True}
            ]
        },
        "percolator": {
            "-picked-protein": search_db,
            "-protein-enzyme": enzyme,
            "-results-proteins": m2r_proteins,
            "-decoy-results-proteins": m2r_proteins_decoys,
            "-protein-decoy-pattern": "_REVERSED",
            "-protein-report-duplicates": ""
        }
    }

    with open(m2r_config, 'w') as f:
        f.write(json.dumps(config, indent=4))
