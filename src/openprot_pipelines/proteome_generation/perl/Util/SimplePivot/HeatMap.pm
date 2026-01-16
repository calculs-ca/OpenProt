package Util::SimplePivot::HeatMap;
use strict;
use warnings;

use GD;
use GD::Text;

use Util::Class::Constr;
use Util::Class::Props (
    {name => 'width', default => sub{'1024'}},
    {name => 'height', default => sub{'633'}},
#     {name => 'padding', default => sub{'20'}},
#     {name => 'legend_offset', default => sub{'0'}},
    {name => 'row_titles'}, # reference to an array of strings
    {name => 'col_titles'}, # reference to an array of strings
    {name => 'row_labels'}, # reference to an array of hashes
    {name => 'col_labels'}, # reference to an array of hashes
#     {name => 'tics_labels'},
    {name => 'cache_image'},
    {name => 'cache_cellprops'}
);

sub _init_image {
    my ($self) = @_;
    if(!defined($self->cache_image) && $self->width > 0 && $self->height > 0){
        my $image = GD::Image->new($self->width,$self->height,1)
            or die("Error: Not enough memory to allocate a $self->width x $self->height image.\n");
        $self->cache_image($image);
        my $white = $self->cache_image->colorAllocate(255,255,255);
        $self->cache_image->fill(0,0,$white);
    }
}

sub prepare_heatmap {
    my ($self) = @_;
    $self->_init_image;
    
    my @largest_col_part = map({length($_)+1} @{$self->col_titles});
    foreach my $label (@{$self->col_labels}) {
        for(my $i = 0; $i<@{$label}; ++$i) {
            if(length($label->[$i]->{field})+1 > $largest_col_part[$i]) {
                $largest_col_part[$i] = length($label->[$i]->{field})+1;
            }
        }
    }
    my $largest_col = 0;
    foreach my $col_part (@largest_col_part) {
        $largest_col += $col_part;
        $col_part = $largest_col-$col_part;
    }
    my @largest_row_part = map({length($_)+1} @{$self->row_titles});
    foreach my $label (@{$self->row_labels}) {
        for(my $i = 0; $i<@{$label}; ++$i) {
            if(length($label->[$i]->{field})+1 > $largest_row_part[$i]) {
                $largest_row_part[$i] = length($label->[$i]->{field})+1;
            }
        }
    }
    my $largest_row = 0;
    foreach my $row_part (@largest_row_part) {
        $largest_row += $row_part;
        $row_part = $largest_row-$row_part;
    }
    
    my $font = gdTinyFont;
    if((gdSmallFont->height*@{$self->row_labels} +
        gdSmallFont->width*($largest_col+@largest_col_part)) < $self->height) {
        if((gdSmallFont->height*@{$self->col_labels} +
            gdSmallFont->width*($largest_row+@largest_row_part)) < $self->width) {
            $font = gdSmallFont;
        }
    }
    if((gdMediumBoldFont->height*@{$self->row_labels} +
        gdMediumBoldFont->width*($largest_col+@largest_col_part)) < $self->height) {
        if((gdMediumBoldFont->height*@{$self->col_labels} +
            gdMediumBoldFont->width*($largest_row+@largest_row_part)) < $self->width) {
            $font = gdMediumBoldFont;
        }
    }
    if((gdLargeFont->height*@{$self->row_labels} +
        gdLargeFont->width*($largest_col+@largest_col_part)) < $self->height) {
        if((gdLargeFont->height*@{$self->col_labels} +
            gdLargeFont->width*($largest_row+@largest_row_part)) < $self->width) {
            $font = gdLargeFont;
        }
    }
    
    my %props_hash = (
        xmin    => $font->width*($largest_row),
        xmax    => $self->width-1,
        ymin    => $font->height,
        ymax    => $self->height - $font->width*($largest_col),
        bottom_line => $self->height,
        largest_col_part => \@largest_col_part,
        largest_row_part => \@largest_row_part,
        font    => $font,
    );
    $props_hash{dx} = $props_hash{xmax} - $props_hash{xmin};
    $props_hash{dy} = $props_hash{ymax} - $props_hash{ymin};
    if(@{$self->col_labels} != 0) {$props_hash{dx} = $props_hash{dx}/@{$self->col_labels}};
    if(@{$self->row_labels} != 0) {$props_hash{dy} = $props_hash{dy}/@{$self->row_labels}};
    $self->cache_cellprops(\%props_hash);
    
    my $black = $self->cache_image->colorAllocate(0,0,0);
    my $xposition;
    for(my $i = 0; $i<@{$self->row_titles}; ++$i) {
        $xposition = $font->width * ($largest_row_part[$i]+0.5);
        $self->cache_image->string($font,$xposition,0,
                                   @{$self->row_titles}[$i],$black);
    }
    
    my $yposition = $props_hash{ymin} + _round($props_hash{dy}/2 - $font->height/2);
    $yposition = $props_hash{ymin} unless $yposition > $props_hash{ymin};
    my $y = 0;
    foreach my $label (@{$self->row_labels}) {
        my $part_idx = 0;
        foreach my $part_label (@{$label}){
            $xposition = $font->width * ($largest_row_part[$part_idx]+0.5);
            $self->cache_image->string($font,$xposition,_round($yposition),
                                       $label->[$part_idx]->{field},$black);
            ++$part_idx;
        }
        $self->raster_row_cells($y, $font, \@largest_row_part);
        $yposition += $props_hash{dy};
        ++$y;
    }
    
    for(my $i = 0; $i<@{$self->col_titles}; ++$i) {
        $yposition = $self->height - $font->width * ($largest_col_part[$i] + 0.5);
        $self->cache_image->stringUp($font,$props_hash{xmin}-$font->height,int($yposition)-1,
                                     @{$self->col_titles}[$i],$black);
    }
    $xposition = $props_hash{xmin} + _round($props_hash{dx}/2 - $font->height/2);
    $xposition = 0 unless $xposition > 0;
    my $x = 0;
    foreach my $label (@{$self->col_labels}) {
        my $part_idx = 0;
        foreach my $part_label (@{$label}){
            $yposition = $self->height - $font->width * ($largest_col_part[$part_idx] + 0.5);
            $self->cache_image->stringUp($font,$xposition,int($yposition)-1,
                                         $label->[$part_idx]->{field},$black);
            ++$part_idx;
        }
        $self->raster_col_cells($x, $font, \@largest_col_part);
        $xposition += $props_hash{dx};
        ++$x;
    }
    return $self->cache_image;
}

sub raster_heatcell {
    my ($self,$y,$x,$aryRGB,$withGrid) = @_;
    my $color = $self->cache_image->colorAllocate($aryRGB->[0],$aryRGB->[1],$aryRGB->[2]);
    my $properties = $self->cache_cellprops;
    my $x1 = _round($properties->{xmin}+$x*$properties->{dx});
    my $y1 = _round($properties->{ymin}+$y*$properties->{dy});
    my $x2 = int($x1+$properties->{dx});
    my $y2 = int($y1+$properties->{dy});
    $self->cache_image->filledRectangle($x1,$y1,$x2,$y2,$color);
    if($withGrid) {
        my $black = $self->cache_image->colorAllocate(0,0,0);
        $self->cache_image->line($x1,$y1,$x1,$y2,$black);
        $self->cache_image->line($x1,$y1,$x2,$y1,$black);
    }
}

sub raster_grid_bottom {
    my ($self,$y,$x) = @_;
    my $properties = $self->cache_cellprops;
    my $y1 = _round($properties->{ymin}+$y*$properties->{dy});
    my $x2 = _round($properties->{xmin}+$x*$properties->{dx});
    my $black = $self->cache_image->colorAllocate(0,0,0);
    $self->cache_image->line(  0,$y1,$x2,$y1,$black);
    $self->cache_image->line($x2,$self->height-1,$x2,$properties->{ymin},$black);
}

sub raster_row_cells {
    my ($self, $y, $font, $lenghts) = @_;
    my $properties = $self->cache_cellprops;
    my $y1 = _round($properties->{ymin}+$y*$properties->{dy});
    my $y2 = _round($properties->{ymin}+($y+1)*$properties->{dy});
    my $black = $self->cache_image->colorAllocate(0,0,0);
    $self->cache_image->line(0,$y1,$properties->{xmin},$y1,$black);
    foreach my $lenght (@{$lenghts}){
        my $x = $font->width * $lenght;
        $self->cache_image->line($x,$y1,$x,$y2,$black);
    }
    $self->cache_image->line($properties->{xmin}-1,$y1,$properties->{xmin}-1,$y2,$black);
}

sub raster_col_cells {
    my ($self, $x, $font, $lenghts) = @_;
    my $properties = $self->cache_cellprops;
    my $x1 = _round($properties->{xmin}+$x*$properties->{dx});
    my $x2 = _round($properties->{xmin}+($x+1)*$properties->{dx});
    my $black = $self->cache_image->colorAllocate(0,0,0);
    $self->cache_image->line($x1,$self->height-1,$x1,$properties->{ymax},$black);
    foreach my $lenght (@{$lenghts}){
        my $y = $self->height-$font->width * $lenght-1;
        $self->cache_image->line($x1,$y,$x2,$y,$black);
    }
    $self->cache_image->line($x1,$properties->{ymax}+1,$x2,$properties->{ymax}+1,$black);
}

sub _round {
    my ($n,$p) = @_;
    $p = 1 unless $p;
    int($n / $p + .5 * ($n <=> 0))*$p;
}

1;