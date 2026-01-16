## Philippe Côté 2004

=head1 NAME

Util::Date - Basic functions to get/render dates

=head1 DESCRIPTION

Basic functions to get/render dates
I've created this module to simplify the use of localtime with sprintf

IMPORTANT NOTE : Some wise guys could be tempt to use Date::Manip, but
                 if you profile your code, you'll see that this efficient
                 module takes a lot of processing time

=head1 METHODS

=cut

package Util::Date;
use strict;
use warnings;

##DOC

=head2 getSqlDate

DESC Retrieve the current date in sql format (YYYY-MM-DD)
RETV String YYYY-MM-DD

=cut

sub getSqlDate {
    my ($sec,$min,$hour,$mday,$mon,$year) = localtime(time());
    return sprintf("%d-%02d-%02d",$year+1900,$mon+1,$mday);
}

##DOC

=head2 getDate

DESC Retrieve the current date by parts
ARGS applyFormatting: boolean, Add zeros to values to get YYYY MM DD
RETV List containing the year, month and day

EXMP my ($year,$month,$day) = Util::Date::getDate;
     my ($year,$month,$day) = Util::Date::getDate(1);

=cut

sub getDate {
    my ($sec,$min,$hour,$mday,$mon,$year) = localtime(time());
    if (shift) {
        return (sprintf("%04d",$year+1900),
                sprintf("%02d",$mon+1),
                sprintf("%02d",$mday));
    } else {
        return ($year+1900,$mon+1,$mday);
    }
}

##DOC

=head2 getSqlTimestamp

DESC Get an sql timestamp
ARGS timeFactor: time modification in seconds
                  undef   => Now
                  60      => Now + 1 minute
                 -60      => Now - 1 minute
                  60 * 24 => Now + 1 hour
                 -60 * 24 => Now - 1 hour
RETV String, YYYYMMDDHHmmSS

=cut

sub getSqlTimestamp {
    my $timeFactor = shift;

    my ($sec,$min,$hour,$mday,$mon,$year,$wday,$yday,$isdst) = localtime(time() + $timeFactor);

    #Timestamp format : YYYYMMDDHHmmSS
    return sprintf("%d%02d%02d%02d%02d%02d",$year+1900,$mon+1,$mday,$hour,$min,$sec);
}

##DOC

=head2 getSearchSqlDate

DESC Get an sql date from a year, month and day
ARGS year: Int, year to use
ARGS month: Int, month to use
ARGS day: Int, day to use
ARGS useWildCards: Boolean
         False, don't use wildcards (Default)
         True, use wildcards for invalid values
RETV String, Search date in format YYYY-MM-DD

EXMP If year, month or day is invalid, they are converted to mysql wildcards
     Examples with wildcards :
         '2003-12-31' => '2003-12-31'
         'asdf-01-10' => '____-01-10'
         '    -2-   ' => '____-02-__'
         'asdf-as-as' => undef

         Example of use
             my $date = Util::Date::getSearchSqlDate($year, $month, $day);
             $dbRestrictions->addRestriction('cb.date', 'LIKE', $date, 1) if ($date);
     Examples without wildcards :
         '2003-12-31' => '2003-12-31'
         'asdf-01-10' => '0000-01-10'
         '    -2-   ' => '0000-02-00'
         'asdf-as-as' => undef

         Example of use
             my $dateFrom = Util::Date::getSearchSqlDate($fromYear, $fromMonth, $fromDay, 1);
             my $dateTo   = Util::Date::getSearchSqlDate($toYear,   $toMonth,   $toDay,   1);
             $dbRestrictions->addRestriction('cb.date', '>=', $dateFrom) if ($dateFrom);
             $dbRestrictions->addRestriction('cb.date', '<=', $dateTo) if ($dateTo);

=cut

sub getSearchSqlDate {
    my ($year,$month,$day,$useWildCards) = @_;

    return undef if ((!$year) and (!$month) and (!$day));

    if ($useWildCards) {
        $year = '____' if ((!$year) ||
                           ($year !~ m/^\d+$/) ||
                           ($year < 1900 || $year > 3000));
        $month = '__'  if ((!$month) ||
                           ($month !~ m/^\d+$/) ||
                           ($month < 1 || $month > 12));
        $day = '__'    if ((!$day) ||
                           ($day !~ m/^\d+$/) ||
                           ($day < 1 || $day > 31));
    } else {
        $year = '0000' if ((!$year) ||
                           ($year !~ m/^\d+$/) ||
                           ($year < 1900 || $year > 3000));
        $month = '00'  if ((!$month) ||
                           ($month !~ m/^\d+$/) ||
                           ($month < 1 || $month > 12));
        $day = '00'    if ((!$day) ||
                           ($day !~ m/^\d+$/) ||
                           ($day < 1 || $day > 31));
    }

    $year  = sprintf("%04d",$year)  if ($year  ne '____');
    $month = sprintf("%02d",$month) if ($month ne '__');
    $day   = sprintf("%02d",$day)   if ($day   ne '__');

    return "$year-$month-$day";
}

sub compareDates{
    my ($date1,$date2) = @_;   
    
    die ('Date format invalid') if $date1 !~ /(\d){4}-(\d){2}-(\d){2}/ ||
                                   $date2 !~ /(\d){4}-(\d){2}-(\d){2}/;
    
    my ($y1,$m1,$d1) = (substr($date1,0,4),substr($date1,5,2),substr($date1,8,2));
    my ($y2,$m2,$d2) = (substr($date2,0,4),substr($date2,5,2),substr($date2,8,2));
    
    return $y1 <=> $y2 if $y1 <=> $y2;
    return $m1 <=> $m2 if $m1 <=> $m2;
    return $d1 <=> $d2;
    
}

1;
