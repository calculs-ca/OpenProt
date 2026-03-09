 """
Snakemake pipeline for structural prediction
Author:
Date: 2026-02-26

Workflow:
1. generate_batches — split input FASTA into short/med/long batches
2. alphafold3_data — MSA generation per batch (CPU)
3. filter_msa — split each batch into high-MSA / low-MSA proteins
4. alphafold3_gpu — inference on high-MSA proteins (GPU, scaled by batch type)
omegafold — inference on low-MSA proteins (GPU)
5. summary — per-batch PDB counts
"""







import os

WORKDIR = os.path.dirname(os.path.abspath(__file__))

configfile: "config.yaml"

# ---------------------------------------------------------------------------
# Path helper — expand relative paths from WORKDIR
# ---------------------------------------------------------------------------

def _expand_path(path):
"""Expand ~ and make relative paths relative to WORKDIR."""
path = os.path.expanduser(path) # Handle ~
if not os.path.isabs(path):
path = os.path.join(WORKDIR, path)
return path

# ---------------------------------------------------------------------------
# Resource helpers
# ---------------------------------------------------------------------------

GPU_CONFIG = {
"short": {"gpu": 1, "mem": 32000, "time": 720}, # 1 GPU, 32 GB, 12 h
"med": {"gpu": 2, "mem": 64000, "time": 1440}, # 2 GPU, 64 GB, 24 h
"long": {"gpu": 4, "mem": 128000, "time": 2880}, # 4 GPU, 128 GB, 48 h
}

def _gpu_cfg(wildcards):
"""Look up GPU tier from the batch prefix (short_1 → short)."""
return GPU_CONFIG.get(wildcards.batch.split("_")[0], GPU_CONFIG["med"])

# ---------------------------------------------------------------------------
# Input functions — resolve *after* the generate_batches checkpoint
# ---------------------------------------------------------------------------

def _all_done_flags(wildcards):
"""Request .done flags for every batch from BOTH AlphaFold3 and OmegaFold.
Because every batch always produces both flags (rules skip gracefully
when their input file is empty), the DAG is fully deterministic after
the checkpoint — no os.path.exists() needed at DAG-build time."""
ck = checkpoints.generate_batches.get()
with open(ck.output.batch_list) as fh:
batches = [l.strip() for l in fh if l.strip()]
return expand("output/alphafold/{b}/.done", b=batches) + \
expand("output/omegafold/{b}/.done", b=batches)

# ---------------------------------------------------------------------------
# Target
# ---------------------------------------------------------------------------

rule all:
input:
_all_done_flags,
"results/summary.tsv",
default_target: True

# ---------------------------------------------------------------------------
# Step 0 — Checkpoint: split input FASTA into batches by sequence length
# ---------------------------------------------------------------------------

checkpoint generate_batches:
input:
fasta=_expand_path(config.get("input_fasta", "input/proteins.fasta")),
output:
batch_dir=directory("data/batches"),
batch_list="data/batch_list.txt",
params:
script=_expand_path(config.get("batch_script", "scripts/generate_batches.py")),
shell:
"""
mkdir -p {output.batch_dir}
python {params.script} \
--input {input.fasta} \
--output_dir {output.batch_dir} \
--batch_list {output.batch_list}
"""

# ---------------------------------------------------------------------------
# Step 1 — MSA generation (CPU-only, no inference)
# ---------------------------------------------------------------------------

rule alphafold3_data:
input:
json_input="data/batches/{batch}.json",
requirements=_expand_path(config.get("alphafold3_requirements", "~/alphafold3-requirements.txt")),
output:
msa_json="data/msa/{batch}_msa.json",
data_dir=directory("data/msa/{batch}_data"),
params:
db_dir=_expand_path(config.get("db_dir", "dbs")),
cache_dir=os.path.expanduser("~/.cache"),
resources:
cpus_per_task=8,
mem_mb=lambda wc, attempt: 64000 * attempt,
time_min=lambda wc, attempt: 1440 * attempt,
shell:
"""
module load StdEnv/2023 hmmer/3.4 rdkit/2024.03.5 python/3.12

virtualenv --no-download $SLURM_TMPDIR/env
source $SLURM_TMPDIR/env/bin/activate
pip install --no-index --upgrade pip
pip install --no-index --requirement {input.requirements}
build_data

export XLA_FLAGS="--xla_gpu_enable_triton_gemm=false"
mkdir -p $SLURM_TMPDIR/af_data

python run_alphafold.py \
--db_dir={params.db_dir} \
--json_path={input.json_input} \
--output_dir=$SLURM_TMPDIR/af_data \
--jax_compilation_cache_dir={params.cache_dir} \
--nhmmer_n_cpu={resources.cpus_per_task} \
--jackhmmer_n_cpu={resources.cpus_per_task} \
--norun_inference

mkdir -p {output.data_dir}
cp -v $SLURM_TMPDIR/af_data/*.json {output.msa_json}
cp -vr $SLURM_TMPDIR/af_data/* {output.data_dir}/
"""





# ---------------------------------------------------------------------------
# Step 2 — Filter by MSA quality → high-MSA → AF3 | low-MSA → OmegaFold
# ---------------------------------------------------------------------------

rule filter_msa:
input:
msa_json="data/msa/{batch}_msa.json",
original_fasta="data/batches/{batch}.fasta",
output:
filtered_json="data/filtered/{batch}.json",
filtered_fasta="data/filtered/{batch}.fasta",
rejected_fasta="data/filtered/{batch}_rejected.fasta",
stats="data/filtered/{batch}_stats.txt",
params:
threshold=config.get("msa_threshold", 10),
script=_expand_path(config.get("filter_script", "scripts/filter_by_msa.py")),
shell:
"""
python {params.script} \
--msa_json {input.msa_json} \
--original_fasta {input.original_fasta} \
--output_json {output.filtered_json} \
--output_fasta {output.filtered_fasta} \
--rejected_fasta {output.rejected_fasta} \
--stats {output.stats} \
--threshold {params.threshold}
"""

# ---------------------------------------------------------------------------
# Step 3a — AlphaFold3 GPU inference (proteins with sufficient MSA)
# ---------------------------------------------------------------------------

rule alphafold3_gpu:
input:
json_input="data/filtered/{batch}.json",
msa_data="data/msa/{batch}_data",
requirements=_expand_path(config.get("alphafold3_requirements", "~/alphafold3-requirements.txt")),
output:
output_dir=directory("output/alphafold/{batch}"),
done_flag="output/alphafold/{batch}/.done",
params:
db_dir=_expand_path(config.get("db_dir", "dbs")),
cache_dir=os.path.expanduser("~/.cache"),
weights=os.path.expanduser(config.get("weights_path", "$HOME/alphafold3/weights")),
resources:
cpus_per_task=8,
mem_mb=lambda wc, attempt: _gpu_cfg(wc.split('_')[0])["mem"] * attempt,
time_min=lambda wc, attempt: _gpu_cfg(wc.split('_')[0])["time"] * attempt,
gpu=lambda wc: _gpu_cfg(wc.split('_')[0])["gpu"],
shell:
"""
# ---- skip if no proteins passed the MSA filter ----
if [ ! -s {input.json_input} ]; then
mkdir -p {output.output_dir}
touch {output.done_flag}
echo "SKIPPED — filtered JSON is empty" > {output.output_dir}/SKIPPED
exit 0
fi

module load StdEnv/2023 hmmer/3.4 rdkit/2024.03.5 python/3.12 cuda/12.1

virtualenv --no-download $SLURM_TMPDIR/env
source $SLURM_TMPDIR/env/bin/activate
pip install --no-index --upgrade pip
pip install --no-index --requirement {input.requirements}
build_data

export XLA_FLAGS="--xla_gpu_enable_triton_gemm=false"
export XLA_PYTHON_CLIENT_PREALLOCATE=true
export XLA_CLIENT_MEM_FRACTION=0.95
mkdir -p $SLURM_TMPDIR/af_inf

python run_alphafold.py \
--db_dir={params.db_dir} \
--json_path={input.json_input} \
--output_dir=$SLURM_TMPDIR/af_inf \
--model_dir={params.weights} \
--jax_compilation_cache_dir={params.cache_dir} \
--norun_data_pipeline

mkdir -p {output.output_dir}
cp -vr $SLURM_TMPDIR/af_inf/* {output.output_dir}/
touch {output.done_flag}
"""

# ---------------------------------------------------------------------------
# Step 3b — OmegaFold (low-MSA proteins)
# ---------------------------------------------------------------------------

rule omegafold:
input:
rejected_fasta="data/filtered/{batch}_rejected.fasta",
output:
output_dir=directory("output/omegafold/{batch}"),
done_flag="output/omegafold/{batch}/.done",
params:
model_dir=os.path.expanduser(config.get("omegafold_model_dir", "$HOME/omegafold/models")),
resources:
cpus_per_task=4,
mem_mb=lambda wc, attempt: 32000 * attempt,
time_min=lambda wc, attempt: 480 * attempt,
gpu=1,
shell:
"""
# ---- skip if no proteins were rejected ----
if [ ! -s {input.rejected_fasta} ]; then
mkdir -p {output.output_dir}
touch {output.done_flag}
echo "SKIPPED — no rejected proteins" > {output.output_dir}/SKIPPED
exit 0
fi

# TODO: implement your OmegaFold execution below
mkdir -p {output.output_dir}
touch {output.done_flag}
"""

# ---------------------------------------------------------------------------
# Step 4 — Summary (shell-only, no Python glue)
# ---------------------------------------------------------------------------

rule summary:
"""Count PDB files per batch and write a TSV report."""
input:
_all_done_flags,
batch_list=_expand_path("data/batch_list.txt"),
output:
report="results/summary.tsv",
run:
import glob, os

def _status(out_dir):
if os.path.isfile(os.path.join(out_dir, "SKIPPED")):
return "SKIPPED"
pdbs = glob.glob(os.path.join(out_dir, "*.pdb"))
return ("OK", len(pdbs)) if pdbs else ("FAILED", 0)

with open(input.batch_list) as fh:
batches = [l.strip() for l in fh if l.strip()]

os.makedirs(_expand_path("results"), exist_ok=True)
with open(output.report, "w") as out:
out.write("batch\taf3_pdbs\tomegafold_pdbs\taf3_status\tomegafold_status\n")
for batch in batches:
af3_s, af3_n = _status(f"output/alphafold/{batch}")
of_s, of_n = _status(f"output/omegafold/{batch}")
out.write(f"{batch}\t{af3_n}\t{of_n}\t{af3_s}\t{of_s}\n")

print("--- Summary ---")
print(open(output.report).read())
