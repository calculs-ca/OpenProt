
from Bio.SeqFeature import FeatureLocation, CompoundLocation

from altorf.parsers.genes_from_genbank import get_qualifier_with_priority_from_feature, \
    parse_all_genes_refseq, parse_all_genes_ensembl


def test_4_debug(start, end):

    # 280295552, 280295714
    if start == 280295552 and end == 280295714:
        print(f"!!!")

    if (start, end) == (280295552, 280295714):
        print("...")

def location_to_segments(location, chromo_offset=0):
    if isinstance(location, FeatureLocation):
        s = int(location.start) + chromo_offset
        e = int(location.end) - 1 + chromo_offset
        test_4_debug(s, e)
        yield [s, e]
    elif isinstance(location, CompoundLocation):
        for p in location.parts:
            assert isinstance(p, FeatureLocation)
            s = int(p.start) + chromo_offset
            e = int(p.end) - 1 + chromo_offset
            test_4_debug(s, e)
            yield [s, e]


def _find_by_name_or_locus(name, feature):
    v = feature.qualifiers.get(name)
    if v is None:
        v = feature.qualifiers.get("locus_tag")
    if v is None:
        return None
    return v[0]


def parse_genes_and_transcript_ensembl(genebank_file, ref_sequence_name, exception_logger=lambda msg: None):

    for gene in parse_all_genes_ensembl(genebank_file, exception_logger):

        gene_id = gene.gene_id

        gene_accession = get_qualifier_with_priority_from_feature(gene.gene_feature, "gene", "locus_tag", "product")
        gene_symbol = get_qualifier_with_priority_from_feature(gene.gene_feature, "gene", "locus_tag")

        if gene_accession is None:
            raise Exception(f"no accession for {gene_id}")

        if gene_symbol is None:
            raise Exception(f"no symbol for {gene_id}")

        gene_args = {
            "symbol": gene_symbol,
            "accession": gene_accession
        }

        def transcript_arg_row(feature, ty):
            accession = get_qualifier_with_priority_from_feature(feature, "standard_name", "locus_tag")
            segments = list(location_to_segments(feature.location, gene.chromo_offset))
            return {
                "ac": accession,
                "ty": ty,
                "st": feature.location.strand,
                "se": segments
            }

        def transcripts():
            for mrna in gene.mrnas + gene.misc_rnas:
                if mrna.location.strand is None:
                    exception_logger(f"null strand in {genebank_file}: feature: {mrna}")
                else:
                    yield transcript_arg_row(mrna, mrna.type)

        tr = list(transcripts())
        if len(tr) == 0:
            exception_logger(f'gene {gene_id} has no transcript, in {genebank_file}')

        yield gene_args, tr


def parse_genes_and_transcript_refseq(
    species_readable_name, genebank_file, ref_sequence_name, exception_logger=lambda msg: None
):

    for gene in parse_all_genes_refseq(species_readable_name, genebank_file, exception_feature_func=exception_logger):

        gene_id = gene.gene_id

        gene_accession = get_qualifier_with_priority_from_feature(gene.gene_feature, "gene", "locus_tag", "product")

        if gene_accession is None:
            raise Exception(f"no accession for {gene_id}")

        gene_symbol = gene_accession

        gene_args = {
            "symbol": gene_symbol,
            "accession": gene_accession
        }

        def transcript_arg_row(feature, feature_type):
            accession = get_qualifier_with_priority_from_feature(feature, "transcript_id", "gene", "locus_tag")
            segments = list(location_to_segments(feature.location))
            return {
                "ac": accession,
                "ty": feature_type,
                "st": feature.location.strand,
                "se": segments
            }

        def transcripts():

            def enum_feature_lists():
                yield gene.mrnas
                yield gene.misc_rnas
                yield gene.misc_features
                yield gene.nc_rnas
                yield gene.t_rnas
                yield gene.r_rnas
                yield gene.tm_rnas

            for feature_list in enum_feature_lists():
                for feature in feature_list:
                    if feature.location.strand is None:
                        exception_logger(f"null strand in {genebank_file}: feature: {feature}")
                    else:
                        yield transcript_arg_row(feature, feature.type)

            if ref_sequence_name in ("MT", "PT"):  #is_mitochondrie:
                for cds in gene.cdss:
                    segments = list(location_to_segments(cds.location))

                    accession = get_qualifier_with_priority_from_feature(cds, "gene", "locus_tag")

                    if accession is None:
                        raise Exception(f"locus_tag can't be None:{gene_id}, {genebank_file}")

                    strand = cds.location.strand

                    if cds.location.strand is None:
                        if accession == "rps12":
                            continue
                        else:
                            raise Exception(f"strand is None in gene: {accession}, {genebank_file}, {cds.location}")

                    yield {
                        "ac": accession,
                        "ty": "mRNA",
                        "st": strand,
                        "se": segments
                    }

        tr = list(transcripts())
        if len(tr) == 0:
            exception_logger(f'gene {gene_id} has no transcript, in {genebank_file}')

        yield gene_args, tr

