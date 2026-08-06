import re

# MSFragger reads MGF files with its own parser: edu.umich.andykong.msfragger.n$1.run()
# (verified against MSFragger-4.2.jar). It only recognizes the TITLE=, CHARGE=, PEPMASS=
# and RTINSECONDS= header keys, SCANS= is never read, so the scan number can only come
# from the title, which must be in one of these two forms:
#
#   1. Bruker style: starts with "Cmpd", scan is taken from  Cmpd[ \t]+([0-9]+)
#   2. anything else: title.split(".") must yield MORE than 3 fields, and the field at
#      index 2 (the third one) must parse as an int, that is the scan number.
#      In practice: <run>.<scan>.<scan>.<charge>, with no dot in <run>.
#
# Any other title makes MSFragger throw
#   RuntimeException: Could not parse the MGF title: <title>
# and skip the whole file with "Failed in checking <file>. Will ignore it."

CMPD_SCAN_RE = re.compile(r"Cmpd[ \t]+([0-9]+)")

# the first TITLE= sits in the first few lines, but an mgf can start with file level headers
# (COM=, SEARCH=, CHARGE=, ...), so give it some room, then give up rather than read a whole
# multi GB file
FIRST_TITLE_SEARCH_LIMIT = 1024 * 1024

READ_CHUNK_SIZE = 64 * 1024

# stands in for the title of a file that has no TITLE= line at all
NO_TITLE_FOUND = "<no TITLE= line>"


def msfragger_scan_from_title(title):
    """
    Return the scan number MSFragger would read from an MGF title,
    or None if MSFragger would fail to parse it.
    """
    title = title.strip()

    if title.startswith("Cmpd"):
        match = CMPD_SCAN_RE.search(title)
        if match is None:
            return None
        return int(match.group(1))

    fields = title.split(".")

    if len(fields) <= 3:
        return None

    try:
        return int(fields[2])
    except ValueError:
        return None


def first_title(mgf_file):
    """
    Return the value of the first TITLE= line of mgf_file, or None if there is none in the
    first FIRST_TITLE_SEARCH_LIMIT bytes.

    Reads only the head of the file, mgf files are big and a survey inspects many of them.
    """

    buffer = b""
    search_from = 0

    with open(mgf_file, "rb") as f:
        while True:
            while True:
                start = buffer.find(b"TITLE=", search_from)
                if start == -1:
                    # keep the tail, a TITLE= can straddle two chunks
                    search_from = max(0, len(buffer) - len(b"TITLE="))
                    break
                if start == 0 or buffer[start - 1] in (0x0A, 0x0D):
                    end = buffer.find(b"\n", start)
                    if end != -1:
                        title = buffer[start + len(b"TITLE="):end]
                        return title.decode("utf-8", errors="replace").strip()
                    # the line is not complete yet, read more
                    search_from = start
                    break
                # TITLE= not at the start of a line, keep looking
                search_from = start + 1

            if len(buffer) >= FIRST_TITLE_SEARCH_LIMIT:
                return None

            chunk = f.read(READ_CHUNK_SIZE)
            if not chunk:
                return None

            buffer += chunk


def first_bad_title_if_incorrect(mgf_file):
    """
    Return None if MSFragger can parse the first title of mgf_file, otherwise return that
    title, ie the one to work out the reconstruction rule from.

    A file with no TITLE= line at all yields NO_TITLE_FOUND: MSFragger treats a missing title
    as the empty string, and rejects it the same way, but there is no title to report.

    Meant for surveying many files: it assumes every title in a file was written by the same
    converter, so the first one is representative of the whole file. Use
    extract_title_reconstruction_info_if_invalid for a verdict on every spectrum.
    """

    title = first_title(mgf_file)

    if title is None:
        return NO_TITLE_FOUND

    if msfragger_scan_from_title(title) is None:
        return title

    return None


def extract_title_reconstruction_info_if_invalid(mgf_file, print_func=print):
    """
    Return None if every spectrum in mgf_file has a title MSFragger can parse.

    Otherwise return the line number (1 based) of the first TITLE= line MSFragger would
    reject, ie the line to replace with a reconstructed title. Also reports it with print_func.

    Raises ValueError for files that no title replacement can repair: a spectrum without a
    TITLE= line, or a file without spectra.
    """

    spectrum_count = 0
    title = None

    with open(mgf_file, encoding="utf-8", errors="replace") as f:
        for line_number, line in enumerate(f, start=1):
            line = line.strip()

            if line.startswith("BEGIN IONS"):
                spectrum_count += 1
                title = None
            elif line.startswith("TITLE="):
                title = line[len("TITLE="):].strip()
                if msfragger_scan_from_title(title) is None:
                    print_func(
                        f"{mgf_file}:{line_number} MSFragger can't parse the MGF title: {title}"
                    )
                    return line_number
            elif line.startswith("END IONS"):
                if title is None:
                    raise ValueError(
                        f"{mgf_file}:{line_number} spectrum has no TITLE= line"
                    )

    if spectrum_count == 0:
        raise ValueError(f"{mgf_file} has no spectrum")

    return None

    return True
