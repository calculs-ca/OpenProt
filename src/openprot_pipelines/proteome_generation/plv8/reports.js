



const altsVsRefsForMSDataset = (openProtReleaseId, datasetId) =>
plv8.execute(`
    SELECT
      r.is_cryptic,
      count(DISTINCT r.peptide_sequence_id)
    from r_ms_peptides_detected_per_prot_per_dataset r
    WHERE r.openprot_release_id = $1
    and r.dataset_id = $2
    GROUP BY r.is_cryptic`,
  [openProtReleaseId, datasetId]
)