#!/usr/bin/perl -w
use strict;
use warnings;
use Test::More tests => 5;

BEGIN { use_ok( 'Util::Apophenia' ); }

ok ((0.0001 > abs (0.4857 - Util::Apophenia::fisher_exact_test(3,1,1,3))),
    'fisher_exact_test');
ok ((0.0001 > abs (0.05478676604108 - Util::Apophenia::t_test([1,2,3],[4,6,8]))),
    't_test');
ok (!defined(Util::Apophenia::t_test([1,1],[2,2,2])),'t_test with no variances, different means');
ok (!defined(Util::Apophenia::t_test([1.5,1.5],[1.5,1.5,1.5])),'t_test with no variances, same means');

