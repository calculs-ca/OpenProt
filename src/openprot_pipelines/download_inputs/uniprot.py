
from dry_pipe import DryPipe
from openprot_pipelines import OpenProtEnv
from openprot_pipelines.proteome_generation.dag import check_env_vars_and_get_db_args
from openprot_pipelines.task_confs import main_task_conf
from openprot_pipelines.pg_utils import AltorfDbSession


def uniprot_download_dag(dsl):

    uniprot_release_date = OpenProtEnv.uniprot_release_date().__str__()
    uniprot_download_folder = OpenProtEnv.uniprot_download_folder().__str__()


    def future_release():
        yield dsl.task(
            key="di_uniprot_download_species.all"
        ).inputs(
            download_folder=uniprot_download_folder,
        ).calls("""
            #!/usr/bin/env bash
            set -ex
            cd $download_folder
            
            wget ftp://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/complete/uniprot_sprot.fasta.gz
            wget ftp://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/complete/uniprot_sprot_varsplic.fasta.gz
            wget ftp://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/complete/uniprot_trembl.fasta.gz
            wget ftp://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/idmapping/idmapping_selected.tab.gz        
        """)

    for species_sn, s in OpenProtEnv.resolved_species_tree().items():

        if OpenProtEnv.skip_species(species_sn):
            continue

        taxon = s.specie_taxon

        db_user, db_pw, db_host, db_port, db_name = check_env_vars_and_get_db_args()

        yield dsl.task(
            key=f"di_uniprot.{species_sn}",
            task_conf=main_task_conf()
        ).inputs(
            uniprot_release_date=uniprot_release_date,
            download_folder=uniprot_download_folder,
            species_sn=species_sn,
            taxon=str(taxon),
            UNIPROT_ID=s.uniprot_id,
            DB_DSN=f"dbi:Pg:dbname=annotations;host={db_host};port={db_port}",
            DB_USER=db_user,
            DB_PWD=db_pw,
            DB="annotations",
            HOST=db_host,
            PORT=db_port,
        ).calls("""
            #!/usr/bin/env bash
            set -ex            
            cd $__task_output_dir
            
            echo "### running taxon $taxon, $species_sn"
        
            echo "filtering uniprot_sprot.fasta"
            seqkit grep --threads 12 -n -r -p ".* OX=$taxon .*" -o ${taxon}.uniprot_sprot.fasta $download_folder/uniprot_sprot.fasta.gz
        
            echo "filtering uniprot_sprot_varsplic.fasta"
            seqkit grep --threads 12 -n -r -p ".* OX=$taxon .*" -o ${taxon}.uniprot_sprot_varsplic.fasta $download_folder/uniprot_sprot_varsplic.fasta.gz
        
            echo "filtering uniprot_trembl.fasta"
            seqkit grep --threads 12 -n -r -p ".* OX=$taxon .*" -o ${taxon}.uniprot_trembl.fasta $download_folder/uniprot_trembl.fasta.gz
        
            echo "combining fasta to ${taxon}.combo.fasta"
            cat ${taxon}.uniprot_sprot.fasta ${taxon}.uniprot_sprot_varsplic.fasta ${taxon}.uniprot_trembl.fasta > ${taxon}.combo.fasta
        """).calls("""
            #!/usr/bin/env bash
            set -ex
            export PERL5LIB=$__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl
            cd $__task_output_dir
        
            echo "filtering idmapping for $taxon"
            zgrep --color -P '\\t'$taxon'\\t' $download_folder/idmapping_selected.tab.gz > ${taxon}.idmapping_selected.tab            
            
            echo "creating merged temp report"
                perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/generate_uniprot_release_temp_report.pl \\
                ${taxon} \\
                ${taxon}.combo.fasta \\
                ${taxon}.idmapping_selected.tab > ${taxon}.mappings.tsv    
        
            echo "inserting to db"
            
            perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/load_uniprot_release.pl \\
                taxon=${taxon} \\
                uniprot_release_date=$uniprot_release_date \\
                uniprot_fasta_filepath=${taxon}.combo.fasta \\
                generated_idmapping=${taxon}.mappings.tsv \\
                dsn=$DB_DSN user=$DB_USER pass=$DB_PWD                       
        """).calls("""
            #!/usr/bin/env bash
            set -ex 

            cd $__task_output_dir            
                    
            echo "downloading $TAXON"
            wget -O ${UNIPROT_ID}_${taxon}_DNA.fasta.gz https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/reference_proteomes/Eukaryota/$UNIPROT_ID/${UNIPROT_ID}_${taxon}_DNA.fasta.gz
            wget -O ${UNIPROT_ID}_${taxon}_additional.fasta.gz https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/reference_proteomes/Eukaryota/$UNIPROT_ID/${UNIPROT_ID}_${taxon}_additional.fasta.gz
            wget -O ${UNIPROT_ID}_${taxon}.fasta.gz https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/reference_proteomes/Eukaryota/$UNIPROT_ID/${UNIPROT_ID}_${taxon}.fasta.gz
            wget -O ${UNIPROT_ID}_${taxon}.idmapping.gz https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/reference_proteomes/Eukaryota/$UNIPROT_ID/${UNIPROT_ID}_${taxon}.idmapping.gz
            
        """).calls(
            """
            #!/usr/bin/env bash
            set -ex 
            
            export PERL5LIB=$__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl

            cd $__task_output_dir            
        
            echo "combine fasta for $taxon"
            zcat ${UNIPROT_ID}_${taxon}.fasta.gz ${UNIPROT_ID}_${taxon}_additional.fasta.gz > ${UNIPROT_ID}_${taxon}_combo.fasta
        
            echo "validate fasta for $taxon"
            fa_size=$(zcat ${UNIPROT_ID}_${taxon}.fasta.gz | wc -l )
            fa_add_size=$(zcat ${UNIPROT_ID}_${taxon}_additional.fasta.gz | wc -l)
            read combo_size filename  <<< $(wc ${UNIPROT_ID}_${taxon}_combo.fasta)
            c=$((fa_size+fa_add_size))
            echo "fasta_size=$fa_size additionnal_fasta_size=$fa_add_size combo_size=$combo_size  --> THESE VALUE SHOULD BE EQUAL: $combo_size and $c"
        
            if [ "$combo_size" -eq "$c" ]; then
                # run idb insertion
                echo "unzipping idmapping for $taxon"
                zcat ${UNIPROT_ID}_${taxon}.idmapping.gz > ${UNIPROT_ID}_${taxon}.idmapping
                echo "creating merged temp report for $taxon"
                perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/generate_uniprot_release_temp_report.pl ${taxon} ${UNIPROT_ID}_${taxon}_combo.fasta ${UNIPROT_ID}_${taxon}.idmapping > ${UNIPROT_ID}_${taxon}.mappings.tsv
        
                echo "unzipping fastas for $taxon"
                zcat ${UNIPROT_ID}_${taxon}.fasta.gz > ${UNIPROT_ID}_${taxon}.fasta
                zcat ${UNIPROT_ID}_${taxon}_additional.fasta.gz > ${UNIPROT_ID}_${taxon}_additional.fasta
        
                echo "inserting release for $taxon"
                perl $__pipeline_code_dir/src/openprot_pipelines/proteome_generation/perl/load_uniprot_release.pl \\
                    taxon=${taxon} \\
                    uniprot_release_date=$uniprot_release_date \\
                    uniprot_fasta_filepath=${UNIPROT_ID}_${taxon}.fasta \\
                    generated_idmapping=${UNIPROT_ID}_${taxon}.mappings.tsv \\
                    dsn=$DB_DSN \\
                    user=$DB_USER \\
                    pass=$DB_PWD
        
            else
                echo "combo fasta as a different # of entries then fasta entries + additional fasta entries... Something is wrong!!!"
                exit 1
            fi        
        """).calls(
            update_latest_release
        )()



@DryPipe.python_call()
def update_latest_release(species_sn):

    from sqlalchemy.sql import text

    with AltorfDbSession(plv8_enabled=False) as session:

        (species_id,) = session.execute(text(
            "select s.species_id from species s where s.short_name = :species_sn"
        ),{"species_sn": species_sn}).fetchone()

        session.execute(text(
            """update uniprot_accession_mapping 
               set is_latest_for_species = false 
               where is_latest_for_species = true and species_id = :species_id"""
        ),{"species_id": species_id})

        (uniprot_release_id,) = session.execute(text(
            """
              select max(r.uniprot_release_id) uniprot_release_id
              from  uniprot_release r
              where r.species_id = :species_id              
            """),
            {"species_id": species_id}
        ).fetchone()

        session.execute(text("""
            update uniprot_accession_mapping 
            set is_latest_for_species = true 
            where uniprot_release_id = :uniprot_release_id    
        """), {
            "uniprot_release_id": uniprot_release_id
        })

        session.commit()

