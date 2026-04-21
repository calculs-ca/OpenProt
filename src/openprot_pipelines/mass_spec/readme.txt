

```

cd /project/def-xroucou/openprot-v3/ms/HS-1-TCGA_BRCA

. env-HS-1-TCGA_BRCA.sh

python3 -m dry_pipe.cli task -k ms-HS-TCGA_BRCA-TCGA_BH-A0EE_AO-A0J9_BH-A0E0_117C_P_BI_20130426_H-JQ_f10.TnP-s1 --tail --regen

```




# Recipe for virtual environment creation, on CC cluster

```
module --force purge
module load StdEnv/2023
module load gcc/12.3
module load python/3.11
module load scipy-stack/2026a
module load arrow/23.0.1

python3 -m venv venv

. ./venv/bin/activate

pip install scikit_learn=1.8.0
```


```
pip install -e .
```

```
pip install ms2rescore
```