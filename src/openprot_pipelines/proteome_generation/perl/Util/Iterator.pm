package Util::Iterator;

use strict;
use Util::Class::Constr 'pre_process';
use Util::Class::Props ({name => '_hasNext'}, {name => '_getNext'}, {name => '_array'});

my $EMPTY_ITERATOR__ = Util::Iterator->new([]);


sub EMPTY_ITERATOR {
    $EMPTY_ITERATOR__
}

sub pre_process {
    my ($self, @args) = @_;

    my $hasNext;
    my $next;
    my $array;

    if (ref($args[0]) eq 'ARRAY') {

        my @a = @{$args[0]};
        $array = \@a;

        $hasNext = sub {
            return @a > 0;
        };

        $next = sub {
            return pop(@a);
        };
    }
    else {
        $hasNext = $args[0];
        $next    = $args[1];
    }

    return (
        _hasNext => $hasNext,
        _getNext => $next,
        _array   => $array
    );
}

sub CreateFromIterators {
    my $ar = \@_;
    
    my $it = shift(@$ar);

    my $hasNext = sub {

        while($it) {
            if($it->hasNext()) {
                return 1;
            }

            $it = shift(@$ar);    
        }
        
        return 0;
    };

    my $next = sub {
        
        return $it->getNext();
    };
    
    return Util::Iterator->new($hasNext, $next);
}

sub CreateFromDBIArrayRefResultSet {
    my ($rs) = @_;

    CreateFromOtherIteratorImplemetation(
        $rs, sub {shift->fetchrow_arrayref()});
}

sub CreateFromOtherIteratorImplemetation {
    my ($rs, $getNextFunc) = @_;
    
    my $row;

    my $hasNext = sub {
        $row = $getNextFunc->($rs)
    };

    my $next = sub {
        $row
    };
    
    return Util::Iterator->new($hasNext, $next);
}
sub CreateFromRecursiveList {
    my ($recursiveList) = @_;
    
    my $res = [];
    _recurseList($recursiveList, $res);
    
    return Util::Iterator->new($res);    
}

sub _recurseList {
    my ($l, $res) = @_;
    
    if(ref($l) ne 'ARRAY') {
        push(@$res, $l);
        return;
    }
    
    for my $le (@$l) {
        _recurseList($le, $res);
    }
}

sub toArray {
    my ($self) = @_;
    
    my $a = $self->_array();
    
    if(defined($a)) {
        my @copy = @{$a};
        return \@copy;
    }
    
    my @res = ();
    
    while($self->hasNext()) {
        push(@res, $self->getNext());
    }
    
    return \@res;
}

sub map {
    my ($self, $func) = @_;

    my @res = ();
    
    while($self->hasNext()) {
        push(@res, $func->($self->getNext()));
    }
    
    \@res
}

sub hasNext {
    my ($self) = @_;

    $self->_hasNext()->();    
}

sub getNext {
    my ($self) = @_;

    $self->_getNext()->();
}

sub TESTS {

    _ASSERT_ABCDEF(Util::Iterator::CreateFromIterators(Util::Iterator->new(['a', 'b', 'c', 'd', 'e', 'f'])));

    my $abc = Util::Iterator->new(['a', 'b', 'c']);
    my $def = Util::Iterator->new(['d', 'e', 'f']);

    _ASSERT_ABCDEF(Util::Iterator::CreateFromIterators($abc, $def));

    $abc = Util::Iterator->new(['a', 'b', 'c']);
    my $empty = Util::Iterator->new([]);
    $def = Util::Iterator->new(['d', 'e', 'f']);

    _ASSERT_ABCDEF(Util::Iterator::CreateFromIterators($abc, $empty, $def));

    print "a";
}

sub _ASSERT_ABCDEF {
    
    my $abcdef = shift;
    
    Util::DC::assertTrue($abcdef->hasNext());
    Util::DC::assertScalarsEqual($abcdef->getNext(), 'a');
    Util::DC::assertTrue($abcdef->hasNext());
    Util::DC::assertScalarsEqual($abcdef->getNext(), 'b');
    Util::DC::assertTrue($abcdef->hasNext());
    Util::DC::assertScalarsEqual($abcdef->getNext(), 'c');
    Util::DC::assertTrue($abcdef->hasNext());
    Util::DC::assertScalarsEqual($abcdef->getNext(), 'd');
    Util::DC::assertTrue($abcdef->hasNext());
    Util::DC::assertScalarsEqual($abcdef->getNext(), 'e');
    Util::DC::assertTrue($abcdef->hasNext());
    Util::DC::assertScalarsEqual($abcdef->getNext(), 'f');
    
}

1;
