

/* regex matching needs sqlean's regexp extension loaded on the connection:
   sqlean-linux-x64/regexp.so (text.so does not provide regexp_like / REGEXP).
   (?s) is set wherever a pattern spans a wildcard, because unlike LIKE's %,
   the regex . does not match a newline, and these logs are multi-line. */

BEGIN;

UPDATE task_status SET error_code = CASE

  /* ---- 1. infrastructure / environment ---------------------------------- */
  WHEN out_log REGEXP 'Disk quota exceeded'                                 THEN 'R_DISK_QUOTA_EXCEEDED'
  WHEN out_log REGEXP 'Input/output error|Stale file handle|No space left on device'
                                                                           THEN 'R_FS_IO_ERROR'
  WHEN out_log REGEXP 'container creation failed|squashfuse|ModuleNotFoundError'
    OR out_log REGEXP 'ClassFormatError: Incompatible magic value'
    OR out_log REGEXP 'Failed to write in the following configuration folders'
                                                                           THEN 'R_ENV_BROKEN'

  /* ---- 2. hard crashes -------------------------------------------------- */
  WHEN out_log REGEXP 'Segmentation fault|\(core dumped\)'
    OR out_log REGEXP 'A fatal error has been detected by the Java Runtime' THEN 'R_NATIVE_CRASH'

  /* ---- 3. OOM that MORE RAM WILL NOT FIX (JVM 32-bit array ceiling) ------
           must stay ahead of block 4/5, which would otherwise swallow these */
  WHEN out_log REGEXP 'OutOfMemoryError: Required array length'             THEN 'F_JAVA_ARRAY_LENGTH_TOO_LARGE'
  WHEN out_log REGEXP 'Requested array size exceeds VM limit'               THEN 'F_JAVA_ARRAY_SIZE_VM_LIMIT'

  /* ---- 4. out of memory, killed by the OS/cgroup ------------------------ */
  WHEN out_log REGEXP '(?s)Killed.*(msfragger_jar_path|MSFRAGGER_MEM)'      THEN 'R_MSFRAGGER_OOM_KILLED'
  WHEN out_log REGEXP '(?s)Killed.*peptideshaker_jar_path'                  THEN 'R_PEPSHAKER_OOM_KILLED'
  WHEN out_log REGEXP '(?s)Killed.*searchgui_jar_path'                      THEN 'R_SEARCHGUI_OOM_KILLED'

  /* ---- 5. out of memory, reported by the tool/JVM ----------------------- */
  WHEN out_log REGEXP 'allocating more memory using the `-Xmx` option'      THEN 'R_MSFRAGGER_OOM'
  WHEN out_log REGEXP 'used up all the memory and had to be stopped|PeptideShaker ran out of memory'
                                                                           THEN 'R_PEPSHAKER_OOM'
  WHEN out_log REGEXP 'OutOfMemoryError: (Java heap space|GC overhead limit)' THEN 'R_JAVA_HEAP_OOM'
  WHEN out_log REGEXP 'Killed '                                             THEN 'R_OOM_KILLED_OTHER'

  /* ---- 6. tool-level logic failures ------------------------------------- */
  WHEN out_log REGEXP '(?s)Modification\.getCategory\(\).*because "ptm" is null'
                                                                           THEN 'B_PEPSHAKER_UNKNOWN_PTM'
  WHEN out_log REGEXP 'PeptideShakerCLI\.createProject'                     THEN 'B_PEPSHAKER_NO_ID_FILES'
  WHEN out_log REGEXP 'SQLITE_TOOBIG'                                       THEN 'B_PEPSHAKER_SQLITE_TOOBIG'
  WHEN out_log REGEXP 'PeptideShaker processing canceled'                   THEN 'U_PEPSHAKER_CANCELED'
  WHEN out_log REGEXP 'PeptideShaker process(ing)? failed'                  THEN 'U_PEPSHAKER_FAILED_OTHER'
  WHEN out_log REGEXP 'error occurred while running SearchGUI'              THEN 'U_SEARCHGUI_FAILED'
  WHEN out_log REGEXP 'same modification is defined for the same residue twice'
                                                                           THEN 'U_MSFRAGGER_BAD_MOD_PARAMS'
  WHEN out_log REGEXP 'TextWritingException'                                THEN 'U_FDRBENCH_WRITE_FAILED'

  /* ---- 7. corrupt / unusable inputs ------------------------------------- */
  WHEN out_log REGEXP 'no more data available - expected end tags'
    OR out_log REGEXP 'error occurred while loading spectrum matches from'  THEN 'U_PEPXML_TRUNCATED'
  WHEN out_log REGEXP 'Input file is empty:'                                THEN 'U_INPUT_FILE_EMPTY'
  WHEN out_log REGEXP 'has no scan number to recover'                       THEN 'U_MGF_MISSING_SCAN_NUMBER'

  /* ---- 8. upstream product never produced (symptom, not cause) --------- */
  /* no (?s) here: the whole cp message is on one line, so staying line-local
     rules out a stray "cannot stat" and an unrelated .mgf matching together */
  WHEN out_log REGEXP 'cp: cannot stat ''.*\.mgf'': No such file or directory'
                                                                           THEN 'R_MISSING_MGF'
  WHEN out_log REGEXP '(?s)No such file or directory: .*ms2out\.psms\.tsv'  THEN 'R_UPSTREAM_MS2RESCORE_PSMS_MISSING'
  WHEN out_log REGEXP '(?s)cannot stat .*searchgui_out\.zip'                THEN 'R_UPSTREAM_SEARCHGUI_ZIP_MISSING'
  WHEN out_log REGEXP '(?s)cannot find or open .*peptideshaker_out\.psdb\.zip'
                                                                           THEN 'R_UPSTREAM_PEPSHAKER_ZIP_MISSING'
  WHEN out_log REGEXP 'FileNotFound(Error|Exception)|cannot stat '           THEN 'U_FILE_NOT_FOUND_OTHER'

  /* ---- 9. rescoring / FDR statistics gave up ---------------------------- */
  WHEN out_log REGEXP 'unique scoring bins, at least'                       THEN 'U_MS2RESCORE_TOO_FEW_SCORE_BINS'
  WHEN out_log REGEXP 'qvality' AND out_log REGEXP 'out of bounds for axis'  THEN 'U_MS2RESCORE_QVALITY_SPLINE'
  WHEN out_log REGEXP 'median decoy score <= score at'                      THEN 'U_PERCOLATOR_TRAIN_FDR'
  WHEN out_log REGEXP 'Error fitting calibration models'
    OR (out_log REGEXP 'deeplc' AND out_log REGEXP 'truth value of an array') THEN 'U_DEEPLC_CALIBRATION_FAILED'

  /* ---- 10. our own parsing / data-shape bugs ---------------------------- */
  WHEN out_log REGEXP 'ProFormaError|PeptidoformException'                  THEN 'U_PROFORMA_PARSE_ERROR'
  WHEN out_log REGEXP 'min\(\) iterable argument is empty'                  THEN 'U_DMO_MASSDIFF_EMPTY_MIN'
  WHEN out_log REGEXP 'Cannot send after transport endpoint shutdown|BrokenPipeError'
                                                                           THEN 'U_BROKEN_PIPE'
  WHEN out_log REGEXP 'Traceback \(most recent call last\)'                 THEN 'U_PYTHON_EXCEPTION_OTHER'
  WHEN out_log REGEXP 'Exception' AND out_log REGEXP '\.java:'              THEN 'U_JAVA_EXCEPTION_OTHER'

  /* ---- 11. walltime exhausted, no error in the tail --------------------- */
  WHEN out_log REGEXP 'spectra/s\]'                                         THEN 'R_MSFRAGGER_TIMEOUT'
  WHEN out_log REGEXP '(?s)Search progress: .* tasks,'                      THEN 'R_SEARCHGUI_TIMEOUT'
  WHEN out_log REGEXP 'Spectrum-to-sequence matching process in progress'   THEN 'R_PEPSHAKER_TIMEOUT'
  WHEN state = 'timed-out' AND out_log REGEXP 'ReportCLI'                   THEN 'R_PEPSHAKER_REPORT_TIMEOUT'
  WHEN state = 'timed-out' AND out_log REGEXP 'PeptideShakerCLI'            THEN 'R_PEPSHAKER_TIMEOUT'
  WHEN state = 'timed-out' AND out_log REGEXP 'ms2rescore'                  THEN 'R_MS2RESCORE_TIMEOUT'
  WHEN state = 'timed-out'                                                  THEN 'R_TIMEOUT_OTHER'

  ELSE 'U_NO_ERROR_IN_TAIL'
END
WHERE out_log <> '';

COMMIT;


CREATE INDEX IF NOT EXISTS task_status_error_code  ON task_status (error_code);
