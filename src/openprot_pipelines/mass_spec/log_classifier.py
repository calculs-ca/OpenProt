import re

# which log a rule searches
OUT_LOG = "out_log"
DRYPIPE_LOG = "drypipe_log"


def ms_error_classifier(default_task_classifier):
    """
    drypipe status-db    --log-classifier openprot_pipelines.mass_spec.log_classifier:ms_error_classifier
    drypipe analyze-logs --log-classifier openprot_pipelines.mass_spec.log_classifier:ms_error_classifier
    """
    return MsErrorClassifier(default_task_classifier)


class MsErrorClassifier:
    """
    The prefix of a signature is the remedy, so it answers "what do I change before relaunching
    this", and a chunk's work list is a LIKE on it:

        select t.chunk, t.ptype, count(*) from task_status t
        where t.log_signature like 'R_MEM_STARVATION_%' and t.has_result = 0
        group by 1, 2 order by 3 desc

        R_MEM_STARVATION_   raise --mem / -Xmx        R_TIMEOUT    raise --time (no suffix, so
        R_DISK_STARVATION_  free space or the quota                'R_TIMEOUT_%' matches nothing)
        R_UPSTREAM_         relaunch the upstream     R_TRANSIENT_ nothing, just relaunch
        F_                  never going to succeed    B_           fix the code or the config
        U_                  not triaged into any of the above

    Rules read out.log, drypipe.log and the task state. The task_inputs, task_outputs and
    runtime_metrics that drypipe's TaskClassifier also offers are unused, left to the fallback.
    """

    # first match wins, the order is the priority — repeating a code expresses OR, several
    # patterns in one rule are ANDed
    RULES = [
        # out of disk
        (OUT_LOG, "R_DISK_STARVATION_QUOTA_EXCEEDED", r"Disk quota exceeded"),
        (OUT_LOG, "R_DISK_STARVATION_NO_SPACE", r"No space left on device"),

        # environment: a missing module never self-heals, the rest do
        (OUT_LOG, "B_PYTHON_MODULE_MISSING", r"ModuleNotFoundError"),
        (OUT_LOG, "R_TRANSIENT_FS_IO_ERROR", r"Input/output error|Stale file handle"),
        (OUT_LOG, "R_TRANSIENT_CONTAINER_FAILED", r"container creation failed|squashfuse"),
        (OUT_LOG, "R_TRANSIENT_BAD_JAR", r"ClassFormatError: Incompatible magic value"),
        (OUT_LOG, "R_TRANSIENT_CONFIG_FOLDER_UNWRITABLE", r"Failed to write in the following configuration folders"),

        # hard crashes
        (OUT_LOG, "R_TRANSIENT_NATIVE_CRASH", r"Segmentation fault|\(core dumped\)"),
        (OUT_LOG, "R_TRANSIENT_NATIVE_CRASH", r"A fatal error has been detected by the Java Runtime"),

        # OOM that MORE RAM WILL NOT FIX (JVM 32-bit array ceiling), must stay ahead of the memory
        # rules, which would otherwise swallow these
        (OUT_LOG, "F_JAVA_ARRAY_LENGTH_TOO_LARGE", r"OutOfMemoryError: Required array length"),
        (OUT_LOG, "F_JAVA_ARRAY_SIZE_VM_LIMIT", r"Requested array size exceeds VM limit"),

        # out of memory, killed by the OS/cgroup: raise --mem
        (OUT_LOG, "R_MEM_STARVATION_MSFRAGGER_KILLED", r"(?s)Killed.*(msfragger_jar_path|MSFRAGGER_MEM)"),
        (OUT_LOG, "R_MEM_STARVATION_PEPSHAKER_KILLED", r"(?s)Killed.*peptideshaker_jar_path"),
        (OUT_LOG, "R_MEM_STARVATION_SEARCHGUI_KILLED", r"(?s)Killed.*searchgui_jar_path"),

        # out of memory, reported by the tool/JVM: raise -Xmx
        (OUT_LOG, "R_MEM_STARVATION_MSFRAGGER_HEAP", r"allocating more memory using the `-Xmx` option"),
        (OUT_LOG, "R_MEM_STARVATION_PEPSHAKER_HEAP", r"used up all the memory and had to be stopped|PeptideShaker ran out of memory"),
        (OUT_LOG, "R_MEM_STARVATION_JAVA_HEAP", r"OutOfMemoryError: (Java heap space|GC overhead limit)"),
        (OUT_LOG, "R_MEM_STARVATION_KILLED_OTHER", r"Killed "),

        # tool-level logic failures
        (OUT_LOG, "B_PEPSHAKER_UNKNOWN_PTM", r'(?s)Modification\.getCategory\(\).*because "ptm" is null'),
        (OUT_LOG, "B_PEPSHAKER_NO_ID_FILES", r"PeptideShakerCLI\.createProject"),
        (OUT_LOG, "B_PEPSHAKER_SQLITE_TOOBIG", r"SQLITE_TOOBIG"),
        (OUT_LOG, "U_PEPSHAKER_CANCELED", r"PeptideShaker processing canceled"),
        (OUT_LOG, "U_PEPSHAKER_FAILED_OTHER", r"PeptideShaker process(ing)? failed"),
        (OUT_LOG, "U_SEARCHGUI_FAILED", r"error occurred while running SearchGUI"),
        (OUT_LOG, "U_MSFRAGGER_BAD_MOD_PARAMS", r"same modification is defined for the same residue twice"),
        (OUT_LOG, "U_FDRBENCH_WRITE_FAILED", r"TextWritingException"),

        # corrupt / unusable inputs
        (OUT_LOG, "U_PEPXML_TRUNCATED", r"no more data available - expected end tags"),
        (OUT_LOG, "U_PEPXML_TRUNCATED", r"error occurred while loading spectrum matches from"),
        (OUT_LOG, "U_INPUT_FILE_EMPTY", r"Input file is empty:"),
        (OUT_LOG, "U_MGF_MISSING_SCAN_NUMBER", r"has no scan number to recover"),
        (OUT_LOG, "B_MSFRAGGER_MGF_TOO_LARGE", r"is larger than the limit of .* GB\. Please use the mzML format instead"),
        (OUT_LOG, "B_MSFRAGGER_MGF_UNREADABLE", r"There are corrupted files\. Please remove those files"),

        # upstream product never produced (symptom, not cause). No (?s) on the mgf rule: the whole cp
        # message is on one line, staying line-local rules out a stray "cannot stat" pairing with an
        # unrelated .mgf
        (OUT_LOG, "R_INPUT_MISSING_MGF", r"cp: cannot stat '.*\.mgf': No such file or directory"),
        (OUT_LOG, "R_UPSTREAM_MS2RESCORE_PSMS_MISSING", r"(?s)No such file or directory: .*ms2out\.psms\.tsv"),
        (OUT_LOG, "R_UPSTREAM_SEARCHGUI_ZIP_MISSING", r"(?s)cannot stat .*searchgui_out\.zip"),
        (OUT_LOG, "R_UPSTREAM_PEPSHAKER_ZIP_MISSING", r"(?s)cannot find or open .*peptideshaker_out\.psdb\.zip"),
        (OUT_LOG, "U_FILE_NOT_FOUND_OTHER", r"FileNotFound(Error|Exception)|cannot stat "),

        # rescoring / FDR statistics gave up
        (OUT_LOG, "U_MS2RESCORE_TOO_FEW_SCORE_BINS", r"unique scoring bins, at least"),
        (OUT_LOG, "U_MS2RESCORE_QVALITY_SPLINE", r"qvality", r"out of bounds for axis"),
        (OUT_LOG, "U_PERCOLATOR_TRAIN_FDR", r"median decoy score <= score at"),
        (OUT_LOG, "U_DEEPLC_CALIBRATION_FAILED", r"Error fitting calibration models"),
        (OUT_LOG, "U_DEEPLC_CALIBRATION_FAILED", r"deeplc", r"truth value of an array"),

        # our own parsing / data-shape bugs
        (OUT_LOG, "U_PROFORMA_PARSE_ERROR", r"ProFormaError|PeptidoformException"),
        (OUT_LOG, "U_DMO_MASSDIFF_EMPTY_MIN", r"min\(\) iterable argument is empty"),
        (OUT_LOG, "U_BROKEN_PIPE", r"Cannot send after transport endpoint shutdown|BrokenPipeError"),
        (OUT_LOG, "U_PYTHON_EXCEPTION_OTHER", r"Traceback \(most recent call last\)"),
        (OUT_LOG, "U_JAVA_EXCEPTION_OTHER", r"Exception", r"\.java:"),

        # out.log said nothing: fall back to drypipe.log. Root cause before symptom — a killed step
        # also fails drypipe's state transition. Deliberately blind to that transition's
        # FileNotFoundError ("state.step-started.N" -> "state.step-completed.N", already renamed):
        # it trails 46% of all logs and every code above, so it is a symptom, never a cause
        (DRYPIPE_LOG, "R_MEM_STARVATION_STEP_KILLED", r"returned non zero 137:"),
        (DRYPIPE_LOG, "U_STEP_KILLED_BY_SIGNAL", r"returned non zero -[0-9]"),
        (DRYPIPE_LOG, "U_STEP_SCRIPT_NONZERO", r"returned non zero "),
    ]

    TIMED_OUT = "R_TIMEOUT"
    NOTHING_FOUND = "U_NO_ERROR_IN_TAIL"

    def __init__(self, default_task_classifier):
        self.default_classifier = default_task_classifier

    def compile(self):
        self.default_classifier.compile()
        self.rules = [
            (source, code, [re.compile(p) for p in patterns])
            for source, code, *patterns in self.RULES
        ]
        return self

    def signature(self, key, out_log, drypipe_log, state, step, task_inputs, task_outputs, runtime_metrics):

        if state == "timed-out":
            # sbatch is given --signal=B:USR1@50 and drypipe's handler writes the state file, so the
            # state is the only trustworthy evidence of a timeout. No rule below may speak for a
            # timed-out task: out.log is appended across steps and attempts, so every error in it
            # predates the timeout. Letting rules see it put 202 tasks on a stack frame from a
            # previous attempt, and read the timeout's own "terminate descendants" kill as memory
            # starvation.
            return self.TIMED_OUT

        if state == "completed":
            # a completed task has no error to classify, and --lean hands over no logs for it:
            # None leaves it out of the analysis
            return None

        if not out_log:
            return self.default_classifier.signature(
                key, out_log, drypipe_log, state, step, task_inputs, task_outputs, runtime_metrics
            )

        def searched_log(source):
            return drypipe_log if source is DRYPIPE_LOG else out_log

        def matches(source, patterns):
            log = searched_log(source)
            return log is not None and all(p.search(log) for p in patterns)

        return next(
            (code for source, code, patterns in self.rules if matches(source, patterns)),
            self.NOTHING_FOUND
        )
