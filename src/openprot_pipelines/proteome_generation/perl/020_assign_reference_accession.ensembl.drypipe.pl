#! /usr/bin/perl

use strict;
use warnings;

# die with stack trace
use Carp;
$SIG{__DIE__} = sub { confess $_[0] };

use FindBin qw($Bin);
use lib $Bin . "/../../lib/";
use DBI;

use Bio::SeqIO;
use JSON;
use Data::Dump qw(dump);

my $DB_DSN = $ENV{'DB_DSN'};
my $DB_USER = $ENV{'DB_USER'};
my $DB_PASS = $ENV{'DB_PASS'};
my $SPECIE_SCN = $ENV{'SPECIE_SCN'};
my $SPECIE_CN = $ENV{'SPECIE_CN'};
my $SPECIE_SN = $ENV{'SPECIE_SN'};
my $SPECIE_TAXON = $ENV{'SPECIE_TAXON'};

my $FASTA_DB_PATH = $ENV{'FASTA_DB_PATH'};
my $ASSEMBLY_PATH = $ENV{'ASSEMBLY_PATH'};
my $ASSEMBLY_VERSION = $ENV{'ASSEMBLY_VERSION'};
my $ASSEMBLY_ACCESSION = $ENV{'ASSEMBLY_ACCESSION'};
my $ASSEMBLY_SOURCE = $ENV{'ASSEMBLY_SOURCE'};

my $ANNOTATION_NAME = $ENV{'ANNOTATION_NAME'};
my $ANNOTATION_SOURCE = $ENV{'ANNOTATION_SOURCE'};
my $ANN_FILE = $ENV{'ANNOTATION_FILE'};
my $ANN_DIR = $ENV{'ANNOTATION_DIR'};
my $GENE2ACCESSION = $ENV{'__task_output_dir'} . "/gene2acc.tsv";
my $UPDATE_BATCHSIZE = 5000;

STDOUT->autoflush(1);
STDERR->autoflush(1);

main();

sub main {

    if($SPECIE_SCN eq '' or $SPECIE_CN eq '' or $SPECIE_SN eq '' or $SPECIE_TAXON eq ''){
        die("Species information is required!");
    }

    if($ASSEMBLY_PATH eq ''){
        die("You must provide a subdirectory path found in FASTA_DB_PATH!");
    }

    if($ASSEMBLY_VERSION eq ''){
        die("You must provide an  assembly version!");
    }

    if($ASSEMBLY_SOURCE eq ''){
        die("You must provide an  assembly source (RefSeq or Ensembl)!");
    }

    if(lc($ASSEMBLY_SOURCE) ne lc('Ensembl') and $ASSEMBLY_SOURCE ne 'RefSeq'){
        die("You must provide an  assembly source (RefSeq or Ensembl)!");
    }

    if($ANN_DIR eq ''){
        die("You must provide an annotation directory");
    }

    if($ANN_FILE eq ''){
        die("You must provide an annotaton list file");
    }

    if($ANNOTATION_SOURCE eq ''){
        die("You must provide annotation source Ensembl!");
    }

    if($ANNOTATION_SOURCE ne 'Ensembl'){
        die("You must provide an  annotation source Ensembl!");
    }

    if($ANNOTATION_NAME eq ''){
        die("You must provide an annotation name.");
    }

    print "Connecting to DB\n";
    my $db = DBI->connect($DB_DSN,$DB_USER,$DB_PASS) || die "Connect Error: $DBI::errstr";
    $db->{AutoCommit} = 0;

    ## init alt sql env
    $db->do("select altorf_init()");

    my $sp_id = find_specie($db);
    my($ass_id,$refseq_struct) = find_assembly($db,$sp_id);
    my $ann_id = find_annotation($db,$ass_id);

    open(my $ANN_FH, '<' . $ANN_FILE) or die("Unable to open $ANN_FILE");
    my @chrs = <$ANN_FH>;
    chomp(@chrs);

    #remove header
    shift(@chrs);

    my $total_not_found = 0;
    foreach my $chr_str (@chrs){
        my($name,$chr_fasta_filename,$chr_genbank_full_path) = split("\t",$chr_str);

        print "************** Processing chromosome $name **************\n";

        print "loading genbank in memory.\n";
        my $gnk_in = Bio::SeqIO->new(
            -file => $ANN_DIR . "/" . $chr_genbank_full_path,
            -format => 'genbank'
        );
        my $genome_annot = $gnk_in->next_seq();
        print STDERR "acc=" . $genome_annot->accession() . "\n";
        my @acc_tokens = split(":",$genome_annot->accession());
        my ($offset) = splice(@acc_tokens,-3,1);

        if($offset =~ /^\D+$/){
            die("offset retrived from accession is not numeric\n offset=$offset\n accession=".$genome_annot->accession());
        }
        $offset--;

        my $rs = $refseq_struct->{$chr_fasta_filename};

        print "reading genbank to assicate CDS to RNA.\n";
        my $associations = read_genbank($genome_annot,$offset);

        print "Associating reference accession to translations.\n";
        my $no_db_seq = assign_reference_proteins(
            $db,
            $ann_id,
            $rs->{name},
            $associations
        );
        print "Will insert not found references on chromosome ".$rs->{name}.".\n";
        my $inserted = insert_not_found($db,$ann_id,$no_db_seq,$rs->{name},$offset);
        print "Insertion done for chromosome ".$rs->{name}.".\n";
        $total_not_found += $inserted;
    }

    print "commmiting to db\n";
    $db->commit();
    print "commmit done\n";
    #$db->disconnect();
    print "$total_not_found unannotated reference proteins inserted successfully\n";
}

sub read_genbank {
    my($genome_annot,$offset) = @_;

    ## get rna -> prot association for refseq
    my @feat_arr = $genome_annot->get_SeqFeatures('CDS');

    my @ref_annot;
    foreach my $f (@feat_arr) {
        my $prot_seq;
        my $prot_id;
        if($f->has_tag('translation')){
            ($prot_seq) = $f->get_tag_values('translation');

            # remove seq with starting gaps
            if($prot_seq =~ /^\-/){
                $prot_seq = substr($prot_seq,1);
            }

            ($prot_id) = $f->get_tag_values('protein_id');
        }
        else{
            print STDERR "No translation entry found for feature:\n";
            debug_feature($f);
        }

        my $start = $f->start();
        my $end = $f->end();
        my $s = $f->strand();

        my ($transcript_acc_note) = $f->get_tag_values('note');
        my ($transcript_acc) = $transcript_acc_note =~ /^transcript_id=(.*)$/;
        if(!defined($transcript_acc)){
            print STDERR "Could not find mrna mapping for: " . $prot_id . "\n";
            $transcript_acc = "";
        }

        push(@ref_annot,{
            'rna_acc' => $transcript_acc,
            'prot_id' => $prot_id,
            'seq' => $prot_seq,
            'start' => $start + $offset,
            'end' => $end + $offset,
            'strand' => $s,
            'f' => $f->location()
        });

    }
    return \@ref_annot;
}

sub find_specie {
    my($db) = @_;
    my $sth = $db->prepare("
    select
        species_id
    from species
    where
        short_name = ?
        and common_name = ?
        and scientific_name = ?
        and taxon = ?
    ") or die $db->errstr();

    $sth->execute($SPECIE_SN,$SPECIE_CN,$SPECIE_SCN,$SPECIE_TAXON) or die $sth->errstr();
    my($sp_id) = $sth->fetchrow_array();

    if(!defined($sp_id)){
        die("Unable to find specie using:\nShort name:$SPECIE_SN\nCommon name:$SPECIE_CN\nScientific name:$SPECIE_SCN\nTaxon:$SPECIE_TAXON");
    }

    print "Using specie $SPECIE_SCN. ID is $sp_id\n";
    return $sp_id;
}

sub find_assembly {
    my($db,$sp_id) = @_;

    my $sth = $db->prepare("
    select
        assembly_id
    from assembly
    where
        name = ?
        AND sequences_path = ?
        AND species_id = ?
        AND source = ?
        AND accession = ?
    ") or die $db->errstr();

    $sth->execute($ASSEMBLY_VERSION,$ASSEMBLY_PATH,$sp_id,$ASSEMBLY_SOURCE,$ASSEMBLY_ACCESSION) or die $sth->errstr();
    my($ass_id) = $sth->fetchrow_array();
    if(!defined($ass_id)){
        die("Unable to find assembly using:\nName:$ASSEMBLY_VERSION\nPath:$ASSEMBLY_PATH\nSpecie ID:$sp_id\nSource:$ASSEMBLY_SOURCE\nAccession:$ASSEMBLY_ACCESSION\n");
    }

    open(my $ANN_FH, '<' . $ANN_FILE) or die("Unable to open $ANN_FILE");
    my @chrs = <$ANN_FH>;
    chomp(@chrs);

    #remove header
    shift(@chrs);

    my %refseq_struct;
    foreach my $chr_str (@chrs){
        my($name,$chr_fasta_filename,$chr_genbank_full_path) = split("\t",$chr_str);

        # insert assembly and dependancies
        my $rs_id = find_reference_sequence($db,$chr_fasta_filename,$ass_id,$name);

        $refseq_struct{$chr_fasta_filename} = {
            id => $rs_id,
            name => $name
        };
    }

    print "Using assembly $ASSEMBLY_VERSION. ID is $ass_id\n";
    return $ass_id,\%refseq_struct;
}

sub find_reference_sequence {
    my($db,$chr_fasta_filename,$ass_id,$rs_name) = @_;

    my $sth = $db->prepare("
    select
        reference_sequence_id
    from reference_sequence
    where
        name = ?
        AND assembly_id = ?
    ") or die $db->errstr();

    $sth->execute($rs_name,$ass_id) or die $sth->errstr();
    my($rs_id) = $sth->fetchrow_array();

    if(!defined($rs_id)){
        die("Unable to find reference sequence using:\nName:$rs_name\nAssembly ID:$ass_id\n");
    }

    return $rs_id;
}

sub find_annotation {
    my($db,$ass_id) = @_;

    my $sth = $db->prepare("
    select
        annotation_source_id
    from annotation_source
    where
        name = ?
    ") or die $db->errstr();

    $sth->execute($ANNOTATION_SOURCE) or die $sth->errstr();
    my($ann_source_id) = $sth->fetchrow_array();

    if(!defined($ann_source_id)){
        die("Annotation source must be defined. Provided name is $ANNOTATION_SOURCE. Annotation source name must be Ensembl.")
    }

    $sth = $db->prepare("
    select
        annotation_id
    from annotation
    where
        name = ?
        AND assembly_id = ?
        AND annotation_source_id = ?
    ") or die $db->errstr();

    $sth->execute($ANNOTATION_NAME,$ass_id,$ann_source_id) or die $sth->errstr();
    my($ann_id) = $sth->fetchrow_array();

    if(!defined($ann_id)){
        die("Unable to find annoation using:\nName:$ANNOTATION_NAME\nAssemblyID:$ass_id\nAnnotation source ID:$ann_source_id\n");
    }

    print "Using annotation $ANNOTATION_NAME. ID is $ann_id\n";
    return $ann_id;
}

sub assign_reference_proteins{
    my($db,$ann_id,$ref_name,$associations) = @_;

    print  "Total accession to assign = " . scalar(@$associations) . "\n";
    print  "Prefetching all transcript translations for annotation id $ann_id and reference sequence name $ref_name.\n";
    my $start = time();
    my $find_tt_sth = $db->prepare("
        SELECT
            tt.transcript_translation_id,
            t.accession,
            ps.sequence
        FROM
            transcript_translation tt
            join transcript t on t.transcript_id=tt.transcript_id
            join protein_seq ps on ps.protein_seq_id=tt.protein_seq_id
        WHERE
            tt.location_chr = ?
            AND tt.annotation_id = ?
    ") or die $db->errstr();

    # prefetch all for spped
    $find_tt_sth->execute($ref_name,$ann_id) or die $find_tt_sth->errstr();
    my @tts = @{$find_tt_sth->fetchall_arrayref()};
    $find_tt_sth->finish;
    my $required_time = time() - $start;
    print "Total transcript_translations: ".scalar(@tts). " fetched in ". $required_time . " sec\n";

    my $total_accessions = 1;
    my @no_db_seq;
    my @valid_acc;
    print  "Total accessions to process: " . scalar(keys(@$associations)) . "\n";
    $start = time();
    my $total_time = 0;
    foreach my $prot (@$associations) {

        if($total_accessions % 500 == 0){
            $required_time = time() - $start;
            $start = time();
            $total_time += ($required_time / 60);
            print  "Processed $total_accessions / " . scalar(keys(@$associations)) . " accessions in $required_time sec (Total: $total_time minutes).\n";
        }
        $total_accessions++;

        my @tt_ids = grep {$_->[2] eq $prot->{'seq'}} @tts;

        if(scalar(@tt_ids) == 0){
            print "New protein detected: ".$prot->{'prot_id'}."\n";
            push(@no_db_seq,$prot);
            next;
        }

        # check if db tt is from same transcript as genbank
        my @t_ids = grep {$_->[1] eq $prot->{rna_acc}} @tt_ids;
        if(scalar(@t_ids) > 1){
            print STDERR "Weird more then one tt retrived with association info:\n";
            print STDERR "rna_acc:".$prot->{rna_acc}."\n";
            print STDERR "seq:".$prot->{seq}."\n";
            print STDERR "retrieved transcript translations are:\n";
            print STDERR dump(@t_ids) . "\n";
            die("");
        }

        if(scalar(@t_ids) == 1){
            push(@valid_acc,[
                'reference',
                $prot->{'prot_id'},
                $t_ids[0]->[0]
            ]);
        }
        else{
            print "Protein detected: ".$prot->{'prot_id'}." on different transcript ".$prot->{rna_acc}."\n";
            push(@no_db_seq,$prot);
        }

    }

    $total_accessions--;
    $required_time = time() - $start;
    $start = time();
    $total_time += ($required_time / 60);
    print "Processed $total_accessions / " . scalar(keys(@$associations)) . " accessions in ".$required_time." sec (Total: ".($total_time / 60)." minutes).\n";

    my $total_acc = scalar(@valid_acc);
    print "All accessions processed\n";
    print "Total transcript translation found: $total_acc\n";
    print "Will update accessions in db. Batch size: $UPDATE_BATCHSIZE\n";

    my $total_processed = 0;
    while (scalar(@valid_acc) > 0) {
        my @to_update = splice(@valid_acc,0,$UPDATE_BATCHSIZE);
        my @to_update_str = map {"('" . $_->[0] . "','" . $_->[1] . "'," . $_->[2] . ")"} @to_update;

        my $update_tt_stmt = $db->prepare("
        UPDATE transcript_translation AS t SET
            type = c.ty,
            accession = c.ac
        FROM (VALUES ".join(",",@to_update_str).") AS c(ty, ac, tt_id)
        WHERE
            t.transcript_translation_id = c.tt_id
        ") or die $db->errstr();

        $update_tt_stmt->execute();
        $total_processed += scalar(@to_update_str);
        print STDERR "Updated accessions: $total_processed / $total_acc\n";
    }

    print "Total reference with no defined sequence in db: ".scalar(@no_db_seq).".\n";
    return \@no_db_seq;
}

sub insert_not_found {
    my($db,$ann_id,$no_db_seq,$rs_name,$offset) = @_;

    my $find_t_sth = $db->prepare("
        SELECT
            transcript_id,
            accession,
            contig_accession
        FROM
            transcript
        WHERE
            location_chr = ?
            AND annotation_id = ?
    ") or die $db->errstr();

    # prefetch all for speed
    $find_t_sth->execute($rs_name,$ann_id) or die $find_t_sth->errstr();
    my @ts = @{$find_t_sth->fetchall_arrayref()};
    print "Chromosome $rs_name has ".scalar(@ts)." transcripts.\n";

    my $insert_tt_not_found_stmt = $db->prepare("
        select altorf_insertTranscriptTranslation(
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            ?,
            (?)::json,
            ?,
            ?,
            (?)::bool
        );
    ") or die $db->errstr();

    my @inserted_tt;
    foreach my $prot (@$no_db_seq){

        my @found_ts = grep {$_->[1] eq $prot->{rna_acc}} @ts;

        if(scalar(@found_ts) == 0){
            print STDERR "Transcript not found for unassigned protein " . $prot->{prot_id} . ". Cannot insert since protein must be linked to a transcript.\n";
            print STDERR "Passed query arugmentss: SELECT transcript_id FROM transcript WHERE accession = '" . $prot->{rna_acc} . "' AND location_chr = \'$rs_name\' AND annotation_id = $ann_id\n";
            next;
        }

        if(scalar(@found_ts) > 1){
            print STDERR "More then 1 RNA retrieved for unassigned prot " . $prot->{prot_id} . "\n";
            print STDERR "Passed query arugmentss: SELECT transcript_id FROM transcript WHERE accession = '" . $prot->{rna_acc} . "' AND location_chr = \'$rs_name\' AND annotation_id = $ann_id\n";
            die();
        }

        my $location = $prot->{'f'};
        my @locs = $location->each_Location();

        my @segments;
        foreach my $l (@locs){
            ##### REMOVE 1 FROM START AND END, WORKS FOR COMPLETE GENOMES ONLY
            push(
                @segments,
                [$l->start()-1+$offset, $l->end()-1+$offset]
            );
        }

        my @segments_sorted;
        if($locs[0]->strand() > 0){
            @segments_sorted = sort { $a->[0] <=> $b->[0] } @segments;
        }
        else{
            @segments_sorted = sort { $b->[0] <=> $a->[0] } @segments;
        }

        if(scalar(@segments_sorted) == 0){
            die("no segments defined for " . $prot->{'prot_id'} . "\n");
        }

        my $bad_coords="FALSE";
        my $prev_start;
        my $prev_end;
        foreach my $coord (@segments_sorted){
            if(!defined($prev_start) ){
                $prev_start = $coord->[0];
                $prev_end = $coord->[1];
                next;
            }

            if($prev_end >= $coord->[0]){
                $bad_coords="TRUE";
            }

            $prev_start = $coord->[0];
            $prev_end = $coord->[1];
        }

        # insertTranscriptTranslation = (
        #     sequence,
        #     accession,
        #     transcript_id,
        #     annotationId,
        #     frame,
        #     strand,
        #     tt_type,
        #     segments,
        #     sequences_path,
        #     contig_accession,
        #     bad_coords
        # )

        $insert_tt_not_found_stmt->execute(
            $prot->{'seq'},
            $prot->{'prot_id'},
            $found_ts[0]->[0],
            $ann_id,
            0,
            $locs[0]->strand(),
            'reference',
            encode_json(\@segments_sorted),
            $ASSEMBLY_PATH,
            $found_ts[0]->[2],
            $bad_coords
        );

        push(@inserted_tt,$prot->{'prot_id'});
    }

    print "Insertion of unannotated reference proteins completed. Total of newly inserted protein: ".scalar(@inserted_tt)."\n";
    return scalar(@inserted_tt);
}

sub find_or_create_protein_seq {
    my($db,$seq) = @_;

    my $find_prot_seq_sth = $db->prepare("
        SELECT
            protein_seq_id
        FROM
            protein_seq
        WHERE
            sequence = ?
    ") or die $db->errstr();

    $find_prot_seq_sth->execute($seq) or die $find_prot_seq_sth->errstr();
    my($ps_id) = $find_prot_seq_sth->fetchrow_array();

    if(!defined($ps_id)){
        my $insert_prot_seq_sth = $db->prepare("
            insert into protein_seq (sequence, peptide_matcher)
            values(?, translate(?,?,?))
        ")  or die $db->errstr();
        $insert_prot_seq_sth->execute($seq,$seq,'I,L','1,1') or die $insert_prot_seq_sth->errstr();
        $ps_id = $insert_prot_seq_sth->last_insert_id(undef,undef,'protein_seq','protein_seq_id');
    }

    return $ps_id;
}

sub debug_feature {
    my($feat) = @_;
    use Data::Dump qw(dump);
    print STDERR "Feature ",$feat,"\n";
    print STDERR "Feature ",$feat->primary_tag,"\n";

    my @sfeat_tags = $feat->get_all_tags();
    print STDERR dump(@sfeat_tags ) . "\n";

    my @sfeats = $feat->get_SeqFeatures();

    foreach my $sfeat ( @sfeats ) {
        print STDERR "Sub-Feature ",$sfeat->primary_tag,"\n";
    }

    die();

}
