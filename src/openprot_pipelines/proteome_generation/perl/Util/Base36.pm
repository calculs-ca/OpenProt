###
## Base36.pm
## Julien Gervais-Bird, 2003

package Bio::MONA::Util::Base36;

use strict;
use warnings;
use 5.6.1;
use Bio::MONA::Root;

use base 'Bio::MONA::Root';

sub new {
    my ($class) = shift;
    my $self = {};
    bless($self, ref $class || $class);
    return $self;
}

sub base36ToNumber {
    my $self   = shift;
    my $number = shift;

    if ($number eq "0") {
        return 0;
    }

    $number = uc($number);
    my $list = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    my $dec  = 0;
    my $len  = length($number);
    for (my $i = 0; $i < $len; $i++) {
        $dec += index($list, substr($number, $i, 1)) * _power(36, $len - $i - 1);
    }
    return $dec;
}

sub numberToBase36 {
    my $self = shift;
    my $dec  = shift;

    if ($dec == 0) {
        return "0";
    }

    my $number    = "";
    my $magnitude = int(log($dec) / log(36));
    my $list      = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    for (my $i = $magnitude; $i >= 0; $i--) {
        my $amount = int($dec / _power(36, $i));
        $number = $number . substr($list, $amount, 1);
        $dec -= $amount * _power(36, $i);
    }
    return $number;
}

sub _power {
    my $base = shift;
    my $exp  = shift;
    if ($exp < 0) {
        return 0;
    }
    elsif ($exp == 0) {
        return 1;
    }
    else {
        my $returnValue = $base;
        while ($exp > 1) {
            $returnValue *= $base;
            $exp--;
        }
        return $returnValue;
    }
}
