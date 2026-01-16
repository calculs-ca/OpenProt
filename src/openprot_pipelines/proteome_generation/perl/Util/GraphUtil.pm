package Util::GraphUtil;
use strict; 

use Bio::MONA::Util::barsWithErrors;
use Bio::MONA::Util::LinespointsWithErrors;
use GD::Graph::colour qw(:colours);
use GD;
use GD::Text;
use Util::Math;

sub drawGraph{
    my ($graphFilePath,$height,$width,$xLabel,$yLabel,$title,
        $legend,$data,$stdDevs,$clrLegend,$nbTicks,$yMin,$yMax,
        $hideErrorBars,$hideDataBars,$returnGD) = @_;
    
    my $IMG;
    my $factors;
    
    #my $publicPath = ".";
    my $graph = Bio::MONA::Util::barsWithErrors->new($width,$height);   
    my @plData;
    my @plErrors;

    push (@plData,$legend);    
    foreach my $dataLine(@$data){
           push (@plData,$dataLine);
    }
    
# we nust do that so that all the error bars will show
    foreach my $stdDev(@{$stdDevs->[0]}){
        push (@$factors,1);   
    }
    
    push (@plErrors,$factors);
    foreach my $stdDev(@$stdDevs){
        push (@plErrors,$stdDev);   
    }
	
    $graph->set(
    x_label           => $xLabel,
    x_label_position  => (0.5),
    x_labels_vertical => 1,
    y_label           => $yLabel,
    y_number_format   => \&round,
    title             => $title,
    legend_placement  => 'RC',        
    t_margin          => 2,
    bar_spacing       => 4,
    b_margin          => 2,
    l_margin          => 2,
    r_margin          => 2,
    y_long_ticks      => 1,
    dclrs             => &grColor,
    axislabelclr      => qw(black),
    labelclr          => qw(dgreen),
    valuesclr         => qw(dgreen),
    fgclr             => qw(black),
    bgclr             => qw(white),
    borderclrs        => [qw(black)]
    ) or die $graph->error;
    $graph->set(y_tick_number    => $nbTicks) if $nbTicks;
    $graph->set(y_min_value      => $yMin) if defined $yMin;
    $graph->set(y_max_value      => $yMax) if $yMax;
    
    $graph->set_legend(@$clrLegend) if ($clrLegend && @$clrLegend > 1);
    $graph->set_title_font(gdLargeFont());
    $graph->set_x_label_font(gdLargeFont());
    $graph->set_x_axis_font(gdSmallFont());
    $graph->set_y_label_font(gdLargeFont());
    $graph->set_y_axis_font(gdMediumBoldFont());
    
   
    if (!defined $plData[1]->[0]){ # we have no data, so we must give some sort of error
        push (@{$plData[0]},'');
        push (@{$plData[1]},0);
        push (@{$plErrors[0]},1); 
        push (@{$plErrors[1]},0); 
        $graph->set( title    => 'Error', 
                     y_label  => 'No Data Available',
                     x_label  => 'Check your experiments '); 
    }
    
    open (IMG ,">$graphFilePath") or die $!;
    binmode IMG;
    
    my $plGraph = $graph->plot(\@plData,\@plErrors,$hideErrorBars,$hideDataBars);
    
    if ($plGraph){
        print IMG $plGraph->png(0);
    }  # shoule never happen but if it does.. the link will appear broken 
 
    close IMG;        
    return $plGraph if $returnGD;
    return $graphFilePath;
    #return 1;    
}

sub drawLinesPointGraph{
    my ($graphFilePath,$height,$width,$xLabel,$yLabel,$title,
        $legend,$data,$stdDevs,$clrLegend,$nbTicks,$yMin,$yMax,
        $hideErrorBars,$hideDataBars,$returnGD) = @_;
    
    my $IMG;
    my $factors;
    
    #my $publicPath = ".";
    my $graph = Bio::MONA::Util::LinespointsWithErrors->new($width,$height);   
    my @plData;
    my @plErrors;

    push (@plData,$legend);    
    foreach my $dataLine(@$data){
           push (@plData,$dataLine);
    }
    
# we nust do that so that all the error bars will show
    foreach my $stdDev(@{$stdDevs->[0]}){
        push (@$factors,1);   
    }
    
    push (@plErrors,$factors);
    foreach my $stdDev(@$stdDevs){
        push (@plErrors,$stdDev);   
    }
	
    $graph->set(
    x_label           => $xLabel,
    x_label_position  => (0.5),
    x_labels_vertical => 1,
    y_label           => $yLabel,
    y_number_format   => \&round,
    title             => $title,
    legend_placement  => 'RC',        
    t_margin          => 2,
    bar_spacing       => 4,
    b_margin          => 2,
    l_margin          => 2,
    r_margin          => 2,
    y_long_ticks      => 1,
    dclrs             => &grColor,
    axislabelclr      => qw(black),
    labelclr          => qw(dgreen),
    valuesclr         => qw(dgreen),
    fgclr             => qw(black),
    borderclrs        => [qw(black)]
    ) or die $graph->error;

    $graph->set(y_tick_number    => $nbTicks) if $nbTicks;
    $graph->set(y_min_value      => $yMin) if defined $yMin;
    $graph->set(y_max_value      => $yMax) if $yMax;
    
    $graph->set_legend(@$clrLegend) if ($clrLegend && @$clrLegend > 1);
    $graph->set_title_font(gdLargeFont());
    $graph->set_x_label_font(gdLargeFont());
    $graph->set_x_axis_font(gdSmallFont());
    $graph->set_y_label_font(gdLargeFont());
    $graph->set_y_axis_font(gdMediumBoldFont());
    
   
    if (!defined $plData[1]->[0]){ # we have no data, so we must give some sort of error
        push (@{$plData[0]},'');
        push (@{$plData[1]},0);
        push (@{$plErrors[0]},1); 
        push (@{$plErrors[1]},0); 
        $graph->set( title    => 'Error', 
                     y_label  => 'No Data Available',
                     x_label  => 'Check your experiments '); 
    }
    
    open (IMG ,">$graphFilePath") or die $!;
    binmode IMG;
    
    my $plGraph = $graph->plot(\@plData,\@plErrors,$hideErrorBars,$hideDataBars);
    
    if ($plGraph){
        print IMG $plGraph->png(0);
    }  # shoule never happen but if it does.. the link will appear broken 
 
    close IMG;        
    return $plGraph if $returnGD;
    return $graphFilePath;
    #return 1;    
}

##DOC

=head2 grColor

DESC Constant colors
RETV colors for GD Graphs
NOTE This is a constant but we'de have to add a module in Constant.pm for it to work there. This is why it is put in here.

=cut

sub grColor{
    
    return [qw(marine gold green lbrown dpink orange lyellow lgray lpurple cyan lgreen)]; 
# The following are already defined constant from GD::colour;
#white, lgray, gray, dgray, black, lblue, blue, dblue, gold, lyellow, yellow, dyellow, lgreen, green, dgreen, lred, red, dred, lpurple, purple, dpurple, lorange, orange, pink, dpink, marine, cyan, lbrown, dbrown.
}


1;