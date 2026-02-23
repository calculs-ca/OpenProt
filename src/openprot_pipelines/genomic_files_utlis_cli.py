import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
from itertools import groupby
from pathlib import Path
from subprocess import Popen

from Bio import SeqIO
from types import SimpleNamespace

from openprot_pipelines import OpenProtEnv


class AnnotationChromosomeMetadata:

    @staticmethod
    def from_row(file_name, row):
        chromosome_name, fasta_file, gb_or_dat = row
        return AnnotationChromosomeMetadata(file_name, chromosome_name, fasta_file, gb_or_dat)

    def __init__(self, file_name, chromosome_name, fasta_file, gb_or_dat):
        self.file_name = file_name
        self.chromosome_name = chromosome_name
        self.fasta_file = fasta_file
        self.gb_or_dat = gb_or_dat


class EnvDefault(argparse.Action):
    def __init__(self, env_var_name, required=True, default=None, **kwargs):
        if env_var_name:
            if env_var_name in os.environ:
                default = os.environ[env_var_name]
        if required and default:
            required = False
        super(EnvDefault, self).__init__(default=default, required=required, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)


class Cli:

    def __init__(self, args):
        self.args = args
        self.parser = argparse.ArgumentParser(
            description="CLI for genomic files manipulation"
        )

        self.parser.add_argument(
            '--v', '-v',
            action='store_true', default=False, help="verbose (logging_level.INFO)"
        )

        self.cmd_funcs = {}

        self.subparsers = self.parser.add_subparsers(required=True, dest='command')

        def dry_run(parser):
            parser.add_argument(
                '--dry-run',
                action='store_true', default=False, help="dry run"
            )

        def positional_file_arg(parser):
            parser.add_argument('file', type=argparse.FileType('r'))

        def optional_positional_file_arg(parser):
            parser.add_argument('file', nargs='?', type=argparse.FileType('r'), default=None)

        def genomic_repo_dir(parser):
            parser.add_argument(
                '--input-repo-dir',
                action=EnvDefault,
                env_var_name='GENOMES_FOLDER',
                type=Path
            )

        def species_sn(parser):
            parser.add_argument(
                "--species-sn", "-sn", type=str, help="two letter code for species, ex: hs, sc, rn, mm"
            )

        def strand(parser):
            parser.add_argument("--strand", type=int, required=True)

        def fasta(parser):
            parser.add_argument("--fasta", type=Path)

        def segments(parser):
            parser.add_argument("--segments", type=str, required=True)

        def diff_only(parser):
            parser.add_argument(
                "--diff-only", action="store_true"
            )

        def chromo_accession_prefix(parser):
            parser.add_argument(
                "--chromo-accession-prefix", default="NC_"
            )

        def contig_accession(parser):
            parser.add_argument(
                "--contig-accession", "-ca",
                required=True,
                type=str, help="contig accession, chromosome symbol (or MT if mitochondria)"
            )

        self.add_subparser(
            'split-genbank-into-chromosomes',
            optional_positional_file_arg,
            genomic_repo_dir,
            dry_run,
            species_sn,
            diff_only,
            chromo_accession_prefix,
            help="Split a genbank a file for each chromosomes"
        )

        self.add_subparser(
            'split-gff-into-chromosomes',
            optional_positional_file_arg,
            species_sn
        )

        self.add_subparser(
            'create-genomic-repo-dir-structure',
            dry_run,
            genomic_repo_dir,
            species_sn,
            help="Creates the directory structure of the genomic files repo"
        )

        self.add_subparser(
            'download-gbff',
            dry_run,
            genomic_repo_dir,
            species_sn,
            help="Downloads the .gbff.gz file for the refseq annotation, then unzips it"
        )

        self.add_subparser(
            'create-species-faidx',
            dry_run,
            genomic_repo_dir,
            species_sn
        )

        self.add_subparser(
            'faidx-coordinates-to-seq',
            genomic_repo_dir,
            species_sn,
            contig_accession,
            strand,
            fasta,
            segments
        )

        for a in dir(self):
            if a.startswith("test"):
                self.add_subparser(a)

        self.logger = logging.getLogger(__name__)
        self.logger.handlers.clear()
        stdout_handler = logging.StreamHandler(sys.stdout)
        self.logger.addHandler(stdout_handler)
        stdout_handler.setFormatter(logging.Formatter('%(asctime)s - %(message)s', datefmt='%H:%M:%S'))

    def add_tests(self):
        return

    def is_dry_run(self):
        return self.parsed_args.dry_run

    def not_dry_run(self):
        return not self.is_dry_run()

    def add_subparser(self, name, *optional_args, **kwargs):
        parser = self.subparsers.add_parser(name, **kwargs)

        for a in optional_args:
            a(parser)

        method_name = name.replace("-", "_")
        m = getattr(self, method_name, None)

        if m is None:
            raise Exception(f"Needs method {method_name} for command {name}")

        self.cmd_funcs[name] = m


    def invoke(self):
        try:
            self.parsed_args = self.parser.parse_args(self.args)

            if self.parsed_args.v:
                self.logger.setLevel(logging.DEBUG)
            else:
                self.logger.setLevel(logging.INFO)

            self.logger.info("command: %s", self.parsed_args.command)

            self.cmd_funcs[self.parsed_args.command]()

        except Exception as e:
            self.logger.exception(e)
            raise e


    def species_for(self, sn):
        t = OpenProtEnv.species_tree()
        for s in t:
            if s["SPECIE_SN"].lower() == sn.lower():
                return s

    def species_readable_name(self, sn):
        return self.species_for(sn).get("SPECIE_READABLE_NAME")

    def annot_file_name_refseq(self, sn):
        readable_name = self.species_readable_name(sn)
        return Path(__file__).parent.joinpath("annotation-files").joinpath(f"{readable_name}.refseq.tsv")

    def parse_refseq_annot_file(self, sn):

        f = self.annot_file_name_refseq(sn)

        def g():
            with open(f, "r") as infile:
                c = 0
                for line in infile:
                    c += 1
                    if c == 1:
                        continue
                    line = line.strip()
                    if line == "":
                        continue
                    yield AnnotationChromosomeMetadata.from_row(f, line.split("\t"))

        return list(g())


    def _find_gbff_for_sn(self, sn):
        for _, s in OpenProtEnv.resolved_species_tree().items():
            if s.specie_sn.lower() != sn.lower():
                continue
            p = s.refseq.resolved_path
            res = list(p.glob("*.gbff"))
            if len(res) == 0:
                raise Exception(f"no .gbff file found in {p}")
            if len(res) > 1:
                raise Exception(f"multiple .gbff files found in {p}")
            return res[0]

    def split_gff_into_chromosomes(self):

        input_file = self.parsed_args.file
        parent_dir = Path(input_file.name).parent

        self.logger.info("will split %s, write chromosome files into %s", input_file.name, parent_dir)

        def iterate_chromo_groups():
            with open(input_file.name, "r") as infile:
                for line in infile:
                    if line.startswith("#"):
                        continue
                    row = line.rstrip().split("\t")

                    if len(row) < 3:
                        continue

                    if row[2] not in ("gene", "mRNA", "CDS", "region", "sequence_feature"):
                        self.logger.debug("skip feature '%s'", row[2])
                        continue

                    chr = row[0]

                    yield chr, line

        c = 0
        for chr, lines in groupby(iterate_chromo_groups(), key=lambda t: t[0]):
            gff_file = Path(parent_dir, f"{chr}.gff")
            with open(gff_file, "w") as out_chr:
                for line in lines:
                    out_chr.write(line[1])
            self.logger.info(f"wrote {gff_file.__str__()}")
            c += 1

        self.logger.info(f"{c} gff files created")

    def split_genbank_into_chromosomes(self):
        input_file = self.parsed_args.file

        if input_file is None:
            input_file = self._find_gbff_for_sn(self.parsed_args.species_sn)
            parent_dir = input_file.parent
        else:

            parent_dir = Path(input_file.name).parent

        if self.parsed_args.species_sn is not None:
            sn = self.parsed_args.species_sn
            chromo_metadatas = self.parse_refseq_annot_file(sn)
            annot_file_name_refseq = self.annot_file_name_refseq(sn).name
        else:
            chromo_metadatas = None
            annot_file_name_refseq = None

        nc_file_names = {
            m.gb_or_dat
            for m in chromo_metadatas
        }

        newly_produced_nc_files = set()

        chromo_accession_prefixes = self.parsed_args.chromo_accession_prefix.split(",")

        def chromo_accession_prefix_match_func(rec):
            for p in chromo_accession_prefixes:
                if rec.id.startswith(p):
                    return True
            return False

        if not self.parsed_args.diff_only:
            self.logger.info("will split %s, write chromosome files into %s", input_file.name, parent_dir)
            total = 0
            written = 0
            for record in SeqIO.parse(input_file, "genbank"):
                total += 1
                if not chromo_accession_prefix_match_func(record):
                    self.logger.debug("will skip %s", record.id)
                    continue

                output_file = Path(parent_dir, f"{record.id}.gb")
                tmp_output_file = Path(parent_dir, f"{record.id}.gb.tmp")

                newly_produced_nc_files.add(output_file.name.__str__())

                with open(tmp_output_file, "w") as out_handle:
                    if self.not_dry_run():
                        SeqIO.write(record, out_handle, "genbank")

                if self.not_dry_run():
                    written += 1
                    os.rename(tmp_output_file, output_file)
                self.logger.info(f"wrote {record.id} to {output_file.absolute()}")

            self.logger.info("total records parsed: %s, total written: %s", total, written)
        else:
            for gb_file in parent_dir.glob("*.gb"):
                newly_produced_nc_files.add(gb_file.name)

        files_only_in_tsv = nc_file_names.difference(newly_produced_nc_files)
        new_produces_nc_files_not_in_tsv = newly_produced_nc_files.difference(nc_file_names)

        self.logger.info("files only in %s : %s", annot_file_name_refseq, files_only_in_tsv)
        self.logger.info("new produced files not in %s, %s ", annot_file_name_refseq, new_produces_nc_files_not_in_tsv)

        if len(files_only_in_tsv) == 0 and len(new_produces_nc_files_not_in_tsv) == 0:
            self.logger.info("file names in %s are identical to new files", annot_file_name_refseq)

    def gunzip(self, file_path):
        with self._popen(['gunzip', '-f', file_path]) as p:
            p.wait()
            if p.returncode != 0:
                stderr = p.stderr.read().decode("utf-8")
                raise Exception(f"gunzip failed: {stderr}")

    def _popen(self, args, **kwargs):
        cmd = ' '.join([str(a) for a in args])
        self.logger.info("%s", cmd)
        kw = {
            **kwargs,
            "stderr": subprocess.PIPE
        }
        return Popen(args, **kw)

    def wget(self, url, download_dir, gunzip_if_gz=True):
        with self._popen(['wget', url, f'--directory-prefix={download_dir}']) as p:
            p.wait()
            if p.returncode != 0:
                stderr = p.stderr.read().decode("utf-8")
                raise Exception(f"wget failed: {stderr}")

            file_name = url.split("/")[-1]

            if gunzip_if_gz and file_name.endswith(".gz"):
                self.gunzip(Path(download_dir, file_name))


    def download_gbff(self):
        for s in OpenProtEnv.resolved_species_tree():
            if self.parsed_args.species_sn.lower() == s.specie_sn.lower():
                if self.not_dry_run():
                    self.wget(s.refseq.url, download_dir=s.refseq.resolved_path)
                self.logger.info("download complete")


    def resolved_species(self, sn):
        for specie_sn, s in OpenProtEnv.resolved_species_tree().items():
            if specie_sn.lower() != sn.lower():
                continue
            return s

    def create_species_faidx(self):

        sn = self.parsed_args.species_sn.lower()

        species = self.resolved_species(sn)

        species.resolved_assembly_path.mkdir(parents=True, exist_ok=True)

        def g():
            for a in self.parse_refseq_annot_file(sn):
                yield species.resolved_assembly_path.joinpath(a.fasta_file)

        fastas = sorted(g(), key=lambda x: x.name)

        cfa = species.resolved_assembly_path.joinpath("complete-genome.fa")
        with open(cfa, "wb") as _cfa:
            for fa in fastas:
                with open(fa, "rb") as _fa:
                    self.logger.debug("concatenating %s into %s", fa.name, _cfa.name)
                    shutil.copyfileobj(_fa, _cfa)

        self.logger.info("concatenated %s", cfa)

        self.logger.info("will build faidx")

        self.build_faidx(str(cfa))

    def _faidx_match_record(self, name):

        if name.startswith("gi"):
            # ici on s'attend a ce format :
            # gi|330443543|ref|NC_001138.5|	270161	3518961	70	71

            parts = name.split("|")
            i = parts.index("gi")
            assert i != -1
            k = parts[3]
            return k

        # ici on s'attend a ce format :
        # 10	133797422	58	60	61

        parts = name.split(" ")
        k = parts[0]
        return k

    def build_faidx(self, fasta_file):

        from pyfaidx import Fasta

        return Fasta(fasta_file, key_function=self._faidx_match_record)

    def faidx_coordinates_to_seq(self):

        from pyfaidx import Fasta

        sn = self.parsed_args.species_sn.lower()

        species = self.resolved_species(sn)
        contig_accession = self.parsed_args.contig_accession
        strand = self.parsed_args.strand
        segments = json.loads(self.parsed_args.segments)

        fasta = self.parsed_args.fasta

        # validate:

        if strand not in (1 , -1):
            raise Exception(f"strand must be 1 or -1, got {strand}")

        species.resolved_assembly_path.mkdir(parents=True, exist_ok=True)

        if fasta is not None:
            fasta_file = fasta.__str__()
        else:
            fasta_file = species.resolved_assembly_path.joinpath("complete-genome.fa").__str__()

        if not Path(fasta_file).exists():
            raise Exception(f"fasta file {fasta_file} does not exists")

        faidx_for_assembly = Fasta(fasta_file, key_function=self._faidx_match_record, rebuild=False)

        record = faidx_for_assembly[contig_accession]

        apply_bioperl_fix = True

        def extract():
            for start, end in segments:

                if start is None or end is None:
                    raise Exception("altorf_dna_seqence given a segment with null coordinate")

                # HACK POUR COMPATIBILITE AVEC BIOPERL:
                if apply_bioperl_fix:
                    end = end + 1

                s = record[start:end]
                if strand == -1:
                    yield s.reverse.complement.seq
                else:
                    yield s.seq

        res = "".join(extract())

        print(f"Seq: '{res}'")



    def create_genomic_repo_dir_structure(self):

        root_dir = self.parsed_args.input_repo_dir
        sns = [self.parsed_args.species_sn]

        for sn in sns:
            species_rname = self.species_readable_name(sn)
            s = self.species_for(sn)
            self.logger.info("creating directory structure for %s / %s", sn, species_rname)

            assembly_path = s["ASSEMBLY_PATH"]
            assembly_path = root_dir.joinpath(assembly_path)

            self.logger.info("mkdir %s", assembly_path)
            assembly_path.mkdir(parents=True, exist_ok=True)

            for annot in ["ensembl", "refseq"]:
                annot_meta = s[annot]

                annot_name = annot_meta["ANNOTATION_NAME"]

                if annot == "refseq":
                    annot_path = assembly_path.joinpath(f"{annot_name}.{annot_meta['DIR_SUFFIX']}")
                else:
                    annot_path = assembly_path.joinpath(annot_name)

                annot_path.mkdir(parents=True, exist_ok=True)
                self.logger.info("mkdir %s", annot_path)
                annot_source_flag = annot_path.joinpath(annot_meta["ANNOTATION_SOURCE"])
                self.logger.info("touch %s", annot_source_flag)
                annot_source_flag.touch()


    def test1(self):
        Cli([
            'split-genbank-into-chromosomes',
            '/home/maxl/dev/altorf/env-laptop-dev/genomes/human/GRCh38.p14/GRCh38.p14.2025-08-06/GCF_000001405.40_GRCh38.p14_genomic.gbff',
            '--species-sn=hs',
            '--diff-only'
        ]).invoke()

    def test2(self):
        Cli([
            'create-genomic-repo-dir-structure',
            '/home/maxl/dev/altorf/env-laptop-dev/genomes',
            '--species-sn=sc',
            '--dry-run',
        ]).invoke()

    def test3(self):

        Cli([
            'create-genomic-repo-dir-structure',
            '--input-repo-dir=/home/maxl/dev/altorf/env-laptop-dev/genomes',
            '--species-sn=sc'
        ]).invoke()

        Cli([
            'download-gbff',
            '--input-repo-dir=/home/maxl/dev/altorf/env-laptop-dev/genomes',
            '--species-sn=sc'
            #'--dry-run'
        ]).invoke()

        Cli([
            'split-genbank-into-chromosomes',
            '--input-repo-dir=/home/maxl/dev/altorf/env-laptop-dev/genomes',
            '--species-sn=sc'
        ]).invoke()


    def test4(self):
        Cli([
            'faidx-coordinates-to-seq',
            '--species-sn=oa',
            '--segments=[[280295552,280295714],[280317242,280317393],[280317703,280317825],[280319740,280319833],[280323378,280323493]]',
            '--strand=1',
            '-ca=1'
        ]).invoke()

    def test5(self):
        Cli([
            'faidx-coordinates-to-seq',
            '--species-sn=pt',
            '--segments=[[40617402,40618094]]',
            '--strand=-1',
            '--fasta=/home/maxl/dev/OpenProt/env-laptop-dev/genomes/pan_troglodyte/Pan_tro_3.0/Pan_troglodytes.Pan_tro_3.0.dna.chromosome.1.fa',
            '-ca=1'
        ]).invoke()

    def test6(self):
        Cli([
            'faidx-coordinates-to-seq',
            '--species-sn=pt',
            '--segments=[[230807682,230807703]]',
            '--strand=-1',
            '--fasta=/home/maxl/dev/OpenProt/env-laptop-dev/genomes/pan_troglodyte/Pan_tro_3.0/Pan_troglodytes.Pan_tro_3.0.dna.chromosome.1.fa',
            '-ca=1'
        ]).invoke()

    def test7(self):
        Cli([
            'split-genbank-into-chromosomes',
            '--input-repo-dir=/home/maxl/dev/altorf/env-laptop-dev/genomes',
            '--species-sn=pt'
        ]).invoke()

def run(args):
    Cli(args).invoke()

if __name__ == '__main__':
    #run(['test7'])
    run(sys.argv[1:])
