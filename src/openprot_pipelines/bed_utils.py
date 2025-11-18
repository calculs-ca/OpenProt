import os



def start_end_from_segments_zero_based(strand, segments):



    if strand == 1:
        return segments[0][0],  end_fix_bad_db_convention(segments[-1][1])
    else:
        return segments[-1][0], end_fix_bad_db_convention(segments[ 0][1])


# end+1 est une correction, la bd est en "zero-based end-1"
def end_fix_bad_db_convention(end):
    return end + 1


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

