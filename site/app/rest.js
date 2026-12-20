import {objectify, sort} from 'radash'


const apiHost = window.openprot_api_host

const apiVersion = "2.0"


export const apiFailureEvent = "openprot-api-failure"

const apiFetch = url => {
    const signalApiFailure = () => window.dispatchEvent(new Event(apiFailureEvent))
    return fetch(url).then(
        res => {
            if (res.status >= 500) {
                signalApiFailure()
            }
            return res
        },
        err => {
            signalApiFailure()
            throw err
        }
    )
}

export const fetchMsWorkSummary = () =>
    apiFetch(`${apiHost}/api/${apiVersion}/ms-work-summary`).then(res => res.json())

export const all_species = [
        {sn: "HS", id:  2, taxid: 9606,
            cn: "Human",
            sc: "Homo Sapiens"},
        {sn: "PT", id:  18, taxid: 9598,
            cn: "Chimp",
            sc: "Pan troglodytes"},
        {sn: "RN", id:  13, taxid: 10116,
            cn: "Rat",
            sc: "Rattus norvegicus"},            
        {sn: "MM", id:  11, taxid: 10090,
            cn: "Mouse",
            sc: "Mus musculus"},
        {sn: "BT", id:  16, taxid: 9913,
            cn: "Cow",
            sc: "Bos taurus"},
        {sn: "OA", id:  20, taxid: 9940,
            cn: "Sheep",
            sc: "Ovis aries"},            
        {sn: "XT", id:  5, taxid: 8364,
            cn: "Xenopus",
            sc: "Xenopus tropicalis"},
        {sn: "DR", id:  6, taxid: 7955,
            cn: "Zebrafish",
            sc: "Danio rerio"},
        {sn: "DM", id:  14, taxid: 7227,
            cn: "Fruitfly",
            sc: "Drosophila melanogaster"},
        {sn: "CE", id:  15, taxid: 6239,
            cn: "Roundworm",
            sc: "Caenorhabditis elegans"},
        {sn: "AT", id:  29, taxid: 3702,
            cn: "Arabidopsis thaliana",
            sc: "Arabidopsis thaliana"},
        {sn: "SC", id:  1, taxid: 559292,
            cn: "Yeast S288c",
            sc: "Saccharomyces cerevisiae S288c"}
    ]


export const all_species_by_sn = objectify(all_species, s => s.sn)

export const all_species_by_id = objectify(all_species, s => s.id)

const speciesQuery = species_sn => path =>
    apiFetch(`${apiHost}/api/${apiVersion}/${species_sn}${path}`).then(res => res.json())

export const fetchDomains = protein_seq_id =>
    apiFetch(`${apiHost}/api/${apiVersion}/proteins/${protein_seq_id}/domains`).then(res => res.json())

export const fetchSlims = protein_seq_id =>
    apiFetch(`${apiHost}/api/${apiVersion}/proteins/${protein_seq_id}/slims`).then(res => res.json())

export const fetchAlphaOmega = protein_seq_id =>
    apiFetch(`${apiHost}/api/${apiVersion}/proteins/${protein_seq_id}/alphaomega`).then(res => res.text())

export const fetchExtSources = (species_sn, protein_seq_id) =>
    apiFetch(`${apiHost}/api/${apiVersion}/${species_sn}/proteins/${protein_seq_id}/external_sources`).then(res => res.json())

export const fetchSubcellLoc = protein_seq_id =>
    apiFetch(`${apiHost}/api/${apiVersion}/proteins/${protein_seq_id}/subcell_location`).then(res => res.json())


// SwissBioPics-cell image for an organism (NCBI taxid) with the given
// subcellular locations highlighted. `goIds` is a comma-separated list of GO
// cellular-component accessions (e.g. "0005737,0005634"); the API returns a
// plain SVG in which each requested location appears as a class named
// GO<accession-with-zeros-stripped> (e.g. GO5737). Returns the raw SVG text.
const swissBiopicsHost = "https://www.swissbiopics.org"
export const fetchSubcellSvg = (taxid, goIds) =>
    apiFetch(`${swissBiopicsHost}/api/${taxid}/go/${goIds}`).then(res => res.text())

export const fetchMsCoverage = (species_sn, protein_seq_id, search = "closed") =>
    apiFetch(`${apiHost}/api/${apiVersion}/${species_sn}/proteins/${protein_seq_id}/ms_coverage?search=${search}`).then(res => res.json())

    
export const fetchEvidenceSummary = (species_sn, protein_seq_id) =>
    apiFetch(`${apiHost}/api/${apiVersion}/${species_sn}/proteins/${protein_seq_id}/evidence_summary`).then(res => res.json())

export const fetchIDRs = protein_seq_id =>
    apiFetch(`${apiHost}/api/${apiVersion}/files/iupred_idr/${protein_seq_id}.csv`).then(res => res.text())

export const getPdbUrl = protein_seq_id => {
    return `${apiHost}/api/${apiVersion}/files/predicted_structures/${protein_seq_id}.pdb`
}

export const fetchRelatedProteins = (species_sn, protein_seq_id) =>
    apiFetch(`${apiHost}/api/${apiVersion}/${species_sn}/proteins/${protein_seq_id}/related_proteins`).then(res => res.json())

export const searchAccessions = (species_sn, query) =>
    speciesQuery(species_sn)(`/pre_search_by_accession/${query}`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }
            return res.map(a => {
                const [text, type_prefix] = a
                switch (type_prefix) {
                    case "g": return {text, type: "gene"}
                    case "t": return {text, type: "transcript"}
                    case "p": return {text, type: "protein"}
                }
        })
        }
    )


export const searchProteins = (species_sn, path_encoded_query) =>
    speciesQuery(species_sn)(`/search_proteins${path_encoded_query}`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res.map(prot_row => {
                const [p, t, g, ga, ua] = prot_row.searchable_accessions.split(";").map(s => s.substring(3, s.length))
                prot_row.searchable_accessions = {
                    p: sort(ua.split(","), i => i).concat(sort(p.split(","), i => i)),
                    t: sort(t.split(","), i => i),
                    g: sort(g.split(","), i => i)
                }
                return  prot_row
            })
        }
    )

export const fetchOrthologs = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/orthologs`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            res.forEach(o => {
                o.subject_species_sn = all_species_by_id[o.subject_species_id].sn
            })

            return res
        }
    )

export const fetchParalogs = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/paralogs`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )

export const fetchOrbl = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/orbl`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )


export const fetchRiboseq = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/riboseq`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )

export const fetchRibocrypt = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/ribocrypt`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )


export const fetchRibocryptDetails = (species_sn, transcript_translation_id) =>
    speciesQuery(species_sn)(`/proteins/${transcript_translation_id}/ribocrypt_details`).then(
        res => {
            if (res && res.details === "Not Found") {
                return null
            }
            // ribocrypt_details returns { coverage, transcript_segments, prot_segments, transcript_sequence, location_chr, strand, bigwig_file }
            return res && typeof res === "object" && !Array.isArray(res) ? res : null
        }
    )


export const fetchTranscripts = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/transcripts`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )


export const fetchProtPsms = (species_sn, protein_seq_id, search = "closed") =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/prot_psms?search=${search}`).then(
        res => {
            
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )


export const fetchProtModsDmo = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/prot_mods_dmo`).then(
        res => {

            if (!res || res.details === "Not Found") {
                return {mods: [], detected_peptides: 0, modified_peptides: 0}
            }

            return res
        }
    )


export const fetchModHeatmapDmo = (species_sn, protein_seq_id) =>
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/mod_heatmap_dmo`).then(
        res => {

            if (!res || res.details === "Not Found") {
                return {group_column: "study_id", rows: [], columns: [], matrix: []}
            }

            return res
        }
    )


export const fetchPsm = (species_sn, psm_id, search = "closed") => 
    speciesQuery(species_sn)(`/psms/${psm_id}?search=${search}`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )

export const fetchUnimod = (species_sn) =>
    speciesQuery(species_sn)(`/unimod`).then(
        res => {
            if (!res || res.details === "Not Found") {
                return []
            }

            return res
        }
    )

export const fetchProtDetails = (species_sn, protein_seq_id) => 
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/details`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )

export const fetchTranscriptProteins = (species_sn, protein_seq_id) => 
    speciesQuery(species_sn)(`/proteins/${protein_seq_id}/transcripts_proteins`).then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            return res
        }
    )

export const fetchGtex = (transcript_acc) => 
    apiFetch(`${apiHost}/api/2.0/gtex/${encodeURIComponent(transcript_acc)}`).then(
        res => {
            if (res.details === "Not Found") {
                return {}
            }

            return res.json()
        }).then(res => {

            const z = res
            const correctedGtex = JSON.parse(
                z.gtex
                .replaceAll('"', '')
                .replaceAll("'", '"')
                .replaceAll("(", "[")
                .replaceAll(")", "]")
            ) // TODO: store valid JSON instead...

            z.gtex = correctedGtex

            return z
        }
    )

export const fetchProteinPDB = (protein_seq_id) =>
    apiFetch(`${apiHost}/api/2.0/files/predicted_structures/${protein_seq_id}.pdb`).then(res =>{
        if(res.ok) {
            return {pdbExists: true, pdbAsText: res.text()}
        }
        else {
            return {pdbExists: false, pdbAsText: null}
        }
    })

export const fetchDownloadFiles = species_sn =>
    speciesQuery(species_sn)("/downloads").then(
        res => {
            if (res.details === "Not Found") {
                return []
            }

            res.forEach(f => {
                f.readmeUrl = `${apiHost}/api/2.0/${species_sn}/downloads/${f.fileName}.readme.html`
                f.zipUrl = `${apiHost}/api/2.0/${species_sn}/downloads/${f.fileName}.zip`
                f.fetchReadme = () => apiFetch(f.readmeUrl).then(res => res.text())
            })

            return res
        }
    )
