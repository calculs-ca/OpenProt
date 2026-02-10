from pathlib import Path

from openprot_pipelines.pg_utils import AltorfDbSession
from sqlalchemy.sql import text
from openprot_pipelines.proteome_generation.funcs import latest_uniprot_release_id, \
    fetch_species_id_and_active_annotation_ids
from openprot_pipelines.release_files_generation.func import gen_tsvs_and_fastas


def info_for_species(species_sn):

    with AltorfDbSession() as session:
        species_id, annotation_ids = fetch_species_id_and_active_annotation_ids(session, species_sn)

        _latest_uniprot_release_id = latest_uniprot_release_id(session, species_id)

        try:
            q = "select r.release_date from uniprot_release r where r.uniprot_release_id = :rid"
            (uniprot_release_date,) = session.execute(
                text(q),
                {"rid": _latest_uniprot_release_id}
            ).fetchone()
        except:
            raise Exception(f"query returned nothing: {q}, species_id = {_latest_uniprot_release_id}")

        common_name, taxon, scientific_name = session.execute(
            text("select s.common_name, s.taxon, s.scientific_name from species s where s.species_id = :SPECIES_ID"),
            {"SPECIES_ID": species_id}
        ).fetchone()

        ensembl_annotation_id = None
        ensembl_name = None

        refseq_annotation_id = None
        refseq_name = None

        for annotation in session.execute(
            text(
                f"""select 
                    a.name, a.annotation_source_id, annotation_id 
                    from annotation a 
                    where a.annotation_id in ({','.join(map(str, annotation_ids))})
                """
            )
        ).fetchall():
            if annotation.annotation_source_id == 3:
                ensembl_name = annotation.name
                ensembl_annotation_id = annotation.annotation_id
            elif annotation.annotation_source_id == 1:
                refseq_name = annotation.name
                refseq_annotation_id = annotation.annotation_id
            else:
                raise Exception(f"unknown annotation source: {annotation.annotation_source_id}")

        species_name = common_name.lower().replace(' ', '_')

        return ensembl_annotation_id, ensembl_name, refseq_annotation_id, \
            refseq_name, uniprot_release_date, species_name, common_name, taxon, scientific_name


def dag_gen(dsl):

    openprot_release_version = "2_2"


    #for species_sn in ["DR", "SC", "RN", "CE", "PT", "DM", "MM"]:
    for species_sn in ["HS", "BT", "OA", "XT", "AT", "DR", "SC", "RN", "CE", "PT", "DM", "MM"]:
    #for species_sn in ["HS"]:

        ensembl_annotation_id, ensembl_name, refseq_annotation_id, refseq_name, \
            uniprot_release_date, species_name, common_name, taxon, scientific_name = \
            info_for_species(species_sn)

        uniprot_version = "uniprot{0}".format(uniprot_release_date.strftime('%Y_%m_%d'))

        yield dsl.task(
            key=f"rf_gen-tsvs-and-fastas.{species_sn}"
        ).consumes(
            openprot_release_version=dsl.val(openprot_release_version),
            species_name=dsl.val(species_name),
            ensembl_name=dsl.val(ensembl_name),
            refseq_name=dsl.val(refseq_name),
            uniprot_version=dsl.val(uniprot_version),
            species_sn=dsl.val(species_sn),
            species_taxon=dsl.val(taxon),
            species_common_name=dsl.val(common_name),
            scientific_name=dsl.val(scientific_name)
        ).produces(
            metadata_on_files_json=dsl.file("metadata.json")
        ).calls(
            gen_tsvs_and_fastas
        )()


def gen_pre_release(__pipeline_instance_dir, openprot_release_version, species_sn='HS'):

    ensembl_annotation_id, ensembl_name, refseq_annotation_id, refseq_name, \
        uniprot_release_date, species_name, common_name, taxon, scientific_name = \
        info_for_species(species_sn)

    uniprot_version = "uniprot{0}".format(uniprot_release_date.strftime('%Y_%m_%d'))

    __task_output_dir = Path(__pipeline_instance_dir,  "output")
    metadata_on_files_json = __task_output_dir.joinpath('metadata.json')

    gen_tsvs_and_fastas.func(
        __pipeline_instance_dir,
        __task_output_dir.__str__(),
        openprot_release_version,
        species_name,
        ensembl_name,
        refseq_name,
        uniprot_version,
        species_sn,
        taxon,
        common_name,
        scientific_name,
        metadata_on_files_json.__str__())


if __name__ == "__main__":
    gen_pre_release('/home/maxl/dev/OpenProt/tmp/zaz/rf', "3_a")
