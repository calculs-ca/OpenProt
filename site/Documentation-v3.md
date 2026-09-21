# ORF prediction

The OpenProt pipeline predicts open reading frames (ORF) based on the 3 frame translation of all annotated transcripts for a given species. All ORFs of 30 codons or more, beginning with an AUG start codon, and ending with a stop codon are considered, regardless of the transcript biotype or presence of a canonical coding sequence. The obtained ORFs are classified as (1) refORF if the sequences has already been annotated by source annotations, (2) novel isoform if the translated sequence shares significant homology with an annotated sequence of the same gene, or (3) altORF if the ORF is significantly different from any currently annotated sequence.

All translated sequences from all predicted ORF are subjected to a BLAST search to assess homology to any sequence within the same species. Sequences with an exact match to an annotated protein (refProt) are given the accession from the source annotation. Sequences with an overlap of at least 50% of the query sequence and a bit score over 40 are considered novel isoforms of the annotated refProt and are given an accession number of the form II_XXXXX. The remaining sequences (altProts) are given accession numbers of the form IP_XXXXX. Each protein sequence is given a unique and persistent identifier.

# Mass Spectrometry

## Closed search

## Detailed mass offset

## Peptide assignment rules

## MS score
The mass spectrometry score (MS score) assigned to every protein is used to indicate the level of MS/MS evidence available for the protein. It represents the sum of the number of unique peptides identified within each dataset among both closed and DMO searches.

# RiboSeq

## RiboCrypt and quality metrics

The RiboCrypt (https://ribocrypt.org/) is an aggreagation of RiboSeq datasets interactively integrated into OpenProt 3.0. The Ribosome Protected Fragments (RPF) of each frame are overlayed with OpenProt ORFs. RiboCrypt data is curently not availble for Pan troglodytes, Bos taurus, Ovis aries and Xenopus tropicalis.
Three quality metrics are calculated for each ORF: p-site in frame (PIF), uniformity (UNI) drop-off (DROP) scores (PMID: 35841888). PIF is a proportion of all inferred P-sites within the ORF that fall in the expected reading frame. UNI is the fraction of codons with in-frame P-sites. DROP is a ratio of in-frame P-sites before stop codone to in-frame P-sites before and after a stop codon.

## Translation effitiency

RiboNN (PMID: 39149337) was applied on human and mouse transcripts, wehre some lack predictions due to unusuall 3' and 5' untranslated regions (shown as missing values).

## RS score

TheRSE (Ribo-Seq) score displayed on the search results page and the Translation tab represents the number of quality metrics (see above) satisfied the species-specific threshold. The best RS score is 3/3.

# Conservation

## Orthologs and Paralogs

Orthologous proteins are similar proteins from different species and share a common ancestor gene. Paralogous proteins are similar proteins from different genes within one species.
The phylogenetic conservation analysis was conducted using the InParanoid approach. The InParanoid algorithm (PMID: 25429972) is used to identify ortholog and paralog groups. It involves an all-vs-all Basic Local Alignment Search Tool (BLAST) comparison of all protein sequences in two species.

For example, all proteins from Homo sapiens are compared (BLAST) against all proteins from Pan troglodytes. The algorithm identifies different types of orthologies, including one-to-one (pairwise best reciprocal hit), one-to-many (multiple orthologs to one query protein), many-to-one (all queries matching one ortholog), and many-to-many (all orthologs to all queries). Additionally, the algorithm can identify paralogs within a species. OpenProt applies a significance filter at a bitscore of 40 for an overlap over 50% of the query sequence, as previously published (PMID: 29083303).

## ORBL

ORF Relative Branch Length (ORBL) (PMID: 42092140) measures cross-species conservation of the ORF. ORBLv scores mesures the fraction of phylogenetic branch length where the ORF remains intact (alignes on start and stop codons without frameshifts). ORBLq is the quantile of the ORBLv score among similar untranslated ORFs of the same biotype and similar length. ORBLq measures evolutionary constraint. ORBL v1.0 was applied to OpenProt-inferred human altORFs on three aliment sets: (1) hg38_243primates (243 primate species), (2) hg38_447mammals_supraprimate (302 species, primarily primates and rodents) and (3) hg38_120mammals_placental (116 species from placental mammals). ORBLq was calculated only for altORFs on protein-coding and long non-coding transcripts with consistent biotype. We highly encorage users to manually validate ORBL scores with the crossreferenced aligment viewers.

# Structure prediction

AlphaFold 3 (PMID: 38718835) and OmegaFold v1.1.0 were used to predict the structure of all altProts. AlphaFold was used in cases where an adequate multiple alignment matrix (min 30 sequences), prepared with MMseqs2 (17-b804f), could be constructed and OmegaFold was used for all other sequences. OmegaFold performs better at structure prediction in cases of limited phylogenetic information.

# Intrinsically Disordered Regions

IUPred3 (PMID: 34048569) was used to predict intrinsically disordered regions across all proteins in the OpenProt database. Amino acids with an IUPred3 score >= 0.5 were classified as disordered.

# Short Linear Motifs

The Eukaryotic Linear Motif (ELM) v1.4 ressource (PMID: 37962385) is a database of manually curated studies on protein sequence motifs. Motifs are organized into classes represented by regular expressions. Short Linear motifs (SLiMs) were predicted in all sequences on OpenProt by matching the regular expressions of the classes provided by ELM. Only SLiMs fully contained within intrinsically disordered regions are reported. ELM warns about the possibility of a high false positive rate and calls for caution in the interpretation of the results.

# Protein functional domain prediction

InterProScan (5.77-108.0) was used with default parameters to scan all protein sequences (PMID: 42222668). When significant (e-value<10-3), domain predictions and gene ontology (GO) are reported.

# Subcellular localization prediction

DeepLoc 2.1 (PMID: 38587188) is a neural deep-learning approach to predict the subcellular localisation of protein. The model was trained on a dataset containing human and eukaryotic proteins with experimentally verified annotations of 9 types of sorting signals and 4 subtypes of membrane localization. The entirety of the Openprot 3.0 database was given to DeepLoc 2.1 and its output added to the website with .
