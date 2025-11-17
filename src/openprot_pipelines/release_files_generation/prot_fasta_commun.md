
### Parse rules

Example for MaxQuant :

```
Identifier parse rule (without quotes)  ">(.*)\|"
```

```
Description parse rule (without quotes) ">(.*)"
```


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
