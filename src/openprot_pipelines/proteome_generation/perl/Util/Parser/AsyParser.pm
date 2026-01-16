package Util::Parser::AsyParser;
use strict;
use warnings;
use Util::DataValidityChecker;
use Statistics::LineFit;

use base 'Util::Parser::Parser';
use Util::Class::Props ( { name => 'data' }, );

sub initialization {
    my ($self) = @_;
    $self->SUPER::initialization();
    $self->token_separator('\r?\n');
    $self->token_name('line');
}

sub content {
    my ($self) = @_;

    my $data = {};
    $data->{dyes}          = [];
    $data->{dates}         = {};
    $data->{readings}      = {};
    $data->{_cts_per_well} = {};
    $self->data($data);

    $self->header_section() or return $self->failure("Missing header section");
    $self->program_section()
      or return $self->failure("Missing program section");
    $self->layout_section() or return $self->failure("Missing layout section");
    $self->data_section()   or return $self->failure("Missing data section");

    $self->rearrange_data() or return $self->failure("Data integrity problem");

    return $data;
}

sub rearrange_data {
    my ($self) = @_;
    my $data = $self->get_data;

    #   amplifications
    #       row
    #       col
    #       fluorescences
    #       dye
    #       date
    #   dissociations
    #       row
    #       col
    #       fluorescences
    #       temperatures
    #       dye
    #       date

    my $date =
      join( '-', map( $data->{dates}->{Start}->{$_}, 'year', 'month', 'day' ) );
    my $melting_temps;
    if ( defined( $data->{melting_first_index} ) ) {
        $melting_temps = $self->dissociation_temperatures_using_line_fit($data)
          or return;
    }

    for ( my $dyeid = 0 ; $dyeid < @{ $data->{dyes} } ; $dyeid++ ) {
        for ( my $row = 0 ; $row < 8 ; $row++ ) {
            for ( my $col = 0 ; $col < 12 ; $col++ ) {

                my $fluorescences =
                  $data->{readings}->{fluorescences}->[$row]->[$col]->[$dyeid];
                next unless $fluorescences;

                my $amplif_fluos = [
                    @$fluorescences[
                      $data->{cycle_first_index} .. $data->{cycle_last_index}
                    ]
                ];

                push(
                    @{ $data->{amplifications} },
                    {
                        row           => $row,
                        col           => $col,
                        fluorescences => $amplif_fluos,
                        dye           => $data->{dyes}->[$dyeid],
                        date          => $date,
                        ct            => $self->{data}->{_cts_per_well}->{ $row . "-" . $col }    
                    }
                );

                if ( defined( $data->{melting_first_index} ) ) {
                    my $melting_fluos = [
                        @$fluorescences[
                          $data->{melting_first_index} ..
                          $data->{melting_last_index}
                        ]
                    ];
                    push(
                        @{ $data->{dissociations} },
                        {
                            row           => $row,
                            col           => $col,
                            fluorescences => $melting_fluos,
                            dye           => $data->{dyes}->[$dyeid],
                            date          => $date,
                            temperatures  => $melting_temps
                        }
                    );
                }
            }
        }
    }
    return 1;
}

sub dissociation_temperatures_using_readings_interpolation {
    my ( $self, $data ) = @_;

#we need to know the temperature associated with each fluorescence reading of the melting
#(dissociation) curve. to do so, foreach fluorescence value, we get it's "time" (stored in
#fluo_times). we then fetch the 2 closest times available in the temperature readings
#(stores in temp_times). finally we interpolate the temperature from these two readings

    my @melting_temps;

    my $fluo_times   = $data->{readings}->{fluo_times};
    my $temp_times   = $data->{readings}->{temp_times};
    my $temperatures = $data->{readings}->{temperatures};

    my $ti = 1;    #start at one because we need to look at $ti-1 later
    for (
        my $mi = $data->{melting_first_index} ;
        $mi <= $data->{melting_last_index} ;
        $mi++
      )
    {

        #the time
        my $t = $fluo_times->[$mi];

        #fetch the two closest time in the temp readings ($ti and $ti-1)
        while ( defined( $temp_times->[$ti] )
            && $temp_times->[$ti] < $t )
        {
            $ti++;
        }
        if ( !defined( $temp_times->[$ti] ) ) {
            return $self->failure("Problem ");
        }

        #interpolate the temp from the two readings
        my $hmin = $temperatures->[ $ti - 1 ];
        my $hmax = $temperatures->[$ti];
        my $tmin = $temp_times->[ $ti - 1 ];
        my $tmax = $temp_times->[$ti];
        my $h = $hmin + ( $hmax - $hmin ) * ( $t - $tmin ) / ( $tmax - $tmin );

        $h *= 10;    #they're storing the data in 10C
        $h = round( $h, 0.001 )
          ;          #this should just remove the float precision errors

        push( @melting_temps, $h );
    }

    return \@melting_temps;
}

sub dissociation_temperatures_using_line_fit {
    my ( $self, $data ) = @_;

    my @melting_temps;

    #fetch the slice of fluo times corresponding to the melting curve;
    my @fluo_times =
      @{ $data->{readings}->{fluo_times} }
      [ $data->{melting_first_index} .. $data->{melting_last_index} ];

    #fetch temperatures red during the melting
    my $start = $fluo_times[0];
    my $end   = $fluo_times[$#fluo_times];
    my @temp_times;
    my @temperatures;
    my $nb_temp_readings = scalar( @{ $data->{readings}->{temp_times} } );
    my $all_times        = $data->{readings}->{temp_times};
    my $all_temps        = $data->{readings}->{temperatures};
    for ( my $i = 0 ; $i < $nb_temp_readings ; $i++ ) {

        if ( $all_times->[$i] >= $start and $all_times->[$i] <= $end ) {
            push( @temp_times,   $all_times->[$i] );
            push( @temperatures, $all_temps->[$i] * 10 )
              ;    #*10 because the data is stored in 10C
        }
    }

    #linear fit the temperature
    my $line_fit = Statistics::LineFit->new();
    $line_fit->setData( \@temp_times, \@temperatures )
      or return $self->failure("Bad melting curve");
    my ( $intercept, $slope ) = $line_fit->coefficients();

    #Calculate a temperature based on the fit
    foreach my $fluo_time (@fluo_times) {
        push( @melting_temps, $fluo_time * $slope + $intercept );
    }

    return \@melting_temps;
}

sub round {
    my ( $d, $p ) = @_;
    $p = 1 unless defined($p);
    int( $d / $p + 0.5 ) * $p;
}

sub header_section {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;
    $line eq '<<epRealPlex Assay File V4>>'
      or return $self->failure("Wrong file version header");

    while ( $self->header_number() ) { }
    return 1;
}

sub header_number {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;

    $line =~ m/^\d+$/
      or return $self->failure("Header contains a non integer value");
    return 1;
}

sub program_section {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;
    $line eq '<<PCR Program>>'
      or return $self->failure("Wrong PCR Program section header");

    my @progLines = ();
    
    while ( defined(my $progLine = $self->non_header_line()) ) {
        
        push(@progLines, $progLine); 
    }
    
    $self->{data}->{'_prog'} = join('\n', @progLines);
    
    return 1;
}

sub non_header_line {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;
    $line !~ m/^<</ or return $self->failure("Header line");
    return $line;
}

sub layout_section {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;
    $line eq '<<Plate Layout>>'
      or return $self->failure("Wrong plate layout section header");

    while ( $self->layout_sub_section() ) { }
    return 1;
}

sub layout_sub_section {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;
    $line =~ m/^LENGTH=/
      or return $self->failure("Wrong plate layout sub section header");

    my $row;
    my $col;
    my $ct;

    while ( $line = $self->layout_line() ) {

        if ( $line =~ m/^RUN_DYE(\d)=(.*)$/ ) {
            $self->get_data->{dyes}->[ $1 - 1 ] = $2 if $2;
        }
        elsif ( $line =~ m/^POSROW=(.*)$/ ) {
            $row = ord($1) - ord('A');
        }
        elsif ( $line =~ m/^POSCOL=(.*)$/ ) {
            $col = $1 - 1;
        }
        elsif ( $line =~ m/^CT0=(.*)$/ ) {
            my $tmp = $1;
            if(Util::DataValidityChecker::validate($tmp,T_REAL,10,1)) {            
                $ct = $tmp;
            }
        }
    }

    if ( defined($row) && defined($col) && defined($ct) ) {

        $self->{data}->{_cts_per_well}->{ $row . "-" . $col } = $ct;
    }

    return 1;
}

sub layout_line {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;
    $line !~ m/^LENGTH=/ or return $self->failure("sub section start line");
    $line !~ m/^<</      or return $self->failure("end of layout section");

    return $line;
}

sub data_section {
    my ($self) = @_;

    $self->read_token() or return;
    my $line = $self->get_token;
    $line eq '<<Kinetic Data>>'
      or return $self->failure("Wrong data section header");

    $self->data_index() or return $self->failure("Missing data index values");
    $self->data_date()  or return $self->failure("Missing start date value");
    $self->data_date()  or return $self->failure("Missing end date value");
    $self->data_fluo_times()
      or return $self->failure(
        "Missing time values associated to fluorescence readings");
    for ( my $i = 1 ; $i <= 384 ; $i++ ) {    #(96 well * 4 dyes)
        $self->data_fluos()
          or return $self->failure("Missing fluorescence readings part $i");
    }
    $self->data_temp_times()
      or return $self->failure(
        "Missing time values associated to temperature readings");
    $self->data_temps()
      or return $self->failure("Missing temperature readings");

    return 1;
}

sub data_index {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;
    if ( $line =~ m/^Idx\t(\d+)\t(\d+)\t(-?\d+)\t(-?\d+)\t-1$/ ) {
        my $data = $self->get_data;
        $data->{cycle_first_index} = $1;
        $data->{cycle_last_index}  = $2;
        if ( $3 >= 0 and $4 >= 0 ) {
            $data->{melting_first_index} = $3;
            $data->{melting_last_index}  = $4;
        }
        return 1;
    }
    return $self->failure("Incorrect data index line");
}

sub data_date {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;

    if ( $line =~ m/^(\w+)\t(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})$/ )
    {
        my $date = {
            year   => $2,
            month  => $3,
            day    => $4,
            hour   => $5,
            minute => $6,
            second => $7
        };
        my $data = $self->get_data;
        $self->get_data->{dates}->{$1} = $date;
        return $date;
    }
    return $self->failure("Incorrect date format");
}

sub data_fluo_times {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;

    if ( $line =~ s/^t\t// ) {
        my $values = [ split( m/\t/, $line ) ];
        $self->get_data->{readings}->{fluo_times} = $values;
        return $values;
    }
    return $self->failure("Incorrect time data format");
}

sub data_fluos {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;

    if ( $line =~ s/^(\d)\/(\d+)\t// ) {
        if ( $line =~ m/^[0\t]+$/ ) {    #who cares about a bunch of zeroes
            return 1;
        }
        else {
            my $values = [ split( m/\t/, $line ) ];
            my $dye = $1 - 1;
            my ( $row, $col ) = $self->well_pos($2) or return;

            $self->get_data->{readings}->{fluorescences}->[$row]->[$col]->[$dye]
              = $values;
            return $values;
        }
    }
    return $self->failure("Incorrect data format");
}

#The well numbers are from 1 to 96 by column (A1:1, B1:2, ..., A2:9, B2:10, ..., H12:96)
#returning 0-based row and column
sub well_pos {
    my ( $self, $n ) = @_;
    if ( !defined($n) or $n < 1 or $n > 96 ) {
        return $self->failure("Well number out of bound");
    }
    my $col = int( ( $n - 1 ) / 8 );    #gives column number from 0 to 11
    my $row = $n - 1 - ( 8 * $col );    #gives row number from 0 to 7
    return ( $row, $col );

}

sub data_temp_times {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;

    if ( $line =~ s/^x\t// ) {
        my $values = [ split( m/\t/, $line ) ];
        $self->get_data->{readings}->{temp_times} = $values;
        return $values;
    }
    return $self->failure("Incorrect time data format");
}

sub data_temps {
    my ($self) = @_;
    $self->read_token() or return;
    my $line = $self->get_token;

    if ( $line =~ s/^y\t// ) {
        my $values = [ split( m/\t/, $line ) ];
        $self->get_data->{readings}->{temperatures} = $values;
        return $values;
    }
    return $self->failure("Incorrect time data format");
}
1;
