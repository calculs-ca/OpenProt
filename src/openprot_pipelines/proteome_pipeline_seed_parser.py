import csv
import json
import os


def _this_dir():
    return os.path.dirname(__file__)


def _species_tree_file():
    return os.path.join(_this_dir(), "proteome_pipeline_seed.json")


def load_species_tree():
    f0 = _species_tree_file()
    try:
        with open(f0) as f:
            return json.loads(f.read())
    except Exception as ex:
        raise Exception(f"error while parsing json file: {f0}")


def species_by_name(species_readable_name):
    species = [s for s in load_species_tree() if s["SPECIE_READABLE_NAME"] == species_readable_name]

    if len(species) == 0:
        raise Exception(f"species {species_readable_name} not found in {_species_tree_file()}")

    return species[0]


def annotation_tsv_rows(species_readable_name, annot_source):

    annot_tsv = os.path.join(
        _this_dir(),
        "annotation-files",
        f"{species_readable_name}.{annot_source.lower()}.tsv"
    )

    with open(annot_tsv) as _f:
        it = csv.reader(_f, delimiter="\t")
        next(it)
        for row in it:
            if len(row) == 0:
                continue
            yield row


def _annotation_tsv_rows_for_species(species_readable_name, return_absolute_genbank_paths=True):

    species = species_by_name(species_readable_name)

    genome_folder = None

    if return_absolute_genbank_paths and genome_folder is None:
        genome_folder = os.environ.get("GENOMES_FOLDER")

        if genome_folder is None:
            raise Exception(f"GENOMES_FOLDER env var must exist, when return_absolute_genbank_paths=True")

    def make_genebank_path_absolute(row, annot_source):
        annot = species[annot_source]
        annot_name = annot["ANNOTATION_NAME"]
        suffix_dir = annot.get("DIR_SUFFIX")
        if suffix_dir is None:
            suffix_dir = ""
        else:
            suffix_dir = f".{suffix_dir}"

        try:
            row[2] = os.path.join(
                genome_folder,
                species["ASSEMBLY_PATH"],
                f"{annot_name}{suffix_dir}",
                row[2]
            )
        except IndexError as e:
            raise Exception(f"error in row {str(row)} {e}") from e
        return row

    return make_genebank_path_absolute


def annotation_tsv_rows_for_species_ensembl(species_readable_name, return_absolute_genbank_paths=True):
    from altorf.parsers.genes_and_transcripts_from_genebank import parse_genes_and_transcript_ensembl

    make_genebank_path_absolute = _annotation_tsv_rows_for_species(species_readable_name, return_absolute_genbank_paths)

    for row in annotation_tsv_rows(species_readable_name, "ensembl"):
        yield make_genebank_path_absolute(row, "ensembl"), parse_genes_and_transcript_ensembl


def annotation_tsv_rows_for_species_refseq(species_readable_name, return_absolute_genbank_paths=True):

    from altorf.parsers.genes_and_transcripts_from_genebank import parse_genes_and_transcript_refseq

    make_genebank_path_absolute = _annotation_tsv_rows_for_species(
        species_readable_name,
        return_absolute_genbank_paths
    )

    for row in annotation_tsv_rows(species_readable_name, "refseq"):
        def f(genebank_file, ref_sequence_name, exception_logger=lambda msg: None):
            return parse_genes_and_transcript_refseq(
                species_readable_name, genebank_file, ref_sequence_name, exception_logger=exception_logger
            )

        yield make_genebank_path_absolute(row, "refseq"), f
