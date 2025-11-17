### Nucleotide FASTA Sequence Header Lines

General format:

```
>Identifier|TX=TaxonomyIdentifier OS=OrganismName GN=GeneName TA= TranscriptAccession PA=ProteinAccession
```

##### Where: 

+ Identifier is the Protein accession number (ID). Proteins annotated in OpenProt have an accession number starting either with IP (for Inferred Protein, i.e. predicted AltProt) or with II (Inferred Isoform, i.e. novel predicted isoform of RefProt). Protein accession numbers for RefProts originate from Ensembl, NCBI RefSeq or UniProtKB annotations.

+ TX Taxonomy Identifier.

+ OS Organism Name.

+ GN Gene Name.

+ TA Transcript accession number(s) (from Ensembl and/or NCBI RefSeq annotations).

+ PA Protein accession number(s).


Examples of OpenProt headers:

```
>IP_066148.1|TX=9606 OS=Human GN=SLC44A5 TA=NM_001130058.1,ENST00000370859 PA=IP_066148.1
 ^              ^        ^         ^        ^                                  ^             
Identifier     Taxonomy  Organism  Gene     Transcript accession(s)    Protein accession(s) 
```

```
>II_057405.1|TX=9606 OS=Human GN=CPSF3L TA=NM_001256460.1 PA=II_057405.1
 ^               ^       ^         ^        ^                  ^             
Identifier  Taxonomy  Organism   Gene Transcript accession(s) Protein accession(s)

```

```
>ENSP00000484222|TX=9606 OS=Human GN=CDK11B TA=ENST00000611150 PA=ENSP00000484222,A0A087X1I0
 ^                ^         ^         ^        ^                     ^             
Identifier        Taxonomy  Organism  Gene Transcript accession(s)  Protein accession(s)
```

```
>XP_006711061.1|TX=9606 OS=Human GN=KIAA1751 TA=XM_006710998.1 PA=XP_006711061.1
 ^                 ^         ^         ^        ^                  ^             
Identifier      Taxonomy  Organism   Gene Transcript accession(s)  Protein accession(s)
```
