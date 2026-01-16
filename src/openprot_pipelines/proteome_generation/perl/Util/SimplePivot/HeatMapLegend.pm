package Util::SimplePivot::HeatMapLegend;
use strict;
use warnings;

use GD;
use GD::Text;

use Util::Class::Constr 'initialization';
use Util::Class::Props (
    {name => 'width'},# default => sub{'512'}},
    {name => 'height'},# default => sub{'316'}},
    {name => 'size', default => sub{'16'}},
    {name => 'heat_function'},
    {name => 'title'},
    {name => 'precision', default => sub{'0.01'}},
    {name => 'cache_image'},
);

sub initialization {
    my ($self) = @_;
    
    if(!defined($self->heat_function)) {
        $self->heat_function(Util::SimplePivot::HeatMapFunction->new());
    }
    $self->calculate_size;
}

sub calculate_size {
    my ($self) = @_;
    
    my $height = 0;
    my $width = 0;
    my $font = gdMediumBoldFont;
    my $function = $self->heat_function;
    
    my $heats = $function->get_array();
    if($heats) {
        my $step = ($function->upper_bound - $function->lower_bound)/@{$heats};
        for(my $i = 0; $i<@{$heats}; ++$i) {
            my $label = _round($function->lower_bound + (($i+0.5)*$step), $self->precision);
            if($height < length($label)) {
                $height = length($label);
            }
        }
        $height = $height*$font->width + $self->size + _round($font->height/2);
        $width = @{$heats}*$self->size;
    }
    
    my $units = $self->title;
    if($units) {
        if($width < length($units)*$font->width) {
            $width = length($units)*$font->width;
        }
        $height += $font->height*2;
    }
    
    my $codes = $function->codes;
    if($codes) {
        foreach my $code (keys %{$codes}) {
            if($width < (length($code)*$font->width + $self->size)) {
                $width = length($code)*$font->width + $self->size;
            }
        }
        $height += scalar(keys %{$codes})*$self->size;
    }
    $self->width($width);
    $self->height($height);
}

sub draw_legend {
    my ($self, $x, $y) = @_;
    
    my $highest_y = 0;
    my $highest_x = 0;
    $highest_x = $self->width if defined($self->width);
    my $font = gdMediumBoldFont;
    my $black = $self->cache_image->colorAllocate(0,0,0);
    my $function = $self->heat_function;

    my $heats = $function->get_array();
    if($heats) {
        my $step = ($function->upper_bound - $function->lower_bound)/@{$heats};
        for(my $i = 0; $i<@{$heats}; ++$i) {
            my $label = _round($function->lower_bound + (($i+0.5)*$step), $self->precision);
            if($highest_y < length($label)) {
                $highest_y = length($label);
            }
            my $yposition = $y + $self->size + ($font->width*(length($label)));
            $self->cache_image->stringUp($font,
                                         $x + _round(($i+0.5)*$self->size)-_round($font->height/2),
                                         _round($yposition),
                                         $label, $black);
            $self->raster_heatcell($x + $i*$self->size,$y,$heats->[$i],'0');
        }
        $highest_y = $highest_y*$font->width + $self->size + _round($font->height/2);
        if($highest_x < @{$heats}*$self->size) {
            $highest_x = @{$heats}*$self->size;
        }
    }
    
    my $units = $self->title;
    if($units) {
        if($highest_x < length($units)*$font->width) {
            $highest_x = length($units)*$font->width;
        }
        $self->cache_image->string($font, $x + _round(($highest_x - length($units)*$font->width)/2),
                                   $y + $highest_y,
                                   $units, $black);
        $highest_y += $font->height*2;
    }
    
    
    my $codes = $function->codes;
    if($codes) {
        foreach my $code (keys %{$codes}) {
            if($highest_x < (length($code)*$font->width + $self->size)) {
                $highest_x = length($code)*$font->width + $self->size;
            }
            my $xposition = $x + $highest_x - ($self->size + $font->width*(length($code)));
            $self->cache_image->string($font, _round($xposition),
                                $y + $highest_y + _round(0.5*$self->size)-_round($font->height/2),
                                $code, $black);
            $self->raster_heatcell($x+$highest_x-$self->size, $y+$highest_y, $codes->{$code}, '1');
            $highest_y += $self->size;
        }
    }
    
    return $self->cache_image;
}

sub raster_heatcell {
    my ($self,$x,$y,$aryRGB,$withGrid) = @_;
    my $color = $self->cache_image->colorAllocate($aryRGB->[0],$aryRGB->[1],$aryRGB->[2]);
    
    my $x2 = _round($x+$self->size);
    my $y2 = _round($y+$self->size);
    
    $self->cache_image->filledRectangle($x,$y,$x2,$y2,$color);
    if($withGrid) {
        my $black = $self->cache_image->colorAllocate(0,0,0);
        $self->cache_image->rectangle($x,$y,$x2,$y2,$black);
    }
}

sub _round {
    my ($n,$p) = @_;
    $p = 1 unless $p;
    int($n / $p + .5 * ($n <=> 0))*$p;
}

1;