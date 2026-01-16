package Util::SimplePivot::Result;
use strict;
use warnings;

use Template;
use Util::SimplePivot::HeatMap;
use Util::SimplePivot::HeatMapFunction;
use Util::SimplePivot::HeatMapLegend;

use Util::Class::Constr;
use Util::Class::Props (
    {name => 'html_template', default => sub{'htmltable.tt'}},
    {name => 'ploticus_template', default => sub{'ploticusheatmap.tt'}},
    {name => 'row_fields'},
    {name => 'col_fields'},
    {name => 'rows_table'},
    {name => 'cols_table'},
    {name => 'data_sets'},
    {name => 'data_hash'},
    {name => 'cache_rowspan'},
    {name => 'cache_colspan'},
    {name => 'cache_heatmap_config'},
    {name => 'cache_errors'},
);

#heatmap subroutine :
# parameters:
#   $heat_function
#       see Util::SimplePivot::HeatMapFunction
#
#   $concatenation_function
#       Should take an array reference as a parameter and return a string (most likely containing
#       the concatenation of the strings in the array passed as a parameter)
#       see subroutine _default_concatenation_function for an example
#
# returns:
#   pointer to a GD::Image object containing the heatmap.
#       ref: http://search.cpan.org/~lds/GD-2.41/GD.pm
sub heatmap {
    my ($self, $width, $height, $with_grid, $heat_function, $concatenation_function) = @_;
    my $file = $self->ploticus_template;
    $heat_function = Util::SimplePivot::HeatMapFunction->new() unless ref($heat_function);
    $concatenation_function = \&_default_concatenation_function unless ref($concatenation_function);
    
    my %new_error_hash = (%{$heat_function->codes}, %{$self->cache_errors});
    $heat_function->codes(\%new_error_hash);
    $heat_function->generate_codes_color;
    
    my @row_labels = @{$self->rows_table};
    my @col_labels = @{$self->cols_table};
    
    if(!defined($height)){
        my @largest_col_part = map({length($_)+1} @{$self->col_fields});
        foreach my $label (@col_labels) {
            for(my $i = 0; $i<@{$label}; ++$i) {
                if(length($label->[$i]->{field})+1 > $largest_col_part[$i]) {
                    $largest_col_part[$i] = length($label->[$i]->{field})+1;
                }
            }
        }
        my $largest_col = 0;
        foreach my $col_part (@largest_col_part) {
            $largest_col += $col_part;
        }
        $height = 16*(@row_labels+1) + $largest_col*7;
    }
    if(!defined($width)){
        my @largest_row_part = map({length($_)+1} @{$self->row_fields});
        foreach my $label (@row_labels) {
            for(my $i = 0; $i<@{$label}; ++$i) {
                if(length($label->[$i]->{field})+1 > $largest_row_part[$i]) {
                    $largest_row_part[$i] = length($label->[$i]->{field})+1;
                }
            }
        }
        my $largest_row = 0;
        foreach my $row_part (@largest_row_part) {
            $largest_row += $row_part;
        }
        $width = 16*(@col_labels+1) + $largest_row*7;
    }
    
    my $hml = Util::SimplePivot::HeatMapLegend->new(heat_function => $heat_function);
    if($width < $hml->width) {
        $width = $hml->width;
    }
    my $heatmap = Util::SimplePivot::HeatMap->new(
        row_titles => $self->row_fields,
        col_titles => $self->col_fields,
        row_labels => \@row_labels,
        col_labels => \@col_labels,
        height => $height+$hml->height, #we allocate some extra space for the legend
        width => $width,
    );
    $heatmap->_init_image;
    $heatmap->height($height);
    $heatmap->prepare_heatmap();
    
    my $i = 0;
    my $j = 0;
    foreach my $row (@{$self->rows_table}) {
        $j = 0;
        foreach my $col (@{$self->cols_table}) {
            my $heat_level = $heat_function->get_color($self->data_hash->{$row}->{$col}->{value});
            $heatmap->raster_heatcell($i,$j,$heat_level,$with_grid);
            ++$j;
        }
        ++$i;
    }
    if($with_grid){
        $heatmap->raster_grid_bottom($i,$j);
    }
    
    $hml->cache_image($heatmap->cache_image);
    $hml->draw_legend(0,$height);
    $self->cache_heatmap_config($heatmap->cache_cellprops);
    return $hml->cache_image;
}

sub html_imagemap {
    my ($self, $id, $link_parse_function, $concatenation_function) = @_;
    my $config = $self->cache_heatmap_config;
    $concatenation_function = \&_default_concatenation_function unless ref($concatenation_function);
    $link_parse_function = sub {return shift;} unless ref($link_parse_function);
    if(!defined($config)) {
        die 'Error: Cannot generate an imagemap without the heatmap image data.';
    }
    my $imagemap = '<map name="values_map_'.$id.'">'."\n";
    my $divs = '';
    my $x = 0;
    my $y = 0;
    my $largest_col_part = $config->{largest_col_part};
    my $largest_row_part = $config->{largest_row_part};
    my $font = $config->{font};
    foreach my $row (@{$self->rows_table}) {
        $x = 0;
        foreach my $cell (@{$row}) {
            my $link = $cell->{href};
            if(defined($link)){
                $link = &$link_parse_function($link);
                my $index =((@{$self->rows_table})*@{$self->cols_table}+$y*@{$largest_row_part}+$x);
                my $x1 = $largest_row_part->[$x]*$font->width;
                my $y1 = _round($config->{ymin}+$y*$config->{dy});
                my $x2 = $config->{xmin};
                if(defined($largest_row_part->[$x+1])){
                    $x2 = $largest_row_part->[$x+1]*$font->width;
                }
                my $y2 = _round($y1+$config->{dy});
                
                $imagemap.= '    <area shape="rect" id="area_'.$index.'_'.$id.'" coords="'
                    ."$x1,$y1,$x2,$y2".'" href="'.$link.'">'."\n";
            }
            ++$x;
        }
        
        $x = 0;
        foreach my $col (@{$self->cols_table}) {
            my $index = ($y*@{$self->cols_table}+$x);
            my $value = $self->data_hash->{$row}->{$col}->{value};
            my $link = $self->data_hash->{$row}->{$col}->{href};
            my $x1 = _round($config->{xmin}+$x*$config->{dx});
            my $y1 = _round($config->{ymin}+$y*$config->{dy});
            my $x2 = _round($x1+$config->{dx});
            my $y2 = _round($y1+$config->{dy}+2);
            
            $imagemap.= '    <area shape="rect" id="area_'.$index.'_'.$id.'" coords="'.
                        "$x1,$y1,$x2,$y2";
            if(defined($link)){
                $link = &$link_parse_function($link);
                $imagemap.= '" href="'.$link;
            }
            $imagemap.= '">'."\n";
            if(defined($value)){
                $divs.= '<div style="display: none;" id="tooltip_'.$index.'_'.$id.'"><b>'.
                        &$concatenation_function($row,' ').'</b><br /><b>'.
                        &$concatenation_function($col,' ').'</b><br />value: '.$value.'</div>'."\n";
            } else {
                $divs.= '<div style="display: none;" id="tooltip_'.$index.'_'.$id.'"><b>'.
                        &$concatenation_function($row,' ').'</b><br /><b>'.
                        &$concatenation_function($col,' ').'</b><br />value: undefined</div>'."\n";
            }
            ++$x;
        }
        
        ++$y;
    }
    my $n = $x*$y;
    $x = 0;
    foreach my $col (@{$self->cols_table}) {
        $y = 0;
        foreach my $cell (@{$col}) {
            my $link = $cell->{href};
            if(defined($link)){
                $link = &$link_parse_function($link);
                my $index = ((@{$self->rows_table})*@{$self->cols_table}+
                             @{$self->rows_table}*@{$largest_row_part}+
                             $x*@{$largest_row_part}+$y);
                my $x1 = _round($config->{xmin}+$x*$config->{dx});
                my $y1 = $config->{bottom_line} - $largest_col_part->[$y]*$font->width;
                my $x2 = _round($x1+$config->{dx});
                my $y2 = $config->{ymax};
                
                if(defined($largest_col_part->[$x+1])){
                    $y2 = $config->{bottom_line} - $largest_col_part->[$y+1]*$font->width;
                }
                $imagemap.= '    <area shape="rect" id="area_'.$index.'_'.$id.'" coords="'
                    ."$x1,$y2,$x2,$y1".'" href="'.$link.'">'."\n";
            }
            ++$y;
        }
        ++$x;
    }
    $imagemap.='</map>'."\n";
    $imagemap.=$divs;
    $divs = '';
    
    return (\$imagemap, $n);
}

sub _default_concatenation_function {
    my ($array_ref, $separator) = @_;
    $separator = '-' unless defined($separator);
    my $toReturn = '';
    foreach my $value (@$array_ref) {
        if(defined($value->{field})) {
            $toReturn = $toReturn.$value->{field}.$separator;
        }
        else {
             $toReturn = $toReturn.'[NULL]'.$separator;
        }
    }
    return $toReturn;
}

sub _round {
    my ($n,$p) = @_;
    $p = 1 unless $p;
    int($n / $p + .5 * ($n <=> 0))*$p;
}

sub html_table {
    my ($self) = @_;
    $self->cache_colspan([]);
    $self->cache_rowspan([]);
    _calculate_cache_spans($self->cols_table,$self->cache_colspan);
    _calculate_cache_spans($self->rows_table,$self->cache_rowspan);
    $self->cache_rowspan(_span_table_transpose($self->cache_rowspan));
    
    my $file = $self->html_template;
    my $vars = {
         'row_fields_ref' => $self->row_fields,
         'row_table_ref' => $self->rows_table,
         'row_spans_ref' => $self->cache_rowspan,
         'col_fields_ref' => $self->col_fields,
         'col_table_ref' => $self->cols_table,
         'col_spans_ref' => $self->cache_colspan,
         'data_hash_ref' => $self->data_hash,
    };
    my $template = Template->new({
         INCLUDE_PATH => File::Basename::dirname(__FILE__).'/templates',
         INTERPOLATE  => 1,
    }) or die($Template::ERROR);
    
    my $output = '';
    $template->process($file,$vars,\$output)
        or die($template->error(),"\n");
    return $output;
}

sub _calculate_cache_spans {
    my ($table_ref,$cache_to_write) = @_;
    for(my $i = 0; $i < @{$table_ref->[0]}; $i++) {
        for(my $j = 0; $j < @$table_ref; $j++) {
            if(!defined($table_ref->[$j]->[$i])) {
                $table_ref->[$j]->[$i] = '[NULL]';
            }
            my $span = 1;
            while($j+1 < @$table_ref && _same_values($table_ref->[$j],$table_ref->[$j+1],$i)) {
                $j++;
                $span++;
            }
            push(@{$cache_to_write->[$i]},$span);
        }
    }
}

sub _same_values {
    my ($x,$y,$top) = @_;
    for(my $i = 0; $i <= $top; $i++) {
        if(!defined($y->[$i])) {
            $y->[$i] = '[NULL]';
        }
        if($x->[$i] ne $y->[$i]) {
            return 0;
        }
    }
    return 1;
}

sub _span_table_transpose {
    my ($table_to_transpose) = @_;
    my @transposed;
    my $level = 0;
    foreach my $row (@$table_to_transpose) {
        my $index = 0;
        foreach my $cell (@$row) {
            my $temp_hash = {
                span => $cell,
                level => $level,
            };
            push(@{$transposed[$index]},$temp_hash);
            $index += $cell;
        }
        $level++;
    }
    return \@transposed;
}

1;