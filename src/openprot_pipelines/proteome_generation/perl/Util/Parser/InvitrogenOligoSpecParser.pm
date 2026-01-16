package Util::Parser::InvitrogenOligoSpecParser;

use strict;
use warnings;

use Text::Trim;
use Spreadsheet::Read;

use Util::Class::Constr;
use Util::Class::Props
  (
    { name => 'plate_barcode', },
    { name => 'plate_title', },
    { name => 'well_h', },

    {
        name       => '_col_pos',
        default    => sub { 'E' },
        validation => sub { die "private" },
    },
    {
        name       => '_col_oli',
        default    => sub { 'L' },
        validation => sub { die "private" },
    },
    {
        name       => '_col_ref',
        default    => sub { 'C' },
        validation => sub { die "private" },
    },
    {
        name       => '_col_plate_barcode',
        default    => sub { 'B' },
        validation => sub { die "private" },
    },
    {
        name       => '_col_plate_title',
        default    => sub { 'D' },
        validation => sub { die "private" },
    },
  );

sub clear
{
    my $self = shift;
    $self->plate_barcode ('');
    $self->plate_title   ('');
    $self->well_h        ({});
}

sub parse
{
    my ($self, $filename) = @_;

    die "Cannot read '$filename': $!" unless -r $filename;

    $self->clear;

    my $sheet = Spreadsheet::Read::ReadData ($filename)->[1]
      or die "Error in reading excel file '$filename'";

    for (my $row = 2 ; $row <= $sheet->{maxrow} ; ++$row)
    {
        my $oligo = $self->_read_cell ($sheet, $row, $self->get__col_oli);

        unless ($oligo)
        {
            print STDERR "WARNING: unamed oligo at row '$row' in '$filename'\n"
              if uc $self->_read_cell ($sheet, $row, $self->get__col_ref) ne 'EMPTY WELL';
            next;
        }

        my $pos = uc $self->_read_cell ($sheet, $row, $self->get__col_pos);
        die "multiple content at position '$pos'" if exists $self->get_well_h->{$pos};

        $self->get_well_h->{$pos} =
          {
            oligo => $oligo,
            reference => $self->_read_cell ($sheet, $row, $self->get__col_ref),
          };

        my $cell = uc $self->_read_cell ($sheet, $row, $self->get__col_plate_barcode);
        if ($cell)
        {
            die "multiple plate barcode in '$filename'"
              if $self->get_plate_barcode and $self->get_plate_barcode ne $cell;
            $self->plate_barcode ($cell);
        }

        $cell = $self->_read_cell ($sheet, $row, $self->get__col_plate_title);
        $self->plate_title ($cell) if $cell;
    }
}

sub _read_cell
{
    my ($self, $sheet, $xrow, $xcol) = @_;
    my $cell = $sheet->{ $xcol . $xrow };
    return defined $cell ? Text::Trim::trim ($cell) : '';
}

1;

