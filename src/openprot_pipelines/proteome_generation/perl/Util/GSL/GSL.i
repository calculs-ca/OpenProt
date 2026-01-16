%module "Util::GSL"

%perlcode %{

use List::Util 'sum';

sub t_test {
    my ($x, $y) = @_;
    #unpaired, two tailed, unequal variance
    return undef if(@$x < 2 or @$y < 2);
    my $nx = @$x;
    my $ny = @$y;
    my $mx = sum(@$x)/$nx;
    my $my = sum(@$y)/$ny;
    my $vx = sum(map(($_-$mx)**2,@$x))/($nx-1);
    my $vy = sum(map(($_-$my)**2,@$y))/($ny-1);
    return Util::GSL::t_test_sufficient($nx,$mx,$vx,$ny,$my,$vy);
}

sub t_test_sufficient {
    my $r = Util::GSL::_t_test_sufficient(@_);
    $r ne 'nan' ? $r: undef;
}

%}


%{

extern double _t_test_sufficient (
    unsigned n_x,
    double mean_x,
    double var_x,
    unsigned n_y,
    double mean_y,
    double var_y
);

%}
%include t_test.c




%inline %{

double *array_alloc_double (double size) 
{
   return (double *) malloc (sizeof (double)*size);
}
void array_free_double (double *array) 
{
   free(array);
}
void array_set_double (double *array, unsigned ix, double val) 
{
   array[ix] = val;
}
double array_get_double (double *array, unsigned ix) 
{
   return array[ix];
}

%}

%perlcode %{

sub create_array_double
{
    my $array = Util::GSL::array_alloc_double (scalar @_);
    for (my $ix = 0; $ix < @_; ++$ix)
    {
        Util::GSL::array_set_double ($array, $ix, $_[$ix]);
    }
    return $array;
}

%}



