package Util::StepProcess::Configurable;
use Moose::Role;

sub add_config_options {
    my ($self, $ezconf) = @_;
}

sub config_group {
    my ($self, $ezconf, $parent_group) = @_;
    my %options;
    $options{group} = $parent_group if defined($parent_group);
    $options{label} = $self->name;
    my $group = $ezconf->add_group(%options);
    return $group;
}

1;
