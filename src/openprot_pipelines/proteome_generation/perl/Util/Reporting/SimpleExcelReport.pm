
package Util::Reporting::SimpleExcelReport;

use strict;
use Spreadsheet::WriteExcel;
use Util::Class::Constr 'pre_process', 'initialization';
use Util::Class::Props (
    {name => 'workbook'},
    {name => 'currentSheet'}, 
    {name => 'pageWidth'},
    {name => 'currentRow'},
    {name => '_memFileHandle'},
    {name => '_lastTableHeader'}
);

sub pre_process {
    my ($self, @args) = @_;

    my $workbook;
    my $memWorksheet;

    if(@args == 1) {
        my $fileName = $args[0];
        $workbook = Spreadsheet::WriteExcel->new($fileName);
        if (!defined($workbook)) {
            die "could not create spreadsheet $fileName";
        }
    }
    else {
        my $fh;
        open($fh, '>', \$memWorksheet);
        $workbook = Spreadsheet::WriteExcel->new($fh);
    }
    
    my $sheet = $workbook->add_worksheet("Sheet1");

    return (
        workbook     => $workbook,    
        currentSheet => $sheet,
        _memFileHandle => \$memWorksheet
    );
}

sub initialization {
    my ($self) = @_;

    $self->pageWidth(80);
    $self->currentRow(0);
}

sub close {
    my ($self) = @_;

    $self->workbook()->close();
}

sub getBinString {
    my ($self) = @_;

    $self->close();    
    my $v = $self->_memFileHandle();

    return ${$v};
}

sub rowInc {
    my ($self) = @_;

    my $i = $self->currentRow();
    $self->currentRow($i + 1);
    return $i;
}

sub writeTitle {
    my ($self, $title) = @_;

    my $sheet = $self->currentSheet();
    my $i     = $self->rowInc();

    $sheet->merge_range($i, 0, $i, 5, $title, $self->createH1Format());
    
    $sheet->set_row($i, 40);    
}

sub writeSectionTitle {
    my ($self, $title) = @_;

    my $sheet = $self->currentSheet();
    my $i     = $self->rowInc();

    $sheet->merge_range($i, 0, $i, 5, $title, $self->createTableHeaderFormat());
    
    #$sheet->set_row($i, 40);    
}

sub createH1Format {
    my ($self) = @_;

    my $format = $self->workbook()->add_format();
    $format->set_bold();
    $format->set_size(15);
    $format->set_color('blue');
    $format->set_align('center');
    $format->set_align('vcenter');

    return $format;
}

sub createTableHeaderFormat {
    my ($self) = @_;

    my $format = $self->workbook()->add_format();
    $format->set_align('center');
    $format->set_align('vcenter');
    $format->set_color('gray');
    $format->set_size(7);
    $format->set_text_wrap();

    return $format;
}

sub createRowsFormat {
    my ($self) = @_;

    my $format = $self->workbook()->add_format();
    $format->set_size(7);

    return $format;
}

sub writeTableHeadersWithSizes {
    my ($self, $headers) = @_;

    my $titles = [];
    my $sizes = [];

    for(my $i = 0; $i < @$headers; $i++) {
        if($i % 2 == 0) {
            push(@$titles, $headers->[$i]);
        }
        else {
            push(@$sizes, $headers->[$i]);
        }
    }

    $self->setWidthOfColumnsByPixelSize($sizes);
    $self->writeTableHeaders($titles);
}

sub writeTableHeaders {
    my ($self, $headers) = @_;

    if(!defined($headers)) {
        $headers = $self->_lastTableHeader();
    }
    else {
        $self->_lastTableHeader($headers);
    }

    my $format = $self->createTableHeaderFormat();

    my $sheet = $self->currentSheet();
    my $i     = $self->currentRow();
    my $j     = 0;

    for my $h (@$headers) {

        $sheet->set_row($i, 25);
        $sheet->write($i, $j, $headers->[$j], $format);
        $j++;
    }

    $self->rowInc();
}

sub writeRow {
    my ($self, $row) = @_;

    $self->writeRows([$row]);
}

sub writeRows {
    my ($self, $rows) = @_;

    my $sheet = $self->currentSheet();
    my $format = $self->createRowsFormat();

    for (my $i = 0; $i < @$rows; $i++) {

        my $cells = $rows->[$i];

        my $rowPos = $self->rowInc();
        
        $sheet->set_row($rowPos, 15, $format);
        
        for (my $j = 0; $j < @$cells; $j++) {

            $sheet->write($rowPos, $j, $cells->[$j]);
        }        
    }
}

sub setWidthOfColumnsByWeightsOfPageWidth {
    my ($self, $weights) = @_;

    my $pw            = $self->pageWidth();
    my @pixelSizeList = ();

    for my $w (@$weights) {
        push(@pixelSizeList, int($w * $pw));
    }

    $self->setWidthOfColumnsByPixelSize(\@pixelSizeList);
}

sub setWidthOfColumnsByPixelSize {
    my ($self, $sizes) = @_;

    my $sheet = $self->currentSheet();

    my $i = 0;
    for my $pixS (@$sizes) {

        $sheet->set_column($i, $i, $pixS);
        $i++;
    }
}

1;
