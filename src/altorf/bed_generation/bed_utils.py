import os



def generate_color_range(begin_color, end_color, steps):
    from colour import Color

    def gen():
        colors = list(Color(begin_color).range_to(Color(end_color),5))
        for c in colors:
            r,g,b = c.rgb
            yield ",".join(map(lambda x: str(int(round(x*255,0))),  [r,g,b]))

    return list(gen())



def color_for_score(score, cryptic_or_reference):
    PSM_SCORE_COLOR_RANGES = {
        "cryptic": generate_color_range("pink", "red", 5),
        "reference": generate_color_range("yellow", "green", 5),
        "isoform": generate_color_range("yellow", "orange", 5)
    }

    return PSM_SCORE_COLOR_RANGES[cryptic_or_reference][4]



def generate_bigbed_file(file_name, sequence_dir=None):

    if sequence_dir is None:
        sequence_dir = os.path.dirname(file_name)

    chrom_size = os.path.join(sequence_dir, "complete-genome.chrom_size")

    if not os.path.exists(chrom_size):
        raise Exception("file not found {0}".format(chrom_size))

    output = file_name.split("bed")[0] + "bb"

    cmd_to_run = "~/bedToBigBed {0} {1} {2} 2>&1".format(file_name, chrom_size, output)

    print("will run: {0}".format(cmd_to_run))

    os.system(cmd_to_run)

    #os.system("rm {0} {1}".format(no_headers, sorted))


# end+1 est une correction, la bd est en "zero-based end-1"
def end_fix_bad_db_convention(end):
    return end + 1

def start_end_from_segments_zero_based(strand, segments):



    if strand == 1:
        return segments[0][0],  end_fix_bad_db_convention(segments[-1][1])
    else:
        return segments[-1][0], end_fix_bad_db_convention(segments[ 0][1])

def start_end_from_segments_one_based(strand, segments):

    s, e = start_end_from_segments_zero_based(strand, segments)

    return s + 1, e


def invert_if_neg_strand(row, list):
    return reversed(list) if row.strand == -1 else list


def block_starts(row):
    return invert_if_neg_strand(
        row,
        list(map(
            lambda segment: str(segment[0] - row.location_start),
            row.segments
        ))
    )

def block_sizes(row):
    return invert_if_neg_strand(
        row,
        list(map(
            lambda segment: str(end_fix_bad_db_convention(segment[1]) - segment[0]),
            row.segments
        ))
    )


def normalize_chr_ucsc(chrom):

    if chrom in ["M", "MT", "X", "Y"]:
        return "chr{0}".format(chrom)

    if not chrom.startswith("chr") and chrom.isdigit():
        return "chr{0}".format(chrom)

    return chrom

def bed_track_line(row, rgb_func=lambda row:"0,153,0", ucsc_normalize=lambda x:x, accession_text_func=lambda row: row.accession):

    tt_start, tt_end = start_end_from_segments_zero_based(row.strand, row.segments)

    accession_text = accession_text_func(row)

    return "\t".join(map(str, [
            ucsc_normalize(row.contig_accession),# 1. chrom
            tt_start,                            # 2. chromStart
            tt_end,                              # 3. chromEnd
            accession_text,                      # 4. name
            0,                                   # 5. score (between 0 and 1000
            "-" if row.strand < 0 else "+",      # 6. strand
            tt_start,                            # 7. thickStart
            tt_end,                              # 8. thickEnd
            rgb_func(row),                       # 9. itemRgb
            len(row.segments),                   # 10. blockCount
            ",".join(block_sizes(row)),          # 11. blockSizes
            ",".join(block_starts(row))          # 12. blockStarts
    ]))

def bed_track_line2(row, rgb_func=lambda row:"0,153,0"):

    def block_starts(row):
        return map(
            lambda segment: str(segment[0] - row.location_start),
            row.segments
        )


    def block_sizes(row):
        return map(
            lambda segment: str(end_fix_bad_db_convention(segment[1]) - segment[0]),
            row.segments
        )


    return "\t".join(map(str, [
            row.contig_accession,                # 1. chrom
            row.location_start,                  # 2. chromStart
            row.location_end+1,                  # 3. chromEnd
            row.accession,                       # 4. name
            0,                                   # 5. score (between 0 and 1000
            "-" if row.strand < 0 else "+",      # 6. strand
            row.location_start,                  # 7. thickStart
            row.location_end+1,                  # 8. thickEnd
            rgb_func(row),                       # 9. itemRgb
            len(row.segments),                   # 10. blockCount
            ",".join(block_sizes(row)),          # 11. blockSizes
            ",".join(block_starts(row))          # 12. blockStarts
    ]))

