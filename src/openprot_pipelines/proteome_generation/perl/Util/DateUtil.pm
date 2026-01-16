#
# Module for Util::DateUtil
#
# Cared for by Jean-Francois Lucier <Jean-Francois.Lucier@USherbrooke.ca>
#
# Copyright Jean-Francois Lucier
#
# You may distribute this module under the same terms as perl itself

# POD documentation - main docs before the code

=head1 NAME

Util::DateUtil - General utility class used to manipulate dates.

=head1 SYNOPSIS

    # class provides
	
	# This is to return the month name given a number
    my $monthName = Util::DateUtil::getMonthName($monthNumber);

=head1 DESCRIPTION

This utility class was created to help all display dates. All functions in this class should be called statically. No
constructor was created for this class.

=head1 CONTACT

Post questions to Jean-Francois Lucier: <Jean-Francois.Lucier@USherbrooke.ca>

=head1 APPENDIX

The rest of the documentation details each of the object methods. Internal methods are usually preceded with a _

=cut

package Util::DateUtil;
use Date::Calc qw(Delta_Days);
use strict;

=head2 getMonthName

  Arg [1]    : int month number
  Example    : my $monthName = Util::DateUtil::getMonthName($monthNum);
  Description: This is a convenience static method. It should be used to retrieve the month name
  Returntype : string
  Exceptions : none
  Caller     : general

=cut
sub getMonthName {
	my ($monthNum) = @_;
	my @monthArr = ("january","february","march","april","may","june","july","august","september","october","november","december");
	return $monthArr[$monthNum-1];
}

sub getMonthAbrevName {
	my ($monthNum) = @_;
	my @monthArr = ("jan","feb","mar","apr","may","june","july","aug","sept","oct","nov","dec");
	return $monthArr[$monthNum-1];
}

sub getFrenchMonthName {
	my ($monthNum) = @_;
	my @monthArr = ("janvier","fevrier","mars","avril","mai","juin","juillet","aout","septembre","octobre","novembre","decembre");
	return $monthArr[$monthNum-1];
}

=head2 float2HrMinSec

  Arg [1]    : float number to transform in the hr:min:sec format
  Example    : my $time = Util::DateUtil::float2HrMinSec(1.345);
  Description: This is a convenience static method. It should be used to transform a floating point number in the hr:min:sec format
  Returntype : string
  Exceptions : none
  Caller     : general

=cut

sub float2HrMinSec {
	my ($num) = @_;
	
	my $hr;
	my $min;
	my $sec;
	
	$hr = int($num);
	$num = $num-$hr;
	$min = int($num*60);
	$sec = int($num*3600 - $min*60);
	
	if ($min == 0){
            $min = "00";
	}
	if ($sec == 0){
	    $sec = "00";
	}
	
	return $hr.':'.$min.':'.$sec;
}

sub getNbDaysLeft{
	my ($startDate, $maxDays) = @_;
	
	#Get the current time
	my @time = gmtime(time);
	#Get the YYYY-MM-DD of today
	my $year1 = $time[5] + 1900;
	my $month1 = $time[4] + 1;
	my $day1 =$time[3];
	#Get the YYYY-MM-DD the ribozyme has been start
	my $year2 = substr($startDate, 0, 4);
	my $month2 = substr($startDate, 5,2);
	my $day2 = substr($startDate, 8,2);
	#Calculate the number of days between those 2 dates
	my $nbDays = Delta_Days( $year2, $month2, $day2, $year1, $month1, $day1);
	my $nbDaysLeft = $maxDays - $nbDays;
	
	return $nbDaysLeft;
}

1; 
 
