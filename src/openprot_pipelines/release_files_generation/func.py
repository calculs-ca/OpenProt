import datetime
import json
import os
import sqlite3
import traceback
import zipfile
from dataclasses import dataclass
from typing import Iterator

from dry_pipe import DryPipe
from openprot_pipelines.databases import Databases
from openprot_pipelines.utils import SqliteHelper, TimeLogger

PROTEIN_TYPES_ALT_ISO = "altprots+isoforms"
PROTEIN_TYPES_ALL = "refprots+altprots+isoforms"

FASTA_SEQUENCE_LINE_WIDTH = 120

LIMIT_FILES_FOR_TESTS_TO_N = None
#LIMIT_FILES_FOR_TESTS_TO_N = 1000

@dataclass
class SpeciesCommonDownloadableFileMetadata:
    openprot_release_version: str
    scientific_name: str
    species_name: str
    uniprot_version: str
    release_date_time: datetime.datetime
    output_dir: str
    refseq_name: str
    ensembl_name: str

    def openprot_release_file_friendly(self):
        return self.openprot_release_version.replace(".", "_")


tsv_headers = [
    "protein accession",
    "protein accession (others)",
    "protein type",
    "protein length (a.a.)",
    "molecular weight (kDa)",
    "isoelectric point",
    "frame",
    "gene symbol",
    "chr",
    "start genomic coordinates",
    "stop genomic coordinates",
    "strand",
    "transcript accession",
    "type",
    "localization",
    "start transcript coordinates",
    "stop transcript coordinates",
    "MS score",
    "TE Translation Event score",
    #"Orthology Across 10 Species",
    "Kozak motif",
    "High-efficiency TIS motif",
    "Domains"
]




class DownloadableFileMetadata:

    # (file_type, PROTEIN_TYPES_ALL, min_pep_filter=False, annotation_sources="a")
    def __init__(
        self, file_type, protein_types, min_pep_filter, annotation_sources, trace_debug=False,
    ):

        if file_type not in ["fasta", "tsv", "bed"]:
            raise Exception(f"unsupported file type: '{file_type}'")

        self.file_type = file_type
        self.protein_types = protein_types
        self.annotation_sources = annotation_sources
        self.min_pep = 2 if min_pep_filter else 0
        self.has_uniprot = protein_types == PROTEIN_TYPES_ALL
        self.file_handle = None
        self.species_common_metadata = None
        self.entries_written = 0
        self.trace_debug = trace_debug

    def full_path(self):
        return os.path.join(
            self.species_common_metadata.output_dir,
            self.file_name()
        )

    def open_file_handle(self):
        self.file_handle = open(self.full_path(), "w")

    def close_file_handle(self):
        self.file_handle.close()

    def write_row_if_applicable(self, row, formatted_row):
        if self.keep_row(row):
            self.file_handle.write(formatted_row)
            self.file_handle.write("\n")
            self.entries_written += 1

    def _trace_reject(self, row, *args):
        if self.trace_debug:
            m = " ".join([str(a) for a in args])
            p = " ".join([
                f"ms:{row['ms_score']}",
                f"ty:{row['tt_type']}",
                f"as:{row['annotation_sources']}"
            ])
            print(f"rejected: {m} ({p})")

    def _trace_pass(self, *args):
        if self.trace_debug:
            m = " ".join([str(a) for a in args])
            print(f"passed {m}")

    def keep_row(self, row):

        ms_score = row["ms_score"]

        if self.min_pep > 0:
            if ms_score < self.min_pep:
                self._trace_reject(row, "ms", ms_score, "<", self.min_pep)
                return False

        self._trace_pass("ms", ms_score)

        """
            case tt0.type
                when 'reference' then 0
                when 'isoform'   then 1
                when 'cryptic'   then 2
                else null
            end as tt_type,    
        """

        # reject tiny amino chains:
        if self.file_type == "fasta" and len(row["sequence"]) < 10:
            return False

        tt_type = row["tt_type"]
        if self.protein_types == "refprots":
            if tt_type != 0:
                self._trace_reject(row, "tt_type", tt_type, "!=", self.protein_types)
                return False

        if self.protein_types == "altprots+isoforms":
            if tt_type == 0:
                self._trace_reject(row, "tt_type", tt_type, "==", self.protein_types)
                return False

        self._trace_pass("type", tt_type)

        annotation_sources = row["annotation_sources"]
        if self.annotation_sources == "e":
            # include 'a' and 'e', exclude 'r'
            if annotation_sources == "r":
                self._trace_reject(
                    row, "annotation_sources", annotation_sources, "!=", self.annotation_sources
                )
                return False

        if self.annotation_sources == "r":
            # include 'a' and 'r', exclude 'e'
            if annotation_sources != "e":
                self._trace_reject(
                    row, "annotation_sources", annotation_sources, "!=", self.annotation_sources
                )
                return False

        self._trace_pass("annotation_sources", annotation_sources)

        return True

    def metadata(self):

        date_string = self.species_common_metadata.release_date_time.strftime('%Y-%m-%d')
        date_string_long = self.species_common_metadata.release_date_time.strftime('%B %e %Y')
        date_string_with_time = "{0} {1}".format(
            date_string, self.species_common_metadata.release_date_time.strftime('%H:%M:%S')
        )

        def annotation_list_display():
            if self.annotation_sources == "a":
                return [self.species_common_metadata.ensembl_name, self.species_common_metadata.refseq_name]
            elif self.annotation_sources == "e":
                return [self.species_common_metadata.ensembl_name]
            elif self.annotation_sources == "r":
                return [self.species_common_metadata.refseq_name]
            else:
                raise Exception(f"invalid annotation_sources: {self.annotation_sources}")

        return {
            "fileName": self.file_name(),
            "speciesName": self.species_common_metadata.scientific_name,
            "fileType": self.file_type,
            "annotationSources": self.annotation_sources,
            "annotationListDisplay": ",".join(annotation_list_display()),
            "uniprotRelease": self.species_common_metadata.uniprot_version,
            "refsAreUniprot": self.has_uniprot,
            "minPep": self.min_pep,
            "proteinTypes": self.protein_types,
            "openProtRelease": self.species_common_metadata.openprot_release_version,
            "openProtReleaseDateLong": date_string_long,
            "openProtReleaseDateWithTime": date_string_with_time,
            "entryCount": self.entries_written
        }

    def file_name(self):

        file_prefix = "{0}-openprot-{1}".format(
            self.species_common_metadata.species_name,
            self.species_common_metadata.openprot_release_file_friendly()
        )

        if self.annotation_sources == "a":
            annot_display = None
        elif self.annotation_sources == "r":
            annot_display = self.species_common_metadata.refseq_name
        elif self.annotation_sources == "e":
            annot_display = self.species_common_metadata.ensembl_name
        else:
            raise Exception(f"invalid annotation_sources {self.annotation_sources}")

        if self.min_pep == 0:
            filtering = None
        elif self.min_pep == 1:
            filtering = "min_1_pep"
        elif self.min_pep == 2:
            filtering = "min_2_pep"
        else:
            raise Exception(f"invalid min_pep: {self.min_pep}")

        if self.has_uniprot:
            uniprot_indicator = self.species_common_metadata.uniprot_version
        else:
            uniprot_indicator = None

        file_parts = [
            file_prefix,
            self.protein_types,
            filtering,
            annot_display,
            uniprot_indicator
        ]

        file_stem = "-".join([p for p in file_parts if p is not None])

        return f"{file_stem}.{self.file_type}"

    def generate_readmes(self):

        import markdown
        from jinja2 import FileSystemLoader, Environment

        readme_file_name = f"{self.full_path()}.readme.txt"
        readme_file_name_html = f"{self.full_path()}.readme.html"

        with open(readme_file_name, 'w') as readme_file_handle:

            template_for_specific_file_type = self.file_type + ".readme.md"

            if self.protein_types == "refprots" and self.file_type == "fasta":
                template_for_specific_file_type = "uniprot-faa.readme.md"

            meta = self.metadata()

            readme_templates_dir = os.path.dirname(__file__)

            jinja_env = Environment(
                loader=FileSystemLoader(searchpath=readme_templates_dir),
                lstrip_blocks=True,
                trim_blocks=True
            )

            meta["SECTION_SPECIFIC_FOR_FILE_TYPE"] = \
                jinja_env.get_template(template_for_specific_file_type).render(**meta)

            readme_content = jinja_env.get_template("generic_header.readme.md").render(**meta)

            readme_file_handle.write(readme_content)

            def render_markdown(text):
                return markdown.markdown(
                    text,
                    extensions=['markdown.extensions.extra']
                )

            with open(readme_file_name_html, 'w') as readme_file_name_html_handle:
                readme_file_name_html_handle.write(
                    render_markdown(readme_content)
                )

        return readme_file_name, readme_file_name_html


def gen_downloadable_files_metadatas_for(file_type):
    """
    All files conatining refs should also contain uniprot exclusive proteins
    """
    #yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, has_uniprot=True)

    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALL, min_pep_filter=False, annotation_sources="a")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALL, min_pep_filter=False, annotation_sources="e")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALL, min_pep_filter=False, annotation_sources="r")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALL, min_pep_filter=True, annotation_sources="a")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALL, min_pep_filter=True, annotation_sources="e")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALL, min_pep_filter=True, annotation_sources="r")

    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, min_pep_filter=False, annotation_sources="a")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, min_pep_filter=False, annotation_sources="e")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, min_pep_filter=False, annotation_sources="r")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, min_pep_filter=True, annotation_sources="a")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, min_pep_filter=True, annotation_sources="e")
    yield DownloadableFileMetadata(file_type, PROTEIN_TYPES_ALT_ISO, min_pep_filter=True, annotation_sources="r")
    
"""    for t in [PROTEIN_TYPES_ALL, PROTEIN_TYPES_ALT_ISO]:
        for min_pep_filter in [True, False]:
            for annotation in ['a', 'r', 'e']:
                yield DownloadableFileMetadata(
                    file_type, t, min_pep=min_pep_filter, annotation_sources=annotation
                    )"""

class FileGroupWriter:

    def __init__(self, species_common_metadata, downloadable_file_metadatas: Iterator[DownloadableFileMetadata]):
        self.species_common_metadata = species_common_metadata
        self.downloadable_file_metadatas = list(downloadable_file_metadatas)
        for m in self.downloadable_file_metadatas:
            m.species_common_metadata = self.species_common_metadata
            m.open_file_handle()

    def gen_readmes_and_zip_files(self):
        for m in self.downloadable_file_metadatas:
            m.close_file_handle()
            print(f"{m.file_name()}: {m.entries_written} {' WARNING !' if m.entries_written == 0 else ''}")

        for m in self.downloadable_file_metadatas:
            f = m.full_path()
            readme_file_name, readme_file_name_html = m.generate_readmes()
            with zipfile.ZipFile(f"{f}.zip", mode='w', compression=zipfile.ZIP_DEFLATED) as z:
                z.write(f, os.path.basename(f))
                z.write(readme_file_name, os.path.basename(readme_file_name))
            os.remove(f)
            os.remove(readme_file_name)

    def write_row_if_applicable(self, row, formatted_row):
        for m in self.downloadable_file_metadatas:
            m.write_row_if_applicable(row, formatted_row)

    def json_metadatas(self):
        return [
            m.metadata() for m in self.downloadable_file_metadatas
        ]


def _query_all_prots(species_sn, __pipeline_instance_dir):

    pipelines_base_dir = os.path.dirname(__pipeline_instance_dir)

    databases = Databases(pipelines_base_dir)

    with SqliteHelper(":memory:", row_factory=sqlite3.Row) as db:

        db.attach(
            search=databases.ui_db(species_sn),
            all_prots=databases.all_prots_db(),
            gttt=databases.db_file_path_g_t_tt_db(species_sn)
        )

        q = f"""
          select 
              s.protein_seq_id,
              s.tt_type,                        
              s.annotation_sources,
              s.ms_score,
              s.rs_score,
              s.domains_detected_count,
              s.protein_length,
              p.sequence,
              p.iep,
              p.weight,
              u.accessions uniprot_accession,
              u.genes uniprot_genes                        
          from 
              search.protein_search s
              join all_prots.protein_seq p on p.protein_seq_id = s.protein_seq_id 
              left outer join gttt.uniprot_accession_mapping u on u.protein_seq_id = s.protein_seq_id
          order by s.protein_seq_id
          {f'limit {LIMIT_FILES_FOR_TESTS_TO_N}' if LIMIT_FILES_FOR_TESTS_TO_N is not None else  ''}
        """

        print(db.debug_info())
        print(q)

        yield from db.execute(q)

def _query_all_tts(species_sn, __pipeline_instance_dir, protein_seq_id):

    pipelines_base_dir = os.path.dirname(__pipeline_instance_dir)

    databases = Databases(pipelines_base_dir)

    with SqliteHelper(":memory:", row_factory=sqlite3.Row) as db:

        db.attach(
            gttt=databases.db_file_path_g_t_tt_db(species_sn)
        )

        q = f"""
          select 
            tt.accession transcript_translation_accession,
            t.accession transcript_accession,
            g.symbol gene_symbol,
            tt.location_chr tt_location_chr,            
            t.strand,
            tt.location_start tt_location_start,
            tt.location_end tt_location_end,
            tt.contig_accession tt_contig_accession,
            tt.as_kosak_motif,
            tt.high_eff_tis_motif,
            tt.aug_start,
            tt.aug_stop,
            tt.frame,
            tt.annotation_source,
            t.segments t_segments,
            tt.segments tt_segments,
            tt.flip_instruction,
            t.type transcript_type,
            tt.type tt_type,
            case
                when tt.type = 'cryptic' then 'AltProt'
                when tt.type = 'isoform' then 'Isoform'
                else 'RefProt'
            end as transcript_translation_type_d,            
            case
                 WHEN tt.type in ('isoform', 'reference') THEN '-'
                 WHEN tt.ref_based_location is null and t.type in ('mRNA', 'CDS') THEN '-'
                 WHEN tt.ref_based_location is null THEN '-'
                 WHEN tt.ref_based_location = 'utr3' THEN '3''UTR'
                 WHEN tt.ref_based_location = 'overlaporf' THEN  '5''UTR'
                 WHEN tt.ref_based_location = 'orf' THEN 'CDS'
                 WHEN tt.ref_based_location = 'overlap5' THEN '5''UTR'
                 WHEN tt.ref_based_location = 'utr5' THEN '5''UTR'
                 WHEN tt.ref_based_location = 'overlap3' THEN 'CDS'
                 else tt.ref_based_location
            end as ref_based_location_d                                                              
          from gttt.transcript_translation tt
          join gttt.transcript t on t.transcript_id = tt.transcript_id
          join gttt.gene g on g.gene_id = t.gene_id
          where tt.protein_seq_id = ?            
          order by tt.transcript_translation_id
        """

        yield from db.execute(q, (protein_seq_id,))




@DryPipe.python_call()
def gen_tsvs_and_fastas(
    __pipeline_instance_dir,
    __task_output_dir,
    openprot_release_version,
    species_name,
    ensembl_name,
    refseq_name,
    uniprot_version,
    species_sn,
    species_taxon,
    species_common_name,
    scientific_name,
    metadata_on_files_json
):

    try:

        release_date_time = datetime.datetime.now()

        species_common_metadata = SpeciesCommonDownloadableFileMetadata(
            openprot_release_version, scientific_name, species_name, uniprot_version, release_date_time, __task_output_dir,
            refseq_name, ensembl_name
        )

        def row_format_tsv(prot_row, alias_tt_accessions):

            weight = prot_row["weight"]
            iep = prot_row["iep"]

            return "\t".join(map(str, [
                tt_row["transcript_translation_accession"],
                alias_tt_accessions,
                tt_row['transcript_translation_type_d'],
                prot_row["protein_length"],
                round(weight / 1000.0, 2) if weight is not None else 0,
                iep if iep is not None else 0,
                tt_row['frame'],
                tt_row['gene_symbol'],
                tt_row['tt_location_chr'],
                tt_row['tt_location_start'],
                tt_row['tt_location_end'],
                tt_row['strand'],
                tt_row['transcript_accession'],
                tt_row['transcript_type'],
                tt_row['ref_based_location_d'],
                tt_row['aug_start'],
                tt_row['aug_stop'],
                prot_row['ms_score'],
                prot_row['rs_score'],

                "+" if tt_row['as_kosak_motif'] == 1 else "-",
                "+" if tt_row['high_eff_tis_motif'] == 1 else "-",
                prot_row['domains_detected_count']
            ]))

        def row_format_tsv_uniprot_exclusive(prot_row):

            weight = prot_row["weight"]
            iep = prot_row["iep"]

            return "\t".join(map(str, [
                prot_row["uniprot_accession"],
                "", #alias_tt_accessions,
                "", #tt_row['transcript_translation_type_d'],
                prot_row["protein_length"],
                round(weight / 1000.0, 2) if weight is not None else 0,
                iep if iep is not None else 0,
                "", #tt_row['frame'],
                prot_row['uniprot_genes'], #tt_row['gene_symbol']
                "", #tt_row['tt_location_chr'],
                "", #tt_row['tt_location_start'],
                "", #tt_row['tt_location_end'],
                "", #tt_row['strand'],
                "", #tt_row['transcript_accession'],
                "", #tt_row['transcript_type'],
                "", #tt_row['ref_based_location_d'],
                "", #tt_row['aug_start'],
                "", #tt_row['aug_stop'],
                prot_row['ms_score'],
                prot_row['rs_score'],
                "", #"+" if tt_row['as_kosak_motif'] == 1 else "-",
                "", #"+" if tt_row['high_eff_tis_motif'] == 1 else "-",
                prot_row['domains_detected_count']
            ]))

        fastas_writer = FileGroupWriter(species_common_metadata, gen_downloadable_files_metadatas_for("fasta"))

        tsvs_writer = FileGroupWriter(species_common_metadata, gen_downloadable_files_metadatas_for("tsv"))

        for m in tsvs_writer.downloadable_file_metadatas:
            m.file_handle.write("\t".join(tsv_headers))
            m.file_handle.write("\n")

        beds_writer = FileGroupWriter(species_common_metadata, gen_downloadable_files_metadatas_for("bed"))

        with TimeLogger("gen files") as _:
            for prot_row in _query_all_prots(species_sn, __pipeline_instance_dir):

                if prot_row['annotation_sources'] == "u":
                    fasta_entry = _uniprot_exlusive_as_fasta(prot_row, species_taxon, species_common_name)
                    fastas_writer.write_row_if_applicable(prot_row, fasta_entry)
                    tsv_line = row_format_tsv_uniprot_exclusive(prot_row)
                    tsvs_writer.write_row_if_applicable(prot_row, tsv_line)
                    continue

                tts = list(_query_all_tts(species_sn, __pipeline_instance_dir, prot_row["protein_seq_id"]))

                all_prots_alias = []

                for tt_row in tts:
                    all_prots_alias.append(tt_row["transcript_translation_accession"])

                for tt_row in tts:
                    tsv_line = row_format_tsv(prot_row, ",".join(all_prots_alias))

                    tsvs_writer.write_row_if_applicable(prot_row, tsv_line)

                    bed_line = bed_track_line(tt_row)
                    beds_writer.write_row_if_applicable(prot_row, bed_line)

                main_tt = _get_main_tt(tts, for_dna=False)

                fasta_entry = _prot_as_fasta(main_tt, prot_row, tts, species_taxon, species_common_name)

                fastas_writer.write_row_if_applicable(prot_row, fasta_entry)

        with TimeLogger("zip files") as _:
            beds_writer.gen_readmes_and_zip_files()
            fastas_writer.gen_readmes_and_zip_files()
            tsvs_writer.gen_readmes_and_zip_files()

        with open(metadata_on_files_json, "w") as metadata_on_files:
            metas = tsvs_writer.json_metadatas() + fastas_writer.json_metadatas() + beds_writer.json_metadatas()
            metadata_on_files.write(json.dumps(metas, indent=4))
    except Exception as exc:
        print(traceback.format_exc())
        raise exc


def _get_main_tt(tts, for_dna):

    def tt_priority_tuple(tt):

        # priority is :

        # Uniprot > Ensembl > RefSeq > II_ > IP_
        # and then tt.segments_length

        is_uniprot = False

        ft = tt['flip_instruction']

        if ft is not None:
            ft = json.loads(ft)
            is_uniprot = ft['flipType'] == "UniprotSameProtein"

        tt_type = tt["tt_type"]

        sort_k1 = 0 if tt_type == "reference" else 5 if tt_type == "isoform" else 10

        annotation_source = tt['annotation_source']

        if for_dna:
            if is_uniprot:
                sort_k2 = 10
            elif annotation_source == "e":
                sort_k2 = 0
            elif annotation_source == "r":
                sort_k2 = 5
            else:
                sort_k2 = 10
        else:
            if is_uniprot:
                sort_k2 = 0
            elif annotation_source == "e":
                sort_k2 = 5
            else:
                sort_k2 = 10

        sort_k3 = 1000000

        t_segments = tt['t_segments']

        # uniprot entries don't have t_segments
        if t_segments is not None:
            t_segments = json.loads(t_segments)
            sum_s = 0
            for t_start_t_end in t_segments:
                sum_s += t_start_t_end[1] - t_start_t_end[0]
            sort_k3 -= sum_s

        #print("{0} --->  {1}".format(tt["transcript_translation_accession"], (sort_k1, sort_k2, sort_k3)))

        return (sort_k1, sort_k2, sort_k3)

    m = sorted(tts, key=tt_priority_tuple)

    return m[0]


def _prot_as_fasta(main_tt, prot_row, tts, species_taxon, species_common_name):
    # >{ap_or_up}|accession_tt|gene_symbol|TX=9606 OS=Homo sapiens
    # PA=acc1,acc2,acc3
    # TA=tt_acc1,tt_acc2,tt_acc3...
    # GA=gene_acc1, gene_acc2....

    pa = []
    ta = []
    ga = []

    for tt in tts:
        pa.append(tt['transcript_translation_accession'])
        ta.append(tt['transcript_accession'])
        ga.append(tt['gene_symbol'])

    #if row.uniprot_accession is not None and row.uniprot_accession != "":
    #    pa.append(row.uniprot_accession)

    main_accession = main_tt['transcript_translation_accession']
    main_gene_symbol = main_tt['gene_symbol']

    uniprot_accession = prot_row["uniprot_accession"]

    if uniprot_accession is not None and uniprot_accession != "":
        pa.append(uniprot_accession)
        main_accession = uniprot_accession

    def to_fasta_list(l):
        return ",".join(list(set(l)))

    def gen():
        header = ">{0}|TX={1} OS={2} GN={3} TA={4} PA={5}".format(
            main_accession,             #0
            species_taxon,              #1
            species_common_name,        #2
            to_fasta_list(ga),          #3
            to_fasta_list(ta),          #4
            to_fasta_list(pa)           #5
        )
        yield header

        yield from gen_prot_fasta_lines(prot_row["sequence"])

    return "\n".join(gen())

def _uniprot_exlusive_as_fasta(prot_row, species_taxon, species_common_name):

    def gen():
        header = ">{0}|TX={1} OS={2} GN={3}".format(
            prot_row['uniprot_accession'],  #0
            species_taxon,                  #1
            species_common_name,            #2
            prot_row['uniprot_genes']       #3
        )
        yield header

        yield from gen_prot_fasta_lines(prot_row["sequence"])

    return "\n".join(gen())


def gen_prot_fasta_lines(sequence):

    def split_into_fasta_sequence_lines(s):
        for i in range(0, len(s), FASTA_SEQUENCE_LINE_WIDTH):
            yield s[i: i + FASTA_SEQUENCE_LINE_WIDTH]
            # yield "\n"

    for line in split_into_fasta_sequence_lines(sequence.replace("*", "X")):
        yield line



def bed_track_line(row):

    accession_text = row["transcript_translation_accession"]
    strand = row["strand"]
    segments = json.loads(row["tt_segments"])
    contig_accession = row["tt_contig_accession"]
    location_start = row["tt_location_start"]
    #location_end = row["location_end"]

    def normalize_chr_ucsc(chrom):

        if chrom in ["M", "MT", "X", "Y"]:
            return "chr{0}".format(chrom)

        if not chrom.startswith("chr") and chrom.isdigit():
            return "chr{0}".format(chrom)

        return chrom

    def end_fix_bad_db_convention(end):
        return end + 1

    def start_end_from_segments_zero_based():
        if strand == 1:
            return segments[0][0], end_fix_bad_db_convention(segments[-1][1])
        else:
            return segments[-1][0], end_fix_bad_db_convention(segments[0][1])

    tt_start, tt_end = start_end_from_segments_zero_based()
    def invert_if_neg_strand(list):
        return reversed(list) if strand == -1 else list

    def block_starts():
        return invert_if_neg_strand(
            list(map(
                lambda segment: str(segment[0] - location_start),
                segments
            ))
        )

    def block_sizes():
        return invert_if_neg_strand(
            list(map(
                lambda segment: str(end_fix_bad_db_convention(segment[1]) - segment[0]),
                segments
            ))
        )

    return "\t".join(map(str, [
            normalize_chr_ucsc(contig_accession), # 1. chrom
            tt_start,                            # 2. chromStart
            tt_end,                              # 3. chromEnd
            accession_text,                      # 4. name
            0,                                   # 5. score (between 0 and 1000
            "-" if strand < 0 else "+",          # 6. strand
            tt_start,                            # 7. thickStart
            tt_end,                              # 8. thickEnd
            "0,0,0",                             # 9. itemRgb
            len(segments),                       # 10. blockCount
            ",".join(block_sizes()),          # 11. blockSizes
            ",".join(block_starts())          # 12. blockStarts
    ]))


def write_nucleotide_fasta_entries(row, file, entry_count_func):
    entry_count_func()

    main_tt = get_main_tt(row, for_dna=True)

    main_accession = main_tt["transcript_translation_accession"]

    header = ">{0}|TX={1} OS={2} GN={3} TA={4} PA={5}\n".format(
        main_accession,  # 0
        species.taxon,  # 1
        species.common_name,  # 2
        row.gene_symbol,  # 3
        to_fasta_list(row.transcript_accessions),  # 4
        to_fasta_list(map(lambda t: t['transcript_translation_accession'], row.tts))  # 5
    )

    file.write(header)

    if dump_fasta_headers:
        print(header)

    # try:
    #    record = faidx_for_assembly[main_tt['tt_contig_accession']]
    # except Exception as ex:
    #    print("Exception with TT: {0}".format(main_accession))
    #    print(traceback.format_exc())
    #    raise

    # seq = get_region_in_record(record, main_tt['tt_segments'], main_tt['tt_strand'])

    seq = row.dna

    for line in split_into_fasta_sequence_lines(seq):
        file.write(line)
