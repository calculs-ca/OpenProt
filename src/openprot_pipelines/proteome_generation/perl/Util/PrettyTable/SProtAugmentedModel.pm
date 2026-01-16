
package Util::PrettyTable::SProtAugmentedModel;

use strict;
use XML::LibXML;
use XML::LibXSLT;

use Moose;

extends 'Util::PrettyTable::AbstractModel';

has _xsltStyleSheet => (is => 'rw');    
has _sprotPath      => (is => 'rw', isa => 'Str');
has _mona2refseq    => (is => 'rw');


after '_createSchema' => sub {
    my ($self) = @_;

    my $parser = XML::LibXML->new();
    my $xslt   = XML::LibXSLT->new();

    my $style_doc = $parser->parse_file($self->_getStyleDocPath());

    my $xsltStyleSheet = $xslt->parse_stylesheet($style_doc);

    $self->_xsltStyleSheet($xsltStyleSheet);

    my $dbhMona = Util::Session::instance()->rawDbiConnection();

    #my $mona2refseq = $dbhMona->prepare("select accession from gene where gene_id = ?");

    my $mona2refseq = $dbhMona->prepare(
       'select g2.accession
        from 
            gene g,
            gene g2
        where 
            g.unique_gene_id = g2.unique_gene_id and  
            g2.gene_source_instance_id = 31 and
            g.gene_id = ?'); 

    $self->_mona2refseq($mona2refseq);
};

sub _getStyleDocPath {

    my $inc_ = \%INC;
    my $pak = __PACKAGE__;
    $pak =~ s/::/\//gi;
    my $packagePath = $inc_->{$pak . '.pm'};
        
    my $packageDirPath =
      substr($packagePath, 0, length($packagePath) - length('SProtAugmentedModel.pm'));

    my $styleDocPath = "$packageDirPath" . 'SProtAugmentedModel.xslt';
    
    return $styleDocPath;    
}

sub createDatabase {
    my ($self, $iteratorOrRows) = @_;
    
    $self->_createSchema();
    
    eval {

        while($iteratorOrRows->hasNext()) {
         
            my $row = $iteratorOrRows->getNext();
            
            $self->_insertRow($row)
        }
        
        $self->_dbhSqlite()->commit;
    };
    if ($@) {

        $self->_dbhSqlite()->rollback;
        
        die "Transaction aborted because $@";
    }    
}

sub _insertRow {
    my ($self, $row) = @_;

    my $sthInsertMain = $self->_insertMainTable();
    my $sthInsertAux  = $self->_insertAuxTable();

    my $monaGeneId = $self->getMonaGeneId($row);
    my $refseqId = $self->getRefseqId($monaGeneId);

    my $sprotText = $self->_loadSprot($refseqId);

    my $i = 1;

    for my $c (@$row) {

        $sthInsertMain->bind_param($i, $c);
        $i++;
    }

    my $ok = $sthInsertMain->execute();

    if (!$ok) {
        die $sthInsertMain->errstr;
    }

    $sthInsertMain->finish();

    $ok = $sthInsertAux->execute($sprotText);

    if (!$ok) {
        die $sthInsertAux->errstr;
    }

    $self->_insertAuxTable;
}

sub getRefseqId {
    my ($self, $monaGeneId) = @_;

    my $mona2refseq = $self->_mona2refseq();

    $mona2refseq->execute($monaGeneId);

    my $res2 = $mona2refseq->fetchrow_arrayref();

    return $res2->[0];
}

sub _loadSprot {
    my ($self, $refseqId) = @_;

    my $parser = XML::LibXML->new();

    my $sprotPath = $self->_sprotPath();

    my $fh;
    my $ok = open $fh, "$sprotPath/$refseqId.xml";

    if (!$ok) {
        print "no refseqId for $refseqId ($refseqId.xml not fould in $sprotPath)\n";
        return undef;
    }

    my $source = $parser->parse_fh($fh);

    my $sheet = $self->_xsltStyleSheet();

    my $results = $sheet->transform($source);

    return $sheet->output_string($results);
}

1;
