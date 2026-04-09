import os
from pathlib import Path

from dry_pipe import DryPipe
from openprot_pipelines.mass_spec.dag import ms_anaysis_task


@DryPipe.python_call()
def can_list(all_prots, pkl):

    with open(pkl, "w") as f:
        f.write(".. fill ... ...")


@DryPipe.python_call()
def modify_headers(in_txt, canonicals_seq, fasta_out):
    """
        # We want a header format >{Canonical/Non-Canonical}_{Target/Entrapment}_{Peptide_Index}
        Clarify header from our peptide database
        The Canonical-NonCanonical classification have two steps

        1- Check if the peptide is only from non-canonicals
        2- Check if the pepides is a non-tryptic peptide of any canonical proteins

    """


    pass


def dag(dsl):

    species_sn = "hs"

    all_prots = Path("/openprot-pipelines-ssd/v3.0/human-openprot-3_a-refprots+altprots+isoforms-uniprot2025_10_15.fasta")

    canonical_seq = dsl.task(
        key="canonical-seq",
    ).inputs(
        fasta_in=all_prots
    ).outputs(
        pkl=dsl.file("canonicals_seq.pkl")
    ).calls(

    )()

    yield canonical_seq

    for seed in ["s1", "s2", "s3"]:

        generate_entrapment_sequences = dsl.task(
            key="gen-entrap-seqs",
        ).inputs(
            seed=seed,
            fasta_in=all_prots
        ).outputs(
            fdr_txt=dsl.file("FDR_db.txt"),
            fdr_fasta=dsl.file("FDR_db.fasta"),
        ).calls(
        """
        #!/usr/bin/env bash
        set -xe
        
        java -Xmx50g -jar {params.fdrbench} \\
            -enzyme 1\\
            -fix_nc c\\
            -level peptide\\
            -db $fasta_in\\
            -o $fdr_tst\\
            -uniprot\\
            -seed $seed\\
            -check\\
            -miss_c 2\\
            -minLength 7\\
            -maxLength 35
                                
        """)()

        yield generate_entrapment_sequences


        task_modify_headers = dsl.task(
            key="mod-headers",
        ).inputs(
            txt=generate_entrapment_sequences.outputs.fdr_txt,
            pkl=canonical_seq.outputs.pkl
        ).calls(
            modify_headers
        )()

        yield task_modify_headers

        yield reverse_decoy_task(dsl, species_sn)

        o, prot_fasta, COMPOMICS_HOME, MS_MGF_DIR = "..."
        _ms_anaysis_task = ms_anaysis_task(dsl, o, prot_fasta, COMPOMICS_HOME, MS_MGF_DIR)

        yield _ms_anaysis_task





def reverse_decoy_task(dsl, species_sn):

    searchgui_jar_path = "..."

    return dsl.task(
        f"ms_gen-fasta-target-decoy.{species_sn}"
    ).inputs(
        species_sn=species_sn,
        # prot_fasta=dsl.file(prot_fastas_by_sn[sn]),
        COMPOMICS_HOME=os.environ[""]
    ).produces(
        target_fasta_decoy=dsl.file(f"decoy-{sn}.fasta")
    ).calls(f"""
        #!/bin/bash
        set -exv        
        echo COMPOMICS_HOME=$COMPOMICS_HOME            
        
        # maybe (bug work around): $copy_compomics_home_cmd
         
        # sanity check (fail if file does not exist):   ls -al {searchgui_jar_path}

        tmp_fasta=$__scratch_dir/tmp.fasta
        cp $prot_fasta $tmp_fasta 

        java -Xmx1G -cp {searchgui_jar_path} \\
            eu.isas.searchgui.cmd.FastaCLI \\
            -in $tmp_fasta \\
            -decoy \\
            -temp_folder $__scratch_dir \\
            -use_log_folder 0

        expected_output_file=$__scratch_dir/tmp_concatenated_target_decoy.fasta

        # ls will cause a failure if the decoy file was not generated:  
        ls -al $expected_output_file
        mv $expected_output_file $target_fasta_decoy            
        rm $tmp_fasta            
    """)()
