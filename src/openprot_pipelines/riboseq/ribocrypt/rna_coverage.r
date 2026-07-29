# See genes_count.sh to run 

args <- commandArgs(trailingOnly = TRUE)

ofst <- args[1]
tsv_file <- args[2]
job_id   <- as.integer(args[3])
n_jobs   <- as.integer(args[4])
o_path   <- as.integer(args[5])

library(ORFik)
library(readr)
library(GenomicRanges)

print('Pkg Loaded')

rna <- fimport(ofst)

print("DB Loaded")

df <- read_tsv(
  tsv_file,
  col_types = cols(
    gene_id  = col_character(),
    seqname  = col_character(),
    strand   = col_character(),
    start    = col_integer(),
    end      = col_integer(),
    length   = col_integer()
  )
)

print("TSV Loaded")

# Faster chunking
rows <- seq_len(nrow(df))
df_sub <- df[((rows - 1) %% n_jobs + 1) == job_id, ]

print("Chunk Done")

# Build all regions at once
regions <- GRanges(
  seqnames = df_sub$seqname,
  ranges   = IRanges(df_sub$start, df_sub$end),
  strand   = df_sub$strand
)

print("Regions sorted")


df_sub$read_count <- countOverlaps(regions, rna)

print("Count done")



file_name <- paste0(
  o_path,
  job_id,
  ".tsv"
)

print("To file")

write.table(
  df_sub,
  file = file_name,
  sep = "\t",
  quote = FALSE,
  row.names = FALSE
)