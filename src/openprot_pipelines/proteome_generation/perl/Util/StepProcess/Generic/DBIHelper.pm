package Util::StepProcess::Generic::DBIHelper;
use Moose;

extends 'Util::StepProcess::Helper';

use DBI;

has 'db' => ( 
    is => 'ro',
    builder => '_build_db',
    lazy    => 1
);

sub _build_db {
    my ($self) = @_;
    my $config = $self->config;
    my $pre = $self->_config_prefix;
    my $dsn = $config->{$pre.'db_dsn'};
    return DBI->connect($dsn, $config->{$pre.'db_user'}, $config->{$pre.'db_password'})
        || die "Connect Error: $DBI::errstr";
}

sub add_config_options {
    my ($self, $ezconf) = @_;
    my $pre = $self->_config_prefix;
    my $label = $self->_config_label;
    my ($dsn,$user,$pass) = $self->_config_defaults;
    
    my $group = $ezconf->add_group(label=>"$label Database");
    $ezconf->add_option(
        id => $pre.'db_dsn',
        label => "$label DB",
        description => "$label DBI connection string (dsn)",
        type => 'string',
        default => $dsn,
        group => $group
    );
    $ezconf->add_option(
        id => $pre.'db_user',
        label => "$label DB user",
        description => "$label DB username",
        type => 'string',
        default => $user,
        group => $group
    );
    $ezconf->add_option(
        id => $pre.'db_password',
        label => "$label DB password",
        description => "$label DB password",
        type => 'string',
        default => $pass,
        group => $group
    );
}

1;
