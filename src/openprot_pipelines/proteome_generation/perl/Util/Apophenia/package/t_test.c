#include <gsl/gsl_cdf.h>
#include <gsl/gsl_math.h>

/*
Code written by philippe, giving different t-test p-values than R. Kept here commented because the
array handling code might be usefull in the future

double __t_test (double *da1, unsigned da1_len, double *da2, unsigned da2_len)
{
  gsl_vector *v1 = apop_array_to_vector (da1, da1_len);
  gsl_vector *v2 = apop_array_to_vector (da2, da2_len);
  apop_data *res_data = apop_t_test (v1, v2);

  // in order of data vector:
  //
  //   mean left - right   0.0611                  
  //         t statistic  1.19458                  
  //                  df       11                 
  //     p value, 1 tail 0.128686                 
  //  confidence, 1 tail 0.871314                  
  //     p value, 2 tail 0.257372                  
  //  confidence, 2 tail 0.742628                  
  double pv = apop_data_get (res_data, 5, -1);

  apop_data_free (res_data);
  gsl_vector_free (v1);
  gsl_vector_free (v2);

  return pv;
}
*/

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



double _t_test_one_tailed (
    unsigned n_x,
    double mean_x,
    double var_x,

    unsigned n_y,
    double mean_y,
    double var_y,

    double hypothesized
) {
    double s = var_x/n_x + var_y/n_y;
    if(s == 0.0) {
        return GSL_NAN;
    }
    double c_x = var_x/n_x/s;
    double c_y = var_y/n_y/s;
    
    double dof = 1.0/(gsl_pow_2(c_x)/(n_x-1.0) + gsl_pow_2(c_y)/(n_y-1.0));
    double t = (mean_x-mean_y-hypothesized)/sqrt(s);
    
    return gsl_cdf_tdist_Q(t,dof);
}
