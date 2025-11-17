import json
import os
import pathlib
import sys

from dry_pipe import DryPipe, TaskConf

from openprot_pipelines.utils import get_mandatory_path_var
from dry_pipe.core_lib import PortablePopen


def apptainer_bind_var(*args):
    return {
        "APPTAINER_BIND": ",".join([f"{p}:{p}" for p in args])
    }


def validate_container_binds(task_conf):

    if task_conf.container is None:
        raise Exception(f"this function validates only TaskConfs with containers")

    if task_conf.command_before_task is None:
        raise Exception(f"you probably want to add command_before_task='module add apptainer/1.1.5' to the task conf")

    apptainer_bind = task_conf.extra_env.get("APPTAINER_BIND")

    if apptainer_bind is None:
        raise Exception(f"no APPTAINER_BIND defined in task_conf.extra_env")
    else:
        print(f"APPTAINER_BIND={apptainer_bind}")

    def exec_cmd_before_launch(command_before_task):

        p = os.path.abspath(sys.executable)

        dump_with_python_script = f'{p} -c "import os, json; print(json.dumps(dict(os.environ)))"'

        with PortablePopen([
            '/bin/bash', '-c', f"{command_before_task} 1>> /dev/null 2>> /dev/null && {dump_with_python_script}"
        ]) as p:
            p.wait_and_raise_if_non_zero()
            out = p.stdout_as_string()
            env = json.loads(out)
            for k, v in env.items():
                os.environ[k] = v

    def paths_to_ensure_accessibility_inside_container():
        if task_conf.extra_env is not None:
            for k, v in task_conf.extra_env.items():
                if k == "PYTHONPATH":
                    for p in v.split(":"):
                        yield p
                elif os.path.exists(v):
                    yield v
        if task_conf.python_bin is not None:
            yield task_conf.python_bin

        for bind_pair in apptainer_bind.split(","):
            p1, p2 = bind_pair.split(":")
            yield p1

    os.environ['__containers_dir'] = os.environ["CONTAINERS_DIR"]

    container_path = os.environ["CONTAINER_PATH"]

    if not pathlib.Path(task_conf.container).exists():
        raise Exception(f"container file not found: {task_conf.container}")

    exec_cmd_before_launch(task_conf.command_before_task)

    env = {
        **os.environ
    }

    env["APPTAINER_BIND"] = apptainer_bind
    os.environ["APPTAINER_BIND"] = apptainer_bind

    for pa in paths_to_ensure_accessibility_inside_container():
        try:
            with PortablePopen(f"singularity exec {container_path} ls {pa}", env=env, shell=True) as p:
                p.wait_and_raise_if_non_zero()
                print(f"path OK: {pa}")
        except Exception as ex:
            raise Exception(f"Failed to access path {pa} in {container_path}. \n you probably want to review" +
                            f"the APPTAINER_BIND var in the task_conf extra_env {ex}")



def main_task_conf():
    return TaskConf(
        container="openprot-do-it-all.sif",
        python_bin="/venv/bin/python3.12",
        #command_before_task="module add apptainer/1.1.5",
        extra_env={
            "PYTHONPATH": os.environ["PYTHONPATH"],
            "DRYPIPE_TASK_DEBUG": "True",
            "GENOMES_FOLDER": os.environ["GENOMES_FOLDER"],
            "SQLALCHEMY_DATABASE_URI": os.environ["SQLALCHEMY_DATABASE_URI"],
            "APPTAINER_BIND": os.environ["APPTAINER_BIND"],
        }
    )

def rorqual_task_conf(sbatch_options):
    return TaskConf(
        executer_type="slurm",
        slurm_account="rrg-xroucou",
        sbatch_options=sbatch_options,
        ssh_remote_dest="maxl@robot.rorqual.alliancecan.ca:/scratch/maxl/openprot-v3.0",
        container = "/home/maxl/openprot-do-it-all.sif",
        python_bin = "/venv/bin/python3.12",
        command_before_task="module add apptainer-suid/1.1",
        extra_env = {
            "PYTHONPATH": os.environ["PYTHONPATH"],
            "DRYPIPE_TASK_DEBUG": "True",
            #"GENOMES_FOLDER": os.environ["GENOMES_FOLDER"],
            #"SQLALCHEMY_DATABASE_URI": os.environ["SQLALCHEMY_DATABASE_URI"],
            "APPTAINER_BIND": "/scratch/maxl,/home/maxl",
        }
    )

def create_main_slurm_task_conf(hours, cpu, mem):
    venv = os.environ["OPENPROT_MAIN_VENV"]
    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="openprot-do-it-all.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=pathlib.Path(venv, "bin", "python3"),
        extra_env={
            ** apptainer_bind_var(venv),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )

def create_interpro_slurm_task_conf(hours, cpu, mem):
    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="openprot-do-it-all.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=f"/nfs3_ib/ip32-ib/openprot-pipelines-ssd/prod/miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            #** apptainer_bind_var(OPENPROT_HOME_DIR),
            "APPTAINER_BIND": "/nfs3_ib/ip32-ib/openprot-pipelines-ssd:/nfs3_ib/ip32-ib/openprot-pipelines-ssd",
            "PYTHONPATH": "/nfs3_ib/ip32-ib/openprot-pipelines-ssd/prod/maxl-altorf/python-lib:/nfs3_ib/ip32-ib/openprot-pipelines-ssd/prod/maxl-altorf/DryPipe",
            "INTERPRO_HOME": "/nfs3_ib/ip32-ib/openprot-pipelines-ssd/prod/containers-libs-and-tools/interproscan-5.69-101.0"
        }
    )


def create_local_ms_task_conf():
    return TaskConf(
        executer_type="process",
        container="mspipe.sif",
        extra_env={
            ** apptainer_bind_var(get_mandatory_path_var("MS_MGF_DIR"))
        }
    )

def create_slurm_ms_task_conf(hours, cpu, mem):
    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="mspipe-2.5.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=f"{OPENPROT_HOME_DIR}/prod/miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            ** apptainer_bind_var(
                get_mandatory_path_var("MS_MGF_DIR"),
                OPENPROT_HOME_DIR
            ),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )


def create_slurm_ms_task_conf_ip34(hours, cpu, mem):

    OPENPROT_HOME_DIR = "/net/nfs-ip34/fast/roucou_temp"

    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="mspipe-2.5.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=f"{OPENPROT_HOME_DIR}/miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            ** apptainer_bind_var(
                get_mandatory_path_var("MS_MGF_DIR"),
                OPENPROT_HOME_DIR
            ),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )


def create_slurm_ms_task_conf_beluga(hours, cpu, mem):

    OPENPROT_HOME_DIR = "/scratch/maxl"

    return TaskConf(
        executer_type="slurm",
        slurm_account="rrg-xroucou",
        container="mspipe-2.5.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin="/home/maxl/miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            "APPTAINER_BIND": f"{OPENPROT_HOME_DIR}:{OPENPROT_HOME_DIR},",
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )


def create_slurm_ms_task_conf_mp2(hours, cpu, mem):

    return TaskConf(
        executer_type="slurm",
        slurm_account="$SLURM_ACCOUNT",
        container="mspipe-2.5.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin="/project/6006799/maxl/Miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            "APPTAINER_BIND": f"/project/6006799/maxl:/project/6006799/maxl",
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )


# /home/maxl/miniconda3/envs/openprot-prod/bin/python3
def create_slurm_ms_task_conf_ip29(hours, cpu, mem):

    OPENPROT_HOME_DIR = "/home/maxl/projects/def-xroucou/maxl"

    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="mspipe-2.5.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=f"{OPENPROT_HOME_DIR}/Miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            ** apptainer_bind_var(
                "/project/6006799",
                get_mandatory_path_var("MS_MGF_DIR"),
                OPENPROT_HOME_DIR
            ),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )


def create_slurm_ms_task_conf_ip29_no_container(hours, cpu, mem):

    OPENPROT_HOME_DIR = "/home/maxl/projects/def-xroucou/maxl"

    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        #container="mspipe-2.5.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=f"{OPENPROT_HOME_DIR}/Miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            ** apptainer_bind_var(
                "/project/6006799",
                get_mandatory_path_var("MS_MGF_DIR"),
                OPENPROT_HOME_DIR
            ),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )


def create_slurm_ms_beluga_task_conf(hours, cpu, mem):
    return TaskConf(
        executer_type="slurm",
        slurm_account="$SLURM_ACCOUNT",
        container="/home/maxl/containers-libs-and-tools/mspipe-2.4.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin="/home/maxl/miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            ** apptainer_bind_var(
                "/scratch/maxl", "/home/maxl"
            ),
            "PYTHONPATH": "/home/maxl/altorf/python-lib:/home/maxl/altorf/DryPipe"
        }
    )


def create_local_blast_task_conf(number_of_nodes, hours=1):


    return TaskConf(
        executer_type="slurm",
        container="openprot-do-it-all.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem=30G --ntasks-per-node=1 --ntasks-per-core=2 --cpus-per-task=24 --nodes={number_of_nodes}"
        ],
        command_before_task="module add apptainer/1.1.5",
        extra_env=main_task_conf().extra_env
    )

def create_conservation_sqlite_intensive_task_conf(hours, mem_gb):

    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="openprot-do-it-all.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem_gb}G --cpus-per-task=14"
        ],
        python_bin=f"/usr/bin/python3",
        command_before_task="module add apptainer/1.1.5",
        extra_env={
            ** apptainer_bind_var(OPENPROT_HOME_DIR),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )

def create_riboseq_slurm_task_conf(hours, cpu, mem):
    return TaskConf(
        executer_type="slurm",
        slurm_account="def-xroucou_cpu",
        container="openprot-riboseq.sif",
        sbatch_options=[
            f"--time={hours}:00:00",
            f"--mem={mem}G --cpus-per-task={cpu}"
        ],
        command_before_task="module add apptainer/1.1.5",
        python_bin=f"{OPENPROT_HOME_DIR}/prod/miniconda3/envs/openprot-prod/bin/python3",
        extra_env={
            ** apptainer_bind_var(OPENPROT_HOME_DIR, "/nfs3_ib/nfs-ip32/openprot-pipelines-ssd", "/home/jflucier", FASTQ_HOME_DIR, os.environ["GENOMES_FOLDER"]),
            "PYTHONPATH": os.environ["PYTHONPATH"]
        }
    )

def riboseq_local_task_conf():
    return TaskConf(
        container="openprot-riboseq.sif",
        python_bin=f"{OPENPROT_HOME_DIR}/prod/miniconda3/envs/openprot-prod/bin/python3",
        command_before_task="module add apptainer/1.1.5",
        extra_env={
            "PYTHONPATH": os.environ["PYTHONPATH"],
            ** apptainer_bind_var(OPENPROT_HOME_DIR, "/nfs3_ib/ip32-ib/home")
        }
    )
