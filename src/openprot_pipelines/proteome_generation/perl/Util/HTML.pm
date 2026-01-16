## Philippe Côté 2004

=head1 NAME

Util::HTML

=head1 DESCRIPTION

Contains all html related things
Note : These methods should be used only when the 
       HTML::Template's escape parameter didn't meet your needs

=cut

package Util::HTML;
require Exporter;
use strict;
use warnings;
use HTML::Entities;

our @ISA = qw(Exporter);

#Export by default
our @EXPORT = qw(
  htmlEncode
  htmlFormat
);

##DOC

=head2 htmlEncode

DESC Encode text to restrain HTML Injection on the website
ARGS str: String to encode
RETV String encoded

=cut

sub htmlEncode {
    my $str = shift;
    $str = '' if not defined $str;
    $str = encode_entities($str);
    return htmlFormat($str);
}

##DOC

=head2 htmlFormat

DESC Format text to its html equivalent WITHOUT ENCODING IT
ARGS str: String to format
RETV String formatted

=cut

sub htmlFormat {
    my $str = shift;
    $str = '' if not defined $str;
    $str =~ s/\n/<br \/>/g;
    return $str;
}

1;
