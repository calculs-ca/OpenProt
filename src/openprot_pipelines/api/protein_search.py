import textwrap
from itertools import groupby

from openprot_pipelines.utils import batch_iterator


class ProtSearchQueryGenerator:

    accession_query = "accession_query"
    prot_type = "prot_type"
    experimental_evidence = "experimental_evidence"
    with_domains = "with_domains"
    annotation_sources = "annotation_sources"

    def __init__(
        self,
        accession_query=None,
        prot_type=None,
        experimental_evidence=None,
        with_domains=None,
        annotation_sources=None,
        is_debug=None
    ):
        self.limit = 2175
        self.prot_type = prot_type
        self.accession_query = accession_query
        self.experimental_evidence = experimental_evidence
        self.with_domains = with_domains
        self.annotation_sources = annotation_sources
        self.is_debug = is_debug

    @staticmethod
    def execute(databases, species_sn: str, path_encoded_query: str, is_debug=False):

        def create_from_encoded_path(path_encoded_query):

            def decode_query_arg_key_and_value():
                for query_arg_key, value in batch_iterator(path_encoded_query.split("/"), 2):
                    if query_arg_key == "a":
                        yield ProtSearchQueryGenerator.accession_query, value.upper()
                    elif query_arg_key == "t":
                        yield ProtSearchQueryGenerator.prot_type, int(value)
                    elif query_arg_key == "e":
                        yield ProtSearchQueryGenerator.experimental_evidence, int(value)
                    elif query_arg_key == "s":
                        yield ProtSearchQueryGenerator.annotation_sources, value
                    elif query_arg_key == "d":
                        yield ProtSearchQueryGenerator.with_domains, True
                    else:
                        raise Exception(f"unknown query arg key: '{query_arg_key}'")

            query_args = dict(decode_query_arg_key_and_value())

            if is_debug:
                query_args["is_debug"] = True

            return ProtSearchQueryGenerator(**query_args)

        with databases.search_db(species_sn) as db:
            q = create_from_encoded_path(path_encoded_query)
            if q.accession_query is not None:
                return q._search_by_accession(db)

    def _search_by_accession(self, db):

        conds, args = self._gen_where_conditions([
            ("s.searchable_accessions like ?", f"%{self.accession_query}%")
        ])

        q = f"""
            select                    
                p.protein_seq_id,          
                p.tt_type,
                p.evidence_category,
                p.ms_score,
                p.rs_score,
                p.domains_detected_count,
                p.protein_length,
                p.annotation_sources,
                p.combined_evidence_score,
                s.searchable_accessions
            from fts_protein_search s
            join protein_search p
                on p.protein_seq_id = s.protein_seq_id
            where
                {conds}                
            order by combined_evidence_score desc
            limit {self.limit}
        """

        if self.is_debug:
            for v in args:
                q = q.replace("?", str(v), 1)

            return f"{db.debug_info()}\n\n{textwrap.dedent(q)}"
        else:
            return self._build_result_set(db.execute(q, args))

    def _gen_where_conditions(self, other_conditions=[]):

        def gen_filters():
            yield from other_conditions

            if self.prot_type is not None:
                yield "p.tt_type = ?", self.prot_type
            elif self.annotation_sources == "a":
                pass
            elif self.annotation_sources == "e":
                yield "p.annotation_sources in ('e', ?)", "a"
            elif self.annotation_sources == "r":
                yield "p.annotation_sources in ('r', ?)", "a"
            if self.experimental_evidence is not None:
                if self.experimental_evidence == 3:
                    yield "p.evidence_category = ?", 3
                elif self.experimental_evidence == 2:
                    yield "p.evidence_category in (2, ?)", 3
                elif self.experimental_evidence == 1:
                    yield "p.evidence_category in (1, ?)", 3
                else:
                    raise Exception(f"unknown evidence_category: {self.experimental_evidence}")
            if self.with_domains is not None:
                yield f"p.domains_detected_count > ?", 0

        f0 = list(gen_filters())

        if len(f0) == 0:
            return "", None
        else:
            conds = " and ".join([t0 for t0, _ in f0])
            args = tuple([t1 for _, t1 in f0])
            return conds, args

    def _search_without_accession(self, db):

        conds, args = self._gen_where_conditions()

        if conds == "":
            where_clause = ""
        else:
            where_clause = f"where {conds}"

        q = f"""
            select                    
                p.protein_seq_id,
                p.transcript_translation_id,                    
                p.transcript_id,
                p.gene_id,                
                p.tt_type,
                p.evidence_category,
                p.ms_score,
                p.rs_score,
                p.domains_detected_count,
                s.searchable_accessions                
            from protein_search p                                                 
            {where_clause}
            order by protein_seq_id
            limit {self.limit}
        """

        return self._build_result_set(db.execute(q, args))

    def _build_result_set(self, row_iterator):
        def gen():
            for row in row_iterator:
                yield dict(row)

        return list(gen())
