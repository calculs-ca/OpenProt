package Util::Parser::Parser;
use strict;
use warnings;
use Carp;

use Util::Class::Constr 'initialization';
use Util::Class::Props (
    {name => '_tokens'},
    {name => '_token_index'},
    {name => '_failure_stack'},
    {name => '_error'},
    {name => 'token_separator'},
    {name => 'token_name'},
    {name => 'token'}
);

sub initialization {
    my ($self) = @_;
    $self->_tokens([]);
    $self->_token_index(0);
    $self->_failure_stack([]);
    $self->token_separator('\r?\n');
    $self->token_name('token');
}

sub content {
    die("A content method must be defined in the parser");
}

sub read_token {
    my ($self) = @_;
    my $index = $self->get__token_index;
    $self->_token_index($index+1);
    my $token = $self->get__tokens->[$index];
    if(!defined($token)) {
        return $self->failure("Premature end of file reached",1);
    }
    else {
        $self->_failure_stack([]);
        $self->_error(undef);
        $self->token($token);
        return 1;
    }
}

sub failure {
    my ($self, $error, $croak) = @_;
    
    #push caller's name in error stack
    my $stack = $self->get__failure_stack;
    my $caller = $croak ? 2 : 1;
    my (undef, undef, undef, $sub) = caller($caller);
    $sub =~ s/^[^:]*\:://;
     
    push(@$stack,$sub);
    
    #set error
    $self->_error($error) if(defined($error) and not defined($self->get__error));
    
    #put the token back if reporting the failure for the first time
    $self->_token_index($self->get__token_index-1) if(@$stack==1);
    
    return undef;
}

sub failure_message {
    my ($self) = @_;
    
    my $msg = '';
    if(defined($self->get__error)) {
        $msg .= 'Error: "'.$self->get__error.'"';
    }
    else {
        $msg .= 'Error';
    }
    return "$msg at ". $self->get_token_name . " number " . ($self->get__token_index + 1)
    ." within " . join(' -> ',reverse(@{$self->get__failure_stack}));
}

sub parse {
    my ($self, $data) = @_;
    my $separator = $self->get_token_separator;
    my @tokens = split(m/$separator/,$data);
    $self->_token_index(0);
    $self->_tokens(\@tokens);
    if(my $content = $self->content) {
        return $content;
    }
}

1;
