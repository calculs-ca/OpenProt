package Util::ClassUtil;

use strict;
use warnings;

use Carp;
use Util::ConstantHash;

##DOC

=head2 optionalArguments

DESC Validate an argument hash with a default hash. Sets any unspecified argument to default value. Die if any argument not defined in defaults.
ARGS opth: A hashref containing the arguments (name => value).
ARGS defaults: A hashref containing the default arguments (name => value).
RETV A hashref containing the passed arguments plus all default arguments not specified. 

=cut

sub optionalArguments
{
    my ($opth, $defaults) = @_;
    my %options = %$defaults;

    while (my ($pname, $pvalue) = each %$opth)
    {
        if (exists $options{$pname})
        {
            $options{$pname} = $pvalue; 
        }
        else
        {
            confess "unknown parameter '$pname'";
        }
    }

    my $tied = {};
    tie %$tied, 'Util::ConstantHash', \%options;

    return $tied;
}


1;
