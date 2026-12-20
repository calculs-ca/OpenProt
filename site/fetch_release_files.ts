/**
 *  Copies metadata.json and the readmes of the Latest openprot-releases release into the built site,
 *  as _site/release-files/{species_sn}/..., read by the Downloads page.
 *  Run after the Lume build.
 */
const latest = "https://github.com/calculs-ca/openprot-releases/releases/latest/download"

const fetchOk = async (url: string) => {
    const res = await fetch(url)
    if (!res.ok) {
        throw new Error(`${res.status} on ${url}`)
    }
    return res
}

const metadataBySpecies = await (await fetchOk(`${latest}/metadata.json`)).json()

for (const [sn, files] of Object.entries(metadataBySpecies)) {
    const dir = `_site/release-files/${sn}`
    await Deno.mkdir(dir, {recursive: true})
    await Deno.writeTextFile(`${dir}/metadata.json`, JSON.stringify(files))

    for (const {fileName} of files as {fileName: string}[]) {
        const readme = `${fileName}.readme.html`
        await Deno.writeTextFile(`${dir}/${readme}`, await (await fetchOk(`${latest}/${readme}`)).text())
    }
}
