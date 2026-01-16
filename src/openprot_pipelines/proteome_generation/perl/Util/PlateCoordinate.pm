package Util::PlateCoordinate;
use strict;
use warnings;
use Error::Simple;
use Error qw(:try);

use overload ('""' => 'stringify');
use Util::Class::Constr 'pre_process';
use Util::Class::Props ({name => '_rowColList'});

my $wellRegex = '^\s*([A-Z-a-z])(\d{1,2})\s*$';
my $ordA = ord('A');

sub IS_VALID {
    my ($sValue) = @_;

    return $sValue =~ $wellRegex;
}

sub Parse {
    my ($coo) = @_;
    
    $coo =~ $wellRegex;

    ($1, int($2))
}

sub pre_process {
    my ($self, @args) = @_;

    my $sValue = $args[0];

    if ($sValue =~ $wellRegex) {

        my $sRow = $1;
        my $sCol = $2;

        my @tmp = (ord($sRow) - ord('A'), $sCol - 1);

        @args = (_rowColList => \@tmp);
    }
    elsif (ref($sValue) eq 'ARRAY' && @$sValue == 2) {
        @args = (_rowColList => $sValue);
    }
    else {
        die $sValue . ' is not a valid plate coordinate';
    }

    return @args;
}

sub stringify {
    my ($self) = @_;
        
    my $res = chr($ordA + $self->_rowColList->[0]);    
    $res = $res . ($self->_rowColList->[1] + 1);
    
    return $res;
}
sub row {
    my ($self) = @_;

    return $self->_rowColList->[0];
}

sub col {
    my ($self) = @_;

    return $self->_rowColList->[1];
}

sub TESTS {
        
    my $pc = Util::PlateCoordinate->new('A23');

    die unless $pc->row() == 0;
    die unless $pc->col() == 22;
    die unless !Util::PlateCoordinate::IS_VALID('4rwe');
    die unless Util::PlateCoordinate::IS_VALID('E13');

    die unless Util::PlateCoordinate::IS_VALID('  E13 ');
    
    Util::PlateCoordinate->new('A1');
    
    my $failed = 0;
    try {
        $pc = Util::PlateCoordinate->new('qA2g3');
    }
    catch Error::Simple with {
        $failed = 1;
    };

    die unless $failed;
}
1;
