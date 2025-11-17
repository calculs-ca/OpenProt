OpenProt database
------------------
{% if openProtRelease == 0 %}
## Warning: this file is part of a nightly release 

#### generated on {{openProtReleaseDateWithTime}}

#### Nightly release files are pre-release files used by developers and contain new features or data that will eventually lead to a final stable release. They may contain bugs and/or not be fully validated and thus should not be used for publishing purposes.

{% else %}
OpenProt release {{openProtRelease}} - {{openProtReleaseDateLong}}
{% endif %}

OpenProt enables improved mapping of the proteome. In addition to currently annotated
CDSs and proteins, OpenProt displays the sequence, functional annotation and expression
evidence of previously hidden alternative ORFs (AltORFs) and their corresponding alternative proteins (AltProts).

+ File: {{fileName}}
+ Species: {{speciesName}}
{% if refsAreUniprot %}
+ RefProts: Uniprot release {{uniprotRelease}}
{% endif %}
+ Annotation: {{annotationListDisplay}}
{# on écris un texte selon qu'on filtre en fonction du nombre de peptide uniques détectés#}
{% if minPep is none and proteinTypes == "refprots" %}
+ This file contains all RefProt sequences, i.e., non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations.
{% elif minPep is none and proteinTypes == "altprots+isoforms" %}
+ This file contains all predicted AltProts and Isoforms, with or without supporting evidence.
{% elif minPep is none and proteinTypes == "refprots+altprots+isoforms" %}
+ This file contains all predicted AltProts and Isoforms and all RefProt sequences, i.e., non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations with or without experimental evidence
{% elif minPep == 2 and proteinTypes == "altprots+isoforms"%}
+ This file contains AltProts and Isoforms for which at least 2 unique peptides has been detected by MS. 
{% elif minPep == 1 and proteinTypes == "altprots+isoforms"%}
+ This file contains AltProts and Isoforms for which at least one unique peptide has been detected by MS.
{% elif minPep == 2 %}
+ This file contains AltProts and Isoforms for which at least 2 unique peptides has been detected by MS and all RefProt sequences, i.e., non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations.
{% elif minPep == 1 %}
+ This file contains AltProts and Isoforms for which at least one unique peptide has been detected by MS and all RefProt sequences, i.e., non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations.
{% elif proteinTypes == "refprots" %}
+ This file contains all RefProt sequences, i.e., non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations.
{% else %}
+ This file contains all predicted AltProts and Isoforms and all RefProt sequences, i.e., non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations with or without experimental evidence.
{% endif %}
+ File type: {{fileType}}


{{SECTION_SPECIFIC_FOR_FILE_TYPE}}

This file can be downloaded [here](http://openprot.org/download/files/{{openProtRelease}}/{{fileName}}.zip)

A selection of files that are available for download is available [here](http://openprot.org/p/download)

### Difference between RefProts, AltProts and Isoforms 

+ RefProts are proteins translated from annotated CDSs found in transcripts classified as mRNAs.

+ AltProts are predicted proteins translated from alternative ORFs (AltORFs) found in transcripts classified as mRNAs or from unannotated AltORFs found in transcripts classified as non-coding RNAs (ncRNAs). Within mRNAs, an altORF may be present in the UTRs or overlapping the annotated CDS in a frameshifted reading frame.

+ Isoforms are novel predicted proteins translated from alternative ORFs (AltORFs) found in transcripts classified as mRNAs or from unannotated AltORFs found in transcripts classified as non-coding RNAs (ncRNAs) that share a clear sequence homology with a RefProt from the same gene.

### File Naming Scheme

```
The files are consistently named following this pattern:
    <species>-openprot-<version>-<refprots AND/OR altprots and isoforms>-<supporting evidence (MS) (IF ALL -> "all")>-<annotation>-<uniprot YES/NO (IF NO -> EMPTY)>.fasta.zip
    <species>-openprot-<version>-<refprots AND/OR altprots and isoforms>-<supporting evidence (MS) (IF ALL -> "all")>-<annotation>-<uniprot YES/NO (IF NO -> EMPTY)>.tsv.zip

<species>:       The systematic name of the species.
<version> :      OpenProt release version
<refprot AND/OR altprot and isoforms> : Reference and/or alternative proteins
<supporting evidence (MS)>: Mass spectrometry detection evidence of alternative proteins and isoforms newly annotated in OpenProt
<annotations>: Genome annotations

fasta (protein) : All files in these directories are FASTA database files with protein sequences
fasta (dna) : All files in these directories are FASTA database files with DNA sequences
tsv: All files in these directories are tsv database files
```

Entries in file: {{entryCount}}

### DISCLAIMER

We make no warranties regarding the correctness of the data, and accept no
liability for damages resulting from its use. We cannot provide unrestricted
permission regarding the use of the data, as some data may be covered by patents
or other rights.

Any medical or genetic information is provided for research, educational and
informational purposes only. It is not in any way intended to be used as a
substitute for professional medical advice, diagnosis, treatment or care.
