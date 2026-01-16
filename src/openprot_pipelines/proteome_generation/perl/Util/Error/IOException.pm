# This type of error is thrown when an input or output error occurs.

package Util::Error::IOException;

use strict;
use warnings;

use Error;
use base 'Error::Simple';

sub new {
    my ($class, $text) = @_;
    my $self = { -text => $text };
    bless($self, (ref $class || $class));
    
    return $self;
}

1;
