# ORF prediction

The OpenProt pipeline predicts open reading frames (ORFs) using three-frame translation of all annotated transcripts for a given species. All ORFs of 30 codons or more, beginning with an AUG start codon and ending with a stop codon, are considered, regardless of transcript biotype or the presence of a canonical coding sequence. Predicted ORFs are classified as: (1) refORF, if the sequence is already annotated in source annotations; (2) novel isoform, if the translated sequence shares significant homology with an annotated sequence from the same gene; or (3) altORF, if the ORF is significantly different from any currently annotated sequence.

All translated sequences from predicted ORFs are subjected to a BLAST search to assess homology to sequences within the same species. Sequences with an exact match to an annotated protein (refProt) are assigned the accession from the source annotation. Sequences with at least 50% query overlap and a bit score above 40 are considered novel isoforms of the annotated refProt and receive accession numbers of the form `II_XXXXX`. Remaining sequences (altProts) receive accession numbers of the form `IP_XXXXX`. Each protein sequence is assigned a unique, persistent identifier.

# Mass spectrometry

## Closed search

## Detailed mass offset

## Peptide assignment rules

## MS score

The mass spectrometry score (MS score) assigned to each protein indicates the level of MS/MS evidence available for that protein. It represents the sum of unique peptides identified within each dataset across both closed and DMO searches.

# RiboSeq

## RiboCrypt and quality metrics

RiboCrypt (https://ribocrypt.org/) is an aggregation of RiboSeq datasets interactively integrated into OpenProt 3.0. Ribosome-protected fragments (RPFs) from each frame are overlaid with OpenProt ORFs. RiboCrypt data are currently unavailable for *Pan troglodytes*, *Bos taurus*, *Ovis aries*, and *Xenopus tropicalis*.

Three quality metrics are calculated for each ORF (PMID: 35841888): p-site in frame (PIF), uniformity (UNI), and drop-off (DROP). PIF is the proportion of inferred P-sites within the ORF that fall in the expected reading frame. UNI is the fraction of codons with in-frame P-sites. DROP is the ratio of in-frame P-sites before the stop codon to in-frame P-sites before and after the stop codon.

## Translation efficiency

RiboNN (PMID: 39149337) was applied to human and mouse transcripts. Some transcripts lack predictions due to unusual 3' and 5' untranslated regions (shown as missing values).

## RS score

The RSE (Ribo-Seq) score displayed on the search results page and in the Translation tab represents the number of quality metrics (see above) that satisfy species-specific thresholds. The best RS score is 3/3.

# Conservation

## Orthologs and paralogs

Orthologous proteins are similar proteins from different species that share a common ancestral gene. Paralogous proteins are similar proteins from different genes within the same species.

Phylogenetic conservation analysis was conducted using the InParanoid approach. The InParanoid algorithm (PMID: 25429972) identifies ortholog and paralog groups through an all-vs-all BLAST comparison of protein sequences from two species.

For example, all proteins from *Homo sapiens* are compared against all proteins from *Pan troglodytes*. The algorithm identifies one-to-one (pairwise best reciprocal hit), one-to-many, many-to-one, and many-to-many orthologies. It can also identify paralogs within a species. OpenProt applies a significance filter of bit score >= 40 with overlap > 50% of the query sequence, as previously published (PMID: 29083303).

## ORBL

ORF Relative Branch Length (ORBL) (PMID: 42092140) measures cross-species conservation of an ORF. ORBLv measures the fraction of phylogenetic branch length over which the ORF remains intact (aligned on start and stop codons without frameshifts). ORBLq is the quantile of the ORBLv score among similar untranslated ORFs of the same biotype and comparable length, and reflects evolutionary constraint.

ORBL v1.0 was applied to OpenProt-inferred human altORFs on three alignment sets: (1) `hg38_243primates` (243 primate species), (2) `hg38_447mammals_supraprimate` (302 species, primarily primates and rodents), and (3) `hg38_120mammals_placental` (116 placental mammal species). ORBLq was calculated only for altORFs on protein-coding and long non-coding transcripts with consistent biotype. We strongly encourage users to manually validate ORBL scores with the cross-referenced alignment viewers.

# Structure prediction

AlphaFold 3 (PMID: 38718835) and OmegaFold v1.1.0 were used to predict structures for all altProts. AlphaFold was used when an adequate multiple-sequence alignment matrix (minimum 30 sequences), generated with MMseqs2 (17-b804f), could be constructed. OmegaFold was used for all other sequences and generally performs better when phylogenetic information is limited.

# Intrinsically disordered regions

IUPred3 (PMID: 34048569) was used to predict intrinsically disordered regions across all proteins in the OpenProt database. Amino acids with an IUPred3 score >= 0.5 were classified as disordered.

# Short linear motifs

The Eukaryotic Linear Motif (ELM) v1.4 resource (PMID: 37962385) is a database of manually curated studies on protein sequence motifs. Motifs are organized into classes represented by regular expressions. Short linear motifs (SLiMs) were predicted for all OpenProt sequences by matching ELM class regular expressions. Only SLiMs fully contained within intrinsically disordered regions are reported. ELM warns of a potentially high false-positive rate; results should therefore be interpreted with caution.

# Protein functional domain prediction

InterProScan (5.77-108.0) was run with default parameters to scan all protein sequences (PMID: 42222668). Significant domain predictions (e-value < 10^-3) and associated Gene Ontology (GO) annotations are reported.

# Subcellular localization prediction

DeepLoc 2.1 (PMID: 38587188) is a deep-learning method for predicting protein subcellular localization. The model was trained on a dataset of human and eukaryotic proteins with experimentally verified annotations covering 9 sorting-signal types and 4 membrane-localization subtypes. The full OpenProt 3.0 database was analyzed with DeepLoc 2.1, and the resulting predictions were integrated into the website.
