
create table domains (
    protein_seq_id protein_seq_id integer PRIMARY KEY,
    match_count integer,
    --
    --  block_number allows creating the path to the interproscan output file:
    --  $__pipeline_instance_dir/output/dp_interpro.all-{block_number}/indexable_interpro_out.json
    --
    block_number  integer,
    -- offsets for the json output:
    offset_start integer,
    offset_end  integer
) without rowid;

