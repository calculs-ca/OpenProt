#!/usr/bin/perl

use strict;
use warnings;

use JSON;
use Data::Dump qw(dump);

my @cit = @ARGV;

my $json_obj;
my $json = JSON->new;
print STDERR "combining cit metadata!\n";
foreach my $c (@cit){
    print STDERR "opneing cit $c\n";
    open(my $fh, "<", "$c") or die "Can't open < $c: $!";
    local $/;
    my $json_str = <$fh>;
    # print $json_str . "\n";
    my $json_obj_tmp = from_json($json_str, {utf8 => 1});

    if(!defined($json_obj)){
        $json_obj = $json_obj_tmp;
    }
    else{
        push @{ $json_obj->{genomic} }, @{ $json_obj_tmp->{genomic} };
        push @{ $json_obj->{conditions} }, @{ $json_obj_tmp->{conditions} };

    }
    close($fh)
}

print to_json($json_obj, {utf8 => 1});

print STDERR "done!\n";

