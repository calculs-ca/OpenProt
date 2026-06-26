import glob
import os
from pathlib import Path

from dry_pipe import TaskConf



def dag(dsl):


    work_root = Path(os.environ.get("OPENPROT_WORK_ROOT", "/scratch/maxl/openprot-v3"))

    nearline_home = Path(os.environ.get("OPENPROT_NEARLINE_HOME", "/nearline/def-xroucou/openprot-v3"))

    def gen_completed_work_chunks():
        for completed_flag_file in glob.glob(Path(work_root, "ms", "*", "completed").__str__()):
            yield "ms", Path(completed_flag_file).parent


    for ms_or_dmo, chunk_dir_to_archive in gen_completed_work_chunks():

        chunk_name = chunk_dir_to_archive.name

        yield dsl.task(
            key=f"arc-{ms_or_dmo}-{chunk_name}",
            task_conf=TaskConf(
                executer_type="slurm",
                slurm_account=os.environ["SLURM_ACCOUNT"]
            ).with_sbatch_options(cpus_per_task=1, mem="4G", time="72:00:00")
        ).inputs(
            nearline_home=nearline_home,
            chunk_root=chunk_dir_to_archive,
            drypipe_files_dar_name=f"{ms_or_dmo}-{chunk_name}-drypipe",
            output_files_dar_name=f"{ms_or_dmo}-{chunk_name}-output"
        ).calls(
            """
            #!/bin/bash
            set -xe

            cd $chunk_root

            dar -Q -c $drypipe_files_dar_name -z2 -g .drypipe
            dar -Q -t $drypipe_files_dar_name

            a="${drypipe_files_dar_name}.1.dar"

            mv $a $nearline_home/
            """
        ).calls(
            """
            #!/bin/bash
            set -xe

            cd $chunk_root

            dar -Q -c $output_files_dar_name -z1 -Z "*.zip" -g output            
            """
        ).calls("""
            #!/bin/bash
            set -xe
            
            cd $chunk_root
                
            dar -Q -t $output_files_dar_name
                
            a="${output_files_dar_name}.1.dar"
            cp $a $nearline_home/
            rm $a
                
            touch $chunk_root/archived
        """)()
        