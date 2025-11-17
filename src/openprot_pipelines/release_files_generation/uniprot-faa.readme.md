### Protein FASTA Sequence Header Lines

General format:

```
>Identifier|TX=TaxonomyIdentifier OS=OrganismName GN=GeneName TA= TranscriptAccession PA=ProteinAccession
```

##### Where: 

+ Identifier Proteins annotated in OpenProt have an accession number starting either with IP (for Inferred Protein, i.e. predicted AltProt) or with II (Inferred Isoform, i.e. novel predicted isoform of RefProt). Protein accession numbers for RefProts originate from Ensembl, NCBI RefSeq or UniProtKB annotations. If the "RefProts Included" option is selected, the FASTA file (protein) will contain all RefProt sequences (non-redundant protein sequences from UniProtKB / SwissProt, Ensembl and NCBI RefSeq annotations). When more than one protein accession number is available for one sequence, UniProtKB annotation is used as the Identifier and others are included in the PA field.


+ TX Taxonomy Identifier.

+ OS Organism Name.

+ GN Gene Name.

+ TA Transcript accession number(s) (from Ensembl and/or NCBI RefSeq annotations).

+ PA Protein accession number(s).

test

{% include "prot_fasta_commun.md" %}