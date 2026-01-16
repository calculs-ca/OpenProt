#==========================================================================
#              Taken from a file made by Martien Verbruggen(1995-1998)
#              Copyright (c) 2004 David Brunelle
#--------------------------------------------------------------------------
#
#   Name:
#       Bio::MONA::Util::barsWithErrors
#
#
#==========================================================================
 
package Util::Graph::RatioBarsWithErrors;

use strict;

use GD::Graph::axestype;
use GD::Graph::utils qw(:all);
use GD::Graph::colour qw(:colours);

use base 'GD::Graph::bars';

use constant PI => 4 * atan2(1,1);

=head2 plot

DESC called by the constructor???

=cut

sub initialise
{
    my $self = shift;
    $self->SUPER::initialise();
    $self->set(correct_width => 1);
}


=head2 plot

DESC draw the graph
ARGS data : list ref, data accoring to the GD::Graph format
ARGS relErrors : list ref, standard deviation according to GD:Grapf format
NOTE This merely call the plot function of the axetypes object
NOTE while adding the std deviations to internal data

=cut

sub plot
{
    my $self = shift;
    my $data = shift;
    my $relErrors = shift;
    my $hideErrorBars = shift;
    my $hideDataBars = shift;
    
    $self->{_hide_error_bars} = $hideErrorBars;
    $self->{_hide_data_bars} = $hideDataBars;
    
    $self->check_rel_errors($relErrors) or return;
    
    $self->SUPER::plot($data);
        
    return $self->{graph};
}

=head2 check_rel_errors 

DESC fill rel errors data to GD::Graph
ARGS relErrors : list ref, standard deviation according to GD:Grapf format
NOTE Very similar to check_data in axetypes

=cut

sub check_rel_errors 
{
    my $self = shift;
    my $relErrors = shift;

    $self->{_rel_errors} = GD::Graph::Data->new($relErrors) 
        or return $self->_set_error(GD::Graph::Data->error);
    
       
    $self->{_rel_errors}->make_strict;

    $self->{_rel_errors}->num_sets > 0 && $self->{_rel_errors}->num_points > 0
        or return $self->_set_error('No data sets or points');
    
    return $self;
}

sub _get_bottom
{
    my $self = shift;
    my ($ds, $np) = @_;
    my $bottom = $self->{zeropoint};
    $bottom = $self->val_to_pixel(0,$self->{y_min_value}) if $self->{y_min_value};
    
    if ($self->{cumulate} && $ds > 1)
    {
        my $left;
        my $pvalue = $self->{_data}->get_y_cumulative($ds - 1, $np);
        ($left, $bottom) = $self->val_to_pixel($np + 1, $pvalue, $ds);
        $bottom = $left if $self->{rotate_chart};
    }

    return $bottom;
}

=head2 plot

DESC draw the graph
ARGS data : list ref, data accoring to the GD::Grapg format
ARGS relErrors : list ref, standard deviation according to GD:Grapf format
NOTE This merely call the plot function of the axetypes object
NOTE while adding the std deviations to internal data

=cut

sub draw_data_set_v
{
    my $self = shift;
    my $ds = shift;  # this look like an indice to the data set
    my $bar_s = $self->{bar_spacing}/2;
    
    # Pick a data colour
    my $dsci = $self->set_clr($self->pick_data_clr($ds));
    # contrib "Bremford, Mike" <mike.bremford@gs.com>
    my $brci = $self->set_clr($self->pick_border_clr($ds));

    my @values = $self->{_data}->y_values($ds) or
        return $self->_set_error("Impossible illegal data set: $ds",
            $self->{_data}->error);
    
	# Added by David Brunelle : For uses in error bars
    my @errValues = $self->{_rel_errors}->y_values($ds) or
             return $self->_set_error("Impossible illegal data set: $ds",
                    $self->{_rel_errors}->error);

    my @erFactor = $self->{_rel_errors}->x_values;
        
    my $topvalues = $self->_top_values;

    for (my $i = 0; $i < @values; $i++) 
    {
        my $value = $values[$i];
        my $errValue = $errValues[$i];
        
        next unless defined $value;

        my $bottom = $self->_get_bottom($ds, $i);
        
        $value = $self->{_data}->get_y_cumulative($ds, $i)
            if ($self->{cumulate});

        # CONTRIB Jeremy Wadsack
        #
        # cycle_clrs option sets the color based on the point, 
        # not the dataset.
        $dsci = $self->set_clr($self->pick_data_clr($i + 1))
            if $self->{cycle_clrs};
        $brci = $self->set_clr($self->pick_data_clr($i + 1))
            if $self->{cycle_clrs} > 1;

        # get coordinates of top and center of bar
        my ($xp, $t) = $self->val_to_pixel($i + 1, $value, $ds);
        
		# Added by David Brunelle for error bar drawing
		# exp is usefull for the error bar, but we need a first variable   
        my ($exp, $et) = $self->val_to_pixel($i + 1, $value + ($errValue * $erFactor[$i]), $ds);
        my ($exp2, $eb) = $self->val_to_pixel($i + 1, $value - ($errValue * $erFactor[$i]), $ds);
          
        # calculate left and right of bar
        my ($l, $r);
        
        if (ref $self eq 'GD::Graph::mixed' || $self->{overwrite})
        {
            $l = $xp - $self->{x_step}/2 + $bar_s + 1;
            $r = $xp + $self->{x_step}/2 - $bar_s;
        }
        else
        {
            $l = $xp 
                - $self->{x_step}/2
                + ($ds - 1) * $self->{x_step}/$self->{_data}->num_sets
                + $bar_s + 1;
            $r = $xp 
                - $self->{x_step}/2
                + $ds * $self->{x_step}/$self->{_data}->num_sets
                - $bar_s;
        }
        
        # draw the bar
		$self->_draw_shadow($ds, $i, $value, $topvalues, $l, $t, $r, $bottom);
        unless ($self->{_hide_data_bars}){
            if ($value >= 0)
            {
                # positive value
                $self->{graph}->filledRectangle($l, $t, $r, $bottom, $dsci)
                    if defined $dsci;
                $self->{graph}->rectangle($l, $t, $r, $bottom, $brci) 
                    if defined $brci && $r - $l > $self->{accent_treshold};
    
                $self->{_hotspots}->[$ds]->[$i] = ['rect', $l, $t, $r, $bottom]
            }
            else
            {
                # negative value
                $self->{graph}->filledRectangle($l, $bottom, $r, $t, $dsci)
                    if defined $dsci;
                $self->{graph}->rectangle($l, $bottom, $r, $t, $brci) 
                    if defined $brci && $r - $l > $self->{accent_treshold};
    
                $self->{_hotspots}->[$ds]->[$i] = ['rect', $l, $bottom, $r, $t]
            }
        }
		# Added By David Brunelle for the Error bar
		# Note : I fixed the color of the bars to black out of convenience
        unless ($self->{_hide_error_bars}){
            my $ec = ($l + $r) / 2;
            my $el = $ec - (($r-$l)/4);
            my $er = $ec + (($r-$l)/4);
            
            if(!defined($self->{black})) {
                $self->{black} = $self->{graph}->colorAllocate(0,0,0);
            }
            if(!defined($self->{dark_red})){
                $self->{dark_red} = $self->{graph}->colorAllocate(100,0,0);
            }
            $self->{graph}->line($ec,$eb,$ec,$et,$self->{black});
            if($self->{_hide_data_bars}){
                $self->{graph}->filledEllipse($ec,$et,($el-$er)/2,($el-$er)/2,$self->{dark_red});
                $self->{graph}->filledEllipse($ec,$eb,($el-$er)/2,($el-$er)/2,$self->{dark_red});
            }
            else{
                
                $self->{graph}->line($el,$eb,$er,$eb,$self->{black});
                $self->{graph}->line($el,$et,$er,$et,$self->{black});    
            }
            
        }
    }

    return $ds;
}

=head2 plot

DESC draw the graph
ARGS data : list ref, data accoring to the GD::Grapg format
ARGS relErrors : list ref, standard deviation according to GD:Grapf format
NOTE This merely call the plot function of the axetypes object
NOTE while adding the std deviations to internal data

=cut

sub draw_data_set_h
{
    my $self = shift;
    my $ds = shift;
    
    my $bar_s = $self->{bar_spacing}/2;

    # Pick a data colour
    my $dsci = $self->set_clr($self->pick_data_clr($ds));
    # contrib "Bremford, Mike" <mike.bremford@gs.com>
    my $brci = $self->set_clr($self->pick_border_clr($ds));

    my @values = $self->{_data}->y_values($ds) or
        return $self->_set_error("Impossible illegal data set: $ds",
            $self->{_data}->error);
	
	# Added by David Brunelle : For uses in error bars
    my @errValues = $self->{_rel_errors}->y_values($ds) or
             return $self->_set_error("Impossible illegal data set: $ds",
                    $self->{_rel_errors}->error);

    my @erFactor = $self->{_rel_errors}->x_values;
   
    my $topvalues = $self->_top_values;

    for my $i (0 .. $#values) 
    {
        my $value = $values[$i];
        my $errValue = $errValues[$i];
        
        next unless defined $value;

        my $l = $self->_get_bottom($ds, $i);
        $value = $self->{_data}->get_y_cumulative($ds, $i)
            if ($self->{cumulate});

        # CONTRIB Jeremy Wadsack
        #
        # cycle_clrs option sets the color based on the point, 
        # not the dataset.
        $dsci = $self->set_clr($self->pick_data_clr($i + 1))
            if $self->{cycle_clrs};
        $brci = $self->set_clr($self->pick_data_clr($i + 1))
            if $self->{cycle_clrs} > 1;

        # get coordinates of right and center of bar
        my ($r, $xp) = $self->val_to_pixel($i + 1, $value, $ds);

		# Added by David Brunelle for error bar drawing
		# exp is usefull for the error bar, but we need a first variable   
        my ($er, $exp) = $self->val_to_pixel($i + 1, $value + ($errValue * $erFactor[$i]), $ds);
        my ($el, $exp2) = $self->val_to_pixel($i + 1, $value - ($errValue * $erFactor[$i]), $ds);
                
        # calculate top and bottom of bar
        my ($t, $b);

        if (ref $self eq 'GD::Graph::mixed' || $self->{overwrite})
        {
            $t = $xp - $self->{x_step}/2 + $bar_s + 1;
            $b = $xp + $self->{x_step}/2 - $bar_s;
        }
        else
        {
            $t = $xp 
                - $self->{x_step}/2
                + ($ds - 1) * $self->{x_step}/$self->{_data}->num_sets
                + $bar_s + 1;
            $b = $xp 
                - $self->{x_step}/2
                + $ds * $self->{x_step}/$self->{_data}->num_sets
                - $bar_s;
        }

        # draw the bar
        unless ($self->{_hide_data_bars}){
            $self->_draw_shadow($ds, $i, $value, $topvalues, $l, $t, $r, $b);
            if ($value >= 0)
            {
                # positive value
                $self->{graph}->filledRectangle($l, $t, $r, $b, $dsci)
                    if defined $dsci;
                $self->{graph}->rectangle($l, $t, $r, $b, $brci) 
                    if defined $brci && $b - $t > $self->{accent_treshold};
    
                $self->{_hotspots}->[$ds]->[$i] = ['rect', $t, $l, $r, $b]
            }
            else
            {
                # negative value
                $self->{graph}->filledRectangle($r, $t, $l, $b, $dsci)
                    if defined $dsci;
                $self->{graph}->rectangle($l, $t, $r, $b, $brci) 
                    if defined $brci && $b - $t > $self->{accent_treshold};
    
                $self->{_hotspots}->[$ds]->[$i] = ['rect', $t, $l, $b, $r];
            }
        }
		# Added By David Brunelle for the Error bar
		# Note : I fixed the color of the bars to black out of convenience
        unless ($self->{_hide_error_bars}){
            my $ec = ($b + $t) / 2;
            my $eb = $ec - (($t-$b)/4);
            my $et = $ec + (($t-$b)/4);
            
            if(!defined($self->{black})) {
                $self->{black} = $self->{graph}->colorAllocate(0,0,0);
            }
            if(!defined($self->{dark_red})){
                $self->{dark_red} = $self->{graph}->colorAllocate(100,0,0);
            }
            $self->{graph}->line($el,$ec,$er,$ec,$self->{black});
            if($self->{_hide_data_bars}){
                $self->{graph}->filledEllipse($ec,$et,($el-$er)/2,($el-$er)/2,$self->{dark_red});
                $self->{graph}->filledEllipse($ec,$eb,($el-$er)/2,($el-$er)/2,$self->{dark_red});
            }
            else{
                $self->{graph}->line($eb,$el,$et,$el,$self->{black});
                $self->{graph}->line($eb,$er,$et,$er,$self->{black});                
            }
            
        }    
    }

    return $ds;
}

=head2 draw_data_set

DESC draw the graph
NOTE This function is identical to its parent, but due to the way it work, it needs to be there

=cut

sub draw_data_set
{
    $_[0]->{rotate_chart} ? goto &draw_data_set_h : goto &draw_data_set_v;
}

sub set_max_min
{
    my $self = shift;

    # XXX fix to calculate min and max for each data set
    # independently, and store in an array. Then, based on use_axis,
    # pick the minimust and maximust for each axis, and use those.

    # First, calculate some decent values
    if ( $self->{two_axes} ) 
    {
        my $min_range_1 = defined($self->{min_range_1})
                ? $self->{min_range_1}
                : $self->{min_range};
        my $min_range_2 = defined($self->{min_range_2})
                ? $self->{min_range_2}
                : $self->{min_range};
        (
	    $self->{y_min}[1], $self->{y_max}[1],
	    $self->{y_min}[2], $self->{y_max}[2],
	    $self->{y_tick_number}
        ) = _best_dual_ends(
                $self->_correct_y_min_max($self->{_data}->get_min_max_y(1)), 
		    $min_range_1,
                $self->_correct_y_min_max($self->{_data}->get_min_max_y(2)), 
		    $min_range_2,
                $self->{y_tick_number}
        );
    } 
    else 
    {
        my ($y_min, $y_max);
        my ($e_min, $e_max);
        if ($self->{cumulate})
        {
            my $data_set = $self->{_data}->copy();
            $data_set->cumulate;
            ($y_min, $y_max) = $data_set->get_min_max_y($data_set->num_sets);
        }
        else
        {
            ($y_min, $y_max) = $self->{_data}->get_min_max_y_all;
            ($e_min, $e_max) = $self->{_rel_errors}->get_min_max_y_all;
        }
	($y_min, $y_max) = $self->_correct_y_min_max($y_min - $e_max, $y_max + $e_max);
        
        ($self->{y_min}[1], $self->{y_max}[1], $self->{y_tick_number}) =
            _best_ends($y_min, $y_max, @$self{'y_tick_number','y_min_range'});
    }

    if (defined($self->{x_tick_number}))
    {
        if (defined($self->{x_min_value}) && defined($self->{x_max_value}))
        {
            $self->{true_x_min} = $self->{x_min_value};
            $self->{true_x_max} = $self->{x_max_value};
        }
        else
        {
            ($self->{true_x_min}, $self->{true_x_max}) = 
                $self->{_data}->get_min_max_x;
            ($self->{x_min}, $self->{x_max}, $self->{x_tick_number}) =
                _best_ends($self->{true_x_min}, $self->{true_x_max},
                        @$self{'y_tick_number','y_min_range'});
 
        }
    }

    # Overwrite these with any user supplied ones
    $self->{y_min}[1] = $self->{y_min_value}  if defined $self->{y_min_value};
    $self->{y_min}[2] = $self->{y_min_value}  if defined $self->{y_min_value};

    $self->{y_max}[1] = $self->{y_max_value}  if defined $self->{y_max_value};
    $self->{y_max}[2] = $self->{y_max_value}  if defined $self->{y_max_value};

    $self->{y_min}[1] = $self->{y1_min_value} if defined $self->{y1_min_value};
    $self->{y_max}[1] = $self->{y1_max_value} if defined $self->{y1_max_value};

    $self->{y_min}[2] = $self->{y2_min_value} if defined $self->{y2_min_value};
    $self->{y_max}[2] = $self->{y2_max_value} if defined $self->{y2_max_value};

    $self->{x_min}    = $self->{x_min_value}  if defined $self->{x_min_value};
    $self->{x_max}    = $self->{x_max_value}  if defined $self->{x_max_value};

    if ($self->{two_axes})
    {
        # If we have two axes, we need to make sure that the zero is at
        # the same spot.
        # And we need to change the number of ticks on the axes

        my $l_range = $self->{y_max}[1] - $self->{y_min}[1];
        my $r_range = $self->{y_max}[2] - $self->{y_min}[2];

        my $l_top = $self->{y_max}[1]/$l_range;
        my $r_top = $self->{y_max}[2]/$r_range;
        my $l_bot = $self->{y_min}[1]/$l_range;
        my $r_bot = $self->{y_min}[2]/$r_range;

        if ($l_top > $r_top)
        {
            $self->{y_max}[2] = $l_top * $r_range;
            $self->{y_min}[1] = $r_bot * $l_range;
            $self->{y_tick_number} *= 1 + abs $r_bot - $l_bot;
        }
        else
        {
            $self->{y_max}[1] = $r_top * $l_range;
            $self->{y_min}[2] = $l_bot * $r_range;
            $self->{y_tick_number} *= 1 + abs $r_top - $l_top;
        }
    }

    # Check to see if we have sensible values
    if ($self->{two_axes}) 
    {
        for my $i (1 .. 2)
        {
            my ($min, $max) = $self->{_data}->get_min_max_y($i);
            return $self->_set_error("Minimum for y" . $i . " too large")
                if $self->{y_min}[$i] > $min;
            return $self->_set_error("Maximum for y" . $i . " too small")
                if $self->{y_max}[$i] < $max;
        }
    } 

    return $self;
}

sub _best_ends 
{
    my ($min, $max, $n_ref, $min_range) = @_;

    # Adjust for the min range if need be
    ($min, $max) = _fit_vals_range($min, $max, $min_range);

    my ($best_min, $best_max, $best_num) = ($min, $max, 1);

    # mgjv - Sometimes, for odd values, and only one data set, this will be
    # necessary _after_ the previous step, not before. Data sets of one
    # long with negative values were causing infinite loops later on.
    ($min, $max) = ($max, $min) if ($min > $max);

    # Check that min and max are not the same, and not 0
    ($min, $max) = ($min) ? ($min * 0.5, $min * 1.5) : (-1,1)
        if ($max == $min);
    
    my @n = ref($n_ref) ? @$n_ref : $n_ref;

    if (@n <= 0)
    {
        @n = (3..6);
    }
    else
    {
        @n = map { ref($_) ? @$_ : /(\d+)/i ? $1 : (3..6) } @n;
    }

    my $best_fit = 1e30;
    my $range = $max - $min;

    # create array of interval sizes
    my $s = 1;
    while ($s < $range) { $s *= 10 }
    while ($s > $range) { $s /= 10 }
    my @step = map {$_ * $s} (0.2, 0.5, 1, 2, 5);

    for my $n (@n) 
    {                               
        # Try all numbers of intervals
        next if ($n < 1);

        for my $step (@step) 
        {
            next if ($n != 1) && ($step < $range/$n); # $step too small

            my ($nice_min, $nice_max, $fit)
                    = _fit_interval($min, $max, $n, $step);

            next if $best_fit <= $fit;

            $best_min = $nice_min;
            $best_max = $nice_max;
            $best_fit = $fit;
            $best_num = $n;
        }
    }
    return ($best_min, $best_max, $best_num)
}


# Takes $min, $max, $step_count, $step_size.  Assumes $min <= $max and both
# $step_count and $step_size are positive.  Returns the fitted $min, $max,
# and a $fit statistic (where smaller is better).  Failure to fit the
# interval results in a poor fit statistic. :-)
sub _fit_interval
{
    my ($min, $max, $step_count, $step_size) = @_;

    my $nice_min = $step_size * int($min/$step_size);
    $nice_min  -= $step_size if ($nice_min > $min);
    my $nice_max   = ($step_count == 1)
            ? $step_size * int($max/$step_size + 1)
            : $nice_min + $step_count * $step_size;

    my $fit = _measure_interval_fit($nice_min, $min, $max, $nice_max);

    # Prevent division by zero errors further up
    return ($min, $max, 0) if ($step_size == 0);
    return ($nice_min, $nice_max, $fit);
}

# Takes 2 values and a minimum range.  Returns a min and max which holds
# both values and is at least that minimum size
sub _fit_vals_range
{
    my ($min, $max, $min_range) = @_;

    ($min, $max) = ($max, $min) if $max < $min;

    if (defined($min_range) and $min_range > $max - $min)
    {
        my $nice_min = $min_range * int($min/$min_range);
        $nice_min = $nice_min - $min_range if $min < $nice_min;
        my $nice_max = $max < $nice_min + $min_range
                ? $nice_min + $min_range
                : $max;
        ($min, $max) = ($nice_min, $nice_max);
    }
    return ($min, $max);
}

# Takes $bmin, $min, $max, $bmax and returns a fit statistic for how well
# ($bmin, $bmax) encloses the interval ($min, $max).  Smaller is better,
# and failure to fit will be a very bad fit.  Assumes that $min <= $max
# and $bmin < $bmax.
sub _measure_interval_fit
{
    my ($bmin, $min, $max, $bmax) = @_;
    return 1000 if $bmin > $min or $bmax < $max;

    my $range = $max - $min;
    my $brange = $bmax - $bmin;

    return $brange < 10 * $range
            ? ($brange / $range)
            : 10;
 }

sub setup_coords
{
    my $s = shift;

    # Do some sanity checks
    $s->{two_axes} = 0 if $s->{_data}->num_sets != 2 || $s->{two_axes} < 0;
    $s->{two_axes} = 1 if $s->{two_axes} > 1;

    delete $s->{y_label2} unless $s->{two_axes};

    # Set some heights for text
    $s->{tfh}  = 0 unless $s->{title};
    $s->{xlfh} = 0 unless $s->{x_label};

    # Make sure the y1 axis has a label if there is one set for y in
    # general
    $s->{y1_label} = $s->{y_label} if !$s->{y1_label} && $s->{y_label};

    # Set axis tick text heights and widths to 0 if they don't need to
    # be plotted.
    $s->{xafh} = 0, $s->{xafw} = 0 unless $s->{x_plot_values}; 
    $s->{yafh} = 0, $s->{yafw} = 0 unless $s->{y_plot_values};

    # Calculate minima and maxima for the axes
    $s->set_max_min() or return;

    # Create the labels for the axes, and calculate the max length
    $s->create_y_labels();
    $s->create_x_labels(); # CONTRIB Scott Prahl

    # Calculate the boundaries of the chart
    $s->_setup_boundaries() or return;

    # CONTRIB Scott Prahl
    # make sure that we can generate valid x tick marks
    undef($s->{x_tick_number}) if $s->{_data}->num_points < 3;
    undef($s->{x_tick_number}) if
        !defined $s->{x_max} || 
        !defined $s->{x_min} || 
        $s->{x_max} == $s->{x_min};

    $s->{rotate_chart} ? $s->setup_x_step_size_h() :
                         $s->setup_x_step_size_v();

    # get the zero axis level
    my ($zl, $zb) = $s->val_to_pixel(0, 0, 1);
    ($zl,$zb) = $s->val_to_pixel(0,$s->{y_min_value},1) if $s->{y_min_value};
    $s->{zeropoint} = $s->{rotate_chart} ? $zl : $zb;
    
    
    # More sanity checks
    $s->{x_label_skip} = 1      if $s->{x_label_skip}  < 1;
    $s->{y_label_skip} = 1      if $s->{y_label_skip}  < 1;
    $s->{y_tick_number} = 1     if $s->{y_tick_number} < 1;

    return $s;
} 
 
1;