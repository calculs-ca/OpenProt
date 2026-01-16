package Util::Outlier;

use Util::ClassUtil;

my $__mad_threshold;

#
# Interface
#
# Returns an arrayref of outliers removed. Ouliers are either a single index
# referring to the input dataset, or a tuple containing the index and the
# outlier distance based on the metric used if the option 'index_with_distance' is used.
#
# By default removes any outlier until no more are detected. The number of outliers
# can be restricted using option 'max_outlier'.
#
sub detect
{
    my ($class, $method, $dataset, $threshold, $opth) = @_;
    return [] if (grep { defined $_ } @$dataset) < 3;

    my $options = Util::ClassUtil::optionalArguments
      (
        $opth,
        {
            index_with_distance => undef,
            max_outlier         => undef,
            mad_threshold       => 3.5,
        },
      );
      
    $__mad_threshold = $options->{mad_threshold};

    # List that will be returned
    my $outliers  = [];
    my $stop_size = 2;
    my $detected  = 1;

    # we need to copy dataset
    $dataset = [@$dataset];

    if (defined $options->{max_outlier})
    {
        $stop_size = @$dataset - $options->{max_outlier};
        $stop_size = 2 if $stop_size < 2;
    }

    while ($detected and (grep { defined $_ } @$dataset) > $stop_size)
    {
        my $rv;
        eval sprintf ('$rv = $class->_detect_%s ($dataset, $threshold)', $method);
        die "$class detect method '$method' failed: $@" if $@;

        if (defined $rv->[0])
        {
            push @$outliers, ($options->{index_with_distance} ? $rv : $rv->[0]);
            $dataset->[$rv->[0]] = undef;
        }
        else
        {
            $detected = undef;
        }
    }

    return $outliers;
}

sub __abs_dist_to_median
{
    my ($d, $m) = @_;
    return $d;
}

sub __rel_dist_to_median

{
    my ($d, $m) = @_;
    return $d / ($m == 0 ? 1e-16 : $m);
}

#
# Detects a single outlier and returns its index in the given dataset.
#
# Modified Z-score (aka MAD) (Iglewicz and Hoaglin, 1993) to detect
# Absolute or relative threshold to median to validate the call.
#
#
sub _detect_MADA
{
    my ($class, $dataset, $threshold) = @_;
    return $class->__detect_MAD ($dataset, $threshold, \&__abs_dist_to_median);
}

sub _detect_MADR
{
    my ($class, $dataset, $threshold) = @_;
    $threshold = 0.025 unless defined $threshold;
    return $class->__detect_MAD ($dataset, $threshold, \&__rel_dist_to_median);
}

sub __detect_MAD
{
    my ($class, $dataset, $threshold, $dfunc) = @_;

    my $med = $class->median (@$dataset);
    my @dists = map { defined $_ ? abs ($_ - $med) : undef } @$dataset;
    my $mad = $class->median (@dists);

    # avoid dividing by zero
    $mad = 1e-16 if 0 == $mad;

    my $z_max;
    my $z_ix;
    my $ix = 0;

    foreach (@dists)
    {
        if (defined $_)
        {
            my $z = 0.6745 * $_ / $mad;

            if ($z > $__mad_threshold and &$dfunc ($_, $med) > $threshold)
            {
                if (not defined $z_max or $z > $z_max)
                {
                    $z_max = $z;
                    $z_ix  = $ix;
                }
            }

        }
        ++$ix;
    }

    return [$z_ix, $z_max];
}

#
# Detects a single outlier and returns its index in the given dataset.
#
# Relative Distance to Median: threshold on the highest relative
# distance to the median. Must be an outlier as called by MAD above.
#
#
sub _detect_RD2M
{
    my ($class, $dataset, $threshold) = @_;
    $threshold = 0.025 unless defined $threshold;

    my $med = $class->median (@$dataset);
    my $max_v;
    my $max_i;
    my $i = 0;

    foreach (@$dataset)
    {
        if (defined $_)
        {
            my $d = abs ($_ - $med) / $med;
            if (not defined $max_v or $d > $max_v)
            {
                $max_v = $d;
                $max_i = $i;
            }
        }
        ++$i;
    }

    undef ($max_i) unless $max_v > $threshold;
    return [$max_i, $max_v];
}

#
# Detects a single outlier and returns its index in the given dataset.
#
# Absolute Distance to Median: threshold on the highest absolute
# distance to the median.
#
#
sub _detect_AD2M
{
    my ($class, $dataset, $threshold) = @_;

    my $med = $class->median (@$dataset);
    $threshold = 0.025 * $med unless defined $threshold;
    my $max_v;
    my $max_i;
    my $i = 0;

    foreach (@$dataset)
    {
        if (defined $_)
        {
            my $d = abs ($_ - $med);
            if (not defined $max_v or $d > $max_v)
            {
                $max_v = $d;
                $max_i = $i;
            }
        }
        ++$i;
    }

    undef ($max_i) unless $max_v > $threshold;
    return [$max_i, $max_v];
}

sub median
{
    #
    # Support both perlish method call homogeneously
    #
    shift if $_[0] eq __PACKAGE__;
    
    #
    # Filter and sort : dereference two arrayref levels, filter out any other refs or undefs
    #
    my @sorted = sort { $a <=> $b } grep { defined $_ and not ref $_ } map { 'ARRAY' eq ref $_ ? @$_ : $_ } map { 'ARRAY' eq ref $_ ? @$_ : $_ } @_;

    return undef if 0 == @sorted;

    if (@sorted % 2 == 0)    # even => average of the two middles
    {
        my $m = @sorted / 2;
        return ($sorted[$m] + $sorted[$m - 1]) / 2;
    }
    else                     # odd => middle
    {
        return $sorted[(@sorted - 1) / 2];
    }
}

1;
