import itertools
import json
from altorf import open_db_session_and_connection
#from altorf.bed_generation.bed_utils import start_end_from_segments_zero_based
from altorf.utils import argzez



# dump all TTs if True, else, only the longest TT for each T
TT_CENTRIC = False

def end_fix_bad_db_convention(end):
    return end + 1

def start_end_from_segments_zero_based(strand, segments):

    if strand == 1:
        return segments[0][0],  end_fix_bad_db_convention(segments[-1][1])
    else:
        return segments[-1][0], end_fix_bad_db_convention(segments[ 0][1])


"""
  ftp://ftp.ensembl.org/pub/release-91/gtf/homo_sapiens/README
  ftp://ftp.ensembl.org/pub/release-83/gtf/homo_sapiens/Homo_sapiens.GRCh38.83.gtf.gz
  http://software.broadinstitute.org/software/igv/?q=book/export/html/16
  http://mblab.wustl.edu/GTF22.html
"""

"""
 intput start, end is zero based coords, format is one based
"""
def format_row(seqname, feature, start, end, score, strand, frame, attribs):
    return [
        seqname,
        "openprot",
        feature,
        start+1, # one based
        end,
        score,
        "+" if strand == 1 else "-",
        frame,
        " ".join([
            '{0} "{1}";'.format(k, v) for k,v in attribs
        ])
    ]


MAIN_FEATURES = set(["transcript", "CDS", "exon","stop_codon","start_codon"])

# def transcript_group_ordering(row):
#     feature = row[2]
#     k1 = 0 if feature in MAIN_FEATURES else 10
#
#     strand = row[6]
#
#     start = row[3]
#
#     if strand == "-":
#         start = -start
#
#     return (k1, start)


def is_ensembl(annotation_source_id):
    return annotation_source_id == 3

# def is_refseq(annotation_source_id):
#     return annotation_source_id == 1

def get_main_tt_row(rows, main_t):

    def priority_key(row):

        # prefer TTs of same T annotation:
        k1 = 0 if row.annotation_id == main_t.annotation_id else 10

        # then prefer longer TTs
        aa_length = 0
        for s in row.tt_segments:
            aa_length += s[1] - s[0]

        return (k1, -aa_length)

    # if len(rows) > 1:
    #     print(f"test!")

    m = sorted(rows, key=priority_key)

    return m[0]

def get_main_transcript_row(rows):

    def priority_key(row):
        #Ensembl > Refseq
        return 0 if is_ensembl(row.annotation_source_id) else 10

    m = sorted(rows, key=priority_key)

    return m[0]

# def gene_min_max(transcript_rows):
#     def all_segs():
#         for row in transcript_rows:
#             for seg in row.t_segments:
#                 yield seg
#     segs = list(all_segs())
#     starts = [s[0] for s in segs]
#     ends = [s[1] for s in segs]
#     return min(starts), max(ends)

def dna_seq(main_t, segments, session):


    #unfixed_segments = [[seg[0], seg[1]-1] for seg in segments]

    segs = json.dumps(segments)

    (aa_seq,) = session.execute(
        "select altorf_dna_seqence((:sequencesPath)::text, (:contigAccession)::text, (:strand)::int, (:segments)::json, FALSE)",
        {
        "sequencesPath": main_t.sequences_path,
        "contigAccession": main_t.contig_accession,
        "strand": main_t.strand,
        "segments": segs,
    }).fetchone()

    return aa_seq

def produce_gtf_rows(transcript_rows, session):

    transcript_rows = list(transcript_rows)

    main_t = get_main_transcript_row(transcript_rows)

    fake_or_real_transcript_id = main_t.transcript_id

    if TT_CENTRIC:
        fake_or_real_transcript_id = "{0}_{1}".format(main_t.transcript_id, main_t.transcript_translation_id)

    t_start, t_end = start_end_from_segments_zero_based(main_t.strand, main_t.t_segments)

    def frame_attribs():
        return [
            ["gene_id", main_t.gene_id],
            ["transcript_id", fake_or_real_transcript_id]
        ]

    yield format_row(
        main_t.contig_accession,
        "transcript",
        t_start,
        t_end, # db correction ALREADY DONE
        ".",#score
        main_t.strand,
        ".",
        frame_attribs()
    )

    for seg in main_t.t_segments:
         yield format_row(
            main_t.contig_accession,
            "exon",
            seg[0],
            seg[1]+1, # db correction
            ".",#score
            main_t.strand,
            ".",
            frame_attribs()
        )

    def filter_out_flipped(row):
        if row.transcript_translation_id is None:
            return False

        fi = row.flip_instruction

        if fi is not None and 'becomeRef' in fi:
            return False

        return True

    transcript_rows_no_fliped_ref = [
        row for row in transcript_rows if filter_out_flipped(row)
    ]
    # transcript_rows_no_fliped_ref = list(filter(filter_out_flipped, transcript_rows))

    if len(transcript_rows_no_fliped_ref) == 0:
        return


    main_tt = get_main_tt_row(transcript_rows_no_fliped_ref, main_t)

    def protein_attributes():
        return [
            ["gene_id", main_t.gene_id],
            ["transcript_id", fake_or_real_transcript_id],
            ["protein_id", main_t.transcript_translation_accession]
        ]

    start_codon_segments, stop_codon_segments = cds_split_peek(main_t.strand, main_tt.tt_segments)

    stop_codon_dna = dna_seq(main_t, stop_codon_segments, session)

    omit_stop_codon = stop_codon_dna not in ['TAA', 'TAG', 'TGA']

    __cds_split = cds_split(main_t.strand, main_tt.tt_segments, True, omit_stop_codon)

    for type, seg in __cds_split:

        start, end = seg

        yield format_row(
            main_t.contig_accession,
            type,
            start,
            end,
            ".",#score
            main_t.strand,
            main_tt.frame,
            protein_attributes()
        )

    """
    if not omit_stop_codon:
        for seg in stop_codon_segments:
            start, end = seg
            yield format_row(
                main_t.contig_accession,
                "stop_codon",
                start,
                end,
                ".",#score
                main_t.strand,
                main_tt.frame,
                protein_attributes()
            )
    """

    if main_t.prot_starts_with_m:
        for seg in start_codon_segments:
            start, end = seg
            yield format_row(
                main_t.contig_accession,
                "start_codon",
                start,
                end,
                ".",#score
                main_t.strand,
                main_tt.frame,
                protein_attributes()
            )


def produce_transcript_row_groups(session, annotation_id, extra_filter, limit):

    q = """
        SELECT
            t.coord_hash,
            t.contig_accession,
            t.accession,
            t.strand,
            t.gene_id,
            t.annotation_id,
            t.segments as t_segments,
            t.transcript_id,
            a.sequences_path as sequences_path,
            tt.segments tt_segments,
            tt.frame,
            tt.transcript_translation_id,
            tt.accession transcript_translation_accession,
            tt.annotation_source_id,
            tt.flip_instruction,
            ps.sequence like 'M%' as prot_starts_with_m
        from transcript t
            left outer join transcript_translation tt
            on tt.transcript_id = t.transcript_id and
               {2}
               tt.annotation_id = :annotation_id
            join assembly a on a.assembly_id=t.assembly_id
            left outer join protein_seq ps on ps.protein_seq_id = tt.protein_seq_id
        WHERE t.annotation_id = :annotation_id
        {0}
        ORDER BY t.coord_hash, t.transcript_id, tt.transcript_translation_id
        {1}
    """.format(
        "" if extra_filter is None else extra_filter,
        "" if limit is None else "limit {0}".format(limit),
        "tt.type = 'reference' and tt.flip_instruction is null and" if not TT_CENTRIC else ""
    )

    query_args = {"annotation_id": annotation_id}

    print("retrieving transcripts and transcript_translations for {0}".format(annotation_id))
    def rows():
        for row in session.execute(q, query_args):
            yield row

    if TT_CENTRIC:
        for row in rows():
            if row.transcript_translation_id is not None:
                yield list(produce_gtf_rows([row], session))
    else:
        for _, transcript_rows in itertools.groupby(rows(),lambda row: row.coord_hash):

            l = list(produce_gtf_rows(transcript_rows, session))
            #l = sorted(l, key=transcript_group_ordering)
            yield l


# def assembly_species_name(session, openprot_release_id, annotation_id):
#
#     (sir,) = session.execute(
#         "select altorf_init(); select altorf_speciesAssembliesAndAnnotationsInRelease(:releaseId)",
#         {"releaseId":openprot_release_id}
#     ).fetchone()
#
#     def get_sepecies_and_annotation_info():
#         for species_info in sir:
#             for ass in species_info["assemblies"]:
#                 for a in ass["annotations"]:
#                     if a["annotation_id"] == annotation_id:
#                         return species_info, a
#
#     species, annotation = get_sepecies_and_annotation_info()
#
#     scientific_name_slug = slugify(species["scientific_name"]).lower()
#
#     file_name = "{0}-{1}-{2}-{3}.gtf".format(
#         "%05d" % species["species_id"],
#         "%05d" % annotation_id,
#         scientific_name_slug,
#         annotation["annotationSourceName"].lower()
#     )
#
#     return file_name


def generate_gtf(annotation_id, output_file, extra_filter=None, limit=None, verbose=False):

    session, _, _ = open_db_session_and_connection()

    print("will generate {0}".format(output_file))

    with open(output_file, 'w') as out_f:

        for t_rows in produce_transcript_row_groups(session, annotation_id, extra_filter, limit):

            for gtf_row in t_rows:
                r = "\t".join(map(str,gtf_row))

                if verbose:
                    print(r)
                out_f.write(r)
                out_f.write("\n")

    session.close()

    print("{0} completed".format(output_file))



# def gen_species(annotation_id, output_dir, extra_filter, limit, verbose):
#
#     def tr(annotation_id, output_dir, extra_filter, limit, verbose):
#         return Thread(target=lambda : go(annotation_id, output_dir, extra_filter, limit, verbose))
#
#     def gen_threads():
#         yield tr(annotation_id, output_dir, extra_filter, limit, verbose)
#
#
#     threads = list([t for t in gen_threads()])
#
#     for t in threads:
#         t.start()
#
#     for t in threads:
#         t.join()
#
#     print("All threads completed")

# def parse_attribs(attrib_string):
#
#     def parse_kv(kv):
#         a = kv.split(" ", 2)
#         if len(a) < 2:
#             return None
#
#         return a[-2], a[-1].replace('"','')
#
#     atts = [
#         parse_kv(kv)
#         for kv in attrib_string.split(';')
#     ]
#
#     atts = filter(lambda e: e is not None, atts)
#
#     return atts

# def validate_with_ensembl_gft(annotation_id_human, openprot_release_id):
#
#     session, _, _ = open_db_session_and_connection()
#
#     def get_rows_for_transcript(transcript_accession):
#         rows = list(
#             produce_transcript_row_groups(
#                 session,
#                 12,
#                 openprot_release_id,
#                 "and t.accession = '{0}'  and t.annotation_id = {1} ".format(transcript_accession, annotation_id_human),
#                 None
#             )
#         )
#
#         return rows[0]
#
#     FEATURES_FOR_COMPARISON = set(["transcript", "CDS", "exon","stop_codon","start_codon"])
#
#     def compare(reference_rows, openprot_rows):
#
#         def row_key(row):
#             #return (r[2], r[3], r[4], r[6])
#             return "{0}:{1}:{2}:{3}".format(r[2], r[3], r[4], r[6])
#
#         ref_rows_4_comp = dict([
#             (row_key(r), r) for r in reference_rows if r[2] in FEATURES_FOR_COMPARISON
#         ])
#
#         openprot_rows_4_comp = dict([
#             (row_key(r), r) for r in openprot_rows if r[2] in FEATURES_FOR_COMPARISON
#         ])
#
#         #s1 = set(openprot_rows_4_comp)
#         #s2 = set(ref_rows_4_comp)
#         #s3 = set(openprot_rows_4_comp) - set(ref_rows_4_comp)
#
#         only_in_openprot = [
#             openprot_rows_4_comp[k] for k in set(openprot_rows_4_comp) - set(ref_rows_4_comp)
#         ]
#
#         only_in_ensembl = [
#             ref_rows_4_comp[k] for k in set(ref_rows_4_comp) - set(openprot_rows_4_comp)
#         ]
#
#         if len(only_in_openprot) > 0 or len(only_in_ensembl):
#             return True, only_in_openprot, only_in_ensembl
#
#         return False, None, None
#
#     with open("/vagrant/tmp/Homo_sapiens.GRCh38.83.gtf") as gft_f:
#         tsvin = csv.reader(gft_f, delimiter='\t')
#
#         def parsed_rows():
#
#             line_number = 0
#
#             for row in tsvin:
#
#                 line_number += 1
#
#                 if row[0].startswith("#"):
#                     continue
#
#                 atts = dict(parse_attribs(row[8]))
#
#                 transcript_accession = atts.get("transcript_id")
#
#                 #if transcript_accession != 'ENST00000620552':
#                 #    continue
#
#                 if transcript_accession is None:
#                     continue
#
#                 yield {
#                     "transcript_id": transcript_accession,
#                     "row": row,
#                     "line": line_number
#                 }
#
#
#         c = 0.0
#         diff_count = 0.0
#
#         for transcript_id, parsed_transcript_rows in itertools.groupby(parsed_rows(),lambda row: row["transcript_id"]):
#
#             pr = get_rows_for_transcript(transcript_id)
#
#             parsed_transcript_rows = list(parsed_transcript_rows)
#
#             starting_line_of_group = parsed_transcript_rows[0]["line"]
#
#             parsed_transcript_rows = [
#                 r["row"] for r in parsed_transcript_rows
#             ]
#
#             has_diff, only_in_openprot, only_in_ensembl = compare(parsed_transcript_rows, pr)
#
#             def print_line(l):
#                 print("\t".join(map(str, l)))
#
#             if has_diff:
#                 diff_count += 1
#                 print("Warning diff: {0}th comparison, error %: {1}".format(int(c), (100*diff_count/c)))
#                 print("lines only_in_openprot:")
#                 for l in only_in_openprot:
#                     print_line(l)
#
#                 if len(only_in_ensembl) > 0:
#                     print("lines only_in_ensembl:")
#                     for l in only_in_ensembl:
#                         print_line(l)
#
#             c += 1
#
#             if c % 100 == 0:
#                 print("{0} compared".format(c))



def cds_split(strand, segs, omit_start_codon, omit_stop_codon):


    def split_stop_codon(segs):
        n = 3

        for seg_type, seg in reversed(segs):
            s0, s1 = seg

            if omit_stop_codon or n == 0:
                yield seg_type,  [s0, s1]
                continue

            len_seg = s1 - s0

            if len_seg > n:

                if strand == 1:
                    yield 'stop_codon', [s1-n, s1]
                    yield seg_type,  [s0, s1-n]
                else:
                    yield 'stop_codon', [s0, s0+n]
                    yield seg_type,  [s0+n, s1]

                n = 0
                continue

            yield 'stop_codon', [s0, s1]

            n -= len_seg


    def split_start_codon(segs):
        n = 3

        for seg_type, seg in segs:
            s0, s1 = seg

            if omit_start_codon or  n == 0:
                yield seg_type, [s0, s1]
                continue

            len_seg = s1 - s0

            if len_seg > n:

                if strand == 1:
                    yield 'start_codon', [s0, s0+n]
                    yield seg_type, [s0+n, s1]
                else:
                    yield 'start_codon', [s1-n, s1]
                    yield seg_type, [s0, s1-n]

                n = 0
                continue

            yield 'start_codon', [s0, s1]

            n -= len_seg

    segs = [('CDS', [seg[0], seg[1]+1]) for seg in segs]

    #s1 = list(reversed(list(split_stop_codon(segs))))
    #s2 = list(split_start_codon(s1))
    #s3 = list(split_start_codon(reversed(list(split_stop_codon(segs)))))

    return list(split_start_codon(reversed(list(split_stop_codon(segs)))))


def cds_split_peek(strand, segments):

    #segs = cds_split(strand, segments, False, False)

    start_codon = [seg for type, seg in cds_split(strand, segments, False, True) if type == "start_codon"]

    #z = cds_split(strand, segments, True, False)

    stop_codon  = [seg for type, seg in cds_split(strand, segments, True, False) if type == "stop_codon"]

    return start_codon, stop_codon

# def test_cds_split():
#
#     test_strand_pos = [
#         [[96240215,96240687],[96241876,96241876]],
#         [[219389038,219389047],[219400322,219400403],[219401989,219401989]],
#         [[35737198,35737361],[35738213,35738317],[35739316,35739316]],
#         [[35312986,35313083],[35318018,35318018]],
#         [[7571485,7571583],[7571841,7571843]],
#         [[129507733,129507761],[129512311,129512411],[129514388,129514389]]
#     ]
#
#     test_strand_neg = [
#         [[1267861,1267991],[1266289,1266289]]
#     ]
#
#     for segs in test_strand_neg:
#         res = cds_split(-1, segs)
#         for t, seg in res:
#             print("{0}\t{1}\t{2}".format(t,seg[0]+1,seg[1]))




# def align(pos, length, strand, segments):
#     return


if __name__ == '__main__':

    #test_cds_split()
    #exit(0)

    named_args = argzez(1)

    # assembly_id = named_args("assembly_id", transform=int)
    # openprot_release_id = named_args("openprot_release_id", transform=int)
    single_annotation_id = named_args("single_annotation_id", transform=int)
    out_dir = named_args("out_dir")
    limit = named_args("limit", transform=int)
    single_transcript = named_args("single_transcript")

    extra_filter = None

    verbose = False

    """
    single_transcript = 'ENST00000450390'
    single_transcript = 'ENST00000378206'
    single_transcript = 'ENST00000341385'
    single_transcript = 'ENST00000377999'
    single_transcript = 'ENST00000472264'
    out_dir ="/vagrant/tmp"
    """

    extra_filter = ""

    if out_dir is None:
        raise Exception("out_dir arg is mandatory")

    if single_transcript is not None:
        extra_filter += "and t.accession = '{0}'".format(single_transcript)

    # if single_annotation_id is not None:
    #     extra_filter += "and t.annotation_id = '{0}'".format(single_annotation_id)

    generate_gtf(single_annotation_id, out_dir, extra_filter, limit, verbose)
