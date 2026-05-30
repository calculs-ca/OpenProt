import re
from pyteomics import mass


def insert_terminal_mod(modified_peptide, ptm_mass, terminus):
    if terminus == "n":
        return f"n[{ptm_mass}]{modified_peptide}"
    if terminus == "c":
        return f"{modified_peptide}c[{ptm_mass}]"
    return modified_peptide
    
def pepxml_term_mass_correct(ptm_mass, the_terminus): #corrected_mass, the_terminus, specific_c=False
    if the_terminus=='n':
        return str( float(ptm_mass) + mass.calculate_mass(formula='H') )
    elif the_terminus=='c':
        return str( float(ptm_mass) + mass.calculate_mass(formula='HO') )#- mass.calculate_mass(formula='H'))
    else:
        raise ValueError(f"Unknown terminus: {the_terminus}")

def resolve_mapping(
    ptm_mass,
    the_terminus
):
    candidates = []
    corrected_mass = pepxml_term_mass_correct(ptm_mass, the_terminus)
    candidates.append(
        {
            "terminus": the_terminus,
            "corrected_mass": corrected_mass,
            "xml_position": None,
        }
    )

    return candidates or None


def process_block(
    block,
    stats
):

    ptm_mass_match = re.search(r'ptm_mass="([^"]+)"', block)
    localization_match = re.search(r'localization_peptide="([^"]+)"', block)
    peptide_match = re.search(r'peptide="([^"]+)"', block)

    if not (ptm_mass_match and localization_match and peptide_match):
        return block
    
    cterm_match = re.search(r'mod_cterm_mass="([^"]+)"', block)
    nterm_match = re.search(r'mod_nterm_mass="([^"]+)"', block)

    if cterm_match:
        the_terminus = "c"
    elif nterm_match:
        the_terminus = "n"
    else:
        stats["skipped_nonterm_modblock"] += 1
        return block

    ptm_mass = ptm_mass_match.group(1)

    if the_terminus is None:
        raise ValueError("Term group is not matched.")

    candidates = resolve_mapping(
        ptm_mass,
        the_terminus

    )

    if candidates is None:
        stats["skipped_nonterm_modblock"] += 1
        return block

    mod_info_match = re.search(
        r'<modification_info[^>]*modified_peptide="([^"]+)"',
        block
    )

    if mod_info_match:
        existing_modified = mod_info_match.group(1)
    else:
        existing_modified = None

    selected_candidate = None

    for candidate in candidates:
        corrected_mass = candidate["corrected_mass"]
        terminus = candidate["terminus"]

        if terminus:
            selected_candidate = candidates[0]
            break
        
    if not selected_candidate:
        return block

    corrected_mass = selected_candidate["corrected_mass"]
    terminus = selected_candidate["terminus"]

    if mod_info_match:
        if terminus:
            mod_info_tag_match = re.search(r'(<modification_info[^>]*>)', block)
            if not mod_info_tag_match:
                print('L414')
                stats["skipped_ambiguous_mapping"] += 1
                return block

            mod_info_tag = mod_info_tag_match.group(1)

            #new_modified = insert_terminal_mod(existing_modified, corrected_mass, terminus)
            mod_term_mass = f' mod_{terminus}term_mass="{corrected_mass}"'
            if re.search(rf'\bmod_{terminus}term_mass="[^"]+"', mod_info_tag):
                stats["rewriten_mod_term_mass"] += 1
                new_tag = re.sub(
                    rf'\bmod_{terminus}term_mass="[^"]+"',
                    f'mod_{terminus}term_mass="{corrected_mass}"',
                    mod_info_tag
                )
            else:
                new_tag = mod_info_tag[:-1] + f'{mod_term_mass}>'

            new_tag = re.sub(
                r'modified_peptide="[^"]+"',
                f'modified_peptide="{existing_modified}"',
                new_tag
            )


            block = block.replace(mod_info_tag, new_tag, 1)

            # remove only tags that contain source="open search"
            block = re.sub(
                r'<mod_aminoacid_mass\b[^>]*\bsource="open search"[^>]*/>',
                '',
                block
            )

            stats["rewritten_blocks"] += 1
            return block
        
    return block


def process_file(input_path, output_path):

    with open(input_path, "r") as f:
        content = f.read()

    stats = {
        "rewritten_blocks": 0,
        "rewriten_mod_term_mass": 0,
        "skipped_ambiguous_mapping" : 0,
        "skipped_nonterm_modblock" : 0
    }

    blocks = re.split(
        r'(<search_hit.*?</search_hit>)',
        content,
        flags=re.DOTALL
    )

    for i in range(len(blocks)):
        if blocks[i].startswith("<search_hit"):
            blocks[i] = process_block(
                blocks[i],
                stats,
            )

    new_content = "".join(blocks)

    with open(output_path, "w") as f:
        f.write(new_content)

    print("fix_ptm_pepxml summary:")
    print(f"  rewritten_blocks: {stats['rewritten_blocks']}")
    print(f"  rewriten_mod_term_mass: {stats['rewriten_mod_term_mass']}")
    print(f"  skipped_ambiguous_mapping: {stats['skipped_ambiguous_mapping']}")
    print(f"  skipped_nonterm_modblock: {stats['skipped_nonterm_modblock']}")


#pepxml_fixed = snakemake.input.pepxml
#pepxml_fixed_ptm = snakemake.output.pepxml_ptm
#
#process_file(pepxml_fixed, pepxml_fixed_ptm)
