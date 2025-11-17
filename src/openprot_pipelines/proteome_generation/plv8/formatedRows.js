


const gtfRows = (openprotReleaseId, assemblyId, limit) => {

  const r = plv8.execute(`
    SELECT
      t.coord_hash,
      t.contig_accession,
      t.accession
    from r_transcript t
    WHERE t.openprot_release_id = $1 and t.assembly_id = $2
    GROUP BY t.coord_hash
    ${limit ? '' : `limit ${limit}`}
    `
    [openprotReleaseId, assemblyId]
  )


}