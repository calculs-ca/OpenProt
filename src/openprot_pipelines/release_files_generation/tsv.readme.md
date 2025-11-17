
### TSV Header columns



| Column                         | Description                                                                                                         |
|--------------------------------|---------------------------------------------------------------------------------------------------------------------|
| protein accession              | Protein accession numbers. Proteins annotated in OpenProt have an accession number starting either with IP (for Inferred Protein, i.e. predicted AltProt) or with II (Inferred Isoform, i.e. novel predicted isoform of RefProt). Protein accession numbers for RefProts originate from Ensembl, NCBI RefSeq or UniProtKB annotations. |
| protein accession (others)     | Protein accession numbers (others). |
| protein type                   | Protein type:  Protein type (AltProt, RefProt or Isoform). AltProts are predicted proteins from translation of AltORFs (mRNA or ncRNA). RefProts are proteins from translation of reported CDSs (mRNA). Isoforms are novel predicted proteins from translation of AltORFs (mRNA or ncRNA) that share a clear sequence homology with a RefProt from the same gene. |
| protein length (a.a.)          | Protein length (amino acids).                                                                                       |
| molecular weight (kDa)         | Protein molecular weight (kDa).                                                                                     |
| isoelectric point              | Isoelectric point predicted using BioPerl v1.006924.                                                                |
| frame                          | Reading frame (+1, +2 or +3). The reading frame for the three-nucleotide codons is determined with respect to the first nucleotide of each transcript (+1 reading frame). AltORFs completely nested within CDSs must be in a different reading frame than the CDSs. AltORFs present in UTRs or in ncRNAs may be in any of the 3 reading frames. |
| gene symbol                    | Gene symbol.                                                                                                        |
| chr                            | Chromosome.                                                                                                         |
| start genomic coordinates      | ATG genomic coordinates (1-start, fully-closed). Genomic coordinates of the predicted AltORF or the annotated CDS from the first nucleotide of the start codon to the last nucleotide of the stop codon. |
| stop genomic coordinates       | Stop genomic coordinates (1-start, fully-closed). Genomic coordinates of the predicted AltORF or the annotated CDS from the first nucleotide of the start codon to the last nucleotide of the stop codon. |
| strand                         | Strand (+ or -).                                                                                                    |
| transcript accession           | Transcript accession numbers from Ensembl or NCBI RefSeq annotations.                                               |
| type                           | Type of transcript (mRNA or ncRNA).                                                                                 |
| localization                   | AltORF localization in a specific transcript. Within mRNAs, the localization of AltORFs is defined according to the localization of the predicted TIS with respect to the annotated CDS TIS, and there are three possible localizations: "5'UTR", "CDS" and "3'UTR". For AltORFs within ncRNAs, the localization is indicated "-". |
| start transcript coordinates   | AUG transcript coordinates (1-start, fully-closed). Transcript coordinates of the predicted AltORF or the annotated CDS from the first nucleotide of the start codon to the last nucleotide of the stop codon (1 = first nucleotide of the transcript). |
| stop transcript coordinates    | Stop transcript coordinates (1-start, fully-closed). Transcript coordinates of the predicted AltORF or the annotated CDS from the first nucleotide of the start codon to the last nucleotide of the stop codon (1 = first nucleotide of the transcript). |
| MS score                       | Mass spectrometry score: Sum of unique peptide per study.                                                           |
| TE Translation Event score     | Number of studies with at least one significant detection of translation.
| Orthology Across 10 Species #:Species Names    | Conservation score (0-10): Number and name of species with at least one ortholog. Names are abbreviated using the first letters of the species and subspecies names (e.g. Rattus norvegicus = RN).
| Kozak motif                    | If the simplified Kozak sequence, RNNATGG (where R = A or G) derived from Kozak M, 1981 and 2002 (PMID: <a href='https://www.ncbi.nlm.nih.gov/pubmed/7301588'>7301588</a>,<a href='https://www.ncbi.nlm.nih.gov/pubmed/12459250'>12459250</a>), is present (+) or not (-).                                               |
| High-efficiency TIS motif      | If the high-efficiency TIS motif (RYMRMVAUGGC, where Y = U or C, M = A or C, R = A or G, and V = A, C, or G) derived from Noderer WL et al., 2014 (PMID: <a href="https://www.ncbi.nlm.nih.gov/pubmed/25170020">25170020</a>) is present (+) or not (-). | 
| Domains                        | Number of predicted domains (InterProScan 5.14-53.0).                                                               |
