
package Util::Parser::NanodropParser;

use base 'Util::Parser::Parser';
use Util::Class::Props ({name => 'fCreateRunParameter'}, {name => 'fCreateNanodropReading'});


=head1 NAME

    parse method is overriden : 
    params are :
     my($self, $text, $fCreateRunParameter, $fCreateNanodropReading) = @_;


    $fCreateRunParameter and $fCreateNanodropReading are functors with signatures :
  
    my ($runParam) = @_;

    my ($wellCoordinate, $alternateWellCoordinate, $concentration, $concentration_unit) = @_;

    $wellCoordinate, $alternateWellCoordinate are strings of the form A12, B5, not necessarily valid.
    
=cut

sub initialization {
    my ($self) = @_;
    $self->SUPER::initialization();
    $self->token_separator('\r?\n');
    $self->token_name('line');
}

sub assertTrue {
    my ($self, $v, $msg) = @_;

    die $msg unless $v;
}

sub assertMatch {
    my ($self, $v, $regex, $msg) = @_;

    if ($msg) {
        die $msg unless $v =~ $regex;
        return;
    }

    $msg = 'unexpected pattern in  ' . $v . ' : was expecting ' . $regex;

    die $msg unless $v =~ $regex;
}

sub content {
    my ($self) = @_;

    my $prematureEOF = 'premature end of file';
    $self->assertTrue($self->read_token(), $prematureEOF);

    my @runParams = ();

    my $line = $self->get_token;
    $self->assertMatch($line, 'Module:.*');
    push(@runParams, $line);

    $self->assertTrue($self->read_token(), $prematureEOF);
    $line = $self->get_token;
    $self->assertMatch($line, 'Path:.*');
    push(@runParams, $line);

    $self->assertTrue($self->read_token(), $prematureEOF);
    $line = $self->get_token;
    $self->assertMatch($line, 'Software:.*');
    push(@runParams, $line);

    $self->assertTrue($self->read_token(), $prematureEOF);
    $line = $self->get_token;
    $self->assertMatch($line, 'Firmware:.*');
    push(@runParams, $line);

    $self->assertTrue($self->read_token(), $prematureEOF);
    $line = $self->get_token;
    $self->assertMatch($line, 'Plate ID\tWell\tSample ID\tUser ID\tDate\tTime.*');

    push(@runParams, $line);

    my $f = $self->fCreateRunParameter;

    &$f(join('\n', @runParams));

    my @headers = split('\t', $line);

    my $concentration_unit = $headers[6];
    
    $f = $self->fCreateNanodropReading;

    while ($self->read_token()) {

        $line = $self->get_token;

        my @vals = split('\t', $line);

        my $wellPos = $vals[1];

        &$f($vals[1],
            $vals[2],
            $vals[6],
            $concentration_unit);
    }
}

sub parse {
    my($self, $text, $fCreateRunParameter, $fCreateNanodropReading) = @_;

    if (!defined($fCreateRunParameter)) {
        die "createRunParameter must be defined";
    }
    if (!defined($fCreateNanodropReading)) {
        die "createNanodropReading must be defined";
    }
    
    $self->fCreateRunParameter($fCreateRunParameter);
    $self->fCreateNanodropReading($fCreateNanodropReading);
    
    $self->SUPER::parse($text);
}

1;
