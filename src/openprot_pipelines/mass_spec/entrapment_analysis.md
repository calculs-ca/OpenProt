
## Pour exécuter, voici un exemple d'initialisation des variables d'env nécessaires :  

Un environement a été créé pour ce pipeline, il suffit de source les variables d'environement 

```
cd /project/def-xroucou/openprot-v3/ms/
. entrap-env.sh
```

(consulter entrap-env.sh pour comprendre les rudiments d'un Pipeline DryPipe)

À l'étape du développement, il est plus facile d'exécuter les tâches unitairement, pour se faire, utilliser la commande "drypipe task -k <key>". Pour lister les clés la commande list-keys :

```
(venv) [maxl@ip40 ms]$ drypipe list-keys
can-seq.AT
entrap-AT-TnP
can-seq.BT
entrap-BT-TnP
...
```

Il est possible de filter les clés de tâches avec expression GLOB (pas regex, voir glob)

```
(venv) [maxl@ip40 ms]$ drypipe list-keys --filter=*HS*
can-seq.HS
entrap-HS-TnP
entrap-HS-T
entrap-HS-LC
entrap-HS-LCnP
```

```
(venv) [maxl@ip40 ms]$ drypipe list-keys --filter=*HS*
can-seq.HS
entrap-HS-TnP
entrap-HS-T
entrap-HS-LC
entrap-HS-LCnP
```

exécutons la tâche can-seq.SC, puisqu'elle est requise pour entrap-SC-TnP

Note: normalement on laisse DryPipe éxécuter des tâches dans le bon ordre selon les dépendances (avec la commande drypipe run), mais la commande "task", n'a pas cette intelligence. Pour tester unitairement elle est cependant utile.

```
(venv) [maxl@ip40 ms]$ drypipe task -k can-seq.SC --tail 
will prepare instance /project/def-xroucou/openprot-v3/ms/entrap
.drypipe/can-seq.SC/out.log: ================ openprot_pipelines.mass_spec.entrapment_analysis:can_list(/project/def-xroucou/openprot-v3/pg/output/pg_gen-prot-fasta-for-species.SC/proteome-SC.fasta,/project/def-xroucou/openprot-v3/ms/entrap/output/can-seq.SC/canonicals_seq.pkl,{}) ====================
```

## la commande "summary", pour voir l'état des tâches existantes: 

```
(venv) [maxl@ip40 ms]$ drypipe summary 
.drypipe/can-seq.HS/state.completed
.drypipe/can-seq.SC/state.completed
.drypipe/entrap-HS-TnP/state.completed
```



```
(venv) [maxl@ip40 ms]$ drypipe task -k entrap-SC-TnP --tail 
.drypipe/entrap-SC-TnP/out.log: 
.drypipe/entrap-SC-TnP/out.log: ================ step 0 restarted after failure =====================
.drypipe/entrap-SC-TnP/out.log: 
.drypipe/entrap-SC-TnP/out.log: ================ entrap-SC-TnP: /project/def-xroucou/openprot-v3/ms/entrap/.drypipe/entrap-SC-TnP/step-0.sh ====================
.drypipe/entrap-SC-TnP/out.log: ++ kiwi /project/def-xroucou/openprot-v3/pg/output/pg_gen-prot-fasta-for-species.SC/proteome-SC.fasta -l 8 -L 30 -M 2 -u -e trypsin-p -o /project/def-xroucou/openprot-v3/ms/entrap/output/entrap-SC-TnP/digested_db.txt
.drypipe/entrap-SC-TnP/out.log: Performing digestion with:
.drypipe/entrap-SC-TnP/out.log: 
.drypipe/entrap-SC-TnP/out.log: min_length: 8
.drypipe/entrap-SC-TnP/out.log: max_length: 30
.drypipe/entrap-SC-TnP/out.log: enzyme: trypsin-p
.drypipe/entrap-SC-TnP/out.log: max_mass: 4600.0
.drypipe/entrap-SC-TnP/out.log: max_miscleavages: 2
.drypipe/entrap-SC-TnP/out.log: 
.drypipe/entrap-SC-TnP/out.log: List of peptide sequences saved as /project/def-xroucou/openprot-v3/ms/entrap/output/entrap-SC-TnP/digested_db.txt
```