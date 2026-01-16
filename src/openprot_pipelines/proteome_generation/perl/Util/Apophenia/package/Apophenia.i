%module "Util::Apophenia"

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
    return Util::Apophenia::t_test_sufficient($nx,$mx,$vx,$ny,$my,$vy);
}

sub t_test_sufficient {
    my $r = Util::Apophenia::_t_test_sufficient(@_);
    $r ne 'nan' ? $r: undef;
}


#null hypothesis: true difference in means (x-y) is <= $h
#alternative hypothesis: true difference in means (x-y) is > $h

#equivalent to t.test(x,y,alternative="g") in R

sub t_test_one_tailed {
    my ($nx,$mx,$vx,$ny,$my,$vy,$h) = @_;
    $h = 0 unless defined($h);
    my $r = Util::Apophenia::_t_test_one_tailed($nx,$mx,$vx,$ny,$my,$vy,$h);
    $r ne 'nan' ? $r: undef;
}


%}


%{

extern double _t_test_one_tailed (
    unsigned n_x,
    double mean_x,
    double var_x,
    unsigned n_y,
    double mean_y,
    double var_y,
    double hypothesized
);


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

%{
extern double fisher_exact_test(double n1, double n2, double n3, double n4);
%}
%include fisher_exact_test.c


/*
#Code written by philippe, giving different t-test p-values than R. Kept here commented because the
#array handling code might be usefull in the future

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
    my $array = Util::Apophenia::array_alloc_double (scalar @_);
    for (my $ix = 0; $ix < @_; ++$ix)
    {
        Util::Apophenia::array_set_double ($array, $ix, $_[$ix]);
    }
    return $array;
}

sub t_test
{
  my ($s1, $s2) = @_;
  return undef if @$s1 == 0 or @$s2 == 0;
  my $s1_c = Util::Apophenia::create_array_double (@$s1);
  my $s2_c = Util::Apophenia::create_array_double (@$s2);
  my $pv = Util::Apophenia::__t_test ($s1_c, scalar @$s1, $s2_c, scalar @$s2);
  Util::Apophenia::array_free_double ($_) foreach ($s1_c, $s2_c);
  $pv = undef if $pv eq 'nan';
  return $pv;
}

*/


