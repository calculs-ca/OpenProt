
package Util::Parser::SequencingZipParser;

use strict;
use warnings;
use Carp;
use Archive::Zip;
use Archive::Zip::MemberRead;
use Bio::SeqIO;
use Moose;


# $func->($targetedGene, $detectionType, $oligoName, $wellPos, $primarySeq);
sub parseZip {
    my ($fileName, $func) = @_;

    # ^[A-Z,0-9]+_ P05240_LGALS9_long_LGALS9_cass_L_1_r_B09_077.seq

    my $zip = Archive::Zip->new( $fileName );

    my @seqFileNames = $zip->membersMatching( '.*\.seq' );

    for my $f (@seqFileNames) {

        my $fh  = new Archive::Zip::MemberRead( $zip, $f );
        my $buf = undef;
        $fh->read($buf);
        my $fh0;
        open($fh0, '<', \$buf);

        my $seqobj = Bio::SeqIO->new( '-fh' => $fh0, '-format' => 'Fasta');

        my $s = $seqobj->next_seq();
        my $primaryId = $s->primary_id();
        my $primarySeq = $s->primary_seq();

        die "bad primaryId format : $primaryId" unless
            $primaryId =~ /([A-Z,0-9]+)_([A-Z,0-9]+)_(long|short|global)_(.*_(r|f))_(.*)_.*\./i;

        my $targetedGene = $2;
        my $detectionType = $3;
        my $oligoName = $4;
        my $wellPos = $6;

        $wellPos = Util::PlateCoordinate->new($wellPos);

        $func->($targetedGene, $detectionType, $oligoName, $wellPos, $primarySeq->seq());
    }
    
}


1;
