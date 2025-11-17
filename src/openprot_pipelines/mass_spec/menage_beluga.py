import glob
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from openprot_pipelines.mass_spec.dag import analysis_task_key_func
from openprot_pipelines.mass_spec.ms2_rescore_config import make_m2r_config
from openprot_pipelines.utils import SqliteHelper
from dry_pipe.script_lib import PortablePopen
"""
export MS_HOURS=32
export MS_MEM=30
export MS_CPUS=13
"""


phase = int(os.environ['MS_PHASE'])
print(f"MS_PHASE: {phase}")
pid = os.environ["DRYPIPE_INSTANCE_DIR"]
print(f"PID: {pid}")
pipeline_control_dir = os.path.join(pid, ".drypipe")



def existing_path(*p):
    p0 = os.path.join(*p)
    if not os.path.exists(p0):
        raise Exception(f"should exist {p0}")
    else:
        return p0

def open_as_json_and_save(f, manip_func):
    with open(f) as _f:
        j = json.loads(_f.read())
        res = manip_func(j)
    #print(json.dumps(res, indent=4))
    with open(f, "w") as _f:
        _f.write(json.dumps(res, indent=4))
    return res

def go(next_for_launch):

    container = "mspipe-2.4.sif"
    ncpus = 8
    mem = "31G"
    wall = "14:00:00"
    slurm_account = "rrg-xroucou"

    pipeline_output_dir = "/scratch/maxl/ms/output"
    mgf_dir = "/scratch/maxl/mgfs"

    experiment_dict = {}

    filterz = "j11745"

    with SqliteHelper("/scratch/maxl/ms-studies-meta-data.db", row_factory=sqlite3.Row) as db:
        for row in db.execute("select e.* from experiments e"):
            en = row["experiment_name"]
            if en in experiment_dict:
                raise Exception(f"dup: {en}")
            experiment_dict[en] = row


    with open(next_for_launch, "w") as nfl:
        nfl.write("#!/bin/bash\n")
        nfl.write("set -xe\n\n")
        nfl.write(f"export SBATCH_ARGS='--time={wall} --mem={mem} --cpus-per-task={ncpus}'\n")
        nfl.write(f"export SLURM_ACCOUNT={slurm_account}\n\n")

        with os.scandir("/scratch/maxl/ms/.drypipe") as dp:
            for task_control_dir in dp:
                task_key = os.path.basename(task_control_dir.path)
                if not task_key.startswith("ms_"):
                    continue
                if not os.path.isdir(task_control_dir.path):
                    continue
                if filterz is not None and filterz not in task_control_dir.path:
                    continue
                print(task_control_dir.path)
                species_sn = task_key[-2:]
                if species_sn.upper() != species_sn:
                    raise Exception(f"invalid sn: {species_sn} in {task_key}, {task_control_dir.path}")
                state_ready = os.path.join(task_control_dir, "state.failed.4")
                if not os.path.exists(state_ready):
                    print(f"skip {task_key}")
                else:
                    task_conf = existing_path(task_control_dir.path, "task-conf.json")
                    gen_m2r_conf(experiment_dict, pipeline_output_dir, task_conf, task_key)

                    #nfl.write(f"{task_control_dir.path}/sbatch-launcher.sh\n")

                    #shutil.copy(
                    #    "/scratch/maxl/ms_task", os.path.join(task_control_dir, "task")
                    #)
                    #shutil.copy(
                    #    "/scratch/maxl/sbatch-launcher.sh", os.path.join(task_control_dir, "sbatch-launcher.sh")
                    #)

    os.chmod(next_for_launch, 0o764)

def get_meta_data_db(pid):
    return SqliteHelper(
        f"{pid}/output/ms_digest-samplesheets.all/ms-studies-meta-data.db",
        row_factory=sqlite3.Row
    )

def gen_all_task_keys_phase(db, phase, extra_cond=None):

    if extra_cond is None:
        extra_cond = ""
    else:
        extra_cond = f"and {extra_cond}"

    q = f"""
        select e.*, s.dataset_identifier
        from experiments e 
        join studies s on s.id = e.study_id
        where 
            e.phase = {phase} {extra_cond}
    """
    print(q)
    for experiment_dict in db.execute(q):
        task_key = task_key_for_experiment(experiment_dict)
        yield task_key, experiment_dict


def list_failed_control_dirs():

    with get_meta_data_db(pid) as db:
        for task_key, e in gen_all_task_keys_phase(db, phase, "e.state like 'state.failed.%' and e.state <> 'state.failed.4'"):
            print(f"{pid}/.drypipe/{task_key}/drypipe.log")


def update_states():

    pipeline_control_dir = os.path.join(pid, ".drypipe")

    with get_meta_data_db(pid) as db:
        def gen():
            n_updated = 0
            for task_key, e in gen_all_task_keys_phase(db, phase, "(e.subphase = 'b')"):
                tcd = os.path.join(pipeline_control_dir, task_key)

                if e["state"] is not None:
                    s0 = os.path.join(tcd, e["state"])
                else:
                    s0 = os.path.join(tcd, "state.queued.0")

                if not os.path.exists(s0):
                    n_updated += 1
                    l = glob.glob(os.path.join(tcd, f"state.*"))
                    if len(l) == 1:
                        s = os.path.basename(l[0])
                        yield s, e["id"]
                    else:
                        raise Exception(f"expected 1 got N: {tcd}")
            print(f"n updated: {n_updated}")

        set_state_many(db, list(gen()))

    print("done.")

def set_state_many(db, list_of_state_x_id):
    db.executemany("update experiments set state = ? where id = ?", list_of_state_x_id)

def requeue():

    requeue_step = 0
    #requeue_state = f"state.launched.{requeue_step}"
    requeue_state = f"state.failed.{requeue_step}"
    #requeue_state = f"state.step-started.{requeue_step}"
    #requeue_state = f"state.completed-unsigned"
    #requeue_state = f"state.killed.{requeue_step}"
    #requeue_state = f"state.timed-out.{requeue_step}"

    print("requeue")

    with get_meta_data_db(pid) as db:
        def gen():
            for task_key, e, in gen_all_task_keys_phase(db, phase, f"e.state in ('{requeue_state}') "):
                #print(e["state"] + " " + task_key)
                task_control_dir = os.path.join(pipeline_control_dir, task_key)
                s1 = os.path.join(task_control_dir, e["state"])
                s2 = os.path.join(task_control_dir, f"state.queued.{requeue_step}")
                os.rename(s1, s2)
                yield f"state.queued.{requeue_step}", e["id"]

        set_state_many(db, list(gen()))
        print(f"done")


def count_running_or_scheduled():
    with PortablePopen("squeue -u maxl | wc -l", shell=True) as p:
        p.wait_and_raise_if_non_zero()
        return int(p.stdout_as_string().strip()) - 1


def can_launch():

    allow_concurrent_n = 1000
    n = count_running_or_scheduled()
    if n >= allow_concurrent_n:
        return 0
    else:
        return allow_concurrent_n - n

def launch_queued():

    n = can_launch()

    def remove_logs(task_control_dir):
        err = os.path.join(task_control_dir, "err.log")
        out = os.path.join(task_control_dir, "out.log")
        dp = os.path.join(task_control_dir, "drypipe.log")
        if os.path.exists(err):
            os.remove(err)
        if os.path.exists(out):
            os.remove(out)
        if os.path.exists(dp):
            os.remove(dp)

    with get_meta_data_db(pid) as db:
        for task_key, e, in gen_all_task_keys_phase(db, phase, "e.state like 'state.queued.%'"):

            print(f"can launch {n}")

            task_control_dir = os.path.join(pipeline_control_dir, task_key)
            current_state = e["state"]
            step = current_state.split(".")[-1]
            next_state = f"state.launched.{step}"
            current_state_file = os.path.join(task_control_dir, e["state"])
            if not os.path.exists(current_state_file):
                print(f"wrong state: {task_control_dir}")
                continue

            remove_logs(task_control_dir)

            sb = os.path.join(pipeline_control_dir, task_key, "sbatch-launcher.sh")

            with PortablePopen([sb], shell=True, env={**os.environ}) as p:
                p.wait_and_raise_if_non_zero()
                transition(task_key, current_state, next_state)
                print(f"{current_state} -> {next_state}   {sb}")
                db.execute(
                    "update experiments set state = ? where id = ?",
                    (next_state, e['id'])
                )
                db.commit()
                print(f"launched {task_key}")

                n -= 1

                if n <= 0:
                    time.sleep(5 * 60)
                    n = can_launch()
                else:
                    time.sleep(1)


    print(f"done")

def purge():
    c = 0
    with get_meta_data_db(pid) as db:
        for task_key, e, in gen_all_task_keys_phase(db, 3):
            task_control_dir = os.path.join(pipeline_control_dir, task_key)
            task_output_dir = os.path.join(pid, "output", task_key)

            if os.path.exists(task_output_dir):
                #print(task_output_dir)
                shutil.rmtree(task_output_dir)

            if os.path.exists(task_control_dir):
                shutil.rmtree(task_control_dir)
                #print(task_control_dir)

            c += 1

    print(f"{c} tasks purged")


def task_key_for_experiment(experiment_dict):
    dataset_identifier = experiment_dict["dataset_identifier"]
    species_sn = experiment_dict["species_sn"]
    experiment_name = experiment_dict["experiment_name"]
    return analysis_task_key_func(dataset_identifier, experiment_name, species_sn)


def transition(task_key, s1, s2):
    task_control_dir = os.path.join(pipeline_control_dir, task_key)
    current_state = os.path.join(task_control_dir, s1)
    if os.path.exists(current_state):
        next_state = os.path.join(task_control_dir, s2)
        os.rename(current_state, next_state)
    else:
        raise Exception(f"task not in expected state {current_state}")

def re_queue(pipeline_control_dir, task_key, s1, s2):
    task_control_dir = os.path.join(pipeline_control_dir, task_key)

    current_state = os.path.join(task_control_dir, s1)
    if os.path.exists(current_state):
        next_state = os.path.join(task_control_dir, s2)
        os.rename(current_state, next_state)
        return True
    else:
        return False


def gen_m2r_conf(pid, experiment_dict):

    pipeline_output_dir = os.path.join(pid, "output")

    dataset_identifier = experiment_dict["dataset_identifier"]
    species_sn = experiment_dict["species_sn"]
    experiment_name = experiment_dict["experiment_name"]

    task_key = analysis_task_key_func(dataset_identifier, experiment_name, species_sn)

    task_output_dir = os.path.join(pipeline_output_dir, task_key)

    with open(os.path.join(pid, ".drypipe", task_key, "task-conf.json")) as task_conf:

        task_conf_json = json.loads(task_conf.read())

        def in_var(name):
            return [
                o for o in task_conf_json["inputs"]
                if o["name"] == name
            ][0]

        def out_var(name):
            return [
                o for o in task_conf_json["outputs"]
                if o["name"] == name
            ][0]

        m2r_config = os.path.join(task_output_dir, "m2r_config.json")
        m2r_config_schema = os.path.join(task_output_dir, "config_schema.json")
        dataset_name = in_var("dataset_name")["value"]

        __scratch_dir = None
        output_filename = f"{task_output_dir}/{dataset_name}"
        peptideshaker_report = os.path.join(
            task_output_dir,
            out_var("peptideshaker_report")["produced_file_name"]
        )
        spectra_file = in_var("spectra_file")["value"]
        # spectra_file = os.path.join(
        #    mgf_dir,
        #    "/".join(Path(spectra_file).parts[-3:])
        # )
        enzyme = in_var("enzyme")["value"]
        m2r_proteins = os.path.join(
            task_output_dir,
            "m2r_proteins.txt"
        )
        m2r_proteins_decoys = os.path.join(
            task_output_dir,
            "m2r_proteins_decoys.txt"
        )
        search_db = in_var("search_db")
        search_db = os.path.join(
            pipeline_output_dir, search_db["upstream_task_key"], search_db["file_name"]
        )
        make_m2r_config.func(
            m2r_config, m2r_config_schema, __scratch_dir, output_filename, peptideshaker_report,
            spectra_file, enzyme, m2r_proteins, m2r_proteins_decoys, search_db,
            samplesheet_row=experiment_dict
        )


if __name__ == '__main__':
    #go(sys.argv[1])
    #gen_all_mr2_confs()
    #purge()
    #requeue()
    #update_states()
    #list_failed_control_dirs()
    launch_queued()
