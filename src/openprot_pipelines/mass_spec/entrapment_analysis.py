


def normalize_enzyme(enzyme):
    if "Trypsin" in enzyme:
        enz = 'T'
    elif "Chymotrypsin" in enzyme:
        enz = "CT"
    elif "Glu-C" in enzyme:
        enz = "GC"
    elif "Lys-C" in enzyme:
        enz = "LC"
    elif enzyme == '':
        enz = ''
    elif enzyme == 'Trypsin (no P rule), Chymotrypsin':
        enz = "TnP-CT"
    else:
        return 'NA'

    if '(no P rule)' in enzyme:
        enz += 'nP'
    return enz
