package Util::Parser::IDTOligoSpecParser;
use strict;
use warnings;

use Spreadsheet::ParseExcel;

use Util::ConstantHash;

use Util::Class::Constr 'initialization';
use Util::Class::Props (
    {
        name => 'data'
    },
    {
        name       => 'idt_spec_path',             # path to IDT excel spec sheet
        validation => \&idt_spec_path_validation
    },
    {
        name => 'idt_filetype',
        default => sub { 1 },
    },
    {
        name => 'spec_sheet',                      # Spreadsheet::ParseExcel::Workbook::Worksheet
    },
);

sub load_from_excel {
    my ($self, $xls_path) = @_;
    my $workbook = Spreadsheet::ParseExcel::Workbook->Parse ($xls_path);
    my $sheet = $workbook->worksheet (0);
    return $sheet;
}

sub idt_spec_path_validation {
    my ($self, $xls_path) = @_;

    #     print STDERR "path=$xls_path" . "\n";
    #     if(-s $xls_path){
    #         print STDERR "file exist\n";
    #     }
    if (-s $xls_path and $xls_path =~ /\.xls$/i) {
        my $sheet = $self->load_from_excel ($xls_path);
        $self->spec_sheet ($sheet);
        $_ = $xls_path;
        return 1;
    }
    return 0;
}

sub initialization {
    my ($self, $xls_path) = @_;
    if (defined ($xls_path)) {
        $self->idt_spec_path ($xls_path);
    }
}

sub parse {
    my ($self, $xls_path) = @_;

    if (defined ($xls_path)) {
        $self->idt_spec_path ($xls_path);
        $self->parse_content ();
    }

    my $data = $self->data ();
    if (!defined ($data)) {
        $self->parse_content ();
    }

    return $self->data ();
}

sub parse_content
{
    my $self = shift;
    my @args = @_;

    eval sprintf ('$self->_parse_content_%d (@args);', $self->get_idt_filetype);
    die "Parse error: $@" if $@;
}

sub _parse_content_1
{
    my ($self) = @_;

    # validate file content, if ok, parse file
    if (!$self->is_valid_content_1 ()) {
        die ("Util::Parser::IDTOligoSpecParser::parse_content) -> The spec sheet content is not as usual. Please check file content and update method is_valid_content accordingly.");
    }

    my $idt_barcode = $self->spec_sheet ()->{Cells}[2][8]->{Val};
    my $plate_title = $self->spec_sheet ()->{Cells}[1][5]->{Val};

    my $data =
      {
        'title'     => $plate_title,
        'barcode'   => $idt_barcode,
        'well_data' => $self->parse_data_section_1,
      };
    tie %$data, 'Util::ConstantHash', $data;

    $self->data ([$data]);
}

sub parse_data_section_1 {
    my ($self) = @_;

    my $line_index = 9;
    my $data       = [];

    while ($self->line_has_well_info ($line_index))
    {
        my $wh =
          {
            reference => $self->spec_sheet ()->{Cells}[$line_index][0]->{Val},
            name      => $self->spec_sheet ()->{Cells}[$line_index][1]->{Val},
            pos       => $self->spec_sheet ()->{Cells}[$line_index][2]->{Val},
            sequence => uc $self->spec_sheet ()->{Cells}[$line_index][3]->{Val},
            qty_nM => $self->spec_sheet ()->{Cells}[$line_index][12]->{Val},
          };

        $wh->{sequence} =~ s/\s//g;
        tie %$wh, 'Util::ConstantHash', $wh;
        push @$data, $wh;
        $line_index++;
    }

    return $data;
}

sub is_valid_content_1 {
    my ($self) = @_;
    if ($self->spec_sheet ()->{Cells}[8][0]->{Val} eq "Ref #"
        and $self->spec_sheet ()->{Cells}[8][1]->{Val} eq "Name"
        and $self->spec_sheet ()->{Cells}[8][2]->{Val} eq "Pos") {
        return 1;
    }

    return 0;
}

sub _parse_content_2
{
    my $self = shift;

    die "Parser indicates invalid file content"
      unless $self->is_valid_content_2;

    my $plate_data = [];
    my $current_plate;
    my $r = 1;
    my $ph;

    while (1)
    {
        my $title = $self->getCell ($r, 0);
        my $barcode = $self->getCell ($r, 2) or last;

        if (not defined $current_plate or $current_plate ne $barcode)
        {
            $ph = {};
            tie %$ph, 'Util::ConstantHash',
              {
                title     => $title,
                barcode   => $barcode,
                well_data => [],
              };

            push @$plate_data, $ph;
            $current_plate = $barcode;
        }

        die "Title changed with same plate barcode at line $r"
          if $title ne $ph->{title};

        my $seq = uc $self->getCell ($r, 7);
        $seq =~ s/\s//g;

        my $wh = {};
        tie %$wh, 'Util::ConstantHash',
          {
            reference => $self->getCell ($r, 4),
            name      => $self->getCell ($r, 6),
            pos       => $self->getCell ($r, 5),
            sequence => $seq,
            qty_nM => $self->getCell ($r, 12),
          };
        push @{ $ph->{well_data} }, $wh;
        ++$r;
    }

    $self->data ($plate_data);
}

sub is_valid_content_2
{
    my $self = shift;
    return
      (
        $self->getCell   (0, 0) eq 'Plate Name'     and
          $self->getCell (0, 1) eq 'Payment Method' and
          $self->getCell (0, 2) eq 'Plate Barcode'  and
          $self->getCell (0, 3) eq 'Sales Order #'  and
          $self->getCell (0, 4) eq 'Reference #'    and
          $self->getCell (0, 5) eq 'Well Position'  and
          $self->getCell (0, 6) eq 'Sequence Name'
      );
}

sub getCell
{
    my ($self, $r, $c) = @_;
    #printf "%d;%d\t%s\n", $r, $c, $self->get_spec_sheet->{Cells}[$r][$c]->{Val};
    return $self->get_spec_sheet->{Cells}[$r][$c]->{Val};
}

sub line_has_well_info {
    my ($self, $line_index) = @_;
    if (defined ($self->spec_sheet ()->{Cells}[$line_index][0]->{Val})
        and defined ($self->spec_sheet ()->{Cells}[$line_index][1]->{Val})
        and defined ($self->spec_sheet ()->{Cells}[$line_index][2]->{Val})) {
        return 1;
    }
    return 0;
}

1;
