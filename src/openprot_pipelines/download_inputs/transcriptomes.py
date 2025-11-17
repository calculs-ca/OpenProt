import os

from openprot_pipelines import OpenProtEnv



def download_refseq_and_ensembl_inputs(dsl):

    for species_sn, s in OpenProtEnv.resolved_species_tree().items():

        if OpenProtEnv.skip_species(species_sn):
            continue

        yield dsl.task(
            key=f"download-{species_sn}"
        ).inputs(
            resolved_assembly_path=s.resolved_assembly_path,
            refseq_path=s.refseq.resolved_path,
            ensembl_path=s.ensembl.resolved_path,
            assembly_fasta_url=s.urls['dna'],
            embl_url=s.urls['rna'],
            species_readable_name=s.species_readable_name,
            refseq_gbff=s.refseq.urls['gbff'],
            refseq_gff=s.refseq.urls['gff'],
            refseq_md5sums=s.refseq.urls['md5sums'],
            GENOMES_FOLDER=os.environ['GENOMES_FOLDER'],
            species_sn=species_sn
        ).calls("""
            #!/usr/bin/env bash
            set -ex
            cd $resolved_assembly_path
            
            dnas=$__pipeline_code_dir/python-lib/openprot_pipeline/annotation-files/${species_readable_name}.ensembl.tsv
                        
            wget -O src.CHECKSUMS $assembly_fasta_url/CHECKSUMS
        
            awk 'NR > 1 {print $2}' $dnas | while IFS= read -r f; do
               # ex: Homo_sapiens.GRCh38.dna.chromosome.3.fa 
               wget -nv $assembly_fasta_url/$f   
               sum $f >> CHECKSUM                                                      
            done             
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            cd $ensembl_path
            
            wget -O src.CHECKSUMS $embl_url/CHECKSUMS
                    
            embls=$__pipeline_code_dir/python-lib/openprot_pipeline/annotation-files/${species_readable_name}.ensembl.tsv
        
            awk 'NR > 1 {print $3}' $dnas | while IFS= read -r f; do
               # Homo_sapiens.GRCh38.115.chromosome.3.dat
               wget -nv $embl_url/$f               
               sum $f >> CHECKSUM                
            done
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            cd $refseq_path
            
            wget -O src.md5sums $refseq_md5sums
                                
            wget -nv $refseq_gbff
            
            sum $refseq_gbff >> CHECKSUM
            
            wget -nv $refseq_gff
            
            sum $refseq_gff >> CHECKSUM
            
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            
            cd $resolved_assembly_path
            
            gunzip *.gz
            
            cd $ensembl_path
            
            gunzip *.gz
            
            cd $refseq_path
            
            gunzip *.gz
            
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            
            python3 $__pipeline_code_dir/python-lib/openprot_pipeline/genomic_files_utlis_cli.py \\
               split-genbank-into-chromosomes \\
               $refseq_gbff \\
               --species-sn = $species_sn
                              
            python3 $__pipeline_code_dir/python-lib/openprot_pipeline/genomic_files_utlis_cli.py \\
               split-gff-into-chromosomes \\
               $refseq_gff \\
               --species-sn = $species_sn
               
            python3 $__pipeline_code_dir/python-lib/openprot_pipeline/genomic_files_utlis_cli.py \\
               create-species-faidx \\               
               --species-sn = $species_sn
                           
        """)()