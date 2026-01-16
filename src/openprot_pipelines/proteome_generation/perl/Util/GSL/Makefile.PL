use ExtUtils::MakeMaker;


# look in LIBRARY_PATH (duh)
my $libpath = $ENV{LIBRARY_PATH};
if ($libpath)
{
    $libpath =~ s/:/ -L/g;
    $libpath = '-L'.$libpath;
}


WriteMakefile
    (
     PREFIX    => exists $ENV{PREFIX} ? $ENV{PREFIX} : '/usr',
     NAME      => 'Util::GSL',
     LIBS      => ["$libpath", "-lgsl"],
     OBJECT    => 't_test.o GSL_wrap.o',
     PREREQ_PM => {'List::Util'=>0}
    );

