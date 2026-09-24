

BEGIN;

UPDATE task_status SET error_code = CASE

  /* ---- 1. infrastructure / environment ---------------------------------- */
  WHEN out_log LIKE '%Disk quota exceeded%'                                THEN 'R_DISK_QUOTA_EXCEEDED'
  WHEN out_log LIKE '%Input/output error%'
    OR out_log LIKE '%Stale file handle%'
    OR out_log LIKE '%No space left on device%'                            THEN 'R_FS_IO_ERROR'
  WHEN out_log LIKE '%container creation failed%'
    OR out_log LIKE '%squashfuse%'
    OR out_log LIKE '%ClassFormatError: Incompatible magic value%'
    OR out_log LIKE '%Failed to write in the following configuration folders%'
    OR out_log LIKE '%ModuleNotFoundError%'                                THEN 'R_ENV_BROKEN'

  /* ---- 2. hard crashes -------------------------------------------------- */
  WHEN out_log LIKE '%Segmentation fault%'
    OR out_log LIKE '%(core dumped)%'
    OR out_log LIKE '%A fatal error has been detected by the Java Runtime%' THEN 'R_NATIVE_CRASH'

  /* ---- 3. OOM that MORE RAM WILL NOT FIX (JVM 32-bit array ceiling) ------
           must stay ahead of block 4/5, which would otherwise swallow these */
  WHEN out_log LIKE '%OutOfMemoryError: Required array length%'            THEN 'JAVA_ARRAY_LENGTH_TOO_LARGE'
  WHEN out_log LIKE '%Requested array size exceeds VM limit%'              THEN 'F_JAVA_ARRAY_SIZE_VM_LIMIT'

  /* ---- 4. out of memory, killed by the OS/cgroup ------------------------ */
  WHEN out_log LIKE '%Killed%msfragger_jar_path%'
    OR out_log LIKE '%Killed%MSFRAGGER_MEM%'                               THEN 'MSFRAGGER_OOM'
  WHEN out_log LIKE '%Killed%peptideshaker_jar_path%'                      THEN 'PEPSHAKER_OOM'
  WHEN out_log LIKE '%Killed%searchgui_jar_path%'                          THEN 'SEARCHGUI_OOM'

  /* ---- 5. out of memory, reported by the tool/JVM ----------------------- */
  WHEN out_log LIKE '%allocating more memory using the `-Xmx` option%'     THEN 'R_MSFRAGGER_OOM'
  WHEN out_log LIKE '%used up all the memory and had to be stopped%'
    OR out_log LIKE '%PeptideShaker ran out of memory%'                    THEN 'R_PEPSHAKER_OOM'
  WHEN out_log LIKE '%OutOfMemoryError: Java heap space%'
    OR out_log LIKE '%OutOfMemoryError: GC overhead limit%'                THEN 'R_JAVA_HEAP_OOM'
  WHEN out_log LIKE '%Killed %'                                            THEN 'R_OOM_KILLED_OTHER'

  /* ---- 6. tool-level logic failures ------------------------------------- */
  WHEN out_log LIKE '%Modification.getCategory()%because "ptm" is null%'   THEN 'B_PEPSHAKER_UNKNOWN_PTM'
  WHEN out_log LIKE '%PeptideShakerCLI.createProject%'                     THEN 'B_PEPSHAKER_NO_ID_FILES'
  WHEN out_log LIKE '%SQLITE_TOOBIG%'                                      THEN 'B_PEPSHAKER_SQLITE_TOOBIG'
  WHEN out_log LIKE '%PeptideShaker processing canceled%'                  THEN 'U_PEPSHAKER_CANCELED'
  WHEN out_log LIKE '%PeptideShaker processing failed%'
    OR out_log LIKE '%PeptideShaker process failed%'                       THEN 'U_PEPSHAKER_FAILED_OTHER'
  WHEN out_log LIKE '%error occurred while running SearchGUI%'             THEN 'U_SEARCHGUI_FAILED'
  WHEN out_log LIKE '%same modification is defined for the same residue twice%' THEN 'U_MSFRAGGER_BAD_MOD_PARAMS'
  WHEN out_log LIKE '%TextWritingException%'                              THEN 'U_FDRBENCH_WRITE_FAILED'

  /* ---- 7. corrupt / unusable inputs ------------------------------------- */
  WHEN out_log LIKE '%no more data available - expected end tags%'
    OR out_log LIKE '%error occurred while loading spectrum matches from%' THEN 'U_PEPXML_TRUNCATED'
  WHEN out_log LIKE '%Input file is empty:%'                              THEN 'U_INPUT_FILE_EMPTY'
  WHEN out_log LIKE '%has no scan number to recover%'                     THEN 'U_MGF_MISSING_SCAN_NUMBER'

  /* ---- 8. upstream product never produced (symptom, not cause) --------- */
  WHEN out_log LIKE '%No such file or directory: %ms2out.psms.tsv%'        THEN 'R_UPSTREAM_MS2RESCORE_PSMS_MISSING'
  WHEN out_log LIKE '%cannot stat %searchgui_out.zip%'                     THEN 'R_UPSTREAM_SEARCHGUI_ZIP_MISSING'
  WHEN out_log LIKE '%cannot find or open %peptideshaker_out.psdb.zip%'    THEN 'R_UPSTREAM_PEPSHAKER_ZIP_MISSING'
  WHEN out_log LIKE '%FileNotFoundError%'
    OR out_log LIKE '%FileNotFoundException%'
    OR out_log LIKE '%cannot stat %'                                       THEN 'U_FILE_NOT_FOUND_OTHER'

  /* ---- 9. rescoring / FDR statistics gave up ---------------------------- */
  WHEN out_log LIKE '%unique scoring bins, at least%'                     THEN 'U_MS2RESCORE_TOO_FEW_SCORE_BINS'
  WHEN out_log LIKE '%qvality%' AND out_log LIKE '%out of bounds for axis%' THEN 'U_MS2RESCORE_QVALITY_SPLINE'
  WHEN out_log LIKE '%median decoy score <= score at%'                     THEN 'U_PERCOLATOR_TRAIN_FDR'
  WHEN out_log LIKE '%Error fitting calibration models%'
    OR (out_log LIKE '%deeplc%' AND out_log LIKE '%truth value of an array%') THEN 'U_DEEPLC_CALIBRATION_FAILED'

  /* ---- 10. our own parsing / data-shape bugs ---------------------------- */
  WHEN out_log LIKE '%ProFormaError%'
    OR out_log LIKE '%PeptidoformException%'                              THEN 'U_PROFORMA_PARSE_ERROR'
  WHEN out_log LIKE '%min() iterable argument is empty%'                  THEN 'U_DMO_MASSDIFF_EMPTY_MIN'
  WHEN out_log LIKE '%Cannot send after transport endpoint shutdown%'
    OR out_log LIKE '%BrokenPipeError%'                                    THEN 'U_BROKEN_PIPE'
  WHEN out_log LIKE '%Traceback (most recent call last)%'                 THEN 'U_PYTHON_EXCEPTION_OTHER'
  WHEN out_log LIKE '%Exception%' AND out_log LIKE '%.java:%'             THEN 'U_JAVA_EXCEPTION_OTHER'

  /* ---- 11. walltime exhausted, no error in the tail --------------------- */
  WHEN out_log LIKE '%spectra/s]%'                                        THEN 'R_MSFRAGGER_TIMEOUT'
  WHEN out_log LIKE '%Search progress: % tasks,%'                         THEN 'R_SEARCHGUI_TIMEOUT'
  WHEN out_log LIKE '%Spectrum-to-sequence matching process in progress%' THEN 'R_PEPSHAKER_TIMEOUT'
  WHEN state = 'timed-out' AND out_log LIKE '%ReportCLI%'                 THEN 'R_PEPSHAKER_REPORT_TIMEOUT'
  WHEN state = 'timed-out' AND out_log LIKE '%PeptideShakerCLI%'           THEN 'R_PEPSHAKER_TIMEOUT'
  WHEN state = 'timed-out' AND out_log LIKE '%ms2rescore%'                 THEN 'R_MS2RESCORE_TIMEOUT'
  WHEN state = 'timed-out'                                                THEN 'R_TIMEOUT_OTHER'

  ELSE 'NO_ERROR_IN_TAIL'
END
WHERE out_log <> '';

COMMIT;


CREATE INDEX IF NOT EXISTS task_status_error_code  ON task_status (error_code);