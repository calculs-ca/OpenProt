import re
from pyteomics import mass
import math
import pandas as pd


def insert_terminal_mod(modified_peptide, ptm_mass, terminus):
    if terminus == "n":
        return f"n[{ptm_mass}]{modified_peptide}"
    if terminus == "c":
        return f"{modified_peptide}c[{ptm_mass}]"
    return modified_peptide
    
def pepxml_term_mass_correct(ptm_mass, the_terminus):
    if the_terminus=='n':
        return str( float(ptm_mass) + mass.calculate_mass(formula='H') )
    elif the_terminus=='c':
        return str( float(ptm_mass) + mass.calculate_mass(formula='HO') )
    else:
        raise ValueError(f"Unknown terminus: {the_terminus}")
    
def round_up_decimals(number, decimals=0):
    factor = 10 ** decimals
    return math.ceil(number * factor) / factor

def add_unimod_table(file):
    df=pd.read_csv(file,sep="\t")
    df["pepxml_nterm"] = df.apply(lambda x: 
                             round_up_decimals( x["monoisotopic_mass"] + mass.calculate_mass(formula='H') , 5)
                             if x["specificity"]=="N-term" or "modnaa" in x["modificationType"]
                             else None, axis=1)
    df["pepxml_cterm"] = df.apply(lambda x: 
                                round_up_decimals( x["monoisotopic_mass"] + mass.calculate_mass(formula='H2O') , 5)
                                if x["specificity"]=="C-term" or "modcaa" in x["modificationType"] else 
                                None, axis=1)
    df["pepsh_nterm"] = df.apply(lambda x: x["monoisotopic_mass"]+ mass.calculate_mass(formula='H') if x["specificity"]=="N-term" or "modnaa" in x["modificationType"] else None, axis=1)
    df["pepsh_cterm"] = df.apply(lambda x: x["monoisotopic_mass"]+ mass.calculate_mass(formula='HO') if x["specificity"]=="C-term" or "modcaa" in x["modificationType"] else None, axis=1)
    return df

def pepxml_fixvar_term_mass_correct(term_mass, the_terminus, unimod_table):
    m=float(term_mass) ; t=the_terminus+"term"
    closest_row = unimod_table.loc[(unimod_table[f"pepxml_{t}"] - (m)).abs().idxmin()]
    match_narrow = abs(closest_row[f"pepxml_{t}"]-m)>=mass.calculate_mass(formula='H2O')
    #print(closest_row)
    if match_narrow:
        print(t, m, closest_row)
        raise ValueError(f"Cannot find closest predicted pepxml value for pepxml {t} mass {m}")
    pepsh_map=closest_row[f"pepsh_{t}"]
    if pd.isna(pepsh_map):
        print(t, m, closest_row)
        raise ValueError(f"nan for {t} mass {m}")
    return round_up_decimals(pepsh_map, 4)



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
    stats,
    unimod_table
):


    ptm_mass_match = re.search(r'ptm_mass="([^"]+)"', block)
    localization_match = re.search(r'localization_peptide="([^"]+)"', block)
    peptide_match = re.search(r'peptide="([^"]+)"', block)

    if not (ptm_mass_match and localization_match and peptide_match):
        return block
    
    cterm_match = re.search(r'mod_cterm_mass="([^"]+)"', block)
    nterm_match = re.search(r'mod_nterm_mass="([^"]+)"', block)

    if not (cterm_match or nterm_match):
        stats["skipped_nonterm_modblock"] += 1
        return block
    else:
        stats["is_term_modblock"] += 1
    
    # just rewrite existing masses retrieving most plausible PeptideShaker-compatible mass
    stats["rewrite_term_block"] += 1
    candidates = []
    if cterm_match:
        the_terminus = "c"
        term_mass = cterm_match.group(1)
        corrected_mass = pepxml_fixvar_term_mass_correct(term_mass, the_terminus, unimod_table)
        candidates.append(
            {
                "terminus": the_terminus,
                "corrected_mass": corrected_mass,
                "xml_position": None,
            }
        )
    if nterm_match:
        the_terminus = "n"
        term_mass = nterm_match.group(1)
        corrected_mass = pepxml_fixvar_term_mass_correct(term_mass, the_terminus, unimod_table)
        candidates.append(
            {
                "terminus": the_terminus,
                "corrected_mass": corrected_mass,
                "xml_position": None,
            }
        )

    mod_info_match = re.search(
        r'<modification_info[^>]*modified_peptide="([^"]+)"',
        block
    )

    for candidate in candidates:

        corrected_mass = candidate["corrected_mass"]
        terminus = candidate["terminus"]

        if mod_info_match:
            if terminus:
                mod_info_tag_match = re.search(r'(<modification_info[^>]*>)', block)

                mod_info_tag = mod_info_tag_match.group(1)

                #new_modified = insert_terminal_mod(existing_modified, corrected_mass, terminus)
                if re.search(rf'\bmod_{terminus}term_mass="[^"]+"', mod_info_tag):
                    new_tag = re.sub(
                        rf'\bmod_{terminus}term_mass="[^"]+"',
                        f'mod_{terminus}term_mass="{corrected_mass}"',
                        mod_info_tag
                    )


                block = block.replace(mod_info_tag, new_tag, 1)

                # remove only tags that contain source="open search"
                # that are terminal
                mod_match = re.search(
                    r'<mod_aminoacid_mass\b[^>]*\bposition="(\d+)"[^>]*\bsource="open search"',
                    block
                )
                if mod_match:
                    mod_position = int(mod_match.group(1))
                    peptide_length = len(peptide_match.group(1))
                    # remove only if it was overwritten
                    if (mod_position == 1 and terminus=="n") or (mod_position >= peptide_length and terminus=="c"):
                        block = re.sub(
                            r'<mod_aminoacid_mass\b[^>]*\bsource="open search"[^>]*/>',
                            '',
                            block
                        )

                return block
        
    return block


def process_file(input_path, output_path, unimod_table_path):

    with open(input_path, "r") as f:
        content = f.read()

    unimod_table = add_unimod_table(unimod_table_path)

    stats = {
        "is_term_modblock": 0,
        "rewrite_term_block":0,
        "skipped_nonterm_modblock": 0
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
                unimod_table
            )

    new_content = "".join(blocks)

    with open(output_path, "w") as f:
        f.write(new_content)

    print("fix_ptm_pepxml summary:")
    print(f"  is_term_modblock: {stats['is_term_modblock']}")
    print(f"  rewrite_term_block: {stats['rewrite_term_block']}")


#pepxml_fixed = snakemake.input.pepxml
#pepxml_fixed_ptm = snakemake.output.pepxml_ptm
#
#process_file(pepxml_fixed, pepxml_fixed_ptm)
