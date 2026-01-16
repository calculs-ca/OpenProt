package Util::Parser::AbiDissocCsvParser;

use strict;
use warnings;
use Statistics::LineFit;

use base 'Util::Parser::Parser';
use Util::Class::Props (
    {name => 'data'},
    {name => 'dyeids'},
);

sub initialization {
    my ($self) = @_;
    $self->SUPER::initialization();
    $self->token_separator('\r?\n');
    $self->token_name('line');
}

sub content {
    my ($self) = @_;
    
    my $data = {};
    $data->{dyes} = [];
    $self->data($data);
    $self->dyeids({});
    
    if($self->format1_section()) {
        while($self->format1_section()) {}
    }
    elsif($self->format2_temperatures_section) {
        $self->format2_fluorescences_section or return $self->failure("Missing fluoresence readings");
        $self->format2_derivatives_section or return $self->failure("Missing derivatives");
    }
    else {
         return $self->failure("Unexpected file content")
    }
    
    #make sure we are at the EOF
    $self->read_token() and return $self->failure("Unexpected file content");
    
    $self->rearrange_data() or return $self->failure("Unexpected file content");
    
    return $data;
}

sub format1_section {
    my ($self) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    if($line =~ m/^Detector = (.*),Reporter = (.*)$/) {
        my $dye = $2;
        my $dyeid = $self->get_dyeids->{$dye};
        if(!defined($dyeid)) {
            my $dyes = $self->get_data->{dyes};
            push(@{$dyes},$dye);
            $dyeid = $self->get_dyeids->{$dye} = $#{$dyes};
        }
        $self->format1_temperatures_section($dyeid) or return $self->failure("Malformed temperatures section");
        $self->format1_fluorescences_section($dyeid) or return $self->failure("Malformed fluorescences section");
        $self->format1_derivatives_section($dyeid) or return $self->failure("Malformed derivatives section");
    }
    else {
        return $self->failure("Missing section header");
    }
    return 1;
}

sub format1_temperatures_section {
    my ($self, $dyeid) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    $line eq "Well, Temperatures (Reading 1...N)" or return $self->failure("Missing temperature section header");
    
    $self->format1_readings('temperatures',$dyeid) or return $self->failure("Missing temperature readings");
    while($self->format1_readings('temperatures',$dyeid)) {}

    return 1;
}

sub format2_temperatures_section {
    my ($self) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    $line =~ m/^Well,Detector,Reporter Dye,Temperatures \(Reading 1\.\.\.\d+\)$/
        or return $self->failure("Missing temperature section header");
    
    $self->format2_readings('temperatures') or return $self->failure("Missing temperature readings");
    while($self->format2_readings('temperatures')) {}

    return 1;
}

sub format1_fluorescences_section {
    my ($self, $dyeid) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    
    $line eq "Well, Raw Data (Reading 1...N)" or return $self->failure("Missing fluorescence section header");
    
    $self->format1_readings('fluorescences',$dyeid) or return $self->failure("Missing fluorescences readings");
    while($self->format1_readings('fluorescences',$dyeid)) {}

    return 1;
}

sub format2_fluorescences_section {
    my ($self) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    $line =~ m/^Well,Detector,Reporter Dye,Raw Data \(Reading 1\.\.\.\d+\)$/
        or return $self->failure("Missing fluorescence section header");
    
    $self->format2_readings('fluorescences') or return $self->failure("Missing fluorescence readings");
    while($self->format2_readings('fluorescences')) {}

    return 1;
}

sub format1_derivatives_section {
    my ($self, $dyeid) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    $line eq "Well, Derivative Data (Reading 1...N)" or return $self->failure("Missing derivative section header");
    
    $self->format1_readings('derivatives',$dyeid) or return $self->failure("Missing derivative readings");
    while($self->format1_readings('derivatives',$dyeid)) {}

    return 1;
}

sub format2_derivatives_section {
    my ($self) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    $line =~ m/Well,Detector,Reporter Dye,Derivative Data \(Reading 1\.\.\.\d+\)/
        or return $self->failure("Missing derivative section header");
    
    $self->format2_readings('derivatives') or return $self->failure("Missing derivative readings");
    while($self->format2_readings('derivatives')) {}

    return 1;
}

sub format1_readings {
    my ($self, $type, $dyeid) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    
    return 1 if length($line) == 0;
    
    $line =~ m/^[\d\.,-]+$/ or return $self->failure("Unexpected character in $type readings");
    my @values = split(m/,/,$line);
    my $well_no = shift(@values);
    my ($row,$col) = $self->well_pos($well_no);
    $self->get_data->{readings}->{$type}->[$row]->[$col]->[$dyeid] = \@values;
}

sub format2_readings {
    my ($self, $type) = @_;
    
    $self->read_token() or return;
    my $line = $self->get_token;
    
    return 1 if length($line) == 0;
    
    $line =~ m/^\d+,[^,]+,[^,]+,[\d\.,-]+$/ or return $self->failure("Unexpected character in $type readings");
    my ($well_no,$detector,$dye,@values) = split(m/,/,$line);
    
    my $dyeid = $self->get_dyeids->{$dye};
    if(!defined($dyeid)) {
        my $dyes = $self->get_data->{dyes};
        push(@{$dyes},$dye);
        $dyeid = $self->get_dyeids->{$dye} = $#{$dyes};
    }
    
    my ($row,$col) = $self->well_pos($well_no);
    $self->get_data->{readings}->{$type}->[$row]->[$col]->[$dyeid] = \@values;
}



#returns $row,$col as 0-based row and column number
sub well_pos {
    my ($self, $w) = @_;
    $w-=1;
    my $row = int($w / 12);
    my $col = $w - $row * 12;
    return ($row,$col);
}

sub rearrange_data {
    my ($self) = @_;
    my $data = $self->get_data;

    #   dissociations
    #       row
    #       col
    #       fluorescences
    #       temperatures
    #       dye
    
    my $melting_temps = $self->temperatures_using_line_fit($data) or return;

    for(my $dyeid = 0; $dyeid < @{$data->{dyes}}; $dyeid++) {
        for(my $row = 0; $row < 8; $row++) {
            for(my $col = 0; $col < 12; $col++) {
                
                my $fluorescences = $data->{readings}->{fluorescences}->[$row]->[$col]->[$dyeid];
                next unless $fluorescences;
                push(@{$data->{dissociations}},{
                        row => $row,
                        col => $col,
                        fluorescences => $fluorescences,
                        dye => $data->{dyes}->[$dyeid],
                        temperatures => $melting_temps
                });
            }
        }
    }
    return 1;
}

sub temperatures_using_line_fit {
    my ($self, $data) = @_;
    
    my @new_temps;

    #Make sure that all temperatures values are identical
    my $orig_temps;
    my $check_string;
    my $temp_readings = $data->{readings}->{temperatures};
    foreach my $r_temp_readings (@$temp_readings) { #rows
        foreach my $rc_temp_readings (@$r_temp_readings) { #cols
            foreach my $rcd_temp_readings (@$rc_temp_readings) { #dyes
                if(!defined($check_string)) {
                    $orig_temps = $rcd_temp_readings;
                    $check_string = join('--',@$rcd_temp_readings);
                }
                elsif($check_string ne join('--',@$rcd_temp_readings)) {
                    return $self->failure("Dissociation temperatures are not all identical");
                }
            }
        }
    }
    
    #linear fit the temperature
    my $line_fit = Statistics::LineFit->new();
    $line_fit->setData([0..$#{$orig_temps}], $orig_temps)
        or return $self->failure("Bad melting curve");
    my ($intercept, $slope) = $line_fit->coefficients();

    #Calculate a temperature based on the fit
    for(my $i = 0; $i < @$orig_temps; $i++) {
        push(@new_temps,$i*$slope+$intercept);
    }
    
    return \@new_temps;
}

1;
