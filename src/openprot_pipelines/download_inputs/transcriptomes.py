import os
import urllib
from pathlib import Path

from dry_pipe import DryPipe
from openprot_pipelines import OpenProtEnv


"""


curl -o datasets 'https://ftp.ncbi.nlm.nih.gov/pub/datasets/command-line/v2/linux-amd64/datasets'

./datasets download genome accession GCA_036323735


"""


def download_refseq_and_ensembl_inputs(dsl):

    for species_sn, s in OpenProtEnv.resolved_species_tree().items():

        if OpenProtEnv.skip_species(species_sn):
            continue

        def refseq_file_from_url(url):
            parsed_url = urllib.parse.urlsplit(url)
            path = parsed_url.path
            filename = os.path.basename(path)
            return os.path.join(s.refseq.resolved_path, filename)

        dsl.logger().info("species: %s", species_sn)

        yield dsl.task(
            key=f"download-{species_sn}"
        ).inputs(
            resolved_assembly_path=s.resolved_assembly_path,
            refseq_path=s.refseq.resolved_path,
            ensembl_path=s.ensembl.resolved_path,
            assembly_fasta_url=s.ensembl.urls['dna'],
            embl_url=s.ensembl.urls['rna'],
            species_readable_name=s.specie_readable_name,
            refseq_gbff=s.refseq.urls['gbff'],
            refseq_gff=s.refseq.urls['gff'],
            refseq_gbff_file=refseq_file_from_url(s.refseq.urls['gbff']),
            refseq_gff_file=refseq_file_from_url(s.refseq.urls['gff']),
            refseq_md5sums=s.refseq.urls['md5sums'],
            GENOMES_FOLDER=os.environ['GENOMES_FOLDER'],
            species_sn=species_sn
        ).calls("""
            #!/usr/bin/env bash
            set -ex
            
            mkdir -p $resolved_assembly_path
            cd $resolved_assembly_path        
            
            dnas=$__pipeline_code_dir/src/openprot_pipelines/annotation-files/${species_readable_name}.ensembl.tsv
                                    
            curl $assembly_fasta_url/CHECKSUMS -o src.CHECKSUMS
            
            cat /dev/null >| CHECKSUMS
        
            awk 'NR > 1 {print $2}' $dnas | while IFS= read -r f; do
               # ex: Homo_sapiens.GRCh38.dna.chromosome.3.fa 
               #wget -nv $assembly_fasta_url/${f}.gz               
               curl $assembly_fasta_url/${f}.gz -o ${f}.gz
               sum ${f}.gz >> CHECKSUMS
            done
            
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            mkdir -p $ensembl_path 
            cd $ensembl_path
            
            curl $embl_url/CHECKSUMS -o src.CHECKSUMS
            
            cat /dev/null >| CHECKSUMS
                    
            embls=$__pipeline_code_dir/src/openprot_pipelines/annotation-files/${species_readable_name}.ensembl.tsv
        
            awk 'NR > 1 {print $3}' $embls | while IFS= read -r f; do
               # Homo_sapiens.GRCh38.115.chromosome.3.dat
               curl $embl_url/${f}.gz -o ${f}.gz
               sum ${f}.gz >> CHECKSUMS                               
            done
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            
            mkdir -p $refseq_path 
            cd $refseq_path
            
            curl $refseq_md5sums -o src.CHECKSUMS
                                
            curl $refseq_gbff --remote-name                        
            
            md5sum $refseq_gbff_file >> CHECKSUMS
            
            curl $refseq_gff --remote-name                        
            
            md5sum $refseq_gff_file >> CHECKSUMS
            
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            
            cd $resolved_assembly_path
            
            gunzip -f *.gz
            
            cd $ensembl_path
            
            gunzip -f *.gz
            
            cd $refseq_path
            
            gunzip -f *.gz
            
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            
            python3 $__pipeline_code_dir/src/openprot_pipelines/genomic_files_utlis_cli.py \\
               split-genbank-into-chromosomes \\
               ${refseq_gbff_file%.*} \\
               --species-sn=$species_sn
                              
            python3 $__pipeline_code_dir/src/openprot_pipelines/genomic_files_utlis_cli.py \\
               split-gff-into-chromosomes \\
               ${refseq_gff_file%.*} \\
               --species-sn=$species_sn
               
            python3 $__pipeline_code_dir/src/openprot_pipelines/genomic_files_utlis_cli.py \\
               create-species-faidx \\
               --species-sn=$species_sn
                                          
            cd $resolved_assembly_path
            
            faidx complete-genome.fa -i chromsizes > complete-genome.chrom_size
                           
        """).calls(
            validate_checksums
        )()

@DryPipe.python_call()
def validate_checksums(resolved_assembly_path, refseq_path, ensembl_path):

    def check(d):
        def g(f):
            with open(f) as _f:
                for line in _f:
                    row = line.strip().split()
                    yield row[0].strip(), line

        src_checksums = Path(d, "src.CHECKSUMS")
        assembly_src = dict(g(src_checksums))

        for s, line in g(Path(d, "CHECKSUMS")):
            if s not in assembly_src:
                yield f"checksum failed: '{s}', not found in {src_checksums}"

    def gen_checksum_fails():
        yield from check(resolved_assembly_path)
        yield from check(refseq_path)
        yield from check(ensembl_path)

    fails = list(gen_checksum_fails())

    if len(fails) > 0:
        z = '\n'.join(fails)
        msg = f"one or more checksum failed:\n {z}"
        print(msg)
        raise Exception(msg)
