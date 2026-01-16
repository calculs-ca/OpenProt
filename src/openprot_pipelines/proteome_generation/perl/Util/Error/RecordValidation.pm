# This type of error occurs when user enters invalid data.

package Util::Error::RecordValidation;

use strict;
use warnings;

use Error;
use base 'Error::Simple';

##DOC

=head2 new

DESC Constructor
ARGS text: The error text or an array ref of other RecordValidation exception
RETV self

=cut

sub new {
    my ($class, $text) = @_;
    my $self = { -text => $text };
    bless($self, (ref $class || $class));
    
    return $self;
}

##DOC

=head2 text

DESC Returns the text string if the text attribute is a string or returns a concatenation of the
     error messages if it is a list of RecordValidation objects.
RETV String, The error message

=cut

sub text {
    my ($self) = @_;
    
    my $text = $self->{-text};
    my $errorString = '';
    
    if (ref($text) eq "ARRAY") {
        foreach my $error (@$text) {
            $errorString .= $error->text . "\n";
        }
    }
    else {
        $errorString = $text;
    }
    
    return $errorString;
}

sub stringify {
    my ($self) = @_;
    
    my $text = $self->{-text};
    my $errorString = '';
    
    if (ref($text) eq "ARRAY") {
        foreach my $error (@$text) {
            $errorString .= $error->text . "\n";
        }
    }
    else {
        $errorString = $text;
    }
    
    return $errorString;
}

1;
