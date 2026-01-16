
package Util::OStats;

use Util::Math;
use Util::Iterator;
use List::Util qw(reduce sum min max);
our $AUTOLOAD;
use Moose;

has 'elements' => (is =>'rw');
has 'indexLookup' => (is =>'rw');

=doc
    elements is a list of objects, hashes, or array
    in the case of array indexLookup needs to be a hash containing
    name=>positionInArray
    
    ex : 
    
    my $elements = [[0, 2, 3], [4, 5, 1]];
    my $indexLookup = {x=>0, y=>1, z=>2}
    
    my $o = Util::OStats->new(
            elements => $elements, 
            indexLookup => $indexLookup);    
            
    my $meanX = $o->mean_x();
    my $sdevZ = $o->sdev_z();

    some group functions consume arguments, ex    
    concat takes a separator arg :
    
    $o->concat_f(',', $a);
    
    $e1->f($a) . ',' . $e2->f($a) . ',' $e3->f($a) ...
    
=cut

sub addElement {
    my $els = shift->elements();
    push(@$els, shift);
}

sub pickAny {        
    shift->elements()->[0];
}

sub count {
    my $els = shift->elements();
    my $res = @{$els};
    
    $res
}

sub iterator {
    my $els = shift->elements();

    Util::Iterator->new($els)
}

sub visitAll {
    my ($self, $func) = @_;
    
    for my $e (@{$self->elements()}) {
        
        $func->($e);
    }
}

sub AUTOLOAD {
    my @params = @_;
    my $self = shift(@params);
    
    my $al = $AUTOLOAD;
    
    #my @l = split('_', $al);    
    #my ($agregateFunctionName, $func2Agregate) =  @l;
    #$agregateFunctionName = $agregateFunctionName . '_';

    my $idxOf_= index($al, '_');

    if($idxOf_ == -1) {
        
        if(my $sub = $self->can($AUTOLOAD)) {            
            $sub->(@params);
        }
        else {
            my $any = $self->pickAny();
            
            if(!defined($any)) {
                return undef;
            }
            
            my $sub = $any->can($AUTOLOAD);
            
            if(!defined($sub)) {
                die "$AUTOLOAD not defined in " . ref($any);
            }
            
            $sub->(@params);
        }
    }

    my $agregateFunctionName = substr($al, 0, $idxOf_ + 1);
    my $func2Agregate = substr($al, $idxOf_ + 1, length($al) - length($agregateFunctionName));

    my $f = $self->can($agregateFunctionName);

    if(!defined($f)) {
        die "no agregate function $f defined in " . __PACKAGE__;
    }

    $f->($self, $func2Agregate, \@params)
}

sub _callFunc {
    my ($indexLookup, $e, $fname, $params) = @_;
    
    my $r;
    
    if(ref($e) eq 'HASH') {
        $r = $e->{$fname};
    }
    elsif($indexLookup) {
        my $idx = $indexLookup->{$fname};
        die "$fname not found in index" unless defined($idx);
        $r = $e->[$idx];
    }
    else {
        $r = $e->$fname(@$params);
    }

    $r    
}

sub _collectResults {
    my ($self, $fname, $params) = @_;

    my @res = ();
    
    my $il = $self->indexLookup();
    
    for my $e (@{$self->elements()}) {

        my $r = _callFunc($il, $e, $fname, $params);

        push(@res, $r) unless !defined($r);
    }
    
    \@res
}

sub list_ {
    my ($self, $fname, $params) = @_;

    my $r = $self->_collectResults($fname, $params);

    $r
}

sub concat_ {
    my ($self, $fname, $params) = @_;

    my $separ = shift(@$params);
    my $prefix = shift(@$params);
    my $suffix = shift(@$params);

    my $r = $self->_collectResults($fname, $params);

    $prefix = '' unless $prefix;
    $suffix = '' unless $suffix;
    
    "$prefix" . join($separ,@$r) . "$suffix"
}

sub mean_ {
    my ($self, $fname, $params) = @_;

    my $r = $self->_collectResults($fname, $params);
    
    @$r ? 
    Util::Math::mean($r) 
    : undef
}

sub sum_ {
    my ($self, $fname, $params) = @_;

    my $r = $self->_collectResults($fname, $params);
    
    @$r ? sum @$r : undef
}

sub min_ {
    my ($self, $fname, $params) = @_;

    my $r = $self->_collectResults($fname, $params);
    
    @$r ? min @$r : undef
}

sub max_ {
    my ($self, $fname, $params) = @_;

    my $r = $self->_collectResults($fname, $params);
    
    @$r ? max @$r : undef
}

sub sdev_ {
    my ($self, $fname, $params) = @_;

    my $r = $self->_collectResults($fname, $params);
    
    @$r ? 
    Util::Math::stdDev($r) 
    : undef
}

sub svar_ {
    my ($self, $fname, $params) = @_;
    
    my $r = $self->_collectResults($fname, $params);
           
    @$r ? 
    Util::Math::variance_sample($r) 
    : undef        
}

=doc
   applies a function (1st param) to all results
=cut
sub apply_ {
    my ($self, $fname, $params) = @_;

    my $noOp = sub {}; 
    my $postFunc = shift(@$params);
    $postFunc = $noOp if !defined($postFunc);    

    my $r = $self->_collectResults($fname, $params);

    my @res = map {$postFunc->($_)} @$r;
    
    \@res
}

=doc
   filters results that satisfies a matching function
   (1st param) 
=cut
sub filter_ {
    my ($self, $fname, $params) = @_;
 
    my $matchFunc = shift(@$params);    

    my @res = ();
    
    unshift(@$params, sub { 
        my $v = shift;
        if($matchFunc->($v)) {
            push(@res, $v);
        }
    });

    $self->apply_($fname, $params);
    
    \@res
}

sub any_ {
    my ($self, $fname, $params) = @_;
    
    my $any = $self->pickAny();
    my $il = $self->indexLookup();
    
    if(defined($any)) {
        return _callFunc($il, $any, $fname, $params);
    } 
    
    undef
}

1;
