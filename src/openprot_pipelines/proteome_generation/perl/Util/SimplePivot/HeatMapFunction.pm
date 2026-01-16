package Util::SimplePivot::HeatMapFunction;
use strict;
use warnings;

use Graphics::ColorUtils qw/hsv2rgb/;

# important notices :
#  - In this object, a color is represented by an array of three values.
#  - The three values of each axis should be integers between 0 and 255 (inclusive).
#  - The color space used as a base is RGB.
#  - The following aliases can be used with the 'XXXX_color' properties :
#    . 'r' : red      [255,  0,  0]
#    . 'g' : green    [  0,255,  0]
#    . 'b' : blue     [  0,  0,255]
#    . 'c' : cyan     [  0,255,255]
#    . 'm' : magenta  [255,  0,255]
#    . 'y' : yellow   [255,255,  0]
#    . 'w' : white    [255,255,255]
#    (you can also use a custom color by using an array reference to the corresponding color)
#  - use 'out_of_range' as the key for out of bounds values in the codes hash (default : [0,0,0])

use Util::Class::Constr 'initialization';
use Util::Class::Props (
    {name => 'lower_bound', default => sub{'-1.0'}},
    {name => 'upper_bound', default => sub{'1.0'}},
    {name => 'cutoff', default => sub{'-0.1'}},
    {name => 'nb_of_steps', default => sub{'21'}},
    
    {name => 'first_color', default => sub{'b'}},
    {name => 'inflexion_color', default => sub{'w'}},
    {name => 'second_color', default => sub{'r'}},
    {name => 'default_max_codes_color', default => sub{'210'}},
    
    
    {name => 'type', default => sub{'difference'}},
    {name => 'get_difference_color'},
    {name => 'get_absolute_color'},
    {name => 'codes'}, #hash of codes with corresponding color
    
    {name => 'linearisation_fct'} #see subroutine _example_linearisation_fct for an example
    # you need to use a linearisation function only if your original scale is nonlinear
);

use constant ERROR_KEY_UNDEF => 'undefined';
use constant ERROR_KEY_OUTOFRANGE => 'out_of_range';

use constant DIFFERENCE_HEATMAP_FUNCTION => 'difference';
use constant ABSOLUTE_HEATMAP_FUNCTION => 'absolute';
#<< new modes should have their name defined here <<

sub initialization {
    my ($self) = @_;
    if(ref($self->codes)){
        my $codes_hash_ref = $self->codes;
        if(!exists($codes_hash_ref->{Util::SimplePivot::HeatMapFunction::ERROR_KEY_UNDEF()})) {
            $codes_hash_ref->{Util::SimplePivot::HeatMapFunction::ERROR_KEY_UNDEF()} = [80,80,80];
        }
        if(!exists($codes_hash_ref->{Util::SimplePivot::HeatMapFunction::ERROR_KEY_OUTOFRANGE()})) {
            $codes_hash_ref->{Util::SimplePivot::HeatMapFunction::ERROR_KEY_UNDEF()} = [0,0,0];
        }
    } else {
        my %codes_hash = (
            Util::SimplePivot::HeatMapFunction::ERROR_KEY_UNDEF() => [80,80,80],
            Util::SimplePivot::HeatMapFunction::ERROR_KEY_OUTOFRANGE() => [0,0,0],
        );
        $self->codes(\%codes_hash);
    }
    if(!defined($self->get_difference_color)) {
        $self->get_difference_color(\&default_get_difference_color);
    }
    if(!defined($self->get_absolute_color)) {
        $self->get_absolute_color(\&default_get_absolute_color);
    }
}

sub generate_codes_color {
    my ($self) = @_;
    my $codes_hash_ref = $self->codes;
    my $i = 0;
    my $step = int($self->default_max_codes_color/(keys(%$codes_hash_ref)-1));
    foreach my $key (keys(%$codes_hash_ref)) {
        $codes_hash_ref->{$key} = [$i,$i,$i];
        $i+=$step;
    }
}
# get_color :
#   Get the color corresponding to the value $value, also handle error codes.
sub get_color {
    my ($self, $value) = @_;
    
    #shorthands
    my $type = $self->type;
    my $cutoff = $self->cutoff;
    my $codes = $self->codes;
    
    if(defined($value)) {
        #check if the value is a valid number
        if($value =~ m/^([-+]?([0-9]+(\.[0-9]*)?|\.[0-9]+))(e[-+][0-9]+)?$/i) {
            #check if the value is in the range
            if($value >= $self->lower_bound && $value <= $self->upper_bound) {
                #return the corresponding color using the correct mode
                
                #  mode: difference
                if($type eq Util::SimplePivot::HeatMapFunction::DIFFERENCE_HEATMAP_FUNCTION()) {
                    #linearisation is optional, use it if the function is defined
                    if($self->linearisation_fct){
                        $value = &{$self->linearisation_fct}($value, $cutoff,
                                                            $self->lower_bound, $self->upper_bound,
                                                            0.50);
                    }
                    return &{$self->get_difference_color}($value,
                                                        $self->lower_bound, $self->upper_bound,
                                                        $self->nb_of_steps, $cutoff,
                                                        $self->first_color, $self->inflexion_color,
                                                        $self->second_color);
                }
                #  mode: absolute
                if($type eq Util::SimplePivot::HeatMapFunction::ABSOLUTE_HEATMAP_FUNCTION()) {
                    return &{$self->get_absolute_color}($value,
                                                        $self->lower_bound, $self->upper_bound,
                                                        $self->nb_of_steps);
                }
                #<< the code to handle new modes should go here <<
                die 'Error: HeatMapFunction cannot handle the type "'.$type.'".';
            } else {
                return $codes->{Util::SimplePivot::HeatMapFunction::ERROR_KEY_OUTOFRANGE()};
            }
        } else {
            #check if it's one of the codes
            if(exists $codes->{$value}) {
                return $codes->{$value};
            }
        }
        die 'Error: this HeatMapFunction cannot handle the value "'.$value.'".';
    }
    
    return $codes->{Util::SimplePivot::HeatMapFunction::ERROR_KEY_UNDEF()};
}

sub get_array {
    my ($self) = @_;
    my $type = $self->type;
    
    if($type eq Util::SimplePivot::HeatMapFunction::DIFFERENCE_HEATMAP_FUNCTION()) {
        return $self->get_difference_array;
    }
    if($type eq Util::SimplePivot::HeatMapFunction::ABSOLUTE_HEATMAP_FUNCTION()) {
        return $self->get_absolute_array;
    }
    #<< the code to handle new modes should go here <<
    
    die 'Error: HeatMapFunction cannot handle the type "'.$type.'".';
}

sub default_linearisation_fct {
    my ($value, $cutoff, $min, $max, $cutoff_position) = @_;
    
    if($max == $min) { return $value; }
    my $abs_norm_value = (($value*($value <=> 0))/(($max-$min)/2));
    my $abs_norm_cutoff = (($cutoff*($cutoff <=> 0))/(($max-$min)/2));
    
    $abs_norm_value = 1 unless $abs_norm_value < 1;
    
    if($abs_norm_value <= $abs_norm_cutoff && $abs_norm_cutoff != 0) {
        #y = ln(-x+1.01)/3.5+1.12
        $abs_norm_value = (log(-$abs_norm_value/$abs_norm_cutoff+1.01)/3.5 + 1.12)*$cutoff_position;
    }
    
    #return to the original domain
    $value = $abs_norm_value * (($max-$min)/2)*($value <=> 0);
    return $value;
}

sub default_get_absolute_color {
    my ($value, $min, $max, $n) = @_;
    my @rainbow = ([127,  0,  0], [255,  0,  0], [255,127,  0],
                   [255,255,  0], [127,255,127], [  0,255,255],
                   [  0,127,255], [  0,  0,255], [  0,  0,127]
    );
    my $n_value = ($value-$min)/($max-$min);
    my ($idx_value) = Util::SimplePivot::HeatMapFunction->
        _linear_scale_discretisation($n_value, undef, $n);
    
    my $rainbow_index = ($idx_value/$n)*8;
    $rainbow_index = 0 unless ($rainbow_index>0);
    $rainbow_index = 7.9999 unless ($rainbow_index<8);
    my $rainbow_rest = 1-($rainbow_index-int($rainbow_index));
    $rainbow_index = int($rainbow_index);
    
    my $color = [0,0,0];
    my $c1 = $rainbow[$rainbow_index];
    my $c2 = $rainbow[$rainbow_index+1];
    
    for(my $i = 0; $i < 3; ++$i){
        $color->[$i] = ($c1->[$i]-$c2->[$i])*$rainbow_rest + $c2->[$i];
    }
    
    return $color;
}

# get_absolute_array :
#   Get an array containing all the possible colors
sub get_absolute_array {
    my ($self) = @_;
    my $n = $self->nb_of_steps;
    my $step = ($self->upper_bound-$self->lower_bound)/$n;
    my @to_return;
    
    for(my $i = $self->lower_bound+$step/2; $i<$self->upper_bound; $i+=$step) {
        push(@to_return, &{$self->get_absolute_color}($i,
                                                    $self->lower_bound, $self->upper_bound,
                                                    $self->nb_of_steps));
    }
    return \@to_return;
}

sub default_get_difference_color {
    my ($value, $min, $max, $n, $cutoff, $c1, $ci, $c2) = @_;
    
    $c1 = 'b' unless defined($c1);
    $ci = 'w' unless defined($ci);
    $c2 = 'r' unless defined($c2);
    
    my $n_cutoff = undef;
    if(defined($cutoff)) {
        $n_cutoff = (($cutoff-$min)/($max-$min));
    }
    my $n_value = (($value-$min)/($max-$min));
    
    my ($idx_value, $idx_cutoff) = Util::SimplePivot::HeatMapFunction->
        _linear_scale_discretisation($n_value, $n_cutoff, $n);
    return Util::SimplePivot::HeatMapFunction->_interpolate_discrete_scale_to_color($idx_value,
                                                    $idx_cutoff, $n-1, _get_color($c1),
                                                    _get_color($ci), _get_color($c2));
}

# get_difference_array :
#   Get an array containing all the possible colors
sub get_difference_array {
    my ($self) = @_;
    my $cutoff = $self->cutoff;
    my $n = $self->nb_of_steps;
    my $step = ($self->upper_bound-$self->lower_bound)/$n;
    my @to_return;
    
    for(my $i = $self->lower_bound+$step/2; $i<$self->upper_bound; $i+=$step) {
        push(@to_return, &{$self->get_difference_color}($i,
                                                        $self->lower_bound, $self->upper_bound,
                                                        $self->nb_of_steps, $cutoff,
                                                        $self->first_color, $self->inflexion_color,
                                                        $self->second_color));
    }
    return \@to_return;
}

sub get_absolute_hsv_color {
    my ($value, $min, $max, $n) = @_;
    
    my $n_value = (($value-$min)/($max-$min));
    
    my $idx_hue = int($n_value*$n);
    
    my $hue = ($idx_hue <= $n) ? _round($idx_hue*320/$n) : 320;
    
    my @to_return = hsv2rgb($hue, 1, 1);
    return \@to_return;
}

sub _round {
    my ($n,$p) = @_;
    $p = 1 unless $p;
    int($n / $p + .5 * ($n <=> 0))*$p;
}

sub _linear_scale_discretisation {
    my ($class, $n_value, $n_cutoff, $n) = @_;
    my $step = 1/$n;
    $n_cutoff = 0.5-$step unless defined($n_cutoff);
    my $idx_value = int($n_value/$step);
    my $idx_cutoff = int($n_cutoff/$step);
    
    $idx_value = $n - 1 unless $idx_value < $n;
    $idx_cutoff = $n - 1 unless $idx_cutoff < $n;
    
    return ($idx_value, $idx_cutoff);
}

sub _get_color {
    my ($name) = @_;
    if(ref($name)){
        return $name; #we suppose $name is already a color
    }
    if($name =~ m/^r/i){
        return [255,0,0];
    }
    if($name =~ m/^g/i){
        return [0,255,0];
    }
    if($name =~ m/^b/i){
        return [0,0,255];
    }
    if($name =~ m/^c/i){
        return [0,255,255];
    }
    if($name =~ m/^m/i){
        return [255,0,255];
    }
    if($name =~ m/^y/i){
        return [0,255,255];
    }
    if($name =~ m/^w/i){
        return [255,255,255];
    }
    return undef;
}

sub _interpolate_discrete_scale_to_color {
    my ($class, $idx_value, $idx_cutoff, $last_idx, $c0, $c_inflx, $c1) = @_;
    $c_inflx = [255,255,255] unless $c_inflx;
    $c0 = [0,0,255] unless $c0;
    $c1 = [255,0,0] unless $c1;
    my $c_temp = [0,0,0];
    my $c_interpolated = [0,0,0];
    
    #interpolation between a dark color based on c0 and c0
    if($idx_value < $idx_cutoff && $idx_cutoff != 0) {
        my $component = $c0->[0];
        for(my $i = 0; $i < 3; $component = $c0->[$i]) {
            if($component) {
                $c_interpolated->[$i] = _round(($c0->[$i] - 100)*
                                               $idx_value/$idx_cutoff+
                                               100);
            }
            ++$i;
        }
        return $c_interpolated;
    }
    #directly on c0
    if($idx_value == $idx_cutoff) {
        my $component = $c0->[0];
        for(my $i = 0; $i < 3; $component = $c0->[$i]) {
            if($component) {
                $c_interpolated->[$i] = _round($c0->[$i]);
            }
            ++$i;
        }
        return $c_interpolated;
    }
    #interpolation between c0 and the inflexion color
    if($idx_value <= $last_idx/2) {
        #the values used in the ratio equation are arbitrary values that gives a nice result
        my $ratio = log(($idx_value-$idx_cutoff)/($last_idx/2-$idx_cutoff)+0.01)/3.5 + 1.12;
        $ratio = 1 unless ($ratio < 1);
        
        for(my $i = 0; $i < 3; ++$i) {
            my $amplitude = $c_inflx->[$i] - $c0->[$i];
            
            $c_interpolated->[$i] = _round($amplitude*$ratio +
                                           $c0->[$i]);
        }
        return $c_interpolated;
    }
    #interpolation between the inflexion color and c1
    my $idx_cutoff_2 = $last_idx - $idx_cutoff; #the function is symmetric
    if($idx_value < $idx_cutoff_2) {
        #the values used in the ratio equation are arbitrary values that gives a nice result
        my $ratio = log(-($idx_value-$last_idx/2)/($idx_cutoff_2-$last_idx/2)+1.01)/3.5 + 1.12;
        $ratio = 1 unless ($ratio < 1);
        
        for(my $i = 0; $i < 3; ++$i) {
            my $amplitude = $c_inflx->[$i] - $c1->[$i];
            
            $c_interpolated->[$i] = _round($amplitude*$ratio +
                                           $c1->[$i]);
        }
        return $c_interpolated;
    }
    #directly on c1
    if($idx_value == $idx_cutoff_2) {
        my $component = $c1->[0];
        for(my $i = 0; $i < 3; $component = $c1->[$i]) {
            if($component) {
                $c_interpolated->[$i] = _round($c1->[$i]);
            }
            ++$i;
        }
        return $c_interpolated;
    }
    #interpolation between c1 and a dark color based on c1
    if($last_idx != $idx_cutoff_2) {
        my $component = $c1->[0];
        for(my $i = 0; $i < 3; $component = $c1->[$i]) {
            if($component) {
                $c_interpolated->[$i] = _round((100 - $c1->[$i])*
                                               ($idx_value-$idx_cutoff_2)/($last_idx-$idx_cutoff_2)+
                                               $c1->[$i]);
            }
            ++$i;
        }
        return $c_interpolated;
    }
    return undef;
}

1;