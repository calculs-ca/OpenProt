package Util::StepProcess::Identifiable;
use Moose::Role;

has 'name' => ( 
    is => 'ro',
    builder => '_build_name',
    lazy    => 1,
    isa => 'Str'
);

has 'namespace' => (
    is => 'ro',
    isa => 'Str',
    required => 1
);


sub _build_name {
    my ($self) = @_;
    my $n = ref($self);
    
    #"NameSpace::FooBar_Baz::funk" -> "FooBar_Baz::funk"
    my $ns = $self->namespace;
    $n =~ s/^$ns\:://;
    
    #"FooBar_Baz::funk" -> "Foo Bar_ Baz::funk"
    $n =~ s/(.)([A-Z])/$1 $2/g;
    
    #"Foo Bar_ Baz::funk" -> "Foo Bar Baz funk"
    $n =~ s/[\W_]+/ /g;
    
    return $n
}

1;
