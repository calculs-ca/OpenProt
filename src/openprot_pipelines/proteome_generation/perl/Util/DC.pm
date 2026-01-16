
package Util::DC;
use strict;


sub hGet {
    my ($href, $key, $message) = @_;

    ensureStaticAccess($href);

    my $val = $href->{$key};
    
    if(defined($val)) {
        return $val;
    }

    my $msg = "key $key not found in hash";
    
    if(defined($message)) {
       $msg = $msg . ' ' .$message;
    }
    
    die $msg;
}

sub aGet {
    my ($arrayRef, $index) = @_;
    
    ensureStaticAccess($arrayRef);

    if($index >= @$arrayRef) {
        die "array index out of bounds : " . $index;
    }
    
    return @$arrayRef[$index];
}

sub ensureStaticAccess {
       
    my $p = shift;
    my $p1 = __PACKAGE__;
    if($p eq $p1) {
        die __PACKAGE__  .  " defines only static methods do not use the '->' operator";
    }
}

sub assertScalarsEqual {
    my ($actual, $expected, $msg) = @_;

    ensureStaticAccess($actual);
    
    if(!$msg) {
        $msg = "expected $expected, got $actual";
    }
        
    assertTrue($actual == $expected, $msg);
}

sub assertStringEqual {
    my ($actual, $expected, $msg) = @_;

    ensureStaticAccess($actual);
    
    if(!$msg) {
        $msg = "expected $expected, got $actual";
    }
        
    assertTrue($actual eq $expected, $msg);
}

sub assertTrue {
    my ($bool, $msg) = @_;
    
    if(!$msg) {
        $msg = "expected TRUE, got $bool";
    }
    
    die $msg unless $bool;
}

sub assertListsEqual {
    my ($list1, $list2) = @_;
    
    ensureStaticAccess($list1);
    
    for ( my $i = 0 ; $i < $list1 ; $i++ ) {
        
        assertTrue($list1->[$i] == $list2->[$i], 
            "lists not equal, values at index $i differ,  $list1->[$i] != $list2->[$i]");            
    }
}

sub assertDies{
    my ($msg, $func) = @_;

    eval {
        $func->();
    };
    
    if(!$@) {
        die "Expected die : $msg";
    }
}

1;
