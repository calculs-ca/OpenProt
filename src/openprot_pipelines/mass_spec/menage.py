import fnmatch
import glob
import os
import shutil
import tarfile
from itertools import groupby

from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.mass_spec.dag import analysis_task_key_func
from openprot_pipelines.utils import SqliteHelper, Counter


# accident de ménage :
# 1. pas de sauvegarde:
# /scratch/maxl/ms/output/ms_analysis-BioPlex_2-q8607.HS/q8607_Extended_PSM_Annotation_Report.txt

def menage_task(task_output_dir, exclusion_glob_patterns):

    archive_tar_name = "drypipe-archive.tar.gz"

    def matches_one_pattern(f_name):
        for p in exclusion_glob_patterns:
            if fnmatch.fnmatch(f_name, p):
                return True

    def gen_to_archive():
        with os.scandir(task_output_dir) as files_in_output_dir:
            for f in files_in_output_dir:
                if not (f.name == archive_tar_name or matches_one_pattern(f.name)):
                    yield f.name

    files_to_archive = list(gen_to_archive())

    to_delete = []
    archive_tar = os.path.join(task_output_dir, archive_tar_name)

    if os.path.exists(archive_tar):
        return False

    with tarfile.open(archive_tar, "w:gz") as tar:
        for f in files_to_archive:
            f0 = os.path.join(task_output_dir, f)
            tar.add(f0, arcname=f)
            to_delete.append(f0)

    for f in to_delete:
        if os.path.isdir(f):
            shutil.rmtree(f)
        else:
            os.remove(f)

    return True


def menage(pid, exclusion_glob_patterns=None, task_key_filter=None):
    print(f"will archive pipeline output files in {pid}, not matching {exclusion_glob_patterns}")
    with os.scandir(os.path.join(pid, "output")) as pipeline_output_dir:
        for task_output_dir in pipeline_output_dir:

            print(f"{task_output_dir.name}: ", end='')
            if task_key_filter(pid, task_output_dir.name):
                r = menage_task(task_output_dir, exclusion_glob_patterns)
                if r:
                    print(f"archived.")
                else:
                    print(f"skipped, was already archived.")
            else:
                print(f"filtered out.")


def filter_failed_4(pid, task_key):
    if task_key == "ms_analysis-BioPlex_2-q8607.HS":
        return False
    return os.path.exists(os.path.join(pid, ".drypipe", task_key, "state.failed.4"))

pipelines_base_dir = "/nfs3_ib/ip32-ib/openprot-pipelines"
pid = "/nfs3_ib/ip32-ib/openprot-pipelines/ms"
pwd = os.path.join(pid, ".drypipe")
pod = os.path.join(pid, "output")

# 12454


complete_count = Counter()


def gen_tasks_failed():
    with os.scandir(pwd) as scanner:
        for d in scanner:
            if d.name.startswith("ms_ana"):
                if os.path.exists(os.path.join(d.path, "state.failed.4")):
                    yield d.path
                else:
                    complete_count.next()


def prepare_relaunch_failed():

    def gen():
        with os.scandir(pwd) as scanner:
            for d in scanner:
                if d.name.startswith("ms_ana"):
                    if os.path.exists(os.path.join(d.path, "state.failed.3")):
                        yield d.name
                    else:
                        complete_count.next()
    tasks_failed = set(gen())

    print(f"{len(tasks_failed)} failed tasks")


    def get_state_file(k):
        state_pattern = os.path.join(pwd, k, "state.*")
        g = glob.glob(state_pattern)
        if len(g) != 1:
            raise Exception(f"expected 1 got {g}")
        return g[0]

    def state_of(k):
        return os.path.basename(get_state_file(k))

    print(f"completed: {complete_count.c}")

    for s, l in groupby(sorted([state_of(k) for k in tasks_failed])):
        print(f"{s}: {len(list(l))}")

    #for k in tasks_failed:
    #    sf = state_of(k)
    #    if "state.step-started." in sf:
    #        print(f"ms/.drypipe/{k}")
    if False:
        for k in tasks_failed:
            sf = state_of(k)
            if sf == "state.launched.0":
                print(sf)
                to = os.path.join(pid, ".drypipe", k)
                tc = os.path.join(pid, "output", k)
            #print(f"{to}")
            #print(f"{tc}")
            #    shutil.rmtree(to)
            #    shutil.rmtree(tc)


    if False:
        for k in tasks_failed:
            state_pattern = os.path.join(pwd, k, "state.*")
            #print(state_pattern)
            g = glob.glob(state_pattern)
            if len(g) == 0:
                #print(f"never launched: {k}")
                pass
            elif len(g) > 1:
                raise Exception(f"more than one state file: {g}")
            else:
                state = g[0]
                if state == "state.launched.0":
                    print(f"NEVER RAN {k}")
                elif "timed" in state:
                    print(f"TIMEOUT: {k}")
                else:
                    print(f"crash: {k}")



def paneton_vers_beluga_ms(filter_pattern=None):

    def gen_tasks_ready_4_ms2():
        with os.scandir(pwd) as scanner:
            for d in scanner:
                if os.path.exists(os.path.join(d.path, "state.failed.4")):
                    if filter_pattern is None:
                        yield d.name
                    elif filter_pattern in d.name:
                        yield d.name

    tasks_ready_4_ms2 = set(gen_tasks_ready_4_ms2())
    print(f"{len(tasks_ready_4_ms2)} tasks ready for ms2")

    rsync_file_list = os.path.join(pid, "paneton-vers-beluga2.txt")
    with open(rsync_file_list, "w") as pan:
        def l(s):
            pan.write(s)
            pan.write("\n")
        for k in tasks_ready_4_ms2:
            task_control_dir = os.path.join(".drypipe", k)
            l(os.path.join(task_control_dir, "state.failed.4"))
            l(os.path.join(task_control_dir, "task-conf.json"))
            task_output_dir = os.path.join("output", k)

            # ms_analysis-PXD010138-160922_BL709-3_R3.HS
            k0 = os.path.basename(k)
            k1 = k0[k0.find("-")+1:-3]
            i_sep = k1.find("-")
            experiment_name = k1[i_sep+1:]

            rep = os.path.join(task_output_dir, f"{experiment_name}_Extended_PSM_Annotation_Report.txt")
            fp = os.path.join(pid, rep)
            if not os.path.exists(fp):
                print(f"->{k0}")
                print(f"->{k1}")
                print(f"->{experiment_name}")
                raise Exception(f"not exists {fp}, {k}")

            l(rep)

        conf = OpenProtPipelineConf(pid)

        for sn in conf.all_species_sns():
            dc = os.path.join(pid, "output", f"ms_gen-fasta-target-decoy.{sn}")
            if os.path.exists(dc):
                dc_fasta = os.path.join(dc, f"decoy-{sn}.fasta")
                if not os.path.exists(dc_fasta):
                    raise Exception(f"should exist: {dc_fasta}")
                l(f"output/ms_gen-fasta-target-decoy.{sn}/decoy-{sn}.fasta")

        l(".drypipe/script_lib.py")
        l(".drypipe/script_lib")

    cmd = f"rsync --progress -az --partial --files-from={rsync_file_list} {pid} " + \
        f" maxl@beluga.computecanada.ca:/scratch/maxl/ms"
    with open(os.path.join(pid, "paneton-vers-beluga.sh"), "w") as pans:
        pans.write("#!/bin/bash\n")
        pans.write(cmd)
        pans.write("\n")

        print(f"paneton:\n{cmd}")

        rsync_file_list2 = os.path.join(pid, "paneton-mgf-vers-beluga.txt")

        with SqliteHelper(
            os.path.join(pid, "output", "ms_digest-samplesheets.all", "ms-studies-meta-data.db")
        ) as db:
            with open(rsync_file_list2, "w") as pan2:
                cond = ""
                if filter_pattern is not None:
                    cond = f"where e.experiment_name like '%{filter_pattern}%'"
                for (dataset_path, ) in db.execute(
                    f"select e.dataset_path from experiments e {cond}"
                ):
                    pan2.write(dataset_path)
                    pan2.write("\n")

        mgf_local = "/nfs3_ib/ip32-ib/home/xroucou_group/no_backup/public_data/"
        cmd2 = f"rsync --progress -az --partial --files-from={rsync_file_list2} {mgf_local} " + \
            f" maxl@beluga.computecanada.ca:/scratch/maxl/mgfs"

        pans.write(f"{cmd2}\n")
        print(cmd2)

def flip_good_crash():

    with open(os.path.join("/nfs3_ib/ip32-ib/openprot-pipelines", "ms-crash-ok")) as cok:
        good_count  = 0
        for line in cok:
            line = line.strip()
            output_dir = os.path.join(line)
            task_key = os.path.basename(output_dir)
            state_file = os.path.join(pwd, task_key, "state.failed.3")
            if not os.path.exists(state_file):
                continue
            report = glob.glob(os.path.join(output_dir, "*_Extended_PSM_Annotation_Report.txt"))
            good = False
            c = 0
            if len(report) == 1:
                with open(report[0]) as f:
                    for rl in f:
                        c += 1
                        if c > 10000:
                            good = True
                            #print(f"-------> {rl}")
                            break
            if not good:
                print(f"bad: {c}")
                continue

            #os.rename(state_file, os.path.join(pwd, task_key, "state.failed.4"))
            print(f"{state_file} -> {os.path.join(pwd, task_key, 'state.failed.4')}")
            good_count += 1

    print(f"good: {good_count}")


def gb(b):
    return b / (1024 ** 3)


def prep_phase1_reports():


    pid_phase1 = os.path.join(pipelines_base_dir, "ms-phase-1-dir")

    with SqliteHelper(os.path.join(pod, "ms_digest-samplesheets.all/ms-studies-meta-data.db")) as db:

        bel_rep_1 = os.path.join(pid, "belu-reports-phase1.txt")
        tot_size = 0
        with open(bel_rep_1, "w") as be:

            for e_id, dataset_path, dataset_identifier, experiment_name, species_sn in db.execute(
                """select e.id, e.dataset_path, dataset_identifier, experiment_name, species_sn 
                from experiments e
                join studies s on s.id = e.study_id
                where e.phase = 1
                """
            ):

                tk = analysis_task_key_func(dataset_identifier, experiment_name, species_sn)
                report = f"output/{tk}/{experiment_name}_Extended_PSM_Annotation_Report.txt"
                report_abs = f"{pid_phase1}/{report}"

                if os.path.exists(report_abs):
                    file_stats = os.stat(report_abs)
                    tot_size += file_stats.st_size
                    be.write(report)
                    be.write("\n")
                else:
                    print(f"Not found: {report_abs}")



        cmd = f"rsync --progress -az --partial --files-from={bel_rep_1} {pid} " + \
                f" maxl@beluga.computecanada.ca:/scratch/maxl/ms"

        print(cmd)
        print(f"tot: {gb(tot_size)}")

def total_mgf():


    phase1_keys = set()

    with open(os.path.join(os.environ["DRYPIPE_INSTANCE_DIR"], "ms-phase-1-keys")) as drtk:
        for line in drtk:
            line = line.strip()
            if line != "":
                phase1_keys.add(line)


    with SqliteHelper(os.path.join(pod, "ms_digest-samplesheets.all/ms-studies-meta-data.db")) as db:

        db.execute("alter table experiments add column phase integer")

        print("!!!")

        tot_size = 0
        c = 0

        bel_mgf = os.path.join(pid, "belu-mgf-2.txt")
        bel_rep_1 = os.path.join(pid, "belu-reports-phase1.txt")
        with open(bel_mgf, "w") as be:

            for e_id, dataset_path, dataset_identifier, experiment_name, species_sn in db.execute(
                """select e.id, e.dataset_path, dataset_identifier, experiment_name, species_sn 
                from experiments e
                join studies s on s.id = e.study_id
                """
            ):
                c += 1

                tk_0 = analysis_task_key_func(dataset_identifier, experiment_name, species_sn)

                if tk_0 in phase1_keys:
                    db.execute("update experiments set phase = 1 where id = ?", (e_id,))


                mgf_file = os.path.join(os.environ["MS_MGF_DIR"], dataset_path)
                file_stats = os.stat(mgf_file)

                be.write(f"{dataset_path}\n")

                tot_size += file_stats.st_size

        db.commit()

        tot_gb = tot_size / (1024 ** 3)
        print(f'Tot {tot_gb}')

        mgf_local = "/nfs3_ib/ip32-ib/home/xroucou_group/no_backup/public_data/"
        cmd2 = f"rsync --progress -az --partial --files-from={bel_mgf} {mgf_local} " + \
            f" maxl@beluga.computecanada.ca:/scratch/maxl/mgfs"
        print(cmd2)


# rsync \
# --list-only --progress -az --partial \
# --exclude=ms_an* --exclude=ms_create* --exclude=*/scratch --exclude=__pycache__ \
# ms/  maxl@beluga.computecanada.ca:/scratch/maxl/ms-0


if __name__ == '__main__':
    #task_to_archive = "/home/maxl/menage/menage-03-30-11-00-AM-0"
    #pid = "/scratch/maxl/ms"
    #p = ["*_Extended_PSM_Annotation_Report.txt", "*.zip", "compomics", "java_user_home"]
    #menage(pid, exclusion_glob_patterns=p, task_key_filter=filter_failed_4)

    #status_ms("j11745")
    #prepare_relaunch_failed()
    #flip_good_crash()
    #relaunch_3()
    #paneton_vers_beluga_ms("j11745")
    total_mgf()
    #prep_phase1_reports()
