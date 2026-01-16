package Util::Group;

use strict;
use Util::Iterator;
use Util::Class::Constr 'pre_process';
use Util::Class::Props ({name => 'identity'}, {name => '_array'});
use Util::ObjectHash;


sub pre_process {
    my ($self, @args) = @_;

    my @a = @{$args[1]};
    my $array = \@a;
    
    return (
        identity   => $args[0],
        _array   => $array
    );
}

# $compareFunc4Sort is optional
sub elements {
    my ($self, $compareFunc4Sort) = @_;
    
    if(!$compareFunc4Sort) {
        return Util::Iterator->new($self->_array());
    }
    
    my $ar = $self->_array();
    
    my @res = sort {$compareFunc4Sort->($a, $b)} @$ar;
    
    return Util::Iterator->new(\@res);    
}

=doc
  returns the sub group having idendity eq to id, or undef
=cut

sub getSubgroupWithIdentity {
    my ($self, $id) = @_;

    my $subGroups = $self->elements();    
    my @res = ();
    
    while($subGroups->hasNext()) {

        my $subGroup = $subGroups->getNext();
        
        if($subGroup->identity() eq $id) {
            
            return $subGroup;
        }
    }
    
    undef
}

# only valid if elements are (sub) Groups
sub elementsSortedByGroupIdentity {
    my ($self) = @_;
    
    $self->elements( 
        sub {
            my $a = shift;
            my $b = shift;
            if(ref($a) eq __PACKAGE__ && ref($b) eq __PACKAGE__) {
                return $a->identity() cmp $b->identity();
            }
            
            1;
        }
    );
}

sub count {
    my ($self) = @_;

    return @{$self->_array()};
}


sub asNestedLists {
    my ($self) = @_;
    
    my $elems = $self->_array();
    
    my @res = ();
    
    for my $e (@$elems) {

        if(ref($e) eq __PACKAGE__) {
            push(@res, $e->asNestedLists());
        }
        else {
            push(@res, $e);
        }
    }
    
    return \@res;
}

sub _hashElements {
    my ($iterator, $signer) = @_;

    if (ref($iterator) eq 'ARRAY') {
        $iterator = Util::Iterator->new($iterator);
    }
    elsif (!ref($iterator) =~ 'Util::Iterator=.*') {
        die "expected a Util::Iterator or an ARRAY.";
    }

    my $h = Util::ObjectHash->new();

    while ($iterator->hasNext()) {
        my $e = $iterator->getNext();

        my $sig = &$signer($e);
        
        if(!defined($sig)) {
            next;
        }

        my $elements = $h->get($sig);

        if (!defined($elements)) {
            $elements = [$e];
            $h->add($sig, $elements);
        }
        else {
            push(@$elements, $e);
        }
    }

    return $h;
}

sub Build {
    my ($elements, $groupingFunctions) = @_;
        
    return _Build(undef, $elements, $groupingFunctions);
}

sub _Build {
    my ($k, $elements, $groupingFunctions) = @_;

    if (@$groupingFunctions == 0) {
        
        return Util::Group->new($k, $elements);
    }
    
    my @gf = @{$groupingFunctions};
    my $f  = shift(@gf);

    my $h = _hashElements($elements, $f);
    my $hEntries = $h->entries();

    my @subGroups = ();
    
    for my $e (@$hEntries) {
                
        my $subGroup = _Build($e->[0], $e->[1], \@gf);
        push(@subGroups, $subGroup);
    }

    my $res = Util::Group->new($k, \@subGroups);

    return $res;
}

=doc

    $groupFuncs is a list of function refs (one for each level in the group tree) that will be applied on 
    each group in a pre order traversal. A function can be substituted for a list of 2 
    function refs to support a post call.
    
    Example :
    
    $g->visit([
      $f1,
      $f2,
      [$f3Pre, $f4Post],
      $f4
    ]);

    $f3Pre and $f3Post will get called on all level 3 groups respectively before and after $f4 
    calls are made on level 4 sub groups.

=cut
sub visitLevels {
    my ($self, $groupFuncs) = @_;

    unshift(@$groupFuncs, undef);
    
    _visitLevels($self, $groupFuncs);
}

sub _visitLevels {
    my ($group, $dimFunc) = @_;

    my @df = @{$dimFunc};
    my $f  = shift(@df);

    my $preFunc;
    my $postFunc;
    
    if(defined($f)) {
        
        if(ref($f) eq 'ARRAY') {
            $preFunc = $f->[0];
            $postFunc = $f->[1];
        }
        elsif(ref($f) eq 'CODE') {
            $preFunc = $f;
        }
        else {
            die "expected a function reference of an array of function reference (preFunc and postFunc).";
        }
        
        $preFunc->($group);
    }
    
    if(ref($group) ne 'Util::Group') {
        return;
    }

    my $subGroups = $group->elementsSortedByGroupIdentity();    

    while($subGroups->hasNext()) {

        my $subGroup = $subGroups->getNext();
        
        _visitLevels($subGroup, \@df);
    }
    
    if(defined($postFunc)) {
        $postFunc->($group);
    }
}

1;
