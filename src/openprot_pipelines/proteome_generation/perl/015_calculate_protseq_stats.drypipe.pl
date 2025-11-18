#! /usr/bin/perl

use strict;
use warnings;

# die with stack trace
use Carp;
$SIG{__DIE__} = sub { confess $_[0] };

use FindBin qw($Bin);
use lib $Bin . "/../../lib/";


use Data::Dump qw(dump);
use Bio::Seq;
use Bio::Tools::SeqStats;
use Bio::Tools::pICalculator;
use DBI;


my $DB_DSN = $ENV{'DB_DSN'};
my $DB_USER = $ENV{'DB_USER'};
my $DB_PASS = $ENV{'DB_PASS'};

main();

sub main {

    print "Connecting to DB\n";
    my $db = DBI->connect($DB_DSN,$DB_USER,$DB_PASS) || die "Connect Error: $DBI::errstr";
    $db->{AutoCommit} = 0;

    print "Count all protein_seq with no iep and weight defined.\n";
    my $count_prot_seq= $db->prepare("
        select
            count(protein_seq.protein_seq_id)
        from
            protein_seq
        where
            protein_seq.iep IS NULL
            AND protein_seq.weight IS NULL
    ");

    $count_prot_seq->execute();

    my($ps_nbr) = $count_prot_seq->fetchrow();
    print "Will update $ps_nbr protein_seq with pI and weight data\n";

    my $fetchall_prot_seq= $db->prepare("
        select
            protein_seq.protein_seq_id,
            protein_seq.sequence
        from
            protein_seq
        where
            protein_seq.iep IS NULL
            AND protein_seq.weight IS NULL
    ");

    my $update_prot_seq= $db->prepare("
        UPDATE
            protein_seq
        SET
            iep = ?,
            weight = ?
        where
            protein_seq_id = ?
    ");

    print "Retrieving protein_seq with no pI and weight data\n";
    $fetchall_prot_seq->execute();

    my $calc = Bio::Tools::pICalculator->new(
        -places => 2,
        -pKset => 'EMBOSS'
    );

    my $counter = 1;
    print "Will analyse sequences\n";
    while( my ($ps_id,$seq) = $fetchall_prot_seq->fetchrow()){
        if(($counter % 1000) == 0) {
            print "analysed $counter sequences\n";
        }
        #print STDERR "seq=$seq\n";
        my $seqobj = Bio::Seq->new(
            -seq      => $seq,
            -alphabet => 'protein',
            -id       => 'test'
        );
        $calc->seq($seqobj);
        my $iep = $calc->iep();
        my $weight = Bio::Tools::SeqStats->get_mol_wt($seqobj);
        $weight = $weight->[0];

        # update protein_seq avec info pi et weight.
        $update_prot_seq->execute(
            $iep,
            $weight,
            $ps_id
        );

        $counter++;
    }

    $counter--;
    print "Done calculating PI and weight for $counter / $ps_nbr \n";
    print "commmiting to db\n";
    $db->commit();
    print "commmit done\n";
    #$db->disconnect();
    print "PI and weight calculation completed successfully\n";
}



sub get_annotation{
    my($schema,$conf) = @_;
    # get the choosen annotation
    if($conf->{species} eq '' or $conf->{annotation_source} eq ''){
        die("Annotation information is required!");
    }

    my @annotation = $schema->resultset('Annotation')->search(
        {
            'species.common_name'    => $conf->{species},
            'annotation_source.name' => $conf->{annotation_source},
            'me.name' => $conf->{annotation_name},
        },
        {
            join => [ {'assembly' => 'species'}, 'annotation_source' ],
            order_by => { -desc => 'me.annotation_id' },
        }
      );

    if(scalar(@annotation) == 0){
        print STDERR ("WARNING: No annotations found with proveded name. Will try retrieving using only annotation source and specie name.\n");
        @annotation = $schema->resultset('Annotation')->search(
            {
                'species.common_name'    => $conf->{species},
                'annotation_source.name' => $conf->{annotation_source},
            },
            {
                join => [ {'assembly' => 'species'}, 'annotation_source' ],
                order_by => { -desc => 'me.annotation_id' },
            }
          )
        or die("Cannot find annotation");
    }

    if(scalar(@annotation) == 0){
        die("Unable to retrieve annotation using provided species, annotation_source. ");
    }

    if(scalar(@annotation) > 1){
        print STDERR "Multiple annotation retrieved using species and annotation_source. Try passing an annotation_name to script. Retreived annotations are:\n";
        use Data::Dump qw(dump);
        print STDERR dump(@annotation) . "\n";
        die();
    }

    print STDERR ("---Annotation Information---\n");
    print STDERR (" - Specie: ", $conf->{species},"\n");
    print STDERR (" - annotation source: ", $conf->{annotation_source}, " ", $annotation[0]->name, "\n");
    print STDERR ("----------------------------\n");

    return $annotation[0];
}
