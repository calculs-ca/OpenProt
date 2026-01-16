package Util::XMLUtil;

use strict;
use XML::LibXML;
use XML::LibXSLT;
use IO::File;

=head1 UTIL::XMLUTIL



=cut
=head1 PUBLIC METHODS
=pod 
=head3 applyXSL

   Parameters :
      stringxslpath  

   Return : 
      string

   Description : 
      

=cut

sub new
{
	my ($class, $file) = @_;
	my $self = ref($class) ? $class : {};
	bless($self => (ref $class || $class));
	$self->{xml_path} = $file ; 
	return $self;	
}

sub applyXSL
{
	my ($self, $xslPath, $outPath) = @_;
	
	my $parser = XML::LibXML->new();
	my $xslt = XML::LibXSLT->new();
  
  my $source = $parser->parse_file($self->{xml_path});
  my $style_doc = $parser->parse_file($xslPath);
  
  my $stylesheet = $xslt->parse_stylesheet($style_doc);
  
  my $results = $stylesheet->transform($source);
  
  
  my $output = new IO::File(">$outPath");
  print $output  $stylesheet->output_string($results);
	
  return $outPath;
}


return 1;
