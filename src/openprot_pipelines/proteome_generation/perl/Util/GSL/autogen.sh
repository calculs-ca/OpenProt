#! /bin/sh -ve

swig -perl5 GSL.i
perl Makefile.PL
