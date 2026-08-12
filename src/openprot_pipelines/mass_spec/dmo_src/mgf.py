import argparse
import os
import re
from pathlib import Path
import shutil
import sys

from openprot_pipelines.utils import TimeLogger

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


def msfragger_scan_from_title(title):
    """
    Return the scan number MSFragger would read from an MGF title,
    or None if MSFragger would fail to parse it.
    """
    title = title.strip()

    if title.startswith("Cmpd"):
        match = re.search(r"Cmpd[ \t]+([0-9]+)", title)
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


def scan_from_nativeid_title(title):
    """
    Return the scan number encoded in a ProteoWizard nativeID title
    ("controllerType=0 controllerNumber=1 scan=5"), or None if there is none.
    """

    match = re.search(r"(?:^|[ \t])scan=([0-9]+)", title)

    return None if match is None else int(match.group(1))


def rewrite_titles_for_ms_fragger(mgf_file, out_file, run_name=None):
    """
    Copy mgf_file to out_file, replacing every TITLE= that MSFragger would reject with
    <run_name>.<scan>.<scan>.<charge>, the shape MSFragger and the TPP tools both read.

    Titles MSFragger already parses are left alone, so this is idempotent and safe to run
    over a tree of mixed provenance. Everything else, peak lines included, is copied
    verbatim: nothing downstream joins on spectrum order, but PeptideShaker does, since it
    resolves a pepXML spectrum_query by its index into the mgf rather than by title.

    run_name is provenance only, no tool joins on it. It defaults to the source file name.

    Returns (spectra_seen, titles_rewritten).
    """

    if run_name is None:
        run_name = Path(mgf_file).stem

    # within a spectrum, every header line precedes the peak list, and a peak line always
    # starts with its m/z, so the first char is enough to tell the header from the peaks
    peak_line_first_chars = "0123456789.-+"

    def first_int(header_line):
        """
        The first integer after the "=" of a header line, ie 4 for "CHARGE=4+", or None.
        """
        if header_line is None:
            return None

        match = re.search(r"[0-9]+", header_line.partition("=")[2])

        return None if match is None else int(match.group())

    def fix_header(header_lines, spectrum_number):
        """
        Replace header_lines' TITLE= line if MSFragger would reject it, in place.
        spectrum_number is the spectrum's 1 based position in the file.
        Returns (title, True if it was rewritten).
        """
        title_index = None
        scans = None
        charge = None

        for i, line in enumerate(header_lines):
            if line.startswith("TITLE="):
                title_index = i
            elif line.startswith("SCANS="):
                scans = line
            elif line.startswith("CHARGE="):
                charge = line

        title = "" if title_index is None else header_lines[title_index][len("TITLE="):].strip()

        if msfragger_scan_from_title(title) is not None:
            return title, False

        # MSFragger never reads SCANS=, but it is the best fallback when the title has no
        # scan of its own. Failing that, the spectrum's own position in the file is as good
        # a scan number as any, and is unique by construction.
        scan = scan_from_nativeid_title(title)

        if scan is None:
            scan = first_int(scans)

        if scan is None:
            scan = spectrum_number

        title = f"{run_name}.{scan}.{scan}.{first_int(charge) or 0}"
        eol = "\r\n" if header_lines and header_lines[0].endswith("\r\n") else "\n"
        line = f"TITLE={title}{eol}"

        if title_index is None:
            header_lines.insert(0, line)
        else:
            header_lines[title_index] = line

        return title, True

    spectra_seen = 0
    titles_rewritten = 0
    seen_titles = set()

    with open(mgf_file, newline="") as f_in, open(out_file, "w", newline="") as f_out:

        # the header lines of the spectrum being read, None while outside a header
        header_lines = None

        for line in f_in:
            if header_lines is None:
                f_out.write(line)
                if line.startswith("BEGIN IONS"):
                    header_lines = []
            elif line[0] in peak_line_first_chars or line.startswith("END IONS"):
                # the header is complete, fix it and hand the rest of the spectrum back
                # to the passthrough branch above
                spectra_seen += 1
                title, was_rewritten = fix_header(header_lines, spectra_seen)

                if title in seen_titles:
                    raise ValueError(
                        f"duplicate spectrum title '{title}' in {mgf_file}, "
                        f"PeptideShaker and MS2Rescore both key spectra by title"
                    )

                seen_titles.add(title)
                titles_rewritten += was_rewritten
                f_out.writelines(header_lines)
                f_out.write(line)
                header_lines = None
            else:
                header_lines.append(line)

        if header_lines is not None:
            raise ValueError(f"truncated last spectrum in {mgf_file}")

    return spectra_seen, titles_rewritten


def first_title(mgf_file, search_limit=1024 * 1024, chunk_size=64 * 1024):
    """
    Return the value of the first TITLE= line of mgf_file, or None if there is none in the
    first search_limit bytes.

    Reads only the head of the file, mgf files are big and a survey inspects many of them.
    The first TITLE= sits in the first few lines, but an mgf can start with file level
    headers (COM=, SEARCH=, CHARGE=, ...), so search_limit gives those room while still
    giving up rather than reading a whole multi GB file that has no title at all.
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

            if len(buffer) >= search_limit:
                return None

            chunk = f.read(chunk_size)
            if not chunk:
                return None

            buffer += chunk


def peek_first_title(mgf_file, no_title_found="<no TITLE= line>"):
    """
    Return None if MSFragger can parse the first title of mgf_file, otherwise return that
    title, ie the one to work out the reconstruction rule from.

    A file with no TITLE= line at all yields no_title_found: MSFragger treats a missing title
    as the empty string, and rejects it the same way, but there is no title to report.

    Meant for surveying many files: it assumes every title in a file was written by the same
    converter, so the first one is representative of the whole file. Use
    rewrite_titles_for_ms_fragger for a verdict on every spectrum.
    """

    title = first_title(mgf_file)

    if title is None:
        return no_title_found

    if msfragger_scan_from_title(title) is None:
        return title

    return None


def check_first_title_is_dependable_indicator(mgf_files):
    
    mgf_files = list(mgf_files)
    n = len(mgf_files)
    
    def g():
        with TimeLogger(f"peek all {n} mgfs") as t:
            for mgf_file in mgf_files:
                t.log_once_every("peek", 1000)
                if peek_first_title(mgf_file) is not None:
                    yield mgf_file            

    needs_fixing = set(g())

    print(f"done peeking")
    

    fully_checked = 0
    false_negatives = 0

    """
    Check the assumption first_bad_title_if_incorrect rests on: that the first TITLE= of an
    mgf tells you whether the whole file needs fixing.
    """

    def has_bad_title_anywhere(mgf_file):
        spectrum_number = 0
        title = None

        with open(mgf_file, newline="") as f:
            for line in f:
                if line.startswith("BEGIN IONS"):
                    spectrum_number += 1
                    title = None
                elif line.startswith("TITLE="):
                    title = line[len("TITLE="):].strip()
                    if msfragger_scan_from_title(title) is None:
                        return spectrum_number, title
                elif line.startswith("END IONS") and title is None:
                    return spectrum_number, ""

        return None

    for mgf_file in mgf_files:
        if mgf_file in needs_fixing:
            continue

        fully_checked += 1
        bad = has_bad_title_anywhere(mgf_file)

        if bad is not None:
            false_negatives += 1
            spectrum_number, title = bad
            print(f"{mgf_file}\tfirst title ok, spectrum {spectrum_number} is not: '{title}'")

    print(
        f"# {len(mgf_files)} mgfs, {len(needs_fixing)} flagged by their first title, "
        f"{fully_checked} fully checked, {false_negatives} false negatives"
    )

    return fully_checked, false_negatives


def check_and_fix_or_copy_spectra_file(__scratch_dir, spectra_file, dataset_name, IS_DMO):
    """
    Ensure <__scratch_dir>/tmp/local_spectra.mgf is a copy of spectra_file that MSFragger
    can read, and return its path.

    Titles are only inspected when IS_DMO is "True": the closed searches run on spectra
    MSFragger never sees, and copy them verbatim.

    Diagnostics go to stderr, the returned path is the only thing this writes to stdout
    when driven from the cli, so callers can capture it with $(...).
    """

    def log(message):
        print(message, file=sys.stderr)

    tmp_dir = Path(__scratch_dir, "tmp")
    tmp_dir.mkdir(parents=True, exist_ok=True)

    local_spectra_file = tmp_dir.joinpath("local_spectra.mgf")

    if local_spectra_file.exists():
        log(f"local_spectra_file exists {local_spectra_file}")
    else:
        log(f"local_spectra_file {local_spectra_file} not found, will fix {spectra_file}")

        # write through a .tmp, a task that dies mid write must not leave a truncated
        # local_spectra.mgf behind, the test above would take it for a finished copy
        tmp_local_spectra_file = tmp_dir.joinpath("local_spectra.mgf.tmp")

        if IS_DMO != "True" or peek_first_title(spectra_file) is None:
            log(f"no fixing needed, will copy")
            shutil.copy(spectra_file, tmp_local_spectra_file)
        else:
            log(f"will fix")
            rewrite_titles_for_ms_fragger(spectra_file, tmp_local_spectra_file, dataset_name)

        os.rename(tmp_local_spectra_file, local_spectra_file)

    return str(local_spectra_file)


def cli(args):

    def parse_args():

        parser = argparse.ArgumentParser(
            description="inspect and fix MGF titles MSFragger would reject"
        )

        subparsers = parser.add_subparsers(required=True, dest="cmd")

        peek = subparsers.add_parser(
            "peek", help="print 'needs-fix' if the first title of <mgf> is unparsable"
        )
        peek.add_argument("mgf", type=Path)

        fix = subparsers.add_parser(
            "fix", help="copy <mgf> to <fixed-mgf>, rewriting the titles that need it"
        )
        fix.add_argument("mgf", type=Path)
        fix.add_argument("fixed_mgf", type=Path, metavar="fixed-mgf")
        fix.add_argument(
            "experiment_name", metavar="experiment-name", nargs="?", default=None,
            help="run name put in the rewritten titles, defaults to the source file name"
        )

        check_fix_or_copy = subparsers.add_parser(
            "check_fix_or_copy",
            help="put a readable copy of <mgf> in <scratch-dir>/tmp/local_spectra.mgf, "
                 "fixing its titles if needed, and print that path"
        )
        check_fix_or_copy.add_argument("scratch_dir", type=Path, metavar="scratch-dir")
        check_fix_or_copy.add_argument("mgf", type=Path)
        check_fix_or_copy.add_argument(
            "experiment_name", metavar="experiment-name",
            help="run name put in the rewritten titles"
        )
        check_fix_or_copy.add_argument(
            "is_dmo", metavar="is-dmo",
            help="'True' to check the titles and fix them if needed, anything else to copy verbatim"
        )

        return parser.parse_args(args)

    parsed_args = parse_args()

    if parsed_args.cmd == "peek":
        res = peek_first_title(parsed_args.mgf)
        if res == None:
            pass
        else:
            print("needs-fix")

    elif parsed_args.cmd == "fix":
        rewrite_titles_for_ms_fragger(parsed_args.mgf, parsed_args.fixed_mgf, parsed_args.experiment_name)

    elif parsed_args.cmd == "check_fix_or_copy":
        print(check_and_fix_or_copy_spectra_file(
            parsed_args.scratch_dir, parsed_args.mgf, parsed_args.experiment_name, parsed_args.is_dmo
        ))

    else:
        raise Exception(f"unknown command {parsed_args.cmd}")


if __name__ == '__main__':
    cli(sys.argv[1:])
