import os

from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.proteome_pipeline_seed_parser import load_species_tree
from openprot_pipelines.riboseq import funcs
from openprot_pipelines.riboseq.funcs import get_studies
from openprot_pipelines.task_confs import create_riboseq_slurm_task_conf, riboseq_local_task_conf


def dag_gen(dsl):
    GENOMES_FOLDER = os.environ.get("GENOMES_FOLDER")
    FASTQ_HOME_DIR = os.environ.get("FASTQ_HOME_DIR")
    # setup
    pipeline_conf = OpenProtPipelineConf(dsl.pipeline_instance.pipeline_instance_dir)

    species_args = load_species_tree()
    assembly_by_sn = {
        species_spec["SPECIE_SN"]: species_spec["ASSEMBLY_PATH"]
        for species_spec in species_args if pipeline_conf.include_species(species_spec["SPECIE_SN"])
    }
    all_species_sns = pipeline_conf.all_species_sns()
    # print(f"{all_species_sns}")

    # filtered_study_acc = pipeline_conf.include_rs_studies()
    # print(f"provided study filtering. Only analysing these studies: {filtered_study_acc}")

    #sed_expr = "s/\//\\\\\\//g"
    sed_expr= "fix_me"

    # generate price genome indexes
    for sn in all_species_sns:

        assembly_path = assembly_by_sn[sn]

        def define_prep_genome_task(t):
            # BUG: need to remove " in key name. Quote outputtted by str(t.outputs.ann_source)
            ann_source = str(t.inputs.ann_source).replace('"', '')
            ann_id = int(t.inputs.ann_id)
            return dsl.task(
                key=f"rs_prepare-genome.{sn}-{ann_source}",
                task_conf=create_riboseq_slurm_task_conf(24, 1, 30)
            ).inputs(
                species_sn=sn,
                gtf=dsl.file(str(t.outputs.gtf_out)),
                ann_id=ann_id,
                ann_source=ann_source,
                assembly=f"{GENOMES_FOLDER}/{assembly_path}/complete-genome.fa",
                sed_expr=sed_expr
            ).outputs(
                # oml_out=dsl.file(f"{sn}_{t.out.annot_id.fetch()}_{t.out.ann_source.fetch()}.oml")
                oml_out=dsl.file(f"{sn}_{ann_id}_{ann_source}.oml")
            ).calls("""
                #!/usr/bin/env bash
                set -ex

                echo "indexing price genome for ${species_sn} ${ann_source}"
                echo "output dir = $__task_output_dir"
                echo "oml out= $oml_out"
                
                oml_f=$(basename $oml_out)
                
                mkdir -p $__scratch_dir/out
                mkdir -p $__scratch_dir/tmp
                
                cp $assembly $__scratch_dir/out/complete-genome.fa
                
                java -Xmx25g -Xms4g \\
                -Djava.io.tmpdir=$__scratch_dir/tmp \\
                -Duser.home=$__scratch_dir/out \\
                -cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.IndexGenome -D -p \\
                -s $__scratch_dir/out/complete-genome.fa \\
                -a $gtf \\
                -n ${species_sn}_${ann_id}_${ann_source} \\
                -nostar -nokallisto \\
                -o $__scratch_dir/out/$oml_f \\
                -f $__scratch_dir/out
                
                echo "escaping path for sed replace"
                echo "escaping path for sed replace"
                task_out_escaped=$(echo "$__task_output_dir" | sed $sed_expr) 
                scratch_out_escaped=$(echo "${__scratch_dir}/out" | sed $sed_expr) 
                
                echo "scratch dir escaped for sed: $scratch_out_escaped"
                echo "out dir escaped for sed: $task_out_escaped"
                sed -i 's/'$scratch_out_escaped'/'$task_out_escaped'/g' $__scratch_dir/out/$oml_f
                
                echo "copying all files to $__task_output_dir"
                cp $__scratch_dir/out/* $__task_output_dir/
                
                echo "copying $__scratch_dir/out/$oml_f file to ${HOME}/.gedi/genomic/ "
                mkdir -p ${HOME}/.gedi/genomic
                cp $__scratch_dir/out/$oml_f ${HOME}/.gedi/genomic/
            """)()

        # external_pipeline_instance_dir = "/nfs3_ib/ip32-ib/openprot-pipelines/test-jflucier/pg"
        gtf_refseq_task = dsl.query(
            f"pg_gen-gtf-for.{sn}-refseq",
            external_pipeline_instance_dir=os.environ["pg_pipeline_instance_dir"]
        ).single()

        gtf_ensembl_task = dsl.query(
            f"pg_gen-gtf-for.{sn}-ensembl",
            external_pipeline_instance_dir=os.environ["pg_pipeline_instance_dir"]
        ).single()

        # print(f"t rs ann source={gtf_refseq_task.outputs.annot_id}")
        # print(f"sn={sn}")

        yield define_prep_genome_task(gtf_refseq_task)
        yield define_prep_genome_task(gtf_ensembl_task)

        rrna_fasta_t = dsl.task(
            key=f"rs_prepare-fasta.{sn}-rrna",
            task_conf=riboseq_local_task_conf()
        ).inputs(
            species_sn=dsl.val(sn),
            ann_id=dsl.val(int(gtf_refseq_task.inputs.ann_id)),
        ).outputs(
            rrna_fasta=dsl.file(f"{sn}_{int(gtf_refseq_task.inputs.ann_id)}_rRNA.fa"),
            oml_out=dsl.file(f"{sn}_{int(gtf_refseq_task.inputs.ann_id)}_rrna.oml")
        ).calls(
            funcs.generate_rrna_fasta
        )()

        yield rrna_fasta_t

        for _ in dsl.wait_for_tasks(rrna_fasta_t):
            yield dsl.task(
                key=f"rs_prepare-genome.{sn}-rrna",
                task_conf=create_riboseq_slurm_task_conf(1, 1, 10)
            ).inputs(
                species_sn=dsl.val(sn),
                ann_id=dsl.val(int(gtf_refseq_task.inputs.ann_id)),
                rrna_fasta=rrna_fasta_t.out.rrna_fasta,
                sed_expr=sed_expr
            ).outputs(
                oml_out=dsl.file(f"{sn}_{int(gtf_refseq_task.inputs.ann_id)}_rrna.oml")
            ).calls("""
                    #!/usr/bin/env bash
                    set -ex
                    
                    echo "indexing price genome for ${species_sn} rrna"
                    echo "output dir = $__task_output_dir"
                    echo "oml out= $oml_out"
                    
                    oml_f=$(basename $oml_out)
                    fa_f=$(basename $rrna_fasta)
                    
                    mkdir -p $__scratch_dir/out
                    mkdir -p $__scratch_dir/tmp
                    
                    cp $rrna_fasta $__scratch_dir/out/$fa_f
                    
                    echo "indexing price genome for ${species_sn} rRNA"
                    java -Xmx8g -Xms4g \\
                    -Djava.io.tmpdir=$__scratch_dir/tmp \\
                    -Duser.home=$__scratch_dir/out \\
                    -cp /Gedi_1.0.5/gedi.jar:/Gedi_1.0.5/lib/.* executables.IndexGenome \\
                    -s $__scratch_dir/out/$fa_f \\
                    -n ${species_sn}_${ann_id}_rrna -nostar -nokallisto -p \\
                    -o $__scratch_dir/out/$oml_f \\
                    -f $__scratch_dir/out
                    
                    echo "escaping path for sed replace"
                    echo "escaping path for sed replace"
                    task_out_escaped=$(echo "$__task_output_dir" | sed $sed_expr) 
                    scratch_out_escaped=$(echo "${__scratch_dir}/out" | sed $sed_expr) 
                    
                    echo "scratch dir escaped for sed: $scratch_out_escaped"
                    echo "out dir escaped for sed: $task_out_escaped"
                    sed -i 's/'$scratch_out_escaped'/'$task_out_escaped'/g' $__scratch_dir/out/$oml_f

                    echo "copying all files to $__task_output_dir"
                    cp $__scratch_dir/out/* $__task_output_dir/
                    
                    echo "copying $__scratch_dir/out/$oml_f file to ${HOME}/.gedi/genomic/ "
                    mkdir -p ${HOME}/.gedi/genomic
                    cp $__scratch_dir/out/$oml_f ${HOME}/.gedi/genomic/
            """)()

    # create study / experiment db
    digest_samplesheets_t = dsl.task(
        key=f"rs_digest-samplesheets",
        task_conf=riboseq_local_task_conf()
    ).inputs(
        samplesheet_path=dsl.val(f"{os.path.dirname(__file__)}/samplesheets/rs_samplesheets.tsv")
    ).outputs(
        rs_sample_db=dsl.file(f"rs-samples-metadata.sqlite"),
        studies_count=dsl.var(int),
        experiment_count=dsl.var(int)
    ).calls(
        funcs.digest_sample_sheets
    )()

    yield digest_samplesheets_t

    # for _ in dsl.wait_for_tasks(f"rs_digest-samplesheets"):
    # foreach exp check if fastq avail, if not, download
    download_missing_fq_t = dsl.task(
        key=f"rs_download_missing_fq",
        task_conf=riboseq_local_task_conf()
    ).inputs(
        rs_sample_db=digest_samplesheets_t.out.rs_sample_db,
        fastq_dir=dsl.val(FASTQ_HOME_DIR)
    ).outputs(
        download_count=dsl.var(int),
    ).calls(
        funcs.download_missing_fastq
    )()

    yield download_missing_fq_t

    for _, _, tm in dsl.wait_for_matching_tasks(
            f"rs_download_missing_fq",
            f"rs_digest-samplesheets",
            f"rs_prepare-genome.*"
    ):

        all_studies = get_studies(str(digest_samplesheets_t.outputs.rs_sample_db))
        print(f"fetched study number: {len(all_studies)}")

        for study in all_studies:
            # print(f"study name: {study['study_name']} filtered acc: {filtered_study_acc}")
            # if study['study_name'] not in filtered_study_acc:
            #     # print(f"filtered study: {study['study_name']}")
            #     continue

            if study['specie'] not in all_species_sns:
                # print(f"filtered study: {study['study_name']}")
                continue

            #print(f"analysing study: {study}")

            # genome_rrna_task = dsl.query(
            #     f"rs_prepare-genome.{study['specie']}-rrna"
            # ).single()
            genome_rrna_task = tm.tasks_by_key[f"rs_prepare-genome.{study['specie']}-rrna"]

            # genome_refseq_task = dsl.query(
            #     f"rs_prepare-genome.{study['specie']}-refseq"
            # ).single()
            genome_refseq_task = tm.tasks_by_key[f"rs_prepare-genome.{study['specie']}-refseq"]

            # genome_ensembl_task = dsl.query(
            #     f"rs_prepare-genome.{study['specie']}-ensembl"
            # ).single()
            genome_ensembl_task = tm.tasks_by_key[f"rs_prepare-genome.{study['specie']}-ensembl"]

            for exp in study["experiments"]:
                def prepare_sample_task(genome_t, rrna_t, fq):
                    threads = 24
                    memory = 251
                    return dsl.task(
                        key=f"rs_prepare_sample.{study['specie']}.{genome_t.inputs.ann_source}.{study['study_name']}.{exp}",
                        task_conf=create_riboseq_slurm_task_conf(48, threads, memory)
                    ).inputs(
                        ann_oml_file=genome_t.out.oml_out,
                        rrna_oml_file=rrna_t.out.oml_out,
                        sample=dsl.val(exp),
                        threads=dsl.val(threads),
                        fastq=dsl.file(fq),
                        mem=dsl.val(memory)
                    ).outputs(
                        read_report=dsl.file(f"{exp}.reads.tsv"),
                        reads_png=dsl.file(f"{exp}.reads.png"),
                        reads_json=dsl.file(f"{exp}.reads.report.json"),
                        readlen_png=dsl.file(f"{exp}.readlengths.png"),
                        readlen_json=dsl.file(f"{exp}.readlengths.report.json"),
                        readlen_tsv=dsl.file(f"{exp}.readlengths.tsv"),
                        cit_file=dsl.file(f"{exp}.cit"),
                        sample_metadata_json=dsl.file(f"{exp}.cit.metadata.json")
                    ).calls(
                        "python-lib/openprot_pipeline/riboseq/prepare_price_sample.sh"
                    )()

                # print(f"{RS_FQ_FOLDER}")
                # print(f"{exp}.fastq")
                fq_path = os.path.join(FASTQ_HOME_DIR, f"{exp}.fastq")
                yield prepare_sample_task(genome_refseq_task, genome_rrna_task, fq_path)
                yield prepare_sample_task(genome_ensembl_task, genome_rrna_task, fq_path)

                # all_task_names = f"rs_prepare_sample.{genome_t.inputs.ann_source}.{study['study_name']}.*"

            # print(f"zzzzzz: rs_prepare_sample.*.{study['study_name']}.*")

            for _ in dsl.wait_for_matching_tasks(f"rs_prepare_sample.*.{study['study_name']}.*"):
                # print(f"yyyyyyy: {study['study_name']}")
                # rs_db=dsl.file(digest_samplesheets_t.outputs.rs_sample_db),
                def run_price_task(genome_t, rrna_t, s):
                    all_task_names = f"rs_prepare_sample.{s['specie']}.{genome_t.inputs.ann_source}.{s['study_name']}.*"
                    # print(f"all_task_names={all_task_names}")
                    threads = 48
                    memory = 251
                    return dsl.task(
                        key=f"rs_run_price.{s['specie']}.{genome_t.inputs.ann_source}.{s['study_name']}",
                        task_conf=create_riboseq_slurm_task_conf(48, threads, memory)
                    ).inputs(
                        ann_oml_file=genome_t.out.oml_out,
                        rrna_oml_file=rrna_t.out.oml_out,
                        study_acc=dsl.val(s['study_name']),
                        threads=dsl.val(threads),
                        rs_db=digest_samplesheets_t.out.rs_sample_db,
                        cit_paths=dsl.val(all_task_names),
                        nthreads=dsl.val(threads),
                        mem=dsl.val(memory)
                    ).outputs(
                        study_cit=dsl.file(f"{s['study_name']}.cit"),
                        study_metadata_json=dsl.file(f"{s['study_name']}.cit.metadata.json"),
                        price_fdr_1per=dsl.file(f"price_fdr_1per"),
                        report=dsl.file(f"report"),
                        rescue_csv=dsl.file(f"{s['study_name']}.rescue.csv")
                    ).calls(
                        "python-lib/openprot_pipeline/riboseq/run_price.sh"
                    )()

                yield run_price_task(genome_refseq_task, genome_rrna_task, study)
                yield run_price_task(genome_ensembl_task, genome_rrna_task, study)

    for _, _, _, _, _ in dsl.wait_for_matching_tasks(
        f"rs_download_missing_fq",
        f"rs_digest-samplesheets",
        f"rs_prepare-genome.*",
        f"rs_prepare_sample.*",
        f"rs_run_price.*",
    ):

        for sn in all_species_sns:
            pg_db_task = dsl.query(
                f"pg_gen-g-t-tt-db.{sn}",
                external_pipeline_instance_dir=os.environ["pg_pipeline_instance_dir"]
            ).single()

            yield dsl.task(
                key=f"rs_price_results.{sn}",
                task_conf=riboseq_local_task_conf()
            ).inputs(
                sample_db_path=digest_samplesheets_t.out.rs_sample_db,
                pg_db_path=dsl.file(str(pg_db_task.outputs.g_t_tt_db)),
                specie=dsl.val(sn)
            ).outputs(
                result_db=dsl.file(f"rs-results.sqlite"),
            ).calls(
                funcs.gen_resultdb
            )()