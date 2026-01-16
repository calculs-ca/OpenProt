package Util::ListUtil;


sub unique
{
    my $class = shift;
    my %h = map { $_ => 1 } @_;
    return (keys %h);
}

1;