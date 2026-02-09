
from Bio import SeqIO



def get_qualifier_with_priority_from_feature(feature, *args):
    for a in args:
        v = feature.qualifiers.get(a)
        if v is not None:
            return v[0]
    return None


def find_by_name_or_locus_tag(name, feature):
    return get_qualifier_with_priority_from_feature(feature, name, "locus_tag")


class GenbankParseFailException(Exception):
    pass


class Gene:
    def __init__(self, gene_feature, gene_id, chromo_offset=0):
        self.gene_feature = gene_feature
        self.gene_id = gene_id
        self.chromo_offset = chromo_offset
        self.mrnas = []
        self.cdss = []
        self.misc_rnas = []
        self.misc_features = []
        self.nc_rnas = []
        self.t_rnas = []
        self.r_rnas = []
        self.tm_rnas = []


def parse_all_genes_refseq(species_readable_name, genebank_file, feature_set=None, exception_feature_func=lambda feature: None):

    if feature_set is None:
        feature_set = {
            "mRNA",
            "misc_feature",
            "ncRNA",
            "misc_RNA",
            "tRNA",
            "rRNA",
            "tmRNA",
            "CDS"
        }

    dup_genes = []

    def build_gene_map():

        def gene_key_func(q):
            gene_id = find_by_name_or_locus_tag("gene", q)
            locus_tag = find_by_name_or_locus_tag("locus_tag", q)
            if locus_tag is not None:
                return f"{gene_id}~{locus_tag}"
            else:
                return gene_id

        genes_by_id = {}

        for q in next(SeqIO.parse(genebank_file, "genbank")).features:

            if q.type != "gene":
                if q.type not in feature_set:
                    continue

            def get_gene():
                k = gene_key_func(q)
                g = genes_by_id.get(k)
                if g is None:
                    raise GenbankParseFailException()
                return g

            try:

                if q.type == "gene":
                    k = gene_key_func(q)
                    g = genes_by_id.get(k)
                    if g is not None:
                        dup_genes.append(g)
                    gene_id = find_by_name_or_locus_tag("gene", q)
                    gene = Gene(q, gene_id)
                    genes_by_id[k] = gene
                elif q.type == "mRNA":
                    get_gene().mrnas.append(q)
                elif q.type == "misc_RNA":
                    get_gene().misc_rnas.append(q)
                elif q.type == "CDS":

                    if species_readable_name not in ["celegans"]:
                        protein_id = find_by_name_or_locus_tag("protein_id", q)
                        if protein_id is not None:
                            get_gene().cdss.append(q)
                    else:
                        protein_id = get_qualifier_with_priority_from_feature(q, "protein_id")
                        if protein_id is not None:
                            get_gene().cdss.append(q)
                        else:
                            pseudogene = q.qualifiers.get("pseudogene")
                            if pseudogene is not None and len(pseudogene) > 0:
                                get_gene().misc_rnas.append(q)
                            else:
                                protein_id = get_qualifier_with_priority_from_feature(q, "locus_tag")
                                if protein_id is not None:
                                    get_gene().cdss.append(q)
                                else:
                                    raise Exception(f"new case {q}\nin genebank file: {genebank_file}")


                elif q.type == "misc_feature":
                    if "pseudo" in q.qualifiers:
                        get_gene().misc_features.append(q)
                    else:
                        exception_feature_func(q)
                elif q.type == "ncRNA":
                    get_gene().nc_rnas.append(q)
                elif q.type == "tRNA":
                    get_gene().t_rnas.append(q)
                elif q.type == "rRNA":
                    get_gene().r_rnas.append(q)
                elif q.type == "tmRNA":
                    get_gene().tm_rnas.append(q)
                else:
                    raise Exception(f"unknown feature type {q.type}")
            except Exception as ex:
                exception_feature_func(q)

        return genes_by_id

    genes_by_id = build_gene_map()

    for gene_id, gene in genes_by_id.items():
        yield gene

    for g in dup_genes:
        yield g


def parse_all_genes_ensembl(genebank_file, exception_feature_func=lambda feature, file: None):

    def build_gene_map():

        feature_set = {"gene", "mRNA", "misc_RNA"}

        def gene_key_func(q):
            return find_by_name_or_locus_tag("gene", q)

        genes_by_id = {}

        try:
            stream_chunk_1 = next(SeqIO.parse(genebank_file, "genbank"))
        except StopIteration as ex:
            raise Exception(f"failed while parsing {genebank_file}\n{ex}")

        accession = [
            a for a in stream_chunk_1.annotations["accessions"] if a.count(":") == 5
        ]

        if len(accession) != 1:
            raise Exception(f"expected 1 accession, got {accession}\nin genebank_file: {genebank_file}")
        accession = accession[0]

        try:
            accession_split = accession.split(":")
            _, assembly, chromo_symbol, chromo_offset, _, _ = accession_split
            chromo_offset = int(chromo_offset) - 1
        except Exception as exx:
            raise Exception(f"failed while parsing header {accession}\n{exx}")

        for q in stream_chunk_1.features:

            if q.type != "gene":
                if feature_set is not None and q.type not in feature_set:
                    continue

            def get_gene():
                k = gene_key_func(q)
                g = genes_by_id.get(k)
                if g is None:
                    raise Exception(f"gene not found: {k}")
                return g

            if q.type == "gene":
                k = gene_key_func(q)
                g = genes_by_id.get(k)
                if g is not None:
                    raise Exception(f"duplicate gene {k}")
                gene_id = find_by_name_or_locus_tag("gene", q)
                gene = Gene(q, gene_id, chromo_offset)
                genes_by_id[k] = gene
            elif q.type == "mRNA":
                get_gene().mrnas.append(q)
            elif q.type == "misc_RNA":
                get_gene().misc_rnas.append(q)
            else:
                raise Exception(f"unknown feature type {q.type}")

        return genes_by_id

    genes_by_id = build_gene_map()

    for gene_id, gene in genes_by_id.items():
        yield gene
