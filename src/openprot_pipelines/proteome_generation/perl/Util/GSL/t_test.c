#include <gsl/gsl_cdf.h>
#include <gsl/gsl_math.h>



double _t_test_sufficient (
    unsigned n_x,
    double mean_x,
    double var_x,
    unsigned n_y,
    double mean_y,
    double var_y
) {
    double s = var_x/n_x + var_y/n_y;
    if(s == 0.0) {
        return GSL_NAN;
    }
    double c_x = var_x/n_x/s;
    double c_y = var_y/n_y/s;
    
    double dof = 1.0/(gsl_pow_2(c_x)/(n_x-1.0) + gsl_pow_2(c_y)/(n_y-1.0));
    double t = fabs(mean_x-mean_y)/sqrt(s);
    
    return 2.0 * gsl_cdf_tdist_Q(t,dof);
}
