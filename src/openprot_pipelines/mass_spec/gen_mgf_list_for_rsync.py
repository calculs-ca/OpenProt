import os
import sqlite3
import sys
from pathlib import Path

from openprot_pipelines.utils import SqliteHelper


def iterate_experiments(pid):

    db = f"{pid}/output/ms_digest-samplesheets.all/ms-studies-meta-data.db"
    batch = os.path.basename(pid).split("-")[1]

    print(f"db : {db}")

    q = f"""
        select e.*, s.dataset_identifier
        from experiments e
        join studies s on s.id = e.study_id
        where e.batch = ?
    """
    with SqliteHelper(db, row_factory=sqlite3.Row) as _db:
        for experiment in _db.execute(q, (batch,)):

            di = experiment["dataset_identifier"]
            sn = experiment["species_sn"]
            en = experiment["experiment_name"]
            task_key = f"ms_analysis-{di}-{en}.{sn}"

            yield experiment, task_key

def gen_mgf_list_for_rsync(pid):

    MS_MGF_DIR = os.environ["MS_MGF_DIR"]
    mgf_list = os.path.join(pid, "mgfs.txt")

    with open(mgf_list, "w") as mgfs:
        for experiment, task_key in iterate_experiments(pid):
            spectra_file = experiment["dataset_path"]
            mgfs.write(spectra_file)
            mgfs.write("\n")

    src = "maxl@ip12.ccs.usherbrooke.ca:/home/xroucou_group/no_backup/public_data/"

    mgf_script = os.path.join(pid, "rsync-mgfs.sh")
    with open(mgf_script, "w") as rsync_script:
        rsync_script.write(f"#!/bin/bash\n\n")
        rsync_script.write(f"rsync --info=progress2 --files-from={mgf_list} {src}  {MS_MGF_DIR}/\n")

    os.chmod(mgf_script, 0o764)


def move_to_step3(pid):
    for experiment, task_key in iterate_experiments(pid):
        if task_key.startswith("ms_analysis-"):
            with os.scandir(os.path.join(pid, ".drypipe", task_key)) as scanner:
                for f in scanner:
                    if f.name.startswith("state."):
                        #dst = os.path.join(pid, ".drypipe", task_key, "state.queued.3")
                        #os.rename(f.path, dst)
                        #print(f"{f.path} {dst}")
                        print(f.path)


def pack_rsync_completed(pid):
    pak_list = os.path.join(pid, "pack-home.txt")
    with open(pak_list, "w") as rsync_list:
        c = 0
        for experiment, task_key in iterate_experiments(pid):
            if task_key.startswith("ms_analysis-"):
                with os.scandir(os.path.join(pid, ".drypipe", task_key)) as scanner:
                    for f in scanner:
                        #if f.name.startswith("state."):
                        #    print(f"{os.path.join(pid, '.drypipe', task_key, f.name)}")
                        if f.name.startswith("state.completed"):
                            c += 1
                            for f in [
                                extended_report_file("output", experiment, task_key),
                                pout_repert_file("output", experiment, task_key),
                                pin_repert_file("output", experiment, task_key)
                            ]:
                                rsync_list.write(f"{f}\n")
                        #else:

        print(f"{c} tasks packed into {pak_list}")

    rsync_home_script = os.path.join(pid, "rsync-home.sh")
    with open(rsync_home_script, "w") as rsync_script:
        rsync_script.write(f"#!/bin/bash\n\n")
        #--ignore-missing-args

        MS_BATCH = os.environ["MS_BATCH"]
        dst = f"maxl@ip12.ccs.usherbrooke.ca:/openprot-pipelines-ssd/ms-completed-april-24/ms-{MS_BATCH}"
        rsync_script.write(f"rsync --info=progress2 --files-from={pak_list} {pid}/  {dst}/\n")

    os.chmod(rsync_home_script, 0o764)



def extended_report_file(base_path, experiment, task_key):
    exp_name = experiment["experiment_name"]
    return os.path.join(
        base_path,
        task_key,
        f"{exp_name}_Extended_PSM_Annotation_Report.txt"
    )

def pout_repert_file(base_path, experiment, task_key):

    exp_name = experiment["experiment_name"]
    return os.path.join(
        base_path,
        task_key,
        f"{exp_name}_searchengine_ms2pip_rt_features.pout"
    )

def pin_repert_file(base_path, experiment, task_key):

    exp_name = experiment["experiment_name"]
    return os.path.join(
        base_path,
        task_key,
        f"{exp_name}_searchengine_ms2pip_rt_features.pin"
    )

def gen_fetch_deps_rsync_4_step4(pid):

    deps_list = os.path.join(pid, "deps-step-4.txt")

    MS_BATCH = os.environ["MS_BATCH"]

    with open(deps_list, "w") as _deps_list:
        for experiment, task_key in iterate_experiments(pid):

            extended_report = extended_report_file("output", experiment, task_key)

            _deps_list.write(extended_report)
            _deps_list.write("\n")

    src = f"maxl@ip15-mp2.ccs.usherbrooke.ca:/project/6006799/maxl/ms-{MS_BATCH}/"

    mgf_script = os.path.join(pid, "rsync-deps-step-4.sh")
    with open(mgf_script, "w") as rsync_script:
        rsync_script.write(f"#!/bin/bash\n\n")
        rsync_script.write(f"rsync --ignore-missing-args --info=progress2 --files-from={deps_list} {src}  {pid}/\n")

    os.chmod(mgf_script, 0o764)


def is_non_failed_4_and_not_complete(pod, task_key):

    if os.path.exists(os.path.join(pod, task_key, "state.completed-unsigned")):
        return False

    state_file = os.path.join(pod, task_key, "state.failed.4")
    return not os.path.exists(state_file)

def is_queued(pod, task_key):
    state_file = os.path.join(pod, task_key, "state.queued.0")
    r = os.path.exists(state_file)
    return r

def gen_array_tsv(pid, array_launch_number, include_func):

    array_base_name = f"array-{array_launch_number}"

    print(f"will generate array {array_launch_number} for {pid}")
    print(f"array_base_name: {array_base_name}")

    Path(pid, array_base_name).mkdir(exist_ok=True)

    array_tsv = os.path.join(pid, f"{array_base_name}.txt")

    pod = os.path.join(pid, ".drypipe")

    with open(array_tsv, "w") as _array_tsv:
        c = 0
        c1 = 0
        for experiment, task_key in iterate_experiments(pid):

            #if task_key == "ms_analysis-CCLE_2020-Protein_02_f04727_Prot_02_F02.HS":
            #    print("!!!!!!!!!!!!!!!!!!!!")
            #    continue

            c += 1
            if include_func(pod, task_key):
                _array_tsv.write(task_key)
                _array_tsv.write("\n")
                c1 += 1

        print(f"tasks in batch: {c}, tasks in array {c1}")


if __name__ == '__main__':
    pid = os.environ["DRYPIPE_INSTANCE_DIR"]

    cmd = sys.argv[1]

    if cmd == "mgf":
        gen_mgf_list_for_rsync(pid)
    elif cmd == "array":
        gen_array_tsv(pid, sys.argv[2], is_non_failed_4_and_not_complete)
    elif cmd == "deps-rsync":
        gen_fetch_deps_rsync_4_step4(pid)
    elif cmd == "step3":
        move_to_step3(pid)
    elif cmd == "pack-home":
        pack_rsync_completed(pid)
