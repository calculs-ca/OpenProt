package Util::StepProcess::Helper;
use Moose;

with 'Util::StepProcess::Configurable';
with 'Util::StepProcess::Identifiable';

has 'config' => ( 
    is => 'rw',
);

around '_build_name'  => sub {
    my $orig = shift;
    my $self = shift;
    my $n = $self->$orig(@_);
    $n = lc($n);
    $n =~ s/[\W]+/_/g;
    return $n;
};

1;
