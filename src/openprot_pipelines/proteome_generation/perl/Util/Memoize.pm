package Util::Memoize;
use warnings;
use strict;

use Memoize;
use Attribute::Handlers;

#simply add :Memoize to the function declaration to get your function's result cached
#You need to "use Util::Memoize" in all packages where you inted to memoize a function

sub import {
    my ($class) = @_;

    #let's put ourselfes in the caller's ISA, otherwise Attribute::Handlers won't work
    eval('push(@'.(caller)[0].'::ISA,"'.__PACKAGE__.'")');
}

sub Memoize :ATTR {
        my ($package, $symbol, $referent, $attr, $data, $phase) = @_;
        memoize(*$symbol{PACKAGE}.'::'.*$symbol{NAME});
}

sub Memoize_debug :ATTR {
        my ($package, $symbol, $referent, $attr, $data, $phase) = @_;
        print(STDERR "Memoizing ". *$symbol{PACKAGE}.'::'.*$symbol{NAME}."\n");
        memoize(*$symbol{PACKAGE}.'::'.*$symbol{NAME});
}

1;
