from lxml import etree as ET

#pepxml = snakemake.input.pepxml
#filtered_pepxml = snakemake.output.filtered_pepxml

def clean_nondmo_massdiff_from_mods_info(pepxml, filtered_pepxml):
    tree = ET.parse(pepxml)
    root = tree.getroot()

    ns = {"pep": "http://regis-web.systemsbiology.net/pepXML"}

    count=0
    massdiff_missing = []
    for hit in root.findall(".//pep:search_hit", ns):

        mod_info = hit.find("pep:modification_info", ns)
        if mod_info is None:
            continue
        has_ptm = hit.find("pep:ptm_result", ns) is not None

        # --- remove open search mod_aminoacid_mass ---
        to_remove = []

        for mod in mod_info.findall("pep:mod_aminoacid_mass", ns):
            if mod.get("source") == "open search":
                to_remove.append(mod)

        if len(to_remove)>0 and not has_ptm:
            count+=1
            for mod in to_remove:
                mod_info.remove(mod)
            massdiff = hit.get("massdiff")
            massdiff = float(massdiff)
            massdiff_missing.append(massdiff)

    print(f"Filtered out {count} massdiff from modification_info of which min {min(massdiff_missing)} Da - max {max(massdiff_missing)} Da.")

    # write output file
    tree.write(
        filtered_pepxml,
        encoding="utf-8",
        xml_declaration=True
    )