import argparse
from concurrent.futures import ProcessPoolExecutor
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
#
# msfragger_scan_from_title answers what MSFragger does, nothing more, because it is the one
# function here that can be checked against the jar. Deciding what to do about a title it
# rejects is the caller's business, see scan_from_* below.

# where a rewritten title's scan number came from. The first three are the scan the
# instrument assigned, the last one is a number we made up.
SCAN_SOURCE_TITLE = "title"
SCAN_SOURCE_SCANS_LINE = "SCANS="
SCAN_SOURCE_POSITION = "position in file"


def split_dots_like_java(title):
    """
    Split title on "." the way java.lang.String.split does, ie discarding trailing empty
    strings, which str.split keeps.

    Not a detail: "run.39.39." (charge field left empty, all 86267 spectra of PXD003115's
    FN01_N179T180_180min_10ug_C1_032714.mgf look like that) splits into 4 fields in python
    but only 3 in java, and MSFragger wants MORE than 3. Splitting it the python way calls
    a file good that MSFragger rejects.
    """

    fields = title.split(".")

    while fields and fields[-1] == "":
        fields.pop()

    return fields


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

    fields = split_dots_like_java(title)

    if len(fields) <= 3:
        return None

    try:
        return int(fields[2])
    except ValueError:
        return None


def scan_from_tpp_like_title(title):
    """
    Return the scan number of a title shaped like <run>.<scan>.<scan> that MSFragger rejects
    anyway, typically because the charge field is missing, as in "run.39.39.".

    The scan is right there in the title, so reading it back beats every other fallback:
    those titles carry the acquisition scan, and numbering the spectra some other way would
    relabel all of them with something the instrument never assigned.

    Returns None when the title is not that shape.
    """

    fields = split_dots_like_java(title.strip())

    if len(fields) < 3 or fields[1] != fields[2]:
        return None

    try:
        return int(fields[1])
    except ValueError:
        return None


def scan_from_nativeid_title(title):
    """
    Return the scan number encoded in a ProteoWizard nativeID title
    ("controllerType=0 controllerNumber=1 scan=5"), or None if there is none.
    """

    match = re.search(r"(?:^|[ \t])scan=([0-9]+)", title)

    return None if match is None else int(match.group(1))


def rewrite_titles_for_ms_fragger(mgf_file, out_file, run_name=None, allow_fabricated_scans=False):
    """
    Copy mgf_file to out_file, replacing every TITLE= that MSFragger would reject with
    <run_name>.<scan>.<scan>.<charge>, the shape MSFragger and the TPP tools both read.

    Titles MSFragger already parses are left alone, so this is idempotent and safe to run
    over a tree of mixed provenance. Everything else, peak lines included, is copied
    verbatim: nothing downstream joins on spectrum order, but PeptideShaker does, since it
    resolves a pepXML spectrum_query by its index into the mgf rather than by title.

    run_name is provenance only, no tool joins on it. It defaults to the source file name.

    A spectrum whose scan cannot be recovered from its title or a SCANS= line raises, unless
    allow_fabricated_scans, which numbers those spectra by their position in the file.

    Returns (spectra_seen, titles_rewritten, scans_fabricated).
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
        Returns (title, scan_source), scan_source being None when nothing was rewritten.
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
            return title, None

        # the title's own scan first, then SCANS=, which MSFragger never reads but which
        # carries the same number the title lost. Both are the instrument's scan.
        scan = scan_from_tpp_like_title(title)
        scan_source = SCAN_SOURCE_TITLE

        if scan is None:
            scan = scan_from_nativeid_title(title)

        if scan is None:
            scan = first_int(scans)
            scan_source = SCAN_SOURCE_SCANS_LINE

        if scan is None:
            # numbering by position would be unique, and MSFragger would accept it, but it
            # is a claim about the instrument that we invented, and nothing downstream can
            # tell it from a real scan. Refuse unless the caller has decided otherwise.
            if not allow_fabricated_scans:
                raise ValueError(
                    f"spectrum {spectrum_number} of {mgf_file} has no scan number to recover: "
                    f"title '{title}' carries none and there is no SCANS= line. Pass "
                    f"allow_fabricated_scans to number the spectra by position instead"
                )
            scan = spectrum_number
            scan_source = SCAN_SOURCE_POSITION

        title = f"{run_name}.{scan}.{scan}.{first_int(charge) or 0}"
        eol = "\r\n" if header_lines and header_lines[0].endswith("\r\n") else "\n"
        line = f"TITLE={title}{eol}"

        if title_index is None:
            header_lines.insert(0, line)
        else:
            header_lines[title_index] = line

        return title, scan_source

    spectra_seen = 0
    titles_rewritten = 0
    scans_fabricated = 0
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
                title, scan_source = fix_header(header_lines, spectra_seen)

                if title in seen_titles:
                    raise ValueError(
                        f"duplicate spectrum title '{title}' in {mgf_file}, "
                        f"PeptideShaker and MS2Rescore both key spectra by title"
                    )

                seen_titles.add(title)
                titles_rewritten += scan_source is not None
                scans_fabricated += scan_source == SCAN_SOURCE_POSITION
                f_out.writelines(header_lines)
                f_out.write(line)
                header_lines = None
            else:
                header_lines.append(line)

        if header_lines is not None:
            raise ValueError(f"truncated last spectrum in {mgf_file}")

    return spectra_seen, titles_rewritten, scans_fabricated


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


# The mgfs peek_first_title clears but that go bad further down, the whole answer of one
# check_first_title_is_dependable_indicator run over the 42730 mgfs of MS_MGF_DIR: 13776 were
# flagged by their first title, the 28954 others were read in full, and these 461 turned out
# to carry a title MSFragger rejects anyway, as late as spectrum 25463 in one case.
#
# Hard coded because that run costs 11h51m of io, and its answer only changes when mgfs are
# added to MS_MGF_DIR, never on its own. Rerun check_first_title_is_dependable_indicator after
# ingesting a study and add what it prints, an mgf missing from here is one MSFragger silently
# drops the whole of.
#
# Keyed by experiment.dataset_path, what both dags join to MS_MGF_DIR to reach an mgf, so the
# set survives MS_MGF_DIR moving from one server to the next.
MGFS_WITH_A_LATE_BAD_TITLE = frozenset({
    "Chorus1043/mgf/ACN9_HepG2_Gal1_D4.mgf",
    "Chorus1043/mgf/ADCK1_HEK293_Gal2_B5.mgf",
    "Chorus1043/mgf/ADCK2_HEK293_Gal2_B5.mgf",
    "Chorus1043/mgf/ADCK3_HEK293_Gal1_F4.mgf",
    "Chorus1043/mgf/ADCK4_HEK293_Gal1_D4.mgf",
    "Chorus1043/mgf/ADCK4_HepG2_Gal1_B10.mgf",
    "Chorus1043/mgf/ADCK5_HEK293_Glu3_C9.mgf",
    "Chorus1043/mgf/BOLA3_HepG2_Gal2_A11.mgf",
    "Chorus1043/mgf/C17orf89_HEK293_Gal1_E10.mgf",
    "Chorus1043/mgf/C21orf33_HepG2_Glu1_G7.mgf",
    "Chorus1043/mgf/C6orf57_HepG2_Gal2_E5.mgf",
    "Chorus1043/mgf/C6orf57_HepG2_Glu2_E2.mgf",
    "Chorus1043/mgf/COQ3_HEK293_Glu2_D8.mgf",
    "Chorus1043/mgf/COQ4_HepG2_Glu1_E1.mgf",
    "Chorus1043/mgf/COQ5_HepG2_Glu1_B7.mgf",
    "Chorus1043/mgf/DHRS4_HepG2_Glu3_G3.mgf",
    "Chorus1043/mgf/FAM136A_HepG2_Gal3_E6.mgf",
    "Chorus1043/mgf/GPAM_HepG2_Gal1_D10.mgf",
    "Chorus1043/mgf/IVD_HEK293_Gal1_G10.mgf",
    "Chorus1043/mgf/IVD_HEK293_Glu1_G7.mgf",
    "Chorus1043/mgf/LACTB_HepG2_Glu2_F8.mgf",
    "Chorus1043/mgf/LYRM1_HEK293_Gal1_F10.mgf",
    "Chorus1043/mgf/MLSGFPFLAG_HEK293_Glu3_H3.mgf",
    "Chorus1043/mgf/NDUFAF4_HepG2_Gal3_A6.mgf",
    "Chorus1043/mgf/NDUFAF4_HepG2_Glu3_A3.mgf",
    "Chorus1043/mgf/NDUFS3_HEK293_Gal3_D6.mgf",
    "Chorus1043/mgf/NIT1_HEK293_Gal2_A11.mgf",
    "Chorus1043/mgf/OPA3_HepG2_Gal1_D4.mgf",
    "Chorus1043/mgf/PHYHIPL_HepG2_Gal1_B4.mgf",
    "Chorus1043/mgf/PHYHIPL_HepG2_Gal2_B5.mgf",
    "Chorus1043/mgf/PPM1K_HEK293_Glu2_F2.mgf",
    "Chorus1043/mgf/PRSS35_HEK293_Gal3_G12.mgf",
    "Chorus1043/mgf/TRUB2_HEK293_Gal1_H4.mgf",
    "PXD002582/mgf/20131128_Macrophage_set1_FN_2_01.mgf",
    "PXD002582/mgf/20140203_Macrophage_4.mgf",
    "PXD002582/mgf/20140203_Macrophage_5.mgf",
    "PXD002815/mgf/MCP_ky_0000305_0222_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0000307_0240_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0000307_0241_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0000307_0242_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002043_0234_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002043_0235_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002043_0237_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002045_0167_18_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002259_0208_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002348_0169_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002363_0243_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002363_0244_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002363_0245_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002536_0230_10_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002708_0235_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002708_0237_31_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002711_0234_45_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002711_0237_45_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002764_0240_46_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002764_0241_35_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002764_0242_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002803_0237_48_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002812_0235_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002812_0237_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002813_0236_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002813_0238_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002818_0235_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002818_0236_46_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002818_0237_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002819_0237_22_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002854_0236_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002854_0238_15_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002854_0239_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002856_0236_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002856_0238_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002856_0239_46_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002878_0236_23_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002878_0238_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002878_0239_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002898_0236_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002898_0238_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002898_0239_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002913_0236_47_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002913_0238_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002913_0239_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002915_0236_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002915_0238_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002916_0236_38_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002916_0238_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002916_0239_35_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002937_0240_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002937_0242_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002950_0236_22_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002950_0238_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002950_0239_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002956_0240_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002956_0241_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002956_0242_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002994_0240_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0002994_0241_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003066_0097_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003105_0239_25_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003155_0240_05_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003155_0241_23_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003155_0242_35_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003156_0227_42_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003247_0240_15_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003247_0241_09_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003247_0242_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003390_0255_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003393_0220_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003394_0249_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003394_0250_45_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003394_0251_19_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003398_0258_23_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003398_0259_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003606_0189_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003839_0257_17_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003900_0216_34_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003905_0154_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003910_0222_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0003991_0222_02_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004112_0255_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004112_0257_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004129_0255_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004129_0257_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004131_0256_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004131_0257_26_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004211_0192_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004230_0252_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004230_0253_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004230_0254_22_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004294_0120_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004450_0189_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004640_0192_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004703_0253_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004703_0254_48_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004719_0236_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004719_0238_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004740_0258_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004740_0260_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004774_0189_26_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004927_0146_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0004930_0146_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005005_0252_05_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005005_0253_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005068_0252_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005068_0253_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005068_0254_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005241_0252_35_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005241_0253_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005241_0254_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005380_0192_19_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005395_0206_47_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005396_0250_20_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005396_0252_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005522_0252_47_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005522_0253_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005522_0254_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005549_0252_20_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005549_0253_08_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005549_0254_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005868_0250_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005868_0251_09_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005896_0256_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005896_0257_12_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005991_0166_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0005997_0179_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006077_0236_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006077_0238_12_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006077_0239_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006079_0259_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006079_0260_48_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006083_0228_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006119_0259_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006119_0260_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006219_0210_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006282_0258_19_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006282_0260_17_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006349_0199_42_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006366_0218_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006466_0258_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006466_0259_22_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006466_0260_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006470_0247_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006470_0248_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006586_0221_38_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006705_0227_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006736_0225_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006752_0231_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006785_0243_08_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006785_0244_43_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006785_0245_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006886_0234_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006901_0234_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006901_0235_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006901_0237_23_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006909_0234_38_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006909_0235_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006909_0237_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006921_0235_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006921_0237_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006935_0235_12_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006935_0237_05_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006936_0234_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006936_0235_10_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006936_0237_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006937_0235_17_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006937_0237_08_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006945_0237_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006946_0234_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006946_0235_46_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006946_0237_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006951_0235_25_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006951_0237_02_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006967_0234_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0006967_0235_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007024_0234_43_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007024_0235_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007028_0235_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007028_0237_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007031_0237_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007032_0235_42_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007032_0237_25_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007040_0235_15_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007040_0237_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007041_0234_46_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007041_0235_47_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007041_0237_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007065_0240_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007065_0242_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007065_0243_48_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007071_023x_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007071_0240_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007071_0242_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007073_0240_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007073_0242_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007073_0243_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007076_0241_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007076_0242_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007084_0265_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007089_0265_25_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007089_0265_26_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007089_0265_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007093_0265_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007093_0265_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007094_0265_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007096_0243_42_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007096_0244_31_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007096_0245_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007097_0243_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007097_0244_02_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007097_0245_09_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007118_0243_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007118_0244_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007118_0245_19_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007124_0249_43_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007124_0251_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007130_0243_20_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007130_0244_17_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007130_0245_08_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007132_0243_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007132_0244_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007132_0245_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007134_0249_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007134_0250_26_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007134_0251_02_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007183_0265_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007183_0265_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007192_0249_45_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007192_0250_34_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007192_0251_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007200_0249_12_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007200_0251_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007243_0249_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007243_0250_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007243_0251_47_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007246_0259_25_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007246_0260_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007266_0249_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007266_0250_10_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007266_0251_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007298_0249_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007298_0250_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007298_0251_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007300_0258_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007300_0260_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007302_0251_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007303_0249_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007303_0250_17_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007303_0251_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007304_0268_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007305_0249_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007305_0250_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007305_0251_16_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007309_0258_05_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007309_0259_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007309_0260_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007314_0249_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007314_0250_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007314_0251_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007322_0250_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007324_0249_18_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007324_0250_37_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007324_0251_18_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007325_0249_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007325_0250_15_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007325_0251_45_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007330_0249_38_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007330_0250_32_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007330_0251_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007333_0249_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007333_0250_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007333_0251_26_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007343_0259_29_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007343_0261_17_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007344_0259_47_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007344_0261_15_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007352_0259_27_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007352_0260_06_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007364_0267_09_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007372_0264_19_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007372_0266_40_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007372_0267_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007374_0267_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007387_0262_34_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007391_0261_39_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007394_0266_02_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007401_0267_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007406_0263_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007407_0261_46_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007408_0263_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007409_0264_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007409_0266_31_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007409_0267_15_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007412_0261_09_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007412_0262_05_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007414_0267_03_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007415_0261_23_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007416_0261_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007422_0267_31_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007425_0266_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007426_0264_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007426_0267_35_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007429_0261_13_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007434_0264_41_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007434_0267_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007449_0267_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007451_0258_18_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007451_0259_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007451_0260_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007452_0261_31_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007453_0264_45_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007454_0261_44_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007460_0261_21_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007460_0262_33_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007460_0263_04_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007462_0266_11_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007464_0263_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007465_0266_28_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007465_0267_24_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007466_0266_14_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007466_0267_07_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007469_0266_36_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007474_0266_19_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007476_0267_30_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007483_0264_01_JBA.mgf",
    "PXD002815/mgf/MCP_ky_0007483_0266_41_JBA.mgf",
    "PXD003115/mgf/FN05_N181T182_180min_10ug_C2_033114.mgf",
    "PXD003115/mgf/FN05_N189T190_180min_10ug_C1_041714.mgf",
    "PXD003115/mgf/FN08_N181T182_180min_10ug_C1_033114.mgf",
    "PXD003115/mgf/FN11_N181T182_180min_10ug_C2_033114.mgf",
    "PXD003115/mgf/FN14_N181T182_180min_10ug_C1_033114.mgf",
    "PXD003115/mgf/FN14_N189T190_180min_10ug_C2_041714.mgf",
    "PXD003115/mgf/FN15_N179T180_180min_10ug_C1_032714.mgf",
    "PXD003115/mgf/FN16_N181T182_180min_10ug_C1_033114.mgf",
    "PXD003115/mgf/FN17_N181T182_180min_10ug_C2_033114.mgf",
    "PXD003115/mgf/FN19_N179T180_180min_10ug_C1_032714.mgf",
    "PXD003115/mgf/FN19_N189T190_180min_10ug_C1_041714.mgf",
    "PXD003115/mgf/FN23_N179T180_180min_10ug_C1_032714.mgf",
    "PXD003115/mgf/FN24_N181T182_180min_10ug_C1_033114.mgf",
    "PXD003115/mgf/Glyco_FN02_N179T180_180min_C2_051814.mgf",
    "PXD003115/mgf/Glyco_FN09_N181T182_180min_C2_052014.mgf",
    "PXD003115/mgf/Glyco_FN12_N179T180_180min_C2_051814.mgf",
    "PXD003115/mgf/Phospho_FN05_N179T180_240min_C2_071414.mgf",
    "PXD003431/mgf/HG_TF_140207_89_OT3_ZNF784_X_GFP_293_1_1.mgf",
    "PXD003431/mgf/HG_TF_140417_30_OT3_ZNF263_X_GFP_293_2_1.mgf",
    "PXD003431/mgf/HG_TF_140417_37_OT3_ZNF490_X_GFP_293_1_1.mgf",
    "PXD003431/mgf/HG_TF_140417_39_OT3_ZNF415_X_GFP_293_1_1.mgf",
    "PXD003431/mgf/HG_TF_140417_40_OT3_ZNF415_X_GFP_293_2_1.mgf",
    "PXD003431/mgf/HG_TF_140508_17_OT3_ZNF419_X_GFP_293_1_1.mgf",
    "PXD003431/mgf/HG_TF_141002_20_OT3_PRDM1_X_GFP_293_2_1.mgf",
    "PXD003431/mgf/HG_TF_141212_14_OT3_ZNF513_X_GFP_293_2_1.mgf",
    "PXD003431/mgf/HG_TF_150113_28_OT3_ZNF278_X_GFP_293_2_1.mgf",
    "PXD003656/mgf/FN05_Mouseretina_set3_180min_10ug_C1_101015.mgf",
    "PXD003656/mgf/FN06_Mouseretina_set2_180min_10ug_C1_091213.mgf",
    "PXD003656/mgf/FN07_Mouseretina_set2_180min_10ug_C2_091213.mgf",
    "PXD003656/mgf/FN09_Mouseretina_set2_180min_10ug_C2_091213.mgf",
    "PXD003656/mgf/FN11_Mouseretina_set2_180min_10ug_C2_091213.mgf",
    "PXD003656/mgf/FN12_Mouseretina_set2_180min_10ug_C1_091213.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_01.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_02.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_03.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_04.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_05.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_06.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_07.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_08.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_09.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_10.mgf",
    "PXD003937/mgf/130319_Renyan_3G_A_11.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_01.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_02.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_03.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_04.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_05.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_06.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_07.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_08.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_09.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_10.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_11.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_12.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_18.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_19.mgf",
    "PXD003937/mgf/130319_Renyan_3G_B_20.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_01.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_02.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_03.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_04.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_05.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_06.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_07.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_08.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_09.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_10.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_11.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_12.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_14.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_17.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_18.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_19.mgf",
    "PXD003937/mgf/130319_Renyan_3G_C_20.mgf",
    "PXD004424/mgf/151218_exo3_1.mgf",
    "PXD004424/mgf/151218_exo3_4.mgf",
    "PXD004424/mgf/151218_exo4_2.mgf",
    "PXD004424/mgf/151218_exo4_3.mgf",
    "PXD004424/mgf/151218_exo4_4.mgf",
    "PXD004424/mgf/151218_exo4_5.mgf",
    "PXD004424/mgf/151218_exo4_6.mgf",
    "PXD004710/mgf/2DRPRP_T42_20ug_Enol_FN03_360min_C1_110215.mgf",
    "PXD004710/mgf/2DRPRP_T42_20ug_Enol_FN07_360min_C1_110915.mgf",
    "PXD004710/mgf/2DRPRP_T42_20ug_Enol_FN09_360min_C1_110915.mgf",
    "PXD004710/mgf/2DRPRP_woCon_T42_20ug_Enol_FN08_360min_C2_112015.mgf",
    "PXD004710/mgf/2DRPRP_woCon_T42_20ug_Enol_FN09_360min_C1_112015.mgf",
    "PXD004710/mgf/2DRPRP_woCon_T42_20ug_Enol_FN10_360min_C2_112015.mgf",
    "PXD005814/mgf/20150812-Jamal-HL3C1.mgf",
    "PXD005814/mgf/HEB-Ex-RSV-1.mgf",
    "PXD005814/mgf/M-SC-3.mgf",
    "PXD005814/mgf/M-SC1-1.mgf",
    "PXD005846/mgf/05056_F1_R1_P0124277A01.mgf",
    "PXD005846/mgf/05056_F1_R1_P0124281A01.mgf",
    "PXD005846/mgf/05056_F1_R1_P0124282A01.mgf",
    "PXD005846/mgf/05056_F1_R1_P0124283A01.mgf",
    "PXD005846/mgf/05056_F1_R1_P0124284A01.mgf",
})


def has_a_known_late_bad_title(mgf_file):
    """
    Return whether mgf_file is one of the mgfs a full read caught a bad title in, past a first
    title that parses. Matches on the last three path components, the dataset_path the set is
    keyed by, so the MS_MGF_DIR prefix in front of it does not matter.
    """

    parts = Path(mgf_file).parts

    return len(parts) >= 3 and "/".join(parts[-3:]) in MGFS_WITH_A_LATE_BAD_TITLE


def needs_title_fixing(mgf_file):
    """
    Return whether MSFragger would reject a title of mgf_file, ie whether it has to go through
    rewrite_titles_for_ms_fragger rather than be copied.

    peek_first_title reads a few KB and answers for the first title only, which is the right
    answer for all but 461 of 42730 mgfs, see MGFS_WITH_A_LATE_BAD_TITLE for those.
    """

    return peek_first_title(mgf_file) is not None or has_a_known_late_bad_title(mgf_file)


def first_spectrum_without_a_title(mgf_file):
    """
    Return (spectrum_number, "") for the first spectrum of mgf_file that carries no TITLE=
    line, or None if every spectrum has one. The empty title is what MSFragger sees, it
    treats a missing title as "" and rejects it like any other unparsable one.

    Reads line by line, which is slow, so has_bad_title_anywhere only calls it for a file
    whose byte sweep counted fewer titles than spectra.
    """
    spectrum_number = 0
    has_title = False

    with open(mgf_file, newline="") as f:
        for line in f:
            if line.startswith("BEGIN IONS"):
                spectrum_number += 1
                has_title = False
            elif line.startswith("TITLE="):
                has_title = True
            elif line.startswith("END IONS") and not has_title:
                return spectrum_number, ""

    return None


def has_bad_title_anywhere(mgf_file, chunk_size=8 * 1024 * 1024):
    """
    Return (spectrum_number, title) for the first spectrum of mgf_file whose title MSFragger
    would reject, or None if MSFragger would parse all of them.

    Reads binary chunks and finds the header lines with bytes.find and bytes.count instead of
    iterating lines: an mgf is almost all peak lines, and paying a python level readline plus
    a startswith for each of them measures 6x slower than letting those two C loops skip them
    (2.5s against 0.42s per 300MB, warm cache).

    So nothing counts spectra as it goes, that would put the work back on every line. The
    number of the spectrum carrying a bad title is recovered by counting the BEGIN IONS
    before it, once, in the one buffer where it was found.
    """

    begin_ions = b"\nBEGIN IONS"
    title_key = b"\nTITLE="

    spectra = 0
    spectra_before_buffer = 0
    titles = 0
    pending = b""  # the last line of the previous chunk, cut short by the chunk boundary

    with open(mgf_file, "rb") as f:
        while True:
            chunk = f.read(chunk_size)

            if chunk:
                # the leading newline stands for the line start pending sits on, it is what
                # lets find() see a header line at the very beginning of the file
                buffer = b"\n" + pending + chunk
                cut = buffer.rfind(b"\n") + 1
                buffer, pending = buffer[:cut], buffer[cut:]
            elif pending:
                # last line of a file that does not end with a newline, still a line
                buffer, pending = b"\n" + pending + b"\n", b""
            else:
                break

            spectra_before_buffer = spectra
            spectra += buffer.count(begin_ions)

            i = buffer.find(title_key)

            while i != -1:
                titles += 1
                end = buffer.find(b"\n", i + 1)
                title = buffer[i + len(title_key):end].decode("utf-8", errors="replace").strip()

                if msfragger_scan_from_title(title) is None:
                    return spectra_before_buffer + buffer.count(begin_ions, 0, i), title

                i = buffer.find(title_key, end)

    if titles < spectra:
        return first_spectrum_without_a_title(mgf_file)

    return None


def check_first_title_is_dependable_indicator(mgf_files, workers=None):
    """
    Check the assumption peek_first_title rests on: that the first TITLE= of an mgf tells you
    whether the whole file needs fixing.

    Every file its first title clears is then read whole, so both passes run over a process
    pool: one file is independent of the next, and has_bad_title_anywhere is fast enough that
    a single worker leaves the storage idle. workers defaults to one per cpu, lower it if the
    pool saturates first.
    """

    mgf_files = list(mgf_files)
    n = len(mgf_files)
    needs_fixing = set()

    with TimeLogger(f"peek all {n} mgfs") as t, ProcessPoolExecutor(max_workers=workers) as pool:
        for mgf_file, first_bad_title in zip(
            mgf_files, pool.map(peek_first_title, mgf_files, chunksize=16)
        ):
            t.log_once_every("peek", 1000)
            if first_bad_title is not None:
                needs_fixing.add(mgf_file)

    print(f"done peeking")

    fully_checked = 0
    false_negatives = 0
    to_check = [mgf_file for mgf_file in mgf_files if mgf_file not in needs_fixing]

    with TimeLogger(f"fully check {len(to_check)} mgfs") as t2, \
            ProcessPoolExecutor(max_workers=workers) as pool:

        # chunksize 1, a task here is seconds of work, handing them out one at a time keeps
        # the workers even when the mgfs differ in size
        for mgf_file, bad in zip(to_check, pool.map(has_bad_title_anywhere, to_check, chunksize=1)):
            t2.log_once_every("full-check", 1000)

            fully_checked += 1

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
        log(f"local_spectra_file {local_spectra_file} not found, will fix or copy {spectra_file}")

        # write through a .tmp, a task that dies mid write must not leave a truncated
        # local_spectra.mgf behind, the test above would take it for a finished copy
        tmp_local_spectra_file = tmp_dir.joinpath("local_spectra.mgf.tmp")

        if IS_DMO != "True" or not needs_title_fixing(spectra_file):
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
            "peek", help="print 'needs-fix' if the first title of <mgf> is unparsable, or if "
                         "<mgf> is one of the known MGFS_WITH_A_LATE_BAD_TITLE"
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
        if needs_title_fixing(parsed_args.mgf):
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
