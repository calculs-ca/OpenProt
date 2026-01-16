=head1 NAME

Util::DataValidityChecker - Module to validate every kind of database values

=head1 DESCRIPTION

Module to validate every kind of database values
This module has been tested with MySQL only

=cut

package Util::DataValidityChecker;

use strict;
use warnings;

use Text::Trim;

use Util::Error::RecordValidation;

use base 'Exporter';

#Export by default
our @EXPORT = qw(
                 T_CHAR
                 T_NUMERIC
                 T_DECIMAL
                 T_INTEGER
                 T_SMALLINT
                 T_FLOAT
                 T_REAL
                 T_DOUBLE
                 T_DATE
                 T_TIME
                 T_TIMESTAMP
                 T_VARCHAR
                 T_LONGVARCHAR
                 T_BINARY
                 T_VARBINARY
                 T_LONGVARBINARY
                 T_BIGINT
                 T_TINYINT
                 T_BIT
                 T_WCHAR
                 T_WLONGVARCHAR
                 T_U_NUMERIC 
                 T_U_DECIMAL 
                 T_U_INTEGER 
                 T_U_SMALLINT
                 T_U_FLOAT   
                 T_U_REAL    
                 T_U_DOUBLE
                 T_U_BIGINT
                 T_U_TINYINT
                );

#MySQL's data types
use constant T_CHAR          => 1;
use constant T_NUMERIC       => 2;  #The DECIMAL and NUMERIC types are implemented as the same type by MySQL.
use constant T_DECIMAL       => 3;
use constant T_INTEGER       => 4;  #int(5) has precision 5 which is display size,
                                    #signed/unsigned does not matter
use constant T_SMALLINT      => 5;
use constant T_FLOAT         => 6;
use constant T_REAL          => 7;
use constant T_DOUBLE        => 8;
use constant T_DATE          => 9;  #date has precision 10 yyyy-mm-dd
use constant T_TIME          => 10; #time has precision 8 hh:mm:ss
use constant T_TIMESTAMP     => 11; #timestamp(14) has precision 14
use constant T_VARCHAR       => 12; #varchar(9) has precision 9
use constant T_LONGVARCHAR   => -1;
use constant T_BINARY        => -2;
use constant T_VARBINARY     => -3;
use constant T_LONGVARBINARY => -4; #text, blob, longblob, etc. have their max length precision
# longblob and longtext (-4) have a 'precision' of -1, but should be in fact 4GB (2 ** 32)
# mediumblob and mediumtext 'precision' is of 16Mb (2 ** 24), so this is ok
use constant T_BIGINT        => -5;
use constant T_TINYINT       => -6;
use constant T_BIT           => -7;
use constant T_WCHAR         => -8;
use constant T_WVARCHAR      => -9;
use constant T_WLONGVARCHAR  => -10;

#Unsigned types are not MySQL data types
use constant T_U_NUMERIC       => 102;
use constant T_U_DECIMAL       => 103;
use constant T_U_INTEGER       => 104;
use constant T_U_SMALLINT      => 105;
use constant T_U_FLOAT         => 106;
use constant T_U_REAL          => 107;
use constant T_U_DOUBLE        => 108;
use constant T_U_BIGINT        => 95;
use constant T_U_TINYINT       => 94;
##DOC

=head2 validate

DESC Validate a value
ARGS value: scalar, Value to validate
ARGS valueType: int, MySQL's value type
ARGS valuePrecision: int, Precision of the value (max length)
ARGS isNullable: boolean, Specify if the value can be null
ARGS availableValuesRef: array ref, Specify possible values that can be used
ARGS availableValuesSeparator: string, Separator when more than one possible can be used at once

NOTE No integer overflow is being verified for now
NOTE Throws a Util::Error::RecordValidation if the value is invalid

=cut

sub validate {
    my ($value, $valueType, $valuePrecision, $isNullable, $availableValuesRef, $availableValuesSeparator) = @_;

    #if "not null" and the value is undef or empty string
    if (!$isNullable && (!defined($value) || ($value =~ /^\s*$/))) {
        return 0;
    } #if "null" and the value is undef
    elsif (!defined($value)) {
        return 1;
    }

    if ($valueType == T_CHAR ||
        $valueType == T_VARCHAR ||
        $valueType == T_LONGVARCHAR ||
        $valueType == T_BINARY ||
        $valueType == T_VARBINARY ||
        $valueType == T_LONGVARBINARY ||
        $valueType == T_WCHAR ||
        $valueType == T_WVARCHAR ||
        $valueType == T_WLONGVARCHAR) {
        return _validateAlphanumeric($valueType,$value,$valuePrecision,$availableValuesRef, $availableValuesSeparator);
    }
    elsif ($valueType == T_INTEGER ||
           $valueType == T_SMALLINT ||
           $valueType == T_BIGINT ||
           $valueType == T_TINYINT ||
           $valueType == T_BIT) {
        return _validateNumeric(Text::Trim::trim ($value),$valuePrecision,$availableValuesRef);
    }
    elsif (
           $valueType == T_U_INTEGER ||
           $valueType == T_U_SMALLINT ||
           $valueType == T_U_BIGINT ||
           $valueType == T_U_TINYINT) {
        return _validateUnsignedNumeric(Text::Trim::trim ($value),$valuePrecision,$availableValuesRef);
    }
    elsif ($valueType == T_NUMERIC ||     
           $valueType == T_DECIMAL ||
           $valueType == T_FLOAT ||
           $valueType == T_REAL ||
           $valueType == T_DOUBLE) {
        return _validateReal(Text::Trim::trim ($value),$availableValuesRef);
    }
    elsif (
           $valueType == T_U_NUMERIC ||     
           $valueType == T_U_DECIMAL ||
           $valueType == T_U_FLOAT ||
           $valueType == T_U_REAL ||
           $valueType == T_U_DOUBLE) {
        return _validateUnsignedReal(Text::Trim::trim ($value),$availableValuesRef);
    }
    elsif ($valueType == T_DATE) {
        return _validateDate($value,$availableValuesRef);
    }
    elsif ($valueType == T_TIME) {
        return _validateTime($value,$availableValuesRef);
    }
    elsif ($valueType == T_TIMESTAMP){
        return _validateTimeStamp($value,$valuePrecision,$availableValuesRef);
    }
    throw Util::Error::RecordValidation("Value type not found ($valueType)");
}


##DOC

=head2 _validateAlphanumeric

DESC Validate a string
ARGS value: String, Value to validate
ARGS valuePrecision: int, Precision of the value (max length)
ARGS availableValuesRef: array ref, Specify possible values that can be used
ARGS availableValuesSeparator: string, Separator when more than one possible can be used at once

=cut

sub _validateAlphanumeric {
    my ($type,$value, $valuePrecision, $availableValuesRef, $availableValuesSeparator) = @_;

    if ($type == T_LONGVARBINARY() && $valuePrecision == -1){ # meaning to is a longblob or longtext
        # since the longtext and longblob precision is -1 from the 
        $valuePrecision = 2 ** 32;
    }
    return 0 if ($valuePrecision && (length($value) > $valuePrecision));
    # NOTE : We can't use this because '' and '  ' and '          ' is the same thing in our mysql version
    #     return 0 if ((length($value) > $valuePrecision) ||
    #                  ((length($value) == 0) && (!$valueNullable)));

    return _validateEnum($value,$availableValuesRef,$availableValuesSeparator);
}

##DOC

=head2 _validateNumeric

DESC Validate a value
ARGS value: int, Value to validate
ARGS valuePrecision: int, Precision of the value (max length)
ARGS availableValuesRef: array ref, Specify possible values that can be used

NOTE No integer overflow is being verified for now

=cut

sub _validateNumeric {
    my ($value, $valuePrecision, $availableValuesRef) = @_;

    return 0 if ($valuePrecision && (length($value) > $valuePrecision));
    return 0 unless ($value =~ m/^[-+]?\d+$/);
    return _validateEnum($value,$availableValuesRef);
}

##DOC

=head2 _validateUnsignedNumeric

DESC Validate a value
ARGS value: int, Value to validate
ARGS valuePrecision: int, Precision of the value (max length)
ARGS availableValuesRef: array ref, Specify possible values that can be used

NOTE No integer overflow is being verified for now

=cut

sub _validateUnsignedNumeric {
    my ($value, $valuePrecision, $availableValuesRef) = @_;

    return 0 if ($valuePrecision && (length($value) > $valuePrecision));
    return 0 unless ($value =~ m/^\d+$/);
    return _validateEnum($value,$availableValuesRef);
}


##DOC

=head2 _validateReal

DESC Validate a real number
ARGS value: real, Value to validate
ARGS availableValuesRef: array ref, Specify possible values that can be used

NOTE +--------------------------------------+
     | INVALID VALUES                       |
     +--------------------------------------+
     | 12345,673.1324  (Thousand separator) |
     | 12345 673.1324  (Thousand separator) |
     | -12345673,1324  (Decimal separator)  |
     | +123456.1324e-  (Not finished)       |
     | +123456.1324e   (Not finished)       |
     +--------------------------------------+
     | VALID VALUES                         |
     +--------------------------------------+
     | 12345673.1324                        |
     | +12345673.1324                       |
     | +12345673.1324e+23456                |
     | +12345673.1324e-23456                |
     | +12345673e+23456                     |
     | +12345673.                           |
     | .12345678                            |
     | .1e-2                                |
     | .e+3                                 |
     +--------------------------------------+
=cut

sub _validateReal {
    #There is no max length to a real, the value will be rounded by mysql
    my ($value, $availableValuesRef) = @_;
    return 0 unless ($value =~ m/^(([-+]?\d+)|(\d*))(\.\d*)?(e[-+]?\d+)?$/i);
    return _validateEnum($value,$availableValuesRef);
}

##DOC

=head2 _validateUnsignedReal

DESC Validate an unsigned real number
ARGS value: real, Value to validate
ARGS availableValuesRef: array ref, Specify possible values that can be used

NOTE +--------------------------------------+
     | INVALID VALUES                       |
     +--------------------------------------+
     | 12345,673.1324  (Thousand separator) |
     | 12345 673.1324  (Thousand separator) |
     | 12345673,1324   (Decimal separator)  |
     | 123456.1324e-   (Not finished)       |
     | 123456.1324e    (Not finished)       |
     | +12345673.1324  (Sign)               |
     +--------------------------------------+
     | VALID VALUES                         |
     +--------------------------------------+
     | 12345673.1324                        |
     | 12345673.1324                        |
     | 12345673.1324e+23456                 |
     | 12345673.1324e-23456                 |
     | 12345673e+23456                      |
     | 12345673.                            |
     | .12345678                            |
     | .1e-2                                |
     | .e+3                                 |
     +--------------------------------------+
=cut

sub _validateUnsignedReal {
    #There is no max length to a real, the value will be rounded by mysql
    my ($value, $availableValuesRef) = @_;
    return 0 unless ($value =~ m/^(\d*)(\.\d*)?(e[-+]?\d+)?$/i);
    return _validateEnum($value,$availableValuesRef);
}


##DOC

=head2 _validateDate

DESC Validate a date in mysql format
ARGS value: real, Value to validate
ARGS availableValuesRef: array ref, Specify possible values that can be used

NOTE +-------------------------------+
     | VALID RANGE                   |
     +-------------------------------+
     | from 1900-01-01 to 2099-12-31 |
     +-------------------------------+
     | VALID VALUES                  |
     +-------------------------------+
     | YYYY-MM-DD                    |
     | YYYY-MM-D                     |
     | YYYY-M-DD                     |
     | YYYY-M-D                      |
     +-------------------------------+
     | VALID SEPARATORS              |
     +-------------------------------+     
     | /, -, .                       |
     +-------------------------------+     
    
=cut

sub _validateDate {
    my ($value, $availableValuesRef) = @_;

    if ($value =~ m!^((?:19|20)\d\d)[-/.](0?[1-9]|1[012])[-/.](0?[1-9]|[12][0-9]|3[01])$!) {
        # At this point, $1 holds the year, $2 the month and $3 the day of the date entered
        if ($3 == 31 and ($2 == 4 or $2 == 6 or $2 == 9 or $2 == 11)) {
          return 0; # 31st of a month with 30 days
        }
        elsif ($3 >= 30 and $2 == 2) {
          return 0; # February 30th or 31st
        }
        elsif ($2 == 2 and $3 == 29 and not ($1 % 4 == 0 and ($1 % 100 != 0 or $1 % 400 == 0))) {
          return 0; # February 29th outside a leap year
        }
        else {
          return _validateEnum($value,$availableValuesRef);
        }
    }
    return 0; # Not a date
}

##DOC

=head2 _validateTime

DESC Validate a time
ARGS value: real, Value to validate
ARGS availableValuesRef: array ref, Specify possible values that can be used

=cut

sub _validateTime {
    my ($value, $availableValuesRef) = @_;

    my @parts = split(':', $value);
    #hour
    return 0 if ((!$parts[0]) ||
                 ($parts[0] !~ m/^\d+$/) ||
                 ($parts[0] < 0 || $parts[0] > 24));
    #min
    return 0 if ((!$parts[1]) ||
                 ($parts[1] !~ m/^\d+$/) ||
                 ($parts[1] < 0 || $parts[1] > 59));
    #sec
    return 0 if ((!$parts[2]) ||
                 ($parts[2] !~ m/^\d+$/) ||
                 ($parts[2] < 0 || $parts[2] > 59));

    return _validateEnum($value,$availableValuesRef);
}

##DOC

=head2 _validateTimeStamp

DESC Validate a timestamp :either a dateTime or a timestamp
ARGS value: real, Value to validate
ARGS availableValuesRef: array ref, Specify possible values that can be used

=cut

sub _validateTimeStamp{
    my ($value, $valuePrecision,$availableValuesRef) = @_;
    
    return 1 if _validateNumeric($value,$valuePrecision,$availableValuesRef);
        
    my ($date,$time) = split(/ /,$value);
    
    return 0 unless _validateDate($date) && _validateTime($time);
    
    return _validateEnum($value,$availableValuesRef);
    
}

##DOC

=head2 _validateEnum

DESC Validate a value an enumeration of values
ARGS value: real, Value to validate
ARGS availableValuesRef: array ref, Specify possible values that can be used
ARGS availableValuesSeparator: string, Separator when more than one possible can be used at once

=cut

sub _validateEnum {
    my $value           = shift;
    my $availableValuesRef = shift;
    my $availableValuesSeparator = shift;

    if (defined($value) && defined($availableValuesRef)) {
        my %possValues;
        foreach my $availableValue (@$availableValuesRef) {
            $possValues{$availableValue}++;
        }
        my @values;
        if(defined($availableValuesSeparator)) {
            @values = split(m/$availableValuesSeparator/,$value);
        }
        else {
            @values = ($value);
        }
        for my $value (@values) {
            return 0 unless $possValues{$value}
        }
    }
    return 1;
}

##DOC

=head2 validateDate

DESC Easy way to validate a date
ARGS value: String, date to validate
ARGS isNullable: Boolean, (Optional) if the value can be null (Default : 0) 
RETV Boolean, valid or not

=cut

sub validateDate {
    my ($value, $isNullable) = @_;
    $isNullable = 0 if not $isNullable;    
    return validate($value, T_DATE(), 10, $isNullable);   
}

1;
