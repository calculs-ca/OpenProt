package Util::Message;

use Moose;
use MooseX::StrictConstructor;    # dies if constructor argument not in class definition

use Term::ProgressBar;
use Text::Trim;
use Try::Tiny;
use Carp;

#use StackTrace::HiPerf;

has print_handler =>
  (
    is => 'rw',
  );

has print_handler_backup =>
  (
    is => 'rw',
  );

has print_fh =>
  (
    is => 'rw',
  );

has die_handler =>
  (
    is => 'rw',
  );

has throw_handler =>
  (
    is => 'rw',
  );

has progress_bar =>
  (
    is        => 'rw',
    isa       => 'Term::ProgressBar',
    predicate => 'has_progress_bar',
    clearer   => 'clear_progress_bar',
  );

has progress_bar_ix =>
  (
    is  => 'rw',
    isa => 'Int',
  );

has ask_question =>
  (
    is      => 'rw',
    isa     => 'Str',
    default => 'Are you sure?',
  );

has ask_choices =>
  (
    is => 'rw',
    default => sub { { 'Y' => 1, 'N' => 1 } },
  );

#
# Attribute switching from array ref to lookup hash ref
#
around ask_choices => sub
{
    my ($orig_method, $self, @args) = @_;

    if (@args > 0)    # set
    {
        my $ar = ref $args[0];
        $ar = '' unless $ar;

        if ($ar eq 'ARRAY')    # switch argument to active type
        {
            $args[0] = { map { ($_ => 1) } @{ $args[0] } };
        }
        elsif ($ar ne 'HASH')
        {
            Util::Message->die ("Invalid attribute 'ask_choices' value '%s'", $args[0]);
        }
    }
    else                       # get
    {
        my $v = $self->$orig_method;

        if (ref $args[0] eq 'HASH')
        {
            return $v;
        }

        # calls the setter with inactive to do the switch
        $self->ask_choices ($v);
    }

    return $self->$orig_method (@args);
};

my $__instance;

sub BUILD
{
    my $self = shift;
    $self->selectSendFH (*STDERR{IO});
    $self->selectDie;
    $self->selectThrow;
}

sub instance
{
    die "use static method!";
    $__instance;
}

sub selectSend
{
    my ($class, $code) = @_;
    $class = $__instance unless ref $class;
    $class->print_handler ($code);
}

sub selectSendFH
{
    my ($class, $fh) = @_;
    $class = $__instance unless ref $class;
    $class->print_fh ($fh);
    $class->selectSend (sub { my $fh = shift->print_fh; printf $fh @_ });
}

sub selectDie
{
    my ($class, $code) = @_;
    $class = $__instance unless ref $class;
    $code = sub 
    { 
        my $self = shift; 
        my $t = shift; 
        $t = sprintf ($t, @_);
        #$class->send ("$t\n\nStacktrace:\n%s\n", Carp::longmess()); 
        #die;
        die sprintf ("$t\n\nStacktrace:\n%s\n", Carp::longmess()); 
    }
      unless defined $code;
    $class->die_handler ($code);
}

sub selectThrow
{
    my ($class, $code) = @_;
    $class = $__instance unless ref $class;
    $code = sub 
    { 
        my $self = shift; 
        my $t = shift; 
        die sprintf ($t, @_);
    }
      unless defined $code;
    $class->throw_handler ($code);
}

sub send
{
    my $class = shift;
    $class = $__instance unless ref $class;
    &{ $class->print_handler }($class, @_);
}

sub die
{
    my $class = shift;
    $class = $__instance unless ref $class;
    &{ $class->die_handler }($class, @_);
}

## die without stacktrace
sub throw
{
    my $class = shift;
    $class = $__instance unless ref $class;
    &{ $class->throw_handler }($class, @_);
}

sub startProgressBar
{
    my ($class, $total_count, $title) = @_;
    $class = $__instance unless ref $class;
    $title = sprintf ('%d %s', $total_count, $title ? $title : 'items');

    unless (-t STDERR)
    {
        $class->send ("$title -- (progress bar inhibited)\n");
        return;
    }

    $class->stopProgressBar if $class->has_progress_bar;
    $class->progress_bar
      (
        Term::ProgressBar->new
          (
            {
                name => $title,
                count => $total_count,
                ETA   => 'linear'
            }
          )
      );

    $class->progress_bar_ix (0);

    if ($class->print_fh == *STDERR{IO} or $class->print_fh == *STDOUT{IO})
    {
        $class->print_handler_backup ($class->print_handler);
        $class->selectSend
          (sub { my $self = shift; my $t = shift; $self->progress_bar->message (sprintf ($t, @_)) });
    }
}

sub stopProgressBar
{
    my $class = shift;
    $class = $__instance unless ref $class;

    return unless -t STDERR;

    $class->clear_progress_bar;

    if ($class->print_fh == *STDERR{IO} or $class->print_fh == *STDOUT{IO})
    {
        $class->print_handler ($class->print_handler_backup);
    }
}

sub updateProgressBar
{
    my ($class, $amount) = @_;
    $class = $__instance unless ref $class;

    return unless -t STDERR;

    $amount = 1 unless $amount;
    $class->progress_bar_ix ($class->progress_bar_ix + $amount);
    $class->progress_bar->update ($class->progress_bar_ix);
}

sub setAsk
{
    my ($class, $question, @choices) = @_;
    $class = $__instance unless ref $class;
    $class->ask_question ($question);
    $class->choices ([@choices]);
}

sub ask
{
    my $class = shift;
    $class = $__instance unless ref $class;

    $class->send
      (
        "%s (%s): ",
        $class->ask_question,
        join ('/', sort keys %{ $class->ask_choices })
      );

    my $ans = <STDIN>;
    Text::Trim::trim ($ans);
    $ans = uc $ans;
    return $ans if exists $class->ask_choices->{$ans};

    $class->ask;
}

no Moose;
__PACKAGE__->meta->make_immutable;

$__instance = __PACKAGE__->new;

1;
