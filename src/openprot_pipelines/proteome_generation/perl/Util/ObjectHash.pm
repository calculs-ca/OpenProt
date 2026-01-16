package Util::ObjectHash;

use Util::Class::Constr 'pre_process';
use Util::Class::Props ({name => _hash});


sub pre_process {
    my ($self, @args) = @_;
    return (_hash => {});
}

sub _getEntry {
    my ($self, $key) = @_;
    
    my $r = ref($key);

    my $stringKey = "$key";
    my $h = $self->_hash();
    my $e = $h->{$stringKey};

    return $e;    
}

sub get {
    my ($self, $key) = @_;
    
    my $e = $self->_getEntry($key);
        
    return defined($e) ? $e->[1] : undef;
}

sub exists {
    my ($self, $key) = @_;
    
    my $e = $self->_getEntry($key);
    
    return defined($e);
}

sub add {
    my ($self, $key, $value) = @_;
    
    my $stringKey = "$key";
    my $h = $self->_hash();
    
    $h->{$stringKey} = [$key, $value];
}

sub remove {
    my ($self, $key) = @_;
    
    my $e = $self->_getEntry($key);
    
    if($self->exists($e)) {
        my $h = $self->_hash();
        delete $h->{"$key"};
    }
}

sub entries {
    my ($self) = @_;
    
    my $h = $self->_hash();
    
    my @result = values %$h;
    
    return \@result;
}

sub sortedEntries {
    my ($self) = @_;
    
    my $h = $self->_hash();

    my @tmpRes = ();

    while(my ($k, $v) = each(%$h)) {
        
        push(@tmpRes, [$k, $v->[0], $v->[1]]);
    }
    
    @tmpRes = sort {$a->[0] <=> $b->[0]} @tmpRes;
    my @result = ();
    
    for my $t (@tmpRes) {
        push(@result, [$t->[1], $t->[2]]);
    }
    
    return \@result;
}

1;
