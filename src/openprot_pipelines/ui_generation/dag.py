import os

from openprot_pipelines import OpenProtPipelineConf
from openprot_pipelines.ui_generation import funcs


def gen_dag(dsl, g_t_tt_db_by_sn):

    pipeline_conf = OpenProtPipelineConf(dsl.pipeline_instance.pipeline_instance_dir)

    pipelines_base_dir = os.path.dirname(dsl.pipeline_instance.pipeline_instance_dir)
    rs = os.path.join(pipelines_base_dir, "rs")
    ms = os.path.join(pipelines_base_dir, "ms")
    dp = os.path.join(pipelines_base_dir, "dp")
    pg = os.path.join(pipelines_base_dir, "pg")

    #print(f"--->{g_t_tt_db_by_sn.keys()}")

    for sn in pipeline_conf.all_species_sns():
        yield dsl.task(
            key=f"ui_gen-search-db.{sn}"
        ).consumes(
            #g_t_tt_db=dsl.file(g_t_tt_db_by_sn[sn]),
            g_t_tt_db=dsl.file(f"{pg}/output/pg_gen-g-t-tt-db.{sn}/genes-transcripts-transcript-translations-{sn}.db"),
            ms_results_db=dsl.file(f"{ms}/output/ms_results-db.{sn}/ms-results-{sn}.db"),
            rs_results_db=dsl.file(f"{rs}/output/rs_price_results.{sn}/rs-results.sqlite"),
            all_prots_db=dsl.file(f"{pg}/output/pg_gen-protein-seq-db.all/protein-sequences.db"),
            domains_db=dsl.file(f"{dp}/output/dp_digest.all/domains.db"),
            mc_db=dsl.file(f"{ms}/output/multicoding-db.{sn}/multicoding-{sn}.db")
        ).produces(
            search_db=dsl.file(f"search-{sn}.db")
        ).calls(
            funcs.gen_search_db
        )()

    for _ in dsl.wait_for_matching_tasks("ui_gen-search-db.*"):

        yield dsl.task(
            key="ui_search.all"
        ).produces(
            search_all_db=dsl.file(f"search-all.db")
        ).calls(
            funcs.gen_search_all_db
        )()
