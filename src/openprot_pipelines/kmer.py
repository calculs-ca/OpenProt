from collections import defaultdict


def build_kmer_index(sequences, k):
    kmer_index = defaultdict(set)
    for seq in sequences:
        for i in range(len(seq) - k + 1):
            kmer = seq[i:i+k]
            kmer_index[kmer].add(seq)
    return kmer_index

def create_kmer_matcher(strs, k):
    kmer_index = build_kmer_index(strs, k)

    def match(query_str):
        if len(query_str) < k:
            raise Exception(f"lengths < {k} no supported: {query_str}")
        else:
            fragment = query_str[:k]
            candidates = kmer_index.get(fragment, set())
            for candidate in candidates:
                if query_str in candidate:
                    return candidate
            return None

    return match



def test_kmer():
    initial_strs = ["__ABC__", "ABC__", "__ABC", "ABC", "000000"]
    k = 3
    match = create_kmer_matcher(initial_strs, k)

    # Cas nominaux existants
    assert match("ABC") in initial_strs
    assert match("_AB") in ["__ABC__", "__ABC"]
    assert match("XYZ") is None

    # Edge Case 1 : Chaîne vide (Doit renvoyer None, pas une exception)
    assert match("") is None

    # Edge Case 2 : Premier fragment valide, mais reste de la chaîne faux (Faux positif)
    assert match("ABC_FAUX") is None

    # Edge Case 3 : Chaîne plus longue que le candidat de l'index
    assert match("ABC__LONGR_QU_INDEX") is None

    # Edge Case 4 : Sensibilité à la casse
    assert match("abc") is None

    # Vérification de l'exception
    exception_raised = False
    try:
        match("AB")
    except Exception as e:
        if str(e) == f"lengths < {k} no supported: AB":
            exception_raised = True
            
    assert exception_raised

    print("all test passed")


# Exécution directe
if __name__ == "__main__":
    test_kmer()
