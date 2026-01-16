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
     NAME      => 'Util::Apophenia',
     LIBS      => ["$libpath -lapophenia"],
     OBJECT    => 'fisher_exact_test.o t_test.o Apophenia_wrap.o',
     PREREQ_PM => {'List::Util'=>0}
    );

