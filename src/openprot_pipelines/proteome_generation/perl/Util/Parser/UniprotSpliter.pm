package Util::Parser::UniprotSpliter;

use strict;
use IO::File;
use XML::SAX::ExpatXS;
use XML::SAX::Writer;
use Text::Trim;

use base qw(XML::SAX::Base);

sub splitWithRegex {
    my ($self, $fName, $outDir) = @_;

    open IN, "<$fName";

    my $line = readline(IN);

    my $entryLines;
    my $refseqId;

    my $c = 0;
#    while (defined($line) && $c < 200) {
#        print $line;
#        $line = readline(IN);
#        $c++;
#    }
    
    while (defined($line)) {
        
        #print $line;
        
        if ($line =~ /\<entry\s.*/) {
            $entryLines = ['<?xml version="1.0" encoding="UTF-8"?>',"\n", $line];
            $refseqId = undef;
        }
        elsif (
            $line     =~ /<dbReference\s.*/ && 
            $line     =~ /key=["']\d*["'].*/ && 
            lc($line) =~ /type=["']geneid["'].*/ &&
            $line     =~ /\s*id=["'](.*)["']/) {
            $refseqId = trim($1);
            push(@$entryLines, $line);
        }
        elsif ($line =~ /<\s*\/\s*entry\s*>/) {
            
            if (defined($refseqId)) {
                
                push(@$entryLines, $line);

                my $fName = "$outDir/$refseqId.xml";
                open OUT, ">$fName";

                for my $s (@$entryLines) {
                    print OUT $s;
                }
                close OUT;
            }
            else {
                $c++;
            }
        }
        elsif ($line) {

            push(@$entryLines, $line);
        }

        $line = readline(IN);
    }
    
}

sub parse {
    my ($self, $fName, $outDir) = @_;

    $self->{_outDir} = $outDir;

    my $p = XML::SAX::ExpatXS->new({Handler => $self});

    #my $p = XML::LibXML::SAX->new({Handler => $self});

    $p->parse_file($fName);

    print "z";
}

sub start_document {
    my ($self, $doc) = @_;

}

sub start_element {
    my ($self, $el) = @_;

    my $elName = $el->{Name};

    if ($elName eq 'uniprot') {
        return;
    }

    if ($elName eq 'entry') {
        my $buf = [];

        my $w = XML::SAX::Writer->new({Output => $buf});

        $w->start_document();
        $self->{_subDocumentBuffer} = $buf;
        $self->set_handler($w);
    }
    elsif ($elName eq 'dbReference') {

        my $att  = $el->{Attributes};
        my $type = $att->{'{}type'};
        my $val  = defined($type) ? $type->{Value} : undef;

        if (defined($val) && lc($val) eq lc('GeneId')) {

            my $outDir = $self->{_outDir};

            my $id = $el->{Attributes}->{'{}id'}->{Value};
            trim $id;

            $self->{_outFileName} = "$outDir/" . $id . '.xml';
        }
    }

    $self->SUPER::start_element($el);
}

my $c = 1;

sub end_element {
    my ($self, $el) = @_;

    my $elName = $el->{Name};

    if ($elName eq 'uniprot') {
        return;
    }

    $self->SUPER::end_element($el);

    if ($elName eq 'entry') {

        my $writer = $self->{Handler};
        $writer->end_document();

        my $fName = $self->{_outFileName};

        if (!defined($fName)) {
            my $outDir = $self->{_outDir};
            $fName = $outDir . "/noGID-$c.xml";
            $c++;
        }
        else {
            open OUT, ">$fName";

            my $strings = $self->{_subDocumentBuffer};

            print OUT '<?xml version="1.0" encoding="UTF-8"?>';
            print OUT "\n";

            for my $s (@$strings) {
                print OUT $s;
            }
            close OUT;
        }

        $self->{_outFileName} = undef;
    }
}

1;
