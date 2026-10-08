import re

from dry_pipe.task_classifier import TaskClassifier


def out_log_rules():
    """
    first match wins, the order is the priority. Repeating a code expresses OR, several patterns in
    one rule are ANDed.
    """
    # out of disk
    yield "R_DISK_STARVATION_QUOTA_EXCEEDED", r"Disk quota exceeded"
    yield "R_DISK_STARVATION_NO_SPACE", r"No space left on device"

    # environment: a missing module never self-heals, the rest do
    yield "B_PYTHON_MODULE_MISSING", r"ModuleNotFoundError"
    yield "R_TRANSIENT_FS_IO_ERROR", r"Input/output error|Stale file handle"
    yield "R_TRANSIENT_CONTAINER_FAILED", r"container creation failed|squashfuse"
    yield "R_TRANSIENT_BAD_JAR", r"ClassFormatError: Incompatible magic value"
    yield "R_TRANSIENT_CONFIG_FOLDER_UNWRITABLE", r"Failed to write in the following configuration folders"

    # hard crashes
    yield "R_TRANSIENT_NATIVE_CRASH", r"Segmentation fault|\(core dumped\)"
    yield "R_TRANSIENT_NATIVE_CRASH", r"A fatal error has been detected by the Java Runtime"

    # OOM that MORE RAM WILL NOT FIX (JVM 32-bit array ceiling), must stay ahead of the memory
    # rules, which would otherwise swallow these
    yield "F_JAVA_ARRAY_BUST", r"OutOfMemoryError: Required array length|Requested array size exceeds VM limit"

    # out of memory, killed by the OS/cgroup: raise --mem
    yield "R_MEM_STARVATION_MSFRAGGER_KILLED", r"(?s)Killed.*(msfragger_jar_path|MSFRAGGER_MEM)"
    yield "R_MEM_STARVATION_PEPSHAKER_KILLED", r"(?s)Killed.*peptideshaker_jar_path"
    yield "R_MEM_STARVATION_SEARCHGUI_KILLED", r"(?s)Killed.*searchgui_jar_path"

    # out of memory, reported by the tool/JVM: raise -Xmx
    yield "R_MEM_STARVATION_MSFRAGGER_HEAP", r"allocating more memory using the `-Xmx` option"
    yield "R_MEM_STARVATION_PEPSHAKER_HEAP", r"used up all the memory and had to be stopped|PeptideShaker ran out of memory"
    yield "R_MEM_STARVATION_JAVA_HEAP", r"OutOfMemoryError: (Java heap space|GC overhead limit)"
    yield "R_MEM_STARVATION_KILLED_OTHER", r"Killed "

    # tool-level logic failures
    yield "B_PEPSHAKER_UNKNOWN_PTM", r'(?s)Modification\.getCategory\(\).*because "ptm" is null'
    yield "B_PEPSHAKER_NO_ID_FILES", r"PeptideShakerCLI\.createProject"
    yield "B_PEPSHAKER_SQLITE_TOOBIG", r"SQLITE_TOOBIG"
    yield "U_PEPSHAKER_CANCELED", r"PeptideShaker processing canceled"
    yield "U_PEPSHAKER_FAILED_OTHER", r"PeptideShaker process(ing)? failed"
    yield "U_SEARCHGUI_FAILED", r"error occurred while running SearchGUI"
    yield "U_MSFRAGGER_BAD_MOD_PARAMS", r"same modification is defined for the same residue twice"
    yield "U_FDRBENCH_WRITE_FAILED", r"TextWritingException"

    # corrupt / unusable inputs
    yield "U_PEPXML_TRUNCATED", r"no more data available - expected end tags"
    yield "U_PEPXML_TRUNCATED", r"error occurred while loading spectrum matches from"
    yield "U_INPUT_FILE_EMPTY", r"Input file is empty:"
    yield "U_MGF_MISSING_SCAN_NUMBER", r"has no scan number to recover"
    yield "B_MSFRAGGER_MGF_TOO_LARGE", r"is larger than the limit of .* GB\. Please use the mzML format instead"
    yield "B_MSFRAGGER_MGF_UNREADABLE", r"There are corrupted files\. Please remove those files"

    # upstream product never produced (symptom, not cause). No (?s) on the mgf rule: the whole cp
    # message is on one line, staying line-local rules out a stray "cannot stat" pairing with an
    # unrelated .mgf
    yield "R_INPUT_MISSING_MGF", r"cp: cannot stat '.*\.mgf': No such file or directory"
    yield "R_UPSTREAM_MS2RESCORE_PSMS_MISSING", r"(?s)No such file or directory: .*ms2out\.psms\.tsv"
    yield "R_UPSTREAM_SEARCHGUI_ZIP_MISSING", r"(?s)cannot stat .*searchgui_out\.zip"
    yield "R_UPSTREAM_PEPSHAKER_ZIP_MISSING", r"(?s)cannot find or open .*peptideshaker_out\.psdb\.zip"
    yield "U_FILE_NOT_FOUND_OTHER", r"FileNotFound(Error|Exception)|cannot stat "

    # rescoring / FDR statistics gave up
    yield "U_MS2RESCORE_TOO_FEW_SCORE_BINS", r"unique scoring bins, at least"
    yield "U_MS2RESCORE_QVALITY_SPLINE", r"qvality", r"out of bounds for axis"
    yield "U_PERCOLATOR_TRAIN_FDR", r"median decoy score <= score at"
    yield "U_DEEPLC_CALIBRATION_FAILED", r"Error fitting calibration models"
    yield "U_DEEPLC_CALIBRATION_FAILED", r"deeplc", r"truth value of an array"

    yield "U_PROFORMA_PARSE_ERROR", r"ProFormaError|PeptidoformException"
    yield "U_DMO_MASSDIFF_EMPTY_MIN", r"min\(\) iterable argument is empty"
    yield "U_BROKEN_PIPE", r"Cannot send after transport endpoint shutdown|BrokenPipeError"
    yield "U_PYTHON_EXCEPTION_OTHER", r"Traceback \(most recent call last\)"
    yield "U_JAVA_EXCEPTION_OTHER", r"Exception", r"\.java:"


def drypipe_log_rules():
    """
    searched only when no out.log rule matched. Root cause before symptom: a killed step also fails
    drypipe's state transition, and these are deliberately blind to that transition's
    FileNotFoundError ("state.step-started.N" -> "state.step-completed.N", already renamed) -- it
    trails 46% of all logs and every code above, so it is a symptom, never a cause.
    """
    yield "R_MEM_STARVATION_STEP_KILLED", r"returned non zero 137:"
    yield "U_STEP_KILLED_BY_SIGNAL", r"returned non zero -[0-9]"
    yield "U_STEP_SCRIPT_NONZERO", r"returned non zero "


def ms_error_classifier(_default_task_classifier):
    """
    drypipe status-db    --log-classifier openprot_pipelines.mass_spec.log_classifier:ms_error_classifier
    drypipe analyze-logs --log-classifier openprot_pipelines.mass_spec.log_classifier:ms_error_classifier
    """
    return MsErrorClassifier()


class MsErrorClassifier(TaskClassifier):
    """
    The prefix of a signature is the remedy, so it answers "what do I change before relaunching
    this", and a chunk's work list is a LIKE on it:

        select t.chunk, t.ptype, count(*) from task_status t
        where t.log_signature like 'R_MEM_STARVATION_%' and t.has_result = 0
        group by 1, 2 order by 3 desc

        R_MEM_STARVATION_   raise --mem / -Xmx        R_TIMEOUT    raise --time
        R_DISK_STARVATION_  free space or the quota    R_CRASH      died without a verdict, retry
        R_UPSTREAM_         relaunch the upstream      R_KILLED     killed from outside, retry
        R_TRANSIENT_        nothing, just relaunch     F_           never going to succeed
        B_                  fix the code or config     U_           not triaged into any of these

    R_TIMEOUT_WITH_<code> is a timeout whose last step also matched <code>: the timeout may be a symptom,
    so raising --time alone is not known to fix it. Select pure timeouts with = 'R_TIMEOUT'.

    Rules read out.log, drypipe.log and the task state. The task_inputs, task_outputs and
    runtime_metrics that drypipe's TaskClassifier also offers are unused, left to the fallback.
    """

    TIMED_OUT = "R_TIMEOUT"
    CRASHED = "R_CRASH"
    KILLED = "R_KILLED"
    NOTHING_FOUND = "U_NO_ERROR_IN_TAIL"

    def compile(self):
        super().compile()

        def compiled(rules):
            return [(code, [re.compile(p) for p in patterns]) for code, *patterns in rules]

        self.out_log_rules = compiled(out_log_rules())
        self.drypipe_log_rules = compiled(drypipe_log_rules())
        return self

    def signature(self, key, state, step, context):

        if state in ("completed", "step-completed"):
            # nothing to classify: a completed task has no error, and a crash after a step completed
            # left its work behind for the next run to resume from. None leaves them out
            return None

        if state == "killed":
            # killed from the outside, so the logs say nothing about why: a retry is the remedy
            return self.KILLED

        if state in ("step-started", "_step-started"):
            # TaskProcess died before it could rename the state file, so nothing it left behind
            # describes the end: out.log stops mid-step, or at the banner of a restart that never
            # ran. Checked against the real logs: the codes the rules find there belong to an
            # earlier attempt. A retry is the only remedy
            return self.CRASHED

        # the extracts hold the last step only, and start at its banner: out.log accumulates every
        # step of every attempt, and searching all of it reaches back in time, ex a disk-full in an
        # earlier step outranking the error that actually ended the task
        out_log = context.out_log_last_step_extract()
        drypipe_log = context.drypipe_log_last_step_extract()

        def matching_codes(log, rules):
            if log:
                for code, patterns in rules:
                    if all(p.search(log) for p in patterns):
                        yield code

        if state == "timed-out":
            prev_error = next(matching_codes(out_log, self.out_log_rules), None)
            return self.TIMED_OUT if prev_error is None else f"{self.TIMED_OUT}_WITH_{prev_error}"

        if not out_log and not drypipe_log:
            return None

        def g():

            yield from matching_codes(out_log, self.out_log_rules)

            yield from matching_codes(drypipe_log, self.drypipe_log_rules)

            yield self.NOTHING_FOUND

        return next(g())
