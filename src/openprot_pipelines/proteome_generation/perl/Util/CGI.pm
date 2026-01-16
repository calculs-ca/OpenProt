## Philippe Côté 2005

=head1 NAME

Util::CGI - Utils related to CGI::Domain and CGI::Application

=head1 DESCRIPTION

Utils related to CGI::Domain and CGI::Application

=head1 SYNOPSIS

use Util::CGI qw(:queryParam);
my @recordIds = $self->getQueryParam(U_RECORD_ID(), QPT_U_INTEGER(), 0);

=cut

package Util::CGI;
use strict;
use warnings;

use Exporter;
use Util::DataValidityChecker;

our @ISA = qw(Exporter);

our @EXPORT      = qw();    #Export by default
our %EXPORT_TAGS = (        #Export as group
    queryParam => [
        qw(getQueryParam
           setQueryParam
           getQueryParams
           QPT_INTEGER
           QPT_U_INTEGER
           QPT_FLOAT
           QPT_U_FLOAT
           QPT_STRING
          )
    ]
);
   
Exporter::export_ok_tags(    #Export by request (into @EXPORT_OK)
    'queryParam'
);

##DOC

=head2 getQueryParam

DESC Retrieve a query param and validate the value if needed, if the value is invalid, it returns the default value
ARGS self:      CGI::Domain instance or any object that inherit from CGI::Domain

                It may be also an object that inherit from CGI::Application but it needs the following method
                sub getQuery {
                    return shift->query;
                }
                
ARGS paramName: String, Param name to retrieve
ARGS paramType: Int, (Optional) Retrieved value must be of that type
ARGS defaultValue:   (Required if paramType supplied) 
                     If value(s) is/are invalid(s), the result value will be this default value

RETV If no param, return the hash param just like $self->getQuery->param does
     If param included, but no paramType, retrieve the value like $self->getQuery->param('myParam')
     If param included, with paramType, and defaultValue, retrieve the parameter and validate 
                        the value, if it is an invalid value, it returns the defaultValue
           
EXMP # http://localhost?id=123
     my $recordId = $self->getQueryParam(U_RECORD_ID(), $self->QPT_U_INTEGER(), 0);
     # params = (123);
     # $recordId = 123;
     
EXMP # http://localhost?id=1&id=allo&id=3
     my @recordIds = $self->getQueryParam(U_RECORD_ID(), $self->QPT_U_INTEGER(), 0);
     # params = (1,'allo',3);
     # @recordIds = (1,3);

EXMP # http://localhost?id=alpha&id=bravo&id=charlie
     my @recordIds = $self->getQueryParam(U_RECORD_ID(), $self->QPT_U_INTEGER(), 0);
     # params = ('alpha','bravo','charlie');
     # @recordIds = (0);
     
=cut

#Query param types used by getQueryParam()
# Integers
use constant QPT_INTEGER => 1;
#Unsigned integer
use constant QPT_U_INTEGER => 2;
# Floats
use constant QPT_FLOAT => 3;
# Unsigned Floats
use constant QPT_U_FLOAT => 4;
# Strings
use constant QPT_STRING => 5;

sub getQueryParam {
    my $self         = shift;
    my $paramName    = shift;
    my $paramType    = shift;  
    my $defaultValue = shift;

    if ($paramName) {
        my @values = $self->getQuery->param($paramName);  # http://localhost?id=1&id=2&id=3
                                                          # @values = [1,2,3]
        
        #Validate
        my $i = 0;
        while ($i < @values){

            if ($paramType && ($paramType == QPT_INTEGER())) {
                if (Util::DataValidityChecker::validate($values[$i],T_INTEGER())){
                    $values[$i] += 0; #Avoid things like "00", "0 but true"
                    $i++
                }
                else{
                    splice(@values,$i,1);    
                }
            }
            #Validate as an unsigned integer
            elsif ($paramType && ($paramType == QPT_U_INTEGER())) {
                if(Util::DataValidityChecker::validate($values[$i],T_U_INTEGER())){
                    $values[$i] += 0; #Avoid things like "00", "0 but true"
                    $i++;
                }
                else{
                    splice(@values,$i,1);    
                }
            }
            elsif ($paramType && ($paramType == QPT_FLOAT())){
                if(Util::DataValidityChecker::validate($values[$i],T_FLOAT())){
                    $values[$i] += 0.0; #Avoid things like "00", "0 but true"
                    $i++;
                }
                else{
                    splice(@values,$i,1);    
                }     
            }
            elsif ($paramType && ($paramType == QPT_U_FLOAT())){
                if(Util::DataValidityChecker::validate($values[$i],T_U_FLOAT())){
                    $values[$i] += 0.0; #Avoid things like "00", "0 but true"
                    $i++;
                }
                else{
                    splice(@values,$i,1);    
                }       
            }  
            elsif ($paramType && ($paramType == QPT_STRING())){
                if(Util::DataValidityChecker::validate($values[$i],T_VARCHAR())){
                    $i++;
                }
                else{
                    splice(@values,$i,1);
                }       
            }              
            else{ # no type to check
                $i++;
            }
        }

        #If no valid values, we return the default value
        if (!@values){
            return wantarray ? ($defaultValue) : $defaultValue;
        }
        
        return wantarray ? @values : $values[0]; 
    } else {
        return $self->getQuery->param;
    }
}

##DOC

=head2 setQueryParam

DESC Set a query param to the defined value
ARGS self: WebApp
ARGS paramName: Param name to set
ARGS paramValue: New param value

=cut

sub setQueryParam {
    my $self = shift;
    my $paramName = shift;
    my $paramValue = shift;
    $self->getQuery->param($paramName => $paramValue);
}

##DOC

=head2 getQueryParams

DESC Get list of parameters that match a regular expression
ARGS self:      CGI::Domain instance or any object that inherit from CGI::Domain

                It may be also an object that inherit from CGI::Application but it needs the following method
                sub getQuery {
                    return shift->query;
                }
ARGS paramNameRegex, String : String to match param name

=cut

sub getQueryParams {
    my $self = shift;
    my $paramNameRegex = shift;
    my @params;
    foreach my $param ($self->getQuery->param()) {
        my @values = $self->getQueryParam($param) if ($param =~ /$paramNameRegex/);
        push(@params, @values);
    }
    return @params;
}

1;
