

/* 

regex matching needs sqlean's regexp extension: 

   SELECT load_extension('/home/maxl/dev/OpenProt/sqlean-linux-x64/regexp.so');        

The prefix is the remedy, so that "relaunch everything that needs more memory"
is  WHERE error_code LIKE 'R_MEM_STARVATION_%'.  The tail keeps the diagnosis.

   R_MEM_STARVATION_   raise --mem / -Xmx, then relaunch
   R_DISK_STARVATION_  free space or raise the quota, then relaunch
   R_TIMEOUT_          raise --time, then relaunch
   R_UPSTREAM_         relaunch the upstream task first
   R_INPUT_MISSING_    restore or re-fetch the input, then relaunch
   R_TRANSIENT_        nothing to change, just relaunch
   F_                  will never succeed
   B_                  fix the code or the config
   U_                  not yet triaged into any of the above
*/

/* Refuse to run on a connection whose regexp is missing, full-match, or ignores
   (?s) — all of which silently classify every row as U_NO_ERROR_IN_TAIL.
   NOT NULL matters: a bare CHECK treats a NULL expression as satisfied.
   The UPDATE below reads this table in its WHERE, so a failed self-test leaves
   the table empty and updates 0 rows even when the caller ignores errors
   (the sqlite3 CLI does unless given -bail). */
DROP TABLE IF EXISTS temp.regexp_selftest;
CREATE TEMP TABLE regexp_selftest (ok int NOT NULL
  CONSTRAINT regexp_engine_broken_load_sqlean_regexp_so CHECK (ok = 1));
INSERT INTO regexp_selftest VALUES ( ('xxa' || char(10) || 'bcdyy') REGEXP '(?s)a.bcd' );

BEGIN;

UPDATE task_status SET error_code = CASE

  /* ---- 1. out of disk -------------------------------------------------- */
  WHEN out_log REGEXP 'Disk quota exceeded'                                 THEN 'R_DISK_STARVATION_QUOTA_EXCEEDED'
  WHEN out_log REGEXP 'No space left on device'                             THEN 'R_DISK_STARVATION_NO_SPACE'

  /* ---- 2. environment: a missing module never self-heals, the rest do -- */
  WHEN out_log REGEXP 'ModuleNotFoundError'                                 THEN 'B_PYTHON_MODULE_MISSING'
  WHEN out_log REGEXP 'Input/output error|Stale file handle'                THEN 'R_TRANSIENT_FS_IO_ERROR'
  WHEN out_log REGEXP 'container creation failed|squashfuse'                THEN 'R_TRANSIENT_CONTAINER_FAILED'
  WHEN out_log REGEXP 'ClassFormatError: Incompatible magic value'          THEN 'R_TRANSIENT_BAD_JAR'
  WHEN out_log REGEXP 'Failed to write in the following configuration folders'
                                                                           THEN 'R_TRANSIENT_CONFIG_FOLDER_UNWRITABLE'

  /* ---- 3. hard crashes -------------------------------------------------- */
  WHEN out_log REGEXP 'Segmentation fault|\(core dumped\)'
    OR out_log REGEXP 'A fatal error has been detected by the Java Runtime' THEN 'R_TRANSIENT_NATIVE_CRASH'

  /* ---- 4. OOM that MORE RAM WILL NOT FIX (JVM 32-bit array ceiling) ------
           must stay ahead of block 5/6, which would otherwise swallow these */
  WHEN out_log REGEXP 'OutOfMemoryError: Required array length'             THEN 'F_JAVA_ARRAY_LENGTH_TOO_LARGE'
  WHEN out_log REGEXP 'Requested array size exceeds VM limit'               THEN 'F_JAVA_ARRAY_SIZE_VM_LIMIT'

  /* ---- 5. out of memory, killed by the OS/cgroup: raise --mem ----------- */
  WHEN out_log REGEXP '(?s)Killed.*(msfragger_jar_path|MSFRAGGER_MEM)'      THEN 'R_MEM_STARVATION_MSFRAGGER_KILLED'
  WHEN out_log REGEXP '(?s)Killed.*peptideshaker_jar_path'                  THEN 'R_MEM_STARVATION_PEPSHAKER_KILLED'
  WHEN out_log REGEXP '(?s)Killed.*searchgui_jar_path'                      THEN 'R_MEM_STARVATION_SEARCHGUI_KILLED'

  /* ---- 6. out of memory, reported by the tool/JVM: raise -Xmx ----------- */
  WHEN out_log REGEXP 'allocating more memory using the `-Xmx` option'      THEN 'R_MEM_STARVATION_MSFRAGGER_HEAP'
  WHEN out_log REGEXP 'used up all the memory and had to be stopped|PeptideShaker ran out of memory'
                                                                           THEN 'R_MEM_STARVATION_PEPSHAKER_HEAP'
  WHEN out_log REGEXP 'OutOfMemoryError: (Java heap space|GC overhead limit)' THEN 'R_MEM_STARVATION_JAVA_HEAP'
  WHEN out_log REGEXP 'Killed '                                             THEN 'R_MEM_STARVATION_KILLED_OTHER'

  /* ---- 7. tool-level logic failures ------------------------------------- */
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

  /* ---- 8. corrupt / unusable inputs ------------------------------------- */
  WHEN out_log REGEXP 'no more data available - expected end tags'
    OR out_log REGEXP 'error occurred while loading spectrum matches from'  THEN 'U_PEPXML_TRUNCATED'
  WHEN out_log REGEXP 'Input file is empty:'                                THEN 'U_INPUT_FILE_EMPTY'
  WHEN out_log REGEXP 'has no scan number to recover'                       THEN 'U_MGF_MISSING_SCAN_NUMBER'
  /* MSFragger refuses an mgf over its 2 GB ceiling, and chokes on one just
     under it with an int-sized ArrayIndexOutOfBounds. Both need the spectra
     converted to mzML, so neither is relaunchable as-is. */
  WHEN out_log REGEXP 'is larger than the limit of .* GB\. Please use the mzML format instead'
                                                                           THEN 'B_MSFRAGGER_MGF_TOO_LARGE'
  WHEN out_log REGEXP 'There are corrupted files\. Please remove those files'
                                                                           THEN 'B_MSFRAGGER_MGF_UNREADABLE'

  /* ---- 9. upstream product never produced (symptom, not cause) --------- */
  /* no (?s) here: the whole cp message is on one line, so staying line-local
     rules out a stray "cannot stat" and an unrelated .mgf matching together */
  WHEN out_log REGEXP 'cp: cannot stat ''.*\.mgf'': No such file or directory'
                                                                           THEN 'R_INPUT_MISSING_MGF'
  WHEN out_log REGEXP '(?s)No such file or directory: .*ms2out\.psms\.tsv'  THEN 'R_UPSTREAM_MS2RESCORE_PSMS_MISSING'
  WHEN out_log REGEXP '(?s)cannot stat .*searchgui_out\.zip'                THEN 'R_UPSTREAM_SEARCHGUI_ZIP_MISSING'
  WHEN out_log REGEXP '(?s)cannot find or open .*peptideshaker_out\.psdb\.zip'
                                                                           THEN 'R_UPSTREAM_PEPSHAKER_ZIP_MISSING'
  WHEN out_log REGEXP 'FileNotFound(Error|Exception)|cannot stat '           THEN 'U_FILE_NOT_FOUND_OTHER'

  /* ---- 10. rescoring / FDR statistics gave up --------------------------- */
  WHEN out_log REGEXP 'unique scoring bins, at least'                       THEN 'U_MS2RESCORE_TOO_FEW_SCORE_BINS'
  WHEN out_log REGEXP 'qvality' AND out_log REGEXP 'out of bounds for axis'  THEN 'U_MS2RESCORE_QVALITY_SPLINE'
  WHEN out_log REGEXP 'median decoy score <= score at'                      THEN 'U_PERCOLATOR_TRAIN_FDR'
  WHEN out_log REGEXP 'Error fitting calibration models'
    OR (out_log REGEXP 'deeplc' AND out_log REGEXP 'truth value of an array') THEN 'U_DEEPLC_CALIBRATION_FAILED'

  /* ---- 11. our own parsing / data-shape bugs ---------------------------- */
  WHEN out_log REGEXP 'ProFormaError|PeptidoformException'                  THEN 'U_PROFORMA_PARSE_ERROR'
  WHEN out_log REGEXP 'min\(\) iterable argument is empty'                  THEN 'U_DMO_MASSDIFF_EMPTY_MIN'
  WHEN out_log REGEXP 'Cannot send after transport endpoint shutdown|BrokenPipeError'
                                                                           THEN 'U_BROKEN_PIPE'
  WHEN out_log REGEXP 'Traceback \(most recent call last\)'                 THEN 'U_PYTHON_EXCEPTION_OTHER'
  WHEN out_log REGEXP 'Exception' AND out_log REGEXP '\.java:'              THEN 'U_JAVA_EXCEPTION_OTHER'

  /* ---- 12. walltime exhausted, no error in the tail: raise --time ------- */
  WHEN out_log REGEXP 'spectra/s\]'                                         THEN 'R_TIMEOUT_MSFRAGGER'
  WHEN out_log REGEXP '(?s)Search progress: .* tasks,'                      THEN 'R_TIMEOUT_SEARCHGUI'
  WHEN out_log REGEXP 'Spectrum-to-sequence matching process in progress'   THEN 'R_TIMEOUT_PEPSHAKER'
  WHEN state = 'timed-out' AND out_log REGEXP 'ReportCLI'                   THEN 'R_TIMEOUT_PEPSHAKER_REPORT'
  WHEN state = 'timed-out' AND out_log REGEXP 'PeptideShakerCLI'            THEN 'R_TIMEOUT_PEPSHAKER'
  WHEN state = 'timed-out' AND out_log REGEXP 'ms2rescore'                  THEN 'R_TIMEOUT_MS2RESCORE'
  WHEN state = 'timed-out'                                                  THEN 'R_TIMEOUT_OTHER'

  /* ---- 13. out_log tail said nothing: fall back to drypipe_log ---------
           Deliberately blind to drypipe's state-rename FileNotFoundError
           ("state.step-started.N" -> "state.step-completed.N", already
           renamed): it trails 46% of all logs and every code below, so it
           is a symptom of failing, never a cause. */
  WHEN drypipe_log REGEXP 'returned non zero 137:'                          THEN 'R_MEM_STARVATION_STEP_KILLED'
  WHEN drypipe_log REGEXP 'returned non zero -[0-9]'                        THEN 'U_STEP_KILLED_BY_SIGNAL'
  WHEN drypipe_log REGEXP 'time out signal recieved'                        THEN 'R_TIMEOUT_OTHER'
  WHEN drypipe_log REGEXP 'returned non zero '                              THEN 'U_STEP_SCRIPT_NONZERO'

  ELSE 'U_NO_ERROR_IN_TAIL'
END
WHERE out_log <> ''
  AND (SELECT ok FROM temp.regexp_selftest) = 1;

COMMIT;


CREATE INDEX IF NOT EXISTS task_status_error_code  ON task_status (error_code);
