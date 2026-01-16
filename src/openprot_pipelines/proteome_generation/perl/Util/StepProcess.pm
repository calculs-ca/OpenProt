package Util::StepProcess;
use Moose;

use FindBin;
use Config::EZConf;
use Term::Size;
use Text::SimpleTable::AutoWidth;
use Term::ANSIColor;
use Time::HiRes 'tv_interval', 'gettimeofday';

has 'namespace' => (is => 'rw', isa => 'Str');
has 'steps' => (
    is      => 'ro',
    isa     => 'ArrayRef[Object]',
    lazy    => 1,
    builder => '_build_steps'
);
has 'helpers' => (
    is      => 'ro',
    isa     => 'ArrayRef[Object]',
    lazy    => 1,
    builder => '_build_helpers'
);
has 'helpers_lookup' => (
    is      => 'ro',
    isa     => 'HashRef[Object]',
    lazy    => 1,
    builder => '_build_helpers_lookup'
);
has 'config' => (
    is      => 'ro',
    isa     => 'HashRef',
    lazy    => 1,
    builder => '_build_config'
);

sub BUILD {
    my ($self) = @_;
    $self->_load_plugins();
}

sub _build_helpers_lookup {
    my ($self) = @_;
    my %helpers = map(($_->name => $_), @{$self->helpers});
    return \%helpers;
}

sub helper {
    my ($self, $name) = @_;
    return $self->helpers_lookup->{$name};
}

sub _load_plugins {
    my ($self) = @_;
    require Module::Pluggable;
    import Module::Pluggable('search_path' => $self->namespace,);
    foreach my $pack ($self->plugins) {
        eval("require $pack;");
        if ($@) {
            die("Could not load $pack: $@");
        }
    }
    my $config = $self->config();
    foreach my $plugin (@{$self->helpers}) {
        $plugin->config($config);
    }
}

sub _build_helpers {
    my ($self) = @_;
    my @helpers;
    foreach my $pack ($self->plugins) {
        if ($pack->isa('Util::StepProcess::Helper')) {
            push(@helpers, $pack->new(namespace => $self->namespace));
        }
    }
    return \@helpers;
}

sub _build_steps {
    my ($self) = @_;
    my @steps;
    foreach my $pack ($self->plugins) {
        if ($pack->isa('Util::StepProcess::Step')) {
            push(@steps, $pack->new(namespace => $self->namespace));
        }
    }
    @steps = sort({$a->step_number <=> $b->step_number} @steps);
    return \@steps;
}

sub _build_config {
    my ($self) = @_;
    my $ezconf = Config::EZConf->new();
    $ezconf->add_option(
        id          => 'list',
        label       => 'List steps',
        description => 'Simply list all steps',
        type        => 'boolean',
        default     => 0,
    );
    $ezconf->add_option(
        id          => 'list_helpers',
        label       => 'List helpers',
        description => 'Simply list all helpers',
        type        => 'boolean',
        default     => 0,
    );
    $ezconf->add_option(
        id          => 'all',
        label       => 'Runs all steps',
        description => 'Runs all steps',
        type        => 'boolean',
        default     => 0,
    );
    $ezconf->add_option(
        id          => 'run',
        label       => 'Run these steps',
        description => 'Runs the specified steps',
        type        => 'string_list',
        default     => [],
    );
    foreach my $plugin (@{$self->helpers}, @{$self->steps}) {
        $plugin->add_config_options($ezconf);
    }
    $ezconf->add_to_documentation("Available steps", $self->list(73));
    
    #When called from /foo/bar.pl, we look for /foo/bar.yaml or /foo/bar.conf
    my $conf_path = $FindBin::Script;
    $conf_path =~ s/\.[^\.]+?$//; #remove extension
    $conf_path = $FindBin::Bin . '/' . $conf_path;
    foreach my $yaml_ext ('yaml','yml','YAML','YML') {
        my $final_path = "$conf_path.$yaml_ext";
        if(-e $final_path) {
            $self->_print_info(">>> Loading configuration file: $final_path");
            $ezconf->load_config_file($final_path,'YAML');
            last;
        }
    }
    foreach my $conf_ext ('conf') {
        my $final_path = "$conf_path.$conf_ext";
        if(-e $final_path) {
            $self->_print_info(">>> Loading configuration file: $final_path");
            $ezconf->load_config_file($conf_ext,'Config::Record');
            last;
        }
    }
    
    return $ezconf->parse_config(@ARGV);
}

sub run {
    my ($self) = @_;
    my $config = $self->config;
    if ($config->{list}) {
        print($self->list());
    }
    elsif ($config->{list_helpers}) {
        print($self->list_helpers());
    }
    else {
        if ($config->{all}) {
            foreach my $step (@{$self->steps}) {
                $self->run_step($step);
            }
        }
        else {
            my %steps = map(($_->name => $_, $_->step_number => $_), @{$self->steps});
            foreach my $run (@{$self->config->{run}}, @{$self->config->{'-keyless-'}}) {
                if ($steps{$run}) {
                    $self->run_step($steps{$run});
                }
                else {
                    die("No such step: '$run'");
                }
            }
        }
    }
}

sub run_step {
    my ($self, $step) = @_;
    $self->_print_info(">>> " . $step->step_number . ": " . $step->name);
    my $elapsed = [gettimeofday];
    $step->run($self);
    $self->_print_info("<<< "
          . $step->step_number
          . ": completed in "
          . sprintf("%.2f", tv_interval($elapsed))
          . " seconds");
}

sub _print_info {
    my ($self, $message) = @_;
    if (-t STDOUT) {
        print(colored($message, 'white on_blue'), "\n");
    }
    else {
        print($message, "\n");
    }
}

sub list {
    my ($self, $max_width) = @_;

    print STDERR "Warning: no steps\n", if 0 == @{$self->steps};

    if (!defined($max_width)) {
        ($max_width) = Term::Size::chars();
        if (!defined($max_width)) {
            $max_width = 1000;
        }
    }
    my $tb = Text::SimpleTable::AutoWidth->new(
        captions  => ['#', 'Name', 'Description'],
        max_width => $max_width
    );
    foreach my $step (@{$self->steps}) {
        $tb->row($step->step_number, $step->name, $step->description);
    }
    my $list = $tb->draw;
    return $list;
}

sub list_helpers {
    my ($self) = @_;
    return join("\n",map($_->name,@{$self->helpers}))."\n";
}

1;
