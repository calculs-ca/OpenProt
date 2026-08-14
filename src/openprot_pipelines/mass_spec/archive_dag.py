import glob
import os
from pathlib import Path
import shutil

from dry_pipe import DryPipe, TaskConf



def dag(dsl):


    work_root = Path(os.environ.get("OPENPROT_WORK_ROOT", "/scratch/maxl/openprot-v3"))

    nearline_home = Path(os.environ.get("OPENPROT_NEARLINE_HOME", "/nearline/def-xroucou/openprot-v3"))

    def gen_completed_work_chunks():
        for completed_flag_file in glob.glob(Path(work_root, "ms", "*", "completed").__str__()):

            chunk_dir = Path(completed_flag_file).parent

            if chunk_dir.name.endswith("-filter"):
                continue

            yield "ms", chunk_dir

        for completed_flag_file in glob.glob(Path(work_root, "msdmo", "*", "completed").__str__()):
            chunk_dir = Path(completed_flag_file).parent

            if chunk_dir.name.endswith("-filter"):
                continue

            yield "msdmo", chunk_dir

    completed_work_chunks = list(gen_completed_work_chunks())

    def tar_name_for(ms_or_dmo, chunk_dir_to_archive):
        return f"{ms_or_dmo}-{chunk_name}.tar"
    
    for ms_or_dmo, chunk_dir_to_archive in completed_work_chunks:

        chunk_name = chunk_dir_to_archive.name        

        yield dsl.task(
            key=f"arc-{ms_or_dmo}-{chunk_name}",
            task_conf=TaskConf(
                executer_type="slurm",
                slurm_account=os.environ["SLURM_ACCOUNT"]
            ).with_sbatch_options(cpus_per_task=1, mem="4G", time="32:00:00")
        ).inputs(
            nearline_home=nearline_home,
            borg=os.environ['borg'],
            chunk_root=chunk_dir_to_archive,
            tar_name=tar_name_for(ms_or_dmo, chunk_dir_to_archive)
        ).calls(
            """
            #!/bin/bash
            set -xe            

            cd "$chunk_root"
            repo_dir="$chunk_root/borg"
            archive_name="run_$(date +%Y%m%d_%H%M%S)"

            if [ ! -f "$repo_dir/config" ]; then
                echo "Borg repository config not found. Initializing new repo"
                $borg init --encryption=none "$repo_dir"
            fi

            mkdir -p .drypipe

            echo "will create archive"

            $borg create --stats --compression auto,zstd,1 --exclude '*.zip' "$repo_dir"::"$archive_name" .drypipe output

            echo "will check archive"

            $borg check "$repo_dir"::"$archive_name"

            $borg extract --dry-run "$repo_dir"::"$archive_name"            

            $borg compact "$repo_dir"

            echo "will check archive"

            tar -cf "$tar_name" -C "$chunk_root" borg

            tar -tf "$tar_name" > /dev/null

            touch $chunk_root/archived

            echo "done"
            """
        )() 
        # /nearline is not mounted on comput nodes : 
        #.calls(        
        #    purge_files
        #)()


    for ms_or_dmo, chunk_dir_to_archive in completed_work_chunks:

        is_archived = chunk_dir_to_archive.joinpath("archived")

        if is_archived.exists():

            tar_name = tar_name_for(ms_or_dmo, chunk_dir_to_archive)
            a = nearline_home.joinpath(tar_name)
            if not (a.exists() or chunk_dir_to_archive.exists()):
                raise Exception(f"DANGER: {a} should exist !")

            if ms_or_dmo == "ms":
                k = f"purge-{chunk_dir_to_archive.name}"
            else:
                k = f"purge-dmo-{chunk_dir_to_archive.name}"
            
            yield dsl.task(
                key=k
            ).inputs(
                chunk_root=chunk_dir_to_archive
            ).calls(purge_files)()
            
                    
        

@DryPipe.python_call()
def purge_files(chunk_root):


    # purging will be done after export to ip40
    
    #drypipe_work_dir = Path(chunk_root, ".drypipe")
    #if drypipe_work_dir.exists():
    #    shutil.rmtree(drypipe_work_dir)

    def purge(f):

        if f.name == "ms2out.psms.tsv":
            return False
        
        if f.name.endswith("_Extended_PSM_Annotation_Report.txt"):
            return False
        
        if f.name.endswith("_Certificate_of_Analysis.txt"):
            return False

        return True
        
    output = Path(chunk_root, "output")

    if not output.exists():
        raise Exception(f"{output} should exist")

    with os.scandir(output) as output_root_iterator:
        for task_output in output_root_iterator:
            if task_output.is_dir():
                with os.scandir(task_output.path) as i:
                    for f in i:
                        if f.is_file() and purge(f):
                            os.unlink(f.path)

    Path(chunk_root).joinpath("purged").touch()
