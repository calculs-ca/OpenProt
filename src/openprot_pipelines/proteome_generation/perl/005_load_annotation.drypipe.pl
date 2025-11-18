#! /usr/bin/perl

use strict;
use warnings;

use Data::Dump qw(dump);
use DBI;

use FindBin qw($Bin);
use lib $Bin . "/../../lib/";

# die with stack trace
use Carp;
$SIG{__DIE__} = sub { confess $_[0] };

# use Config::EZConf;
# use Bio::Annotations;
use Bio::SeqIO;
use JSON;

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
        die("You must provide an annotation source name: Ensembl or RefSeq!");
    }

    if($ANNOTATION_SOURCE ne 'Ensembl' and $ANNOTATION_SOURCE ne 'RefSeq'){
        die("You must provide an  annotation source (RefSeq or Ensembl)!");
    }

    if($ANNOTATION_NAME eq ''){
        die("You must provide an annotation name.");
    }

    print "Connecting to DB\n";
    my $db = DBI->connect($DB_DSN,$DB_USER,$DB_PASS) || die "Connect Error: $DBI::errstr";
    $db->{AutoCommit} = 0;

    my $sp_id = insert_or_find_specie($db);

    my($ass_id,$refseq_struct) = insert_or_find_assembly($db,$sp_id);

    my $ann_id = insert_annotation($db,$ass_id,$sp_id);

    # insert_annotation_features($db,$ann_id,$refseq_struct);

    print "commmiting to db\n";
    $db->commit();
    print "commmit done\n";
    #$db->disconnect();
    print "annotation inserted successfully\n";
}

sub insert_or_find_specie {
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
        $sth = $db->prepare("
        INSERT INTO species (short_name,common_name,scientific_name,taxon)
        VALUES (?,?,?,?)
        ") or die $db->errstr();
        $sth->execute($SPECIE_SN,$SPECIE_CN,$SPECIE_SCN,$SPECIE_TAXON) or die $sth->errstr();
        $sp_id = $sth->last_insert_id(undef,undef,'species','species_id');
        print "Inserted new specie $SPECIE_SCN returned id is $sp_id\n";
    }

    print "Using specie $SPECIE_SCN. ID is $sp_id\n";
    return $sp_id;
}

sub insert_or_find_assembly {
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
        $sth = $db->prepare("
        INSERT INTO assembly (name,sequences_path,species_id,source,accession)
        VALUES (?,?,?,?,?)
        ") or die $db->errstr();
        $sth->execute($ASSEMBLY_VERSION,$ASSEMBLY_PATH,$sp_id,$ASSEMBLY_SOURCE,$ASSEMBLY_ACCESSION) or die $sth->errstr();
        $ass_id = $sth->last_insert_id(undef,undef,'assembly','assembly_id');
        print "Inserted new assembly $ASSEMBLY_VERSION returned id is $ass_id\n";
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
        my $rs_id = insert_or_find_reference_sequence($db,$chr_fasta_filename,$ass_id,$name);

        $refseq_struct{$chr_fasta_filename} = {
            id => $rs_id,
            name => $name
        };
    }

    print "Using assembly $ASSEMBLY_VERSION. ID is $ass_id\n";
    return $ass_id,\%refseq_struct;
}

sub insert_or_find_reference_sequence {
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
        $sth = $db->prepare("
        INSERT INTO reference_sequence (name,assembly_id)
        VALUES (?,?)
        ") or die $db->errstr();
        $sth->execute($rs_name,$ass_id) or die $sth->errstr();
        $rs_id = $sth->last_insert_id(undef,undef,'reference_sequence','reference_sequence_id');
        print "Inserted new reference sequence $rs_name returned id is $rs_id\n";

        my($accession,$start,$stop) = fetch_assembly_info($chr_fasta_filename);

        if(!defined($accession)){
            die("Unable to parse display id from reference chromosome header.");
        }

        $sth = $db->prepare("
        INSERT INTO reference_sequence_contig (accession,reference_sequence_id,start,\"end\")
        VALUES (?,?,?,?)
        ") or die $db->errstr();
        $sth->execute($accession,$rs_id,$start,$stop) or die $sth->errstr();
        my $rsc_id = $sth->last_insert_id(undef,undef,'reference_sequence_contig','reference_sequence_contig_id');
        print "Inserted new reference sequence contig $accession:  $start-$stop. Returned id is $rsc_id\n";

    }

    return $rs_id;
}

sub fetch_assembly_info {
    my($gen_file) = @_;

    my $fa_in = Bio::SeqIO->new(
        -file => '<' . $FASTA_DB_PATH . "/" . $ASSEMBLY_PATH . "/" . $gen_file,
        -format => 'fasta'
    );

    my $seq = $fa_in->next_seq();

    return ($seq->display_id(),1,$seq->length());
}

sub insert_annotation {
    my($db,$ass_id,$sp_id) = @_;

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
        die("Annotation source must be defined. Provided name is $ANNOTATION_SOURCE. Annotation source name can be either RefSeq or Ensembl.")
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

    if(defined($ann_id)){
        die(
            "An annotation with same name, assembly id and annotation source was detected in db.\n".
            "Please remove or rename before calling this script. Passed values are:\n".
            "name: $ANNOTATION_NAME\n".
            "assembly id: $ass_id\n".
            "annotation source: $ANNOTATION_SOURCE\n"
        );
    }

    $sth = $db->prepare("
    INSERT INTO annotation (annotation_source_id,assembly_id,name, species_id)
    VALUES (?,?,?,?)
    ") or die $db->errstr();
    $sth->execute($ann_source_id,$ass_id,$ANNOTATION_NAME,$sp_id) or die $sth->errstr();

    $ann_id = $sth->last_insert_id(undef,undef,'annotation','annotation_id');
    print "Inserted new annotation $ANNOTATION_NAME returned id is $ann_id\n";

    return $ann_id;
}
