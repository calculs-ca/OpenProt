package Util::StepProcess::Step;
use Moose;

with 'Util::StepProcess::Configurable';
with 'Util::StepProcess::Identifiable';

has 'description' => ( 
    is => 'ro',
    builder => '_build_description',
    lazy    => 1,
    isa => 'Str'
);

has 'step_number' => ( 
    is => 'ro',
    builder => '_build_step_number',
    lazy    => 1,
    isa => 'Int'
);

sub _build_description {
    my ($self) = @_;
    return $self->name;
}


1;

