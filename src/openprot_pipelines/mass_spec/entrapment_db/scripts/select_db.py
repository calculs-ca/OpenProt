def get_db(row, seeds):

    def enzyme(enzyme):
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
    

    def specie(specie):
        return (specie.split(' ')[0][0] + specie.split(' ')[0][0]).upper()

    enzyme = enzyme(row['enzyme list'])
    specie = specie(row['specie_name'])

    db_list = [f"/openprot-pipelines-ssd/entrapment_db/{specie}/{specie}_{enzyme}.fa"]
    db_list += [f"/openprot-pipelines-ssd/entrapment_db/{specie}/{specie}_{enzyme}_{seed}.fa" for seed in seeds]     
    
    return db_list
