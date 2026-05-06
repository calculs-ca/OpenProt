import os
from pathlib import Path

from openprot_pipelines import OpenProtPipelineConf, OpenProtEnv
from openprot_pipelines.ui_generation import funcs


def gen_dag(dsl):


    pipelines_base_dir = Path(os.path.dirname(dsl.pipeline_instance_dir()))
    rs = pipelines_base_dir.joinpath("rs")
    ms = pipelines_base_dir.joinpath("ms")
    dp = pipelines_base_dir.joinpath("dp")
    pg = pipelines_base_dir.joinpath("pg")

    for sn, s in OpenProtEnv.resolved_species_tree().items():
        yield dsl.task(
            key=f"ui_gen-search-db.{sn}"
        ).inputs(
            g_t_tt_db=dsl.file(f"{pg}/output/pg_gen-g-t-tt-db.{sn}/genes-transcripts-transcript-translations-{sn}.db"),
            ms_results_db=dsl.file(f"{ms}/output/ms_results-db.{sn}/ms-results-{sn}.db"),
            rs_results_db=dsl.file(f"{rs}/output/rs_price_results.{sn}/rs-results.sqlite"),
            all_prots_db=dsl.file(f"{pg}/output/pg_gen-protein-seq-db.all/protein-sequences.db"),
            domains_db=dsl.file(f"{dp}/output/dp_digest.all/domains.db")
        ).outputs(
            search_db=dsl.file(f"search-{sn}.db")
        ).calls(
            funcs.gen_search_db
        )()

    for _ in dsl.query_all_or_nothing("ui_gen-search-db.*"):

        yield dsl.task(
            key="ui_search.all"
        ).produces(
            search_all_db=dsl.file(f"search-all.db")
        ).calls(
            funcs.gen_search_all_db
        )()
