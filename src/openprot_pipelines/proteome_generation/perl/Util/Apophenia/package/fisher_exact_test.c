#include <apop.h>

double fisher_exact_test(double n1, double n2, double n3, double n4)
{
  double p;
  double data[] = {0,0,0,0};
  data[0]=n1; data[1]=n2;data[2]=n3;data[3]=n4;
  apop_data *testdata = apop_line_to_data(data,0,2,2);
  testdata = apop_test_fisher_exact(testdata);
  p = apop_data_get(testdata, 1, -1);
  apop_data_free(testdata);
  return p;
}
