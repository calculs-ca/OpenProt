## Math.pm

package Util::Math;
use strict;
use warnings;

use base 'Exporter';

our @EXPORT = qw(mean
                 median
                 mad
                 round
                 stdDev
                 volumeToUl 
                 smooth
                 normalValue
                 logBase
                 variance_sample
                 variance_population);

use constant PI =>    4 * atan2(1, 1);
                 
##DOC

=head2 round

DESC round a number to the defined digit number
ARGS value: Float, value to round
ARGS digits: Int, (Optional) Number of digits we want
RETV Float, Rounded value

=cut

sub round {
    my ($value, $digits) = @_;
    $digits = 2 if !$digits;
    $digits = '1' . '0' x $digits;
    return int($value * $digits + 0.5) / $digits if ($value);
    return 0;
}

##DOC

=head2 volumeToUl

DESC Convert a given volume to microlitre(ul)
ARGS $value : the volume to convert
ARGS $unit : The unit of the volume to convert
RETV float : The converted volume

=cut
sub volumeToUl{
    my ($value, $unit) = @_;
    
    return $value unless $value;
    
    
    if ($unit eq 'fg'){
        return (($value / 1000.00) / 1000.00);
    }
    if ($unit eq 'pg'){
        return ($value / 1000.00);
    }
    if ($unit eq 'ul' || $unit eq 'cells' || $unit eq 'ng' || $unit eq 'nM'){
        return $value;
    }

    if ($unit eq 'ml' || $unit eq 'ug' || $unit eq 'uM'){
        return ($value * 1000.00);
    }

    if ($unit eq 'l' || $unit eq 'mg' || $unit eq 'mM(nmol/ul)'){
        return (($value * 1000.00) * 1000.0);
    }
    if ($unit eq 'g' || $unit eq 'M'){
        return ((($value * 1000.00) * 1000.0) * 1000.0);
    }
    return $value;  # if we got there, then there must be a mistake.
}

##DOC

=head2 stdDev

DESC computes one standard deviation value for a whole array of data
ARGS data: array ref, the datas for which we search a standard deviation
RETV float, the standard deviation of the data in the data array

=cut

sub stdDev {
    my ($data) = @_;
    my $mean = mean($data);
    my $sumSquaredDifferences = 0;
    
    foreach my $y (@$data){
        $sumSquaredDifferences += (($y - $mean)**2);
    }
    
    return sqrt($sumSquaredDifferences/@$data) if (@$data);
    return 0;
}

##DOC

=head2 variance_sample

DESC computes the sample variance
ARGS data: array ref, the datas for which we search a standard deviation
RETV float, the standard deviation of the data in the data array

=cut

sub variance_sample {
    my ($data) = @_;
    my $mean = mean($data);
    my $sumSquaredDifferences = 0;
    
    foreach my $y (@$data){
        $sumSquaredDifferences += (($y - $mean)**2);
    }
    
    my $denom = scalar(@$data) - 1;
    
    return $sumSquaredDifferences/$denom if $denom > 0;
    return 0;
}

##DOC

=head2 variance_population

DESC computes the sample variance
ARGS data: array ref, the datas for which we search a standard deviation
RETV float, the standard deviation of the data in the data array

=cut

sub variance_population {
    my ($data) = @_;
    my $mean = mean($data);
    my $sumSquaredDifferences = 0;
    
    foreach my $y (@$data){
        $sumSquaredDifferences += (($y - $mean)**2);
    }
    
    return $sumSquaredDifferences/scalar(@$data) if (@$data);
    return 0;
}

##DOC

=head2 mean

DESC computes one mean value for a whole array of data
ARGS data: array ref, the datas for which we search a mean
RETV float, the mean of the data in the data array

=cut

sub mean {
    my ($data) = @_;
    my $sum = 0;
    
    foreach my $y (@$data){
        $sum += $y;
    }
    
    return $sum/@$data if (@$data);
    return 0;
}

sub median{
    my ($data) = @_;
   
    my $nbData = scalar(@$data);
    return 0 unless $nbData;
    my @sortedData = sort({$a <=> $b} @$data);
    
    if ($nbData % 2){ # odd number
        return $sortedData[int($nbData/2)];
    }
    else{
        return (($sortedData[int($nbData/2)] + $sortedData[(int($nbData/2) -1)]) / 2); 
    }
    
}

#1.4826 * median(abs(roi.roi_prop_value - plate_stats.median_val))
sub mad{
    my ($data) = @_;
    
    my $nbData = scalar(@$data);
    return 0 unless $nbData;
    
    my $median = median($data);
    
    my @arr;
    foreach my $d (@$data){
        push(@arr, abs($d - $median));
    }
    
    my $mad = 1.4826 * median(\@arr);
    
    return $mad;
}

# $data = an array ref to data points
# $distance = a float number that will be used to determine outlier threshold based on median and mad
# $min_num_points = the minimal number of points to return. All outliers are filtered out and the 
# min number of points is completed with outliers with minimal distance from the median.
sub mad_based_outlier_filter {
    my ($data,$distance,$min_num_points) = @_;
    
    if(scalar(@$data) <= 2){
#         print STDERR "Util::Math::mad_based_outlier_filter() --> An array of data with less then 2 points was passed. Impossible to filter outliers from 2 points. Outliers filtering will be skipped.\n";
        return $data;
    }
    
    if(!defined($distance)){
        die("Util::Math::mad_based_outlier_filter() --> No distance from median was sepcified. Please provide a value for this parameter.");
    }
    
    my $median = median($data);
    my $mad = mad($data);
    
    my $max_threshold = abs($median) + ($distance * $mad);
    my $min_threshold = abs($median) - ($distance * $mad);
    
    my @valid_points;
    my @outliers;
    foreach my $d (@$data){
        if((abs($d) > $max_threshold)
           or (abs($d) < $min_threshold)){
            # this is an outlier
            push(@outliers, $d);
        }
        else{
            push(@valid_points, $d);
        }
    }
    
    if(defined($min_num_points) and scalar(@valid_points) < $min_num_points){
        my @sorted = sort { abs($a - $median) <=> abs($b - $median) } @outliers;
        
        push(
             @valid_points,
             splice(@sorted,0,$min_num_points - scalar(@valid_points))
        );
        
    }
    
#     print STDERR "Util::Math::mad_based_outlier_filter() --> ouliers were filtered: "
#         . scalar(@valid_points) . " / " . scalar(@$data) ." \n";
    
    return \@valid_points;
}

##DOC

=head2 normalValue

DESC return the y value of the normal equation 
ARGS x: float, the x value we want to evaluate
ARGS mu: float ,the mean value
ARGS sigma: float, the std dev (not the variance, which would be sigma2)
RETV float, the y value of the normal equation

=cut

sub normalValue{
    my ($x,$mu, $sigma) = @_;   
    
    my $lExp = $sigma * (sqrt(2*PI()));
    
    my $eExpN = ($x - $mu)**2;
    my $eExpD = 2 * ($sigma ** 2);
    my $eExp = -($eExpN/$eExpD);
    
    return (exp($eExp)) / $lExp;
}

sub logBase{
    my ($value,$base) = @_;

    return (log($value) / log($base));

}

sub smooth {
    my ($ys, $radius) = @_;

    $radius = 4 unless $radius;

    my @newYs;

    #For each value
    for (my $i = 0; $i < @$ys; $i++) {
        my $y = 0;

        #For each point to average
        for (my $j = $i - $radius; $j <= $i + $radius; $j++) {

            #Use the first value if the point to average is before the first value
            if ($j < 0) {
                $y += $ys->[0];
            }

            #Use the last value if the point to average is passed the last value
            elsif ($j >= @$ys) {
                $y += $ys->[@$ys - 1];
            }
            else {
                $y += $ys->[$j];
            }
        }
        $y /= $radius * 2 + 1;
        push(@newYs, $y);
    }

    return \@newYs;

}

##DOC

=head2 gaussianRandomNumber

DESC return a Gaussian pseudo-random number (Box-Muller transformation with mean and standard deviation) 
ARGS mean: float, the mean value that we want to apply on the Gaussian distribution
ARGS stdev: float ,the standard deviation value that we want to apply on the Gaussian distribution
RETV float, the x value of Gaussian distribution 

=cut

sub gaussianRandomNumber{
	my ($mean,$stdev) = @_;
	
	if (!defined($mean)){
		$mean = 0;
	}
	
	if (!defined($stdev)){
		$stdev = 1;
	}
	
	my ($v1,$v2,$r);
    do{
        $v1=rand(2)-1;
        $v2=rand(2)-1;
        $r = $v1*$v1+$v2*$v2;
    }while( $r >= 1 || $r == 0 );
    $r = sqrt(-2*(log $r)/$r);
    $v1 *= $r;
    $v2 *= $r;
    
    return $stdev * $v1 + $mean;
}

1;
