import os
from threading import Thread
import time
import sys
import traceback
from openprot_pipelines.pg_utils import AltorfDbConnection
import json
from altorf.utils import argzez




def _launch_workers(func_name, func_args, n_workers, batch_size, isolation_level=None):

    n_workers_override = os.environ.get("OPENPROT_DB_WORKERS")

    if n_workers_override is not None:
        print(f"OPENPROT_DB_WORKERS={n_workers_override}")
        n_workers = int(n_workers_override)

    print(f"will run {n_workers} db workers")

    worker_failed = [False]
    error_msg = []

    def work(func_name, func_args, worker_id, n_workers, batch_size):

        print(f"Worker {worker_id} started, args: {func_name}, {func_args}")

        with AltorfDbConnection(isolation_level) as connection:
            connection.execute("select altorf_init()")
            while True:
                try:
                    if worker_failed[0]:
                        print("A worker failed, will halt worker {0}".format(worker_id))
                        break

                    proc_start = time.time()

                    q = "select r from {0}('{1}'::json,'{2}'::json) r".format(
                        func_name,
                        func_args,
                        '{{"workerId":{0}, "nWorkers":{1}, "batchSize":{2}}}'.format(worker_id, n_workers, batch_size)
                    )

                    # {"count":1,"newTTount":7,"newProtCount":0,"lastTTId":109347871, "errorMsg": null}

                    res = connection.execute(q).fetchall()[0].r

                    rows_processed = res["count"]

                    caught_error_msg = res.get("errorMsg")

                    if caught_error_msg is not None:
                        worker_failed[0] = True
                        error_msg.append(caught_error_msg)

                    connection.commit()

                    proc_end = time.time()

                    dur = float(proc_end - proc_start)

                    print("  worker {0} took {1} s, processed {2} per second of {3}. RES: {4}".format(
                        worker_id,
                        round(dur, 2),
                        round(rows_processed / dur),
                        func_name,
                        res
                    ))

                    if rows_processed == 0:
                        print("Worker {0} has completed.".format(worker_id))
                        break

                except Exception as ex:
                    worker_failed[0] = True
                    error_msg.append(traceback.format_exc())
                    traceback.print_exc(file=sys.stdout)
                    raise ex

    proc_start_global = time.time()

    threads = list(map(
        lambda worker_id: Thread(target=lambda: work(func_name, func_args, worker_id, n_workers, batch_size)),
        [i for i in range(n_workers)]
    ))

    for t in threads:
        t.start()
        time.sleep(1)

    for t in threads:
        t.join()

    proc_end = time.time()

    dur = float(proc_end - proc_start_global)

    if worker_failed[0]:
        raise Exception(
            "Worker failed after {0} minutes {1}".format(
                round(dur / 60, 2),
                error_msg
            )
        )

    print("Complete !")

    print("All completed, {0} workers took {1} minutes.".format(
        n_workers,
        round(dur / 60, 2)
    ))



def update_transcript_frames_with_transeq(annotation_ids, transeq_table, transeq_table_mt, transeq_table_pt, threads):

    if threads is None:
        threads = 4

    func_args = json.dumps({
        "annotationIds": annotation_ids,
        "transeqTable": transeq_table,
        "transeqTableMT": transeq_table_mt,
        "transeqTablePT": transeq_table_pt
    })

    _launch_workers('altorf_updateTranscriptRawFrames', func_args, threads, 2000)


#@cli.command()
#@click.option('--annotation_id', required=True, type=click.INT)
#@click.option('--threads', default=5)
#@click.option('--batch-size', default=2000)
def create_new_transcript_translations(annotation_id, threads, batch_size):

    func_args = json.dumps({"annotationId": annotation_id})

    _launch_workers('altorf_createNewTranscriptTranslations', func_args, threads, batch_size, "READ_UNCOMMITTED")


def update_kosaks(annotation_id, threads):

    if threads is None:
        threads = 4

    func_args = json.dumps({"annotationId": annotation_id})

    _launch_workers('altorf_computeKosaks', func_args, threads, 2000)

def flip_ips_phase_2(species_id,threads):

    if threads is None:
        threads = 6

    func_args = json.dumps({"speciesId": species_id})

    _launch_workers('altorf_flipIPsForSpeciesPhase2', func_args, threads, 2000)


def process_ms_truth_table(threads, batch_size):

    _launch_workers('altorf_processMSTrutnBatchNG', 'null', threads, batch_size)



def _old_main():


    #update_transcript_frames_with_transeq([46], 0, 2)
    create_new_transcript_translations(46)


    named_args = argzez(2)
    thread_count = named_args("threads", transform=int)

    batch_size = named_args("batch_size", transform=int)

    if sys.argv[1] == "updateTranscriptRawFrames":


        annotation_id = named_args("annotation_id", transform=int)
        transeq_table = named_args("transeq_table", transform=int)
        transeq_table_mt = named_args("transeq_table_mt", transform=int)

        update_transcript_frames_with_transeq([annotation_id], transeq_table, transeq_table_mt, thread_count)

    elif sys.argv[1] == "createNewTranscriptTranslations":

        annotation_id = named_args("annotation_id", transform=int)

        raise Exception("obsolete call: create_new_transcript_translations(annotation_id, thread_count)")

    elif sys.argv[1] == "computeKosaks":

        annotation_id = named_args("annotation_id", transform=int)

        update_kosaks(annotation_id, thread_count)

    elif sys.argv[1] == "flipIPsForSpeciesPhase2":

        species_id = named_args("species_id", transform=int)

        flip_ips_phase_2(species_id, thread_count)

    elif sys.argv[1] == "process_ms_truth":

        if batch_size is None:
            batch_size = 200

        process_ms_truth_table(thread_count, batch_size)

    else:
        raise Exception("Unknown command {0}".format(sys.argv[1]))


#if __name__ == '__main__':
#    cli()
