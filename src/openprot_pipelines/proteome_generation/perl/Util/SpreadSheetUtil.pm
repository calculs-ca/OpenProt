## David Brunelle 2005

=head1 NAME

Util::SpreadSheetUtil

=head1 DESCRIPTION

This module create various excel file using constant formats and variable data

=head1 IMPORTANT

You should always call the closeFile command to reduce problems(like circular reference) when finished working with the file. The file need not to be opened to get its binary content. In fact, it is better if it's closed.

When calling writeIDTFormat. The hash ref passes should contains the following keys

date : yyyy-mm-dd format
scale : can be 25,100,250 or 1000
purification : can be 'std' , 'page', 'hplc' or 'na'
plate: can be 'deep', 'bottom' or 'other'    
plate_other : can be anything, used if plate eq 'other'
scheme : can be 'row','col' or 'mixed'       
shipping : can be 'wet' or 'dry'   
perwell :  0 for Full Yield, > 0 for other
remainder : can be 'plates' or 'tubes'
concentration : must be a positive float
final_volume : must be a positive float
first_name : must be a string
last_name : must be a string
email : must be a value email address
company : must be a string
department ; must be a string
address : must be a string
city : must be a string
province : must be a string
contry : must be a string
investigator : must be a string
ext : must be a string
phone : must be a string
fax : must be a string

=cut

package Util::SpreadSheetUtil;

use Spreadsheet::WriteExcel;
use Error qw(:try);
use strict;
use warnings;

use constant DATA_START_ROW         => 59;
use constant DATA_TUBE_START_ROW    => 31;
use constant MICROPLATE_WIDTH       => 12;
use constant MICROPLATE_HEIGHT      => 8;
use constant LIGHT_GRAY_CLR         => 55;
use constant DARK_BLUE_CLR          => 56;

##DOC

=head2 new

DESC Constructor. Create the default object for this package at the same time
ARGS filePath, string, the location of the temp file.
ARGS type: string, the type of workbook we are doing. Decide which format we use.
RETV Util::SpreadSheetUtil, a reference to itself

=cut

sub new{
    my ($class,$filePath,$type) = @_;
    my $self = {};
    $self = bless($self, $class);
    
    my $workbook = new Spreadsheet::WriteExcel($filePath);
    $self->setWorkbook($workbook);
    $self->setFilePath($filePath); # for retrieval when we'll want its content
        
    $self->addWorkSheet;
    $self->formatWorkbook($type);
    $workbook->set_custom_color(LIGHT_GRAY_CLR(),200,200,200);    
    $workbook->set_custom_color(DARK_BLUE_CLR(),0,000,150);    
    
    return $self;   
}
 
##DOC

=head2 setWorkbook

DESC set the workbook object to this object
ARGS values: workbook Object, the workbook to link to the object

=cut

sub setWorkbook{
    my ($self,$value) = @_;
    $self->{_workbook} = $value;   
}

##DOC

=head2 getWorkbook

DESC return the workbook object
ARGS workBook Object, 

=cut

sub getWorkbook{
    my $self = shift;
    return $self->{_workbook};
}

##DOC

=head2 setFilePath

DESC set the file location of the file.
ARGS value, string, the file path to set

=cut

sub setFilePath{
    my ($self,$value) = @_;
    $self->{_file_path} = $value;   
}

##DOC

=head2 getFilePath

DESC return the file locatio of the file
RETV string, the file location

=cut

sub getFilePath{
    my $self = shift;
    return $self->{_file_path};
}

##DOC

=head2 addWorkSheet

DESC Add a worksheet object to the workbook
ARGS type: string, the type of workbook we are doing. Decide which format we use.

=cut

sub addWorkSheet{
    my $self = shift;
    my $workbook = $self->getWorkbook;
    
    $workbook->add_worksheet();
    
}

##DOC

=head2 addFormat

DESC Add a format object to the list of available format
ARGS format: format object, the format object to include

=cut

sub addFormat{
    my ($self,$format,$name) = @_;
    
    $self->{'_format_' . $name} = $format;   
    
}

##DOC

=head2 getFormat

DESC return the format that corespond to a specific name
RETV format Object

=cut

sub getFormat{
    my ($self,$name) = @_;
    
    return $self->{'_format_' . $name};   
}

##DOC

=head2 formatWorkbook

DESC Add format objects to the workbook and format some cells depending ot the type
ARGS type: string, the type of workbook we are doing. Decide which format we use.

=cut

sub formatWorkbook{
    my ($self,$type) = @_;
    
    $type = 'IDT' unless $type;
    
    my $wBook = $self->getWorkbook;
    my $wSheet = $wBook->sheets(0);

    if ($type eq 'rogues_plate'){
        my $centerBorder = $wBook->add_format(left    => 1,
                                              right   => 1,
                                              size    => 8);
        my $topBorder    = $wBook->add_format(left    => 1,
                                              right   => 1,
                                              top     => 1,
                                              size    => 8);
        my $bottomBorder = $wBook->add_format(left    => 1,
                                              right   => 1,
                                              bottom  => 1,    
                                              size    => 8);
        my $centerGrayBorder = $wBook->add_format(left     => 1,
                                                  right    => 1,
                                                  size     => 8,
                                                  bg_color => LIGHT_GRAY_CLR());
        my $topGrayBorder    = $wBook->add_format(left     => 1,
                                                  right    => 1,
                                                  top      => 1,
                                                  size     => 8,
                                                  bg_color => LIGHT_GRAY_CLR());
        my $bottomGrayBorder = $wBook->add_format(left     => 1,
                                                  right    => 1,
                                                  bottom   => 1,    
                                                  size     => 8,
                                                  bg_color => LIGHT_GRAY_CLR());    
            
        $self->addFormat($centerBorder,'center_border');
        $self->addFormat($topBorder,'top_border');
        $self->addFormat($bottomBorder,'bottom_border');
        $self->addFormat($centerGrayBorder,'center_border_gray');
        $self->addFormat($topGrayBorder,'top_border_gray');
        $self->addFormat($bottomGrayBorder,'bottom_border_gray');        
        
        for (my $row = 0; $row < MICROPLATE_HEIGHT(); $row++){
            for (my $col = 0; $col < MICROPLATE_WIDTH(); $col++){
                $wSheet->set_column($col,$col,9);
                unless ($row % 2 == 1){
                    $wSheet->write(($row*3),$col,'',$topBorder) ;
                    $wSheet->write(($row*3)+1,$col,'',$centerBorder) ;
                    $wSheet->write(($row*3)+2,$col,'',$bottomBorder);
                }
                else{
                    $wSheet->write(($row*3),$col,'',$topGrayBorder);
                    $wSheet->write(($row*3)+1,$col,'',$centerGrayBorder) ;
                    $wSheet->write(($row*3)+2,$col,'',$bottomGrayBorder) ;
                }
            }
        }
    }
    elsif ($type eq 'IDT'){
        my $redBold   = $wBook->add_format(size      =>    12,
                                           bold      =>    1,
                                           color     =>    'red',
                                           underline =>    1);
                                           
        my $hugeTitle = $wBook->add_format(size      =>    16,
                                           bold      =>    1,
                                           bg_color  =>    LIGHT_GRAY_CLR(),
                                           valign    =>    'vcenter',
                                           align     =>    'center');
        
        my $bigTitle = $wBook->add_format( size      =>    14,
                                           border    =>    1,
                                           bold      =>    1,
                                           bg_color  =>    LIGHT_GRAY_CLR(),
                                           valign    =>    'vcenter',
                                           align     =>    'center');
        my $bigTitleSequence = $wBook->add_format( size      =>    14,
                                                   border    =>    1,
                                                   bold      =>    1,
                                                   bg_color  =>    LIGHT_GRAY_CLR(),
                                                   valign    =>    'vcenter',
                                                   align     =>    'center');
        
        
        my $normalTitle = $wBook->add_format( size      =>    12,
                                              bold      =>    1,
                                              bg_color  =>    LIGHT_GRAY_CLR(),
                                              valign    =>    'vcenter',
                                              align     =>    'center');
        
        my $smallTitle = $wBook->add_format(size      =>    11,
                                            bold      =>    1,
                                            bg_color  =>    LIGHT_GRAY_CLR(),
                                            valign    =>    'vcenter',
                                            align     =>    'center');
        
        my $mergeBold = $wBook->add_format(size     => 10,
                                           align    => 'center',
                                           bold     => 1); 
        
        my $grayBold = $wBook->add_format(size     => 11,
                                          bold     => 1,
                                          bg_color => LIGHT_GRAY_CLR());
        my $bold = $wBook->add_format(size     => 10,
                                      bold     => 1);
        
        my $rightBold = $wBook->add_format(size     => 10,
                                            bold     => 1,
                                            align    => 'right');
        
        my $boldItalic = $wBook->add_format(size     => 10,
                                            bold     => 1,
                                            italic   => 1);
        
        my $normal =  $wBook->add_format(size    => 10,
                                        bold    => 0);   
        my $underline = $wBook->add_format(bottom    => 1);
        
        $self->addFormat($redBold,'red_bold');
        $self->addFormat($hugeTitle,'huge_title');
        $self->addFormat($bigTitle,'big_title');
        $self->addFormat($bigTitleSequence,'big_title_sequence');
        $self->addFormat($normalTitle,'normal_title');
        $self->addFormat($smallTitle,'small_title');
        $self->addFormat($mergeBold,'merge_bold');
        $self->addFormat($grayBold,'gray_bold');
        $self->addFormat($bold,'bold');
        $self->addFormat($rightBold,'right_bold');
        $self->addFormat($boldItalic,'bold_italic');
        $self->addFormat($normal,'normal');
        $self->addFormat($underline,'underline');
        
        $self->_formatRowsHeightAndColWidthForIDT;
    }
    elsif ($type eq 'IDTTube'){
        my $small       = $wBook->add_format(size     => 9,
                                             left     => 1,
                                             right    => 1,
                                             top      => 1,
                                             bottom   => 1);
                                             
        my $smallNotice = $wBook->add_format(size     => 9,
                                             align    => 'center',
                                             bg_color => DARK_BLUE_CLR());
        my $smallBoldNotice = $wBook->add_format(size     => 9,
                                                 bold     => 1,
                                                 align    => 'center',
                                                 bg_color => DARK_BLUE_CLR());
        my $grayNoLine      = $wBook->add_format(size     => 10,
                                                 bold     => 1,
                                                 bg_color => LIGHT_GRAY_CLR());
        my $grayCentered    = $wBook->add_format(size     => 10,
                                                 bold     => 1,
                                                 align    => 'center',
                                                 bg_color => LIGHT_GRAY_CLR());                                                 
        my $grayUnderline   = $wBook->add_format(size     => 10,
                                                 right    => 1,
                                                 bg_color => LIGHT_GRAY_CLR(),
                                                 top      => 1,
                                                 left     => 1,
                                                 right    => 1,
                                                 bottom   => 1);
        my $bigGrayBold     = $wBook->add_format(size     => 11,
                                                 bg_color => LIGHT_GRAY_CLR());
        my $bold            = $wBook->add_format(size     => 10,
                                                 bold     => 1);
        my $title           = $wBook->add_format(size     => 16,
                                                 bg_color => DARK_BLUE_CLR(),
                                                 align    => 'center',
                                                 color    => 'white');
        $self->addFormat($small,'small');                                 
        $self->addFormat($smallNotice,'small_notice');
        $self->addFormat($smallBoldNotice,'small_bold_notice');
        $self->addFormat($grayNoLine,'gray_no_line');
        $self->addFormat($grayUnderline,'gray_underline');
        $self->addFormat($grayCentered,'gray_centered');
        $self->addFormat($bigGrayBold,'big_gray_bold');
        $self->addFormat($bold,'bold');
        $self->addFormat($title,'title');
        $self->_formatRowsHeightAndColWidthForIDTTube;                      
    }
       
}

##DOC

=head2 _formatRowsHeightAndColWidthForIDT

DESC format the rows and columns for IDT order forms

=cut

sub _formatRowsHeightAndColWidthForIDT{
    my ($self) = @_;
    
    my $wSheet = $self->getWorkbook->sheets(0);
    
    $wSheet->set_row(0,21);
    $wSheet->set_row(1,16);
    $wSheet->set_row(2,16);
    $wSheet->set_row(3,14);
    $wSheet->set_row(4,14);
    $wSheet->set_row(5,14);
    $wSheet->set_row(6,14);
    $wSheet->set_row(7,14);
    $wSheet->set_row(8,14);
    $wSheet->set_row(9,14);
    $wSheet->set_row(10,14);
    $wSheet->set_row(11,14);
    
    $wSheet->set_row(12,16);
    $wSheet->set_row(13,14);
    $wSheet->set_row(14,14);
    $wSheet->set_row(15,14);
    $wSheet->set_row(16,14);
    $wSheet->set_row(17,14);
    $wSheet->set_row(18,14);
    $wSheet->set_row(19,14);
    $wSheet->set_row(20,14);
    $wSheet->set_row(21,14);
    $wSheet->set_row(22,14);
    $wSheet->set_row(23,14);
    $wSheet->set_row(24,14);
    $wSheet->set_row(25,14);
    $wSheet->set_row(26,14);
    $wSheet->set_row(27,14);
    $wSheet->set_row(28,14);
    $wSheet->set_row(29,14);
    $wSheet->set_row(30,14);
    $wSheet->set_row(31,14);
    $wSheet->set_row(32,14);
    $wSheet->set_row(33,14);
    $wSheet->set_row(34,17);
    $wSheet->set_row(35,14);
    $wSheet->set_row(36,7,$self->getFormat('underline'));
    $wSheet->set_row(37,14);
    $wSheet->set_row(38,7,$self->getFormat('underline'));
    $wSheet->set_row(39,14);
    $wSheet->set_row(40,7,$self->getFormat('underline'));
    $wSheet->set_row(41,14);
    $wSheet->set_row(42,14);
    $wSheet->set_row(43,7,$self->getFormat('underline'));
    $wSheet->set_row(44,14);
    $wSheet->set_row(45,7,$self->getFormat('underline'));
    $wSheet->set_row(46,14);
    $wSheet->set_row(47,14);
    $wSheet->set_row(48,14);
    $wSheet->set_row(49,7,$self->getFormat('underline'));
    $wSheet->set_row(50,14);
    $wSheet->set_row(51,14);
    $wSheet->set_row(52,7,$self->getFormat('underline'));
    $wSheet->set_row(53,14);
    $wSheet->set_row(54,7,$self->getFormat('underline'));
    $wSheet->set_row(55,14);
    $wSheet->set_row(56,14);
    $wSheet->set_row(57,14);
    $wSheet->set_row(58,21);
    
    $wSheet->set_column(0,0,27);
    $wSheet->set_column(1,1,24);
    $wSheet->set_column(2,2,24);
    $wSheet->set_column(3,3,28);
    $wSheet->set_column(4,4,10);
}

sub _formatRowsHeightAndColWidthForIDTTube{
    my $self = shift;
    
    my $wSheet = $self->getWorkbook->sheets(0);
    
    $wSheet->set_row(0,81);
    $wSheet->set_row(1,15);
    $wSheet->set_row(2,15);
    $wSheet->set_row(3,15);
    $wSheet->set_row(4,15);
    $wSheet->set_row(5,15);
    $wSheet->set_row(6,15);
    $wSheet->set_row(7,15);
    $wSheet->set_row(8,15);
    $wSheet->set_row(9,15);
    $wSheet->set_row(10,15);
    $wSheet->set_row(11,15);    
    $wSheet->set_row(12,15);
    
    $wSheet->set_row(13,15);
    $wSheet->set_row(14,15);
    $wSheet->set_row(15,15);
    $wSheet->set_row(16,15);
    $wSheet->set_row(17,15);
    $wSheet->set_row(18,15);
    $wSheet->set_row(19,15);
    $wSheet->set_row(20,15);
    $wSheet->set_row(21,15);
    $wSheet->set_row(22,15);
    $wSheet->set_row(23,15);
    $wSheet->set_row(24,15);
    $wSheet->set_row(25,15);
    $wSheet->set_row(26,15);
    $wSheet->set_row(27,15);
    $wSheet->set_row(28,15);
    $wSheet->set_row(29,15);
    $wSheet->set_row(30,15);    
    
    $wSheet->set_column(0,0,30);
    $wSheet->set_column(1,1,50);
    $wSheet->set_column(2,2,15);
    $wSheet->set_column(3,3,20);
    $wSheet->set_column(4,4,16);    
}

##DOC

=head2 writeIDTFormat

DESC Write the whole IDT product order file.
ARGS oligoDesigns: List ref, a list of hash that contains information about oligos to order
ARGS values: hash ref, values given to the API when the call was made.

=cut

sub writeIDTFormat{
    my ($self,$oligoDesigns,$values,$offset) = @_;
    
    if ($oligoDesigns && @$oligoDesigns > 96){
           throw Error::Simple('Too Much Oligos ' . @$oligoDesigns);
    }
    
    my $wBook = $self->getWorkbook;
    
    $self->_writeHeaderSectionIDTFormat($values);
    $self->_writeDataSectionIDTFormat($oligoDesigns,$offset);
}

sub writeIDTTubeFormat{
    my ($self,$oligoDesigns,$values,$offset) = @_;
    
    #if ($oligoDesigns && @$oligoDesigns > 96){
    #       throw Error::Simple('Too Much Oligos ' . @$oligoDesigns);
    #}
    
    my $wBook = $self->getWorkbook;
    
    $self->_writeHeaderSectionIDTTubeFormat($values);
    $self->_writeDataSectionIDTTubeFormat($oligoDesigns,$offset,$values);
}

##DOC

=head2 _writeHeaderSectionIDTFormat

DESC Generate a product Order file from a tab delimited file (using jules's format)
ARGS values: hash ref, values given when the API call was performed

=cut

sub _writeHeaderSectionIDTFormat{
    my ($self,$values) = @_;
    
    my $wSheet = $self->getWorkbook->sheets(0);
    
    $wSheet->write(0,0, 'PLATE ORDER FORM');
    $wSheet->merge_range(0,0,0,4,undef,$self->getFormat('huge_title'));
    
    $wSheet->write(1,0, 'Date',$self->getFormat('normal'));
    $wSheet->write(1,1, $values->{date}, $self->getFormat('normal'));
    
    $wSheet->write(2,0, 'PERSONAL INFORMATION',$self->getFormat('gray_bold'));
    $wSheet->write(2,1, '',$self->getFormat('gray_bold'));
    $wSheet->write(2,2, '',$self->getFormat('gray_bold'));
    $wSheet->write(2,3, 'SHIPPING INFORMATION',$self->getFormat('gray_bold'));
    $wSheet->write(2,4, '',$self->getFormat('gray_bold'));

    $wSheet->write_string(3,0, 'First Name:',$self->getFormat('bold'));
    $wSheet->write_string(3,1, $values->{first_name},$self->getFormat('bold'));
    $wSheet->write_string(4,0, 'Last Name:',$self->getFormat('bold'));
    $wSheet->write_string(4,1, $values->{last_name},$self->getFormat('bold'));
    $wSheet->write_string(5,0, 'Email Address:',$self->getFormat('bold'));
    $wSheet->write_url(5,1, 'mailto:' . $values->{email},$self->getFormat('normal'));
    $wSheet->write_string(6,0, 'Customer #:',$self->getFormat('bold'));
    $wSheet->write_string(7,0, 'Principal Investigator:',$self->getFormat('bold'));
    $wSheet->write_string(7,1, $values->{investigator},$self->getFormat('bold'));
    $wSheet->write_string(8,0, 'Phone:',$self->getFormat('bold'));
    $wSheet->write_string(8,1, $values->{phone},$self->getFormat('bold'));
    $wSheet->write_string(9,0, 'Ext:',$self->getFormat('bold'));
    $wSheet->write_string(9,1, $values->{ext},$self->getFormat('bold'));
    $wSheet->write_string(10,0,'Fax:',$self->getFormat('bold'));
    $wSheet->write_string(10,1,$values->{fax},$self->getFormat('bold'));
    
    $wSheet->write(3,3, 'Company/Institution:',$self->getFormat('bold'));
    $wSheet->write(3,4, $values->{company},$self->getFormat('bold'));
    $wSheet->write(4,3, 'Street Address:',$self->getFormat('bold'));
    $wSheet->write(4,4, $values->{address},$self->getFormat('bold'));
    $wSheet->write(5,3, 'Department:',$self->getFormat('bold'));
    $wSheet->write(5,4, $values->{department},$self->getFormat('bold'));
    $wSheet->write(6,3, 'City, State, Postal Code:',$self->getFormat('bold'));
    $wSheet->write(6,4, $values->{city},$self->getFormat('bold'));
    $wSheet->write(7,3, 'Province (outside U.S.):',$self->getFormat('bold'));
    $wSheet->write(7,4, $values->{province},$self->getFormat('bold'));
    $wSheet->write(8,3, 'Country:',$self->getFormat('bold'));
    $wSheet->write(8,4, $values->{contry},$self->getFormat('bold'));
    
    $wSheet->write(12,0, 'BILLING INFORMATION',$self->getFormat('gray_bold'));
    $wSheet->write(12,1, '',$self->getFormat('gray_bold'));
    $wSheet->write(12,2, '',$self->getFormat('gray_bold'));
    $wSheet->write(12,3, 'PAYMENT INFORMATION',$self->getFormat('gray_bold'));
    $wSheet->write(12,4, '',$self->getFormat('gray_bold'));
    
    if ($values->{'idt_header'} eq 'lgfus'){
        $wSheet->write(13,0, 'Company/Institution:',$self->getFormat('bold'));
        $wSheet->write(13,1, 'Universite de Sherbrooke',$self->getFormat('bold'));
        $wSheet->write(14,0, 'Street Address:',$self->getFormat('bold'));
        $wSheet->write(14,1, '2500, bld Universite',$self->getFormat('bold'));
        $wSheet->write(15,0, 'Department:',$self->getFormat('bold'));
        $wSheet->write(15,1, $values->{department},$self->getFormat('bold'));
        $wSheet->write(16,0, 'City, State, Postal Code:',$self->getFormat('bold'));
        $wSheet->write(16,1, 'Sherbrooke, J1K 2R1',$self->getFormat('bold'));
        $wSheet->write(17,0, 'Province (outside U.S.):',$self->getFormat('bold'));
        $wSheet->write(17,1, 'QC',$self->getFormat('bold'));
        $wSheet->write(18,0, 'Country:',$self->getFormat('bold'));
        $wSheet->write(18,1, 'Canada',$self->getFormat('bold'));
        $wSheet->write(19,0, 'Billing Contact Phone:',$self->getFormat('bold'));
        $wSheet->write(20,0, 'Billing Contact Ext:',$self->getFormat('bold'));
        $wSheet->write(21,0, 'Billing Contact Fax:',$self->getFormat('bold'));
        
        $wSheet->write(13,3, 'Credit Card #: ',$self->getFormat('bold'));
        $wSheet->write(14,3, 'Name on card:',$self->getFormat('bold'));
        $wSheet->write(15,3, 'Expiration Date:',$self->getFormat('bold'));
        $wSheet->write(16,3, 'Purchase Order Number:',$self->getFormat('bold'));
        $wSheet->write(16,4, $values->{purchase_order_no},$self->getFormat('bold'));
        $wSheet->write(17,3, 'Quote Number:',$self->getFormat('bold'));
        $wSheet->write(17,4, $values->{quotation_no},$self->getFormat('bold'));
        $wSheet->write(55,0, 'Documentation:',$self->getFormat('right_bold'));
        $wSheet->write(55,1, '[Printed form]',$self->getFormat('normal'));
        $wSheet->write(55,2, sprintf ('[Excel, Emailed to:%s]', $values->{send_spec_sheet_to}),$self->getFormat('normal'));
    }
    else
    {
        die "invalid header " . $values->{'idt_header'};
    }
#    else{
#        # override
#        $wSheet->write_string(3,0, 'First Name:',$self->getFormat('bold'));
#        $wSheet->write_string(3,1, 'Christine',$self->getFormat('bold'));
#        $wSheet->write_string(4,0, 'Last Name:',$self->getFormat('bold'));
#        $wSheet->write_string(4,1, 'Cellier',$self->getFormat('bold'));
#        $wSheet->write_string(5,0, 'Email Address:',$self->getFormat('bold'));
#        $wSheet->write_url(5,1, 'mailto: order@genomequebec.com',$self->getFormat('normal'));
#
#        $wSheet->write(13,0, 'Company/Institution:',$self->getFormat('bold'));
#        $wSheet->write(13,1, 'Genome Quebec',$self->getFormat('bold'));
#        $wSheet->write(14,0, 'Street Address:',$self->getFormat('bold'));
#        $wSheet->write(14,1, '630, boul. Rene-Levesque Ouest',$self->getFormat('bold'));
#        $wSheet->write(15,0, 'Department:',$self->getFormat('bold'));
#        $wSheet->write(15,1, 'Bureau 2660',$self->getFormat('bold'));
#        $wSheet->write(16,0, 'City, State, Postal Code:',$self->getFormat('bold'));
#        $wSheet->write(16,1, 'Montreal, H3B 1S6',$self->getFormat('bold'));
#        $wSheet->write(17,0, 'Province (outside U.S.):',$self->getFormat('bold'));
#        $wSheet->write(17,1, 'QC',$self->getFormat('bold'));
#        $wSheet->write(18,0, 'Country:',$self->getFormat('bold'));
#        $wSheet->write(18,1, 'Canada',$self->getFormat('bold'));
#        $wSheet->write(19,0, 'Billing Contact Phone:',$self->getFormat('bold'));
#        $wSheet->write(19,1, '(514) 398-0668',$self->getFormat('bold'));
#        $wSheet->write(20,0, 'Billing Contact Ext:',$self->getFormat('bold'));
#        $wSheet->write(21,0, 'Billing Contact Fax:',$self->getFormat('bold'));
#        $wSheet->write(21,1, '(514) 398-0883',$self->getFormat('bold'));
#        
#        $wSheet->write(13,3, 'Credit Card #: ',$self->getFormat('bold'));
#        $wSheet->write(14,3, 'Name on card:',$self->getFormat('bold'));
#        $wSheet->write(15,3, 'Expiration Date:',$self->getFormat('bold'));
#        $wSheet->write(16,3, 'Purchase Order Number:',$self->getFormat('bold'));
#        
#        $wSheet->write(17,3, 'Quote Number:',$self->getFormat('bold'));
#        $wSheet->write_string(17,4,'7894',$self->getFormat('bold'));
#
#        $wSheet->write(55,0, 'Documentation:',$self->getFormat('right_bold'));
#        $wSheet->write(55,1, '[Printed form]',$self->getFormat('normal'));
#        $wSheet->write(55,2, '[Excel, Emailed to:philippe.thibault2@usherbrooke.ca]',$self->getFormat('normal'));
#    }
    
    $wSheet->write(23,0, 'Plate ordering notes');
    $wSheet->merge_range(23,0,23,4,undef,$self->getFormat('normal_title'));
    
    $wSheet->write(24,0, 'Quality Control: Plate oligos up to fifty bases in length are individually analyzed by MALDI-TOF Mass Spectrometry (inquire for details). ',$self->getFormat('normal'));    
    $wSheet->write(25,0, ' Capillary Electrophoresis, Ion-Exchange HPLC and other custom analytical services are also available for an additional charge',$self->getFormat('normal'));    
    $wSheet->write(26,0, 'Turn Around Time: Standard 96-Well plates are shipped within 5-7 working days.  384-Well plates please inquire.',$self->getFormat('normal'));    
    $wSheet->write(27,0, ' Plates containing oligos that require additional purification or modifications please inquire.',$self->getFormat('normal'));    
    $wSheet->write(28,0, 'The File: The file name should be the same as the name of the plate. ',$self->getFormat('normal'));    
    $wSheet->write(29,0, 'Forward and reverse primer mix plate names should include a For or Rev in the plate name and put in seperate files. ',$self->getFormat('normal'));    
    $wSheet->write(30,0, ' If there are more than ten plates in an order, please place them into a compressed .ZIP file.',$self->getFormat('normal'));    
    
    $wSheet->write(31,0, 'Email order to "orders@idtdna.com"');
    $wSheet->merge_range(31,0,31,4,undef,$self->getFormat('merge_bold'));   
    $wSheet->write(32,0, 'Additional questions please call Customer Service at 1-800-328-2661');
    $wSheet->merge_range(32,0,32,4,undef,$self->getFormat('merge_bold'));  
    $wSheet->write(33,0, 'Please choose from each of the following categories with brackets [ ]');
    $wSheet->merge_range(33,0,33,4,undef,$self->getFormat('small_title'));
    
    $wSheet->write(35,0, 'Scale:',$self->getFormat('right_bold'));
    $wSheet->write(35,1, '25nmole',$self->getFormat('normal'));
    $wSheet->write(35,2, '100 nmole',$self->getFormat('normal'));
    $wSheet->write(35,3, '250nmole',$self->getFormat('normal'));
    $wSheet->write(35,4, '1umole',$self->getFormat('normal'));
    $wSheet->write(35,1, '[25nmole]',$self->getFormat('normal')) if $values->{scale} == 25;
    $wSheet->write(35,2, '[100 nmole]',$self->getFormat('normal')) if $values->{scale} == 100;
    $wSheet->write(35,3, '[250nmole]',$self->getFormat('normal')) if $values->{scale} == 250;
    $wSheet->write(35,4, '[1umole]',$self->getFormat('normal')) if $values->{scale} == 1000;
    
    $wSheet->write(37,0, 'Purification:',$self->getFormat('right_bold'));
    $wSheet->write(37,1, 'STD',$self->getFormat('normal'));
    $wSheet->write(37,2, 'PAGE',$self->getFormat('normal'));
    $wSheet->write(37,3, 'HPLC',$self->getFormat('normal'));
    $wSheet->write(37,4, 'Na+ exchange',$self->getFormat('normal'));
    $wSheet->write(37,1, '[STD]',$self->getFormat('normal')) if $values->{purification} eq 'std';
    $wSheet->write(37,2, '[PAGE]',$self->getFormat('normal')) if $values->{purification} eq 'page';
    $wSheet->write(37,3, '[HPLC]',$self->getFormat('normal')) if $values->{purification} eq 'hplc';
    $wSheet->write(37,4, '[Na+ exchange]',$self->getFormat('normal')) if $values->{purification} eq 'na';
    
    $wSheet->write(39,0, 'Plate Type:',$self->getFormat('right_bold'));
    $wSheet->write(39,1, 'Deep Well',$self->getFormat('normal'));
    $wSheet->write(39,2, 'U bottom',$self->getFormat('normal'));   
    $wSheet->write(39,3, 'Other_________________',$self->getFormat('normal'));  
    $wSheet->write(39,1, '[Deep Well]',$self->getFormat('normal')) if $values->{plate} eq 'deep';
    $wSheet->write(39,2, '[U bottom]',$self->getFormat('normal')) if $values->{plate} eq 'bottom';   
    $wSheet->write(39,3, '[Other: ' . $values->{plate_other} . ']',$self->getFormat('normal')) 
        if $values->{plate} eq 'other';
    
    $wSheet->write(41,0, 'Load Scheme:',$self->getFormat('right_bold'));
    $wSheet->write(41,1, 'Rows [A01,A02,A03]',$self->getFormat('normal'));
    $wSheet->write(41,2, 'Columns [A01,B01,C01]',$self->getFormat('normal'));
    $wSheet->write(41,3, 'Forward/Reverse Mixed in Wells',$self->getFormat('normal'));
    $wSheet->write(41,1, '[Rows [A01,A02,A03]]',$self->getFormat('normal')) if $values->{scheme} eq 'row';
    $wSheet->write(41,2, '[Columns [A01,B01,C01]]',$self->getFormat('normal')) if $values->{scheme} eq 'col';
    $wSheet->write(41,3, '[Forward/Reverse Mixed in Wells]',$self->getFormat('normal')) if $values->{scheme} eq 'mixed';
    
    $wSheet->write(42,0, 'Custom Instructions:',$self->getFormat('right_bold'));
    $wSheet->write(42,1, '***** "MAT CAP AS SEAL" *****',$self->getFormat('red_bold'));
        
    
    $wSheet->write(44,0, 'Shipping:',$self->getFormat('right_bold'));
    $wSheet->write(44,1, 'Wet-Frozen',$self->getFormat('normal'));
    $wSheet->write(44,2, 'Dry',$self->getFormat('normal'));  
    $wSheet->write(44,1, '[Wet-Frozen]',$self->getFormat('normal')) if $values->{shipping} eq 'wet';
    $wSheet->write(44,2, '[Dry]',$self->getFormat('normal')) if $values->{shipping} eq 'dry';  
    
    $wSheet->write(46,0, 'Amount Per Well:',$self->getFormat('right_bold'));
    $wSheet->write(46,1, 'Option A:',$self->getFormat('bold'));
    $wSheet->write(46,2, 'Full Yield',$self->getFormat('normal'));
    $wSheet->write(47,1, 'OR',$self->getFormat('bold_italic'));
    $wSheet->write(48,1, 'Option B:',$self->getFormat('bold'));
    $wSheet->write(48,2, 'max standard amount possible_nmole/well',$self->getFormat('normal'));
    my $perwell = $values->{perwell} || 0;
    $wSheet->write(46,2, '[Full Yield]',$self->getFormat('normal')) if $perwell <= 0 ;
    $wSheet->write(48,2, '[max standard amount possible '. $perwell . 'nmole/well]',$self->getFormat('normal'))
        if $perwell > 0;
    
    $wSheet->write(50,0, 'If Wet:',$self->getFormat('normal'));
    $wSheet->write(50,1, 'Concentration',$self->getFormat('normal'));
    $wSheet->write(50,2, $values->{concentration},$self->getFormat('normal'));
    $wSheet->write(51,1, 'Final Volume',$self->getFormat('normal'));
    $wSheet->write(51,2, $values->{final_volume},$self->getFormat('normal'));
    
    $wSheet->write(53,0, 'Remainders (dry):',$self->getFormat('right_bold'));
    $wSheet->write(53,1, 'Plates',$self->getFormat('normal'));
    $wSheet->write(53,2, 'Tubes',$self->getFormat('normal'));
    $wSheet->write(53,3, 'No Remainder',$self->getFormat('normal'));
    $wSheet->write(53,1, '[Plates]',$self->getFormat('normal')) if $values->{remainder} eq 'plates';
    $wSheet->write(53,2, '[Tubes]',$self->getFormat('normal')) if $values->{remainder} eq 'tubes';
    $wSheet->write(53,3, '[No Remainder]',$self->getFormat('normal')) if $values->{remainder} eq 'none';
        
    $wSheet->write(58,0, 'Sequence Name',$self->getFormat('big_title'));
    $wSheet->write(58,1, 'Well Position',$self->getFormat('big_title'));
    $wSheet->write(58,2, 'Sequence',$self->getFormat('big_title'));
    $wSheet->merge_range(58,2,58,4,undef,$self->getFormat('big_title_sequence'));
    
}

sub _writeHeaderSectionIDTTubeFormat{
    my ($self,$values) = @_;
    
    my $wSheet = $self->getWorkbook->sheets(0);
    
    $wSheet->write(0,0, 'TUBE ORDER FORM');
    $wSheet->merge_range(0,0,0,4,undef,$self->getFormat('title'));
    
    $wSheet->write(1,0,'CUSTOMER  INFORMATION',$self->getFormat('gray_no_line'));
    $wSheet->write(1,1,'',$self->getFormat('gray_no_line'));
    $wSheet->write(1,2,'BILLING INFORMATION',$self->getFormat('gray_no_line'));
    $wSheet->write(1,3,'',$self->getFormat('gray_no_line'));
    $wSheet->write(1,4,'',$self->getFormat('gray_no_line'));
    
    my ($firstName,$lastName,$pi,$company,$phone,$ext,$fax,$email,$address,$department,$city,$province,$country);
    my ($shCompany,$shAddress,$shDepartment,$shCity,$shProvince,$shCountry,$shPhone,
        $shExt,$shCredit,$shCreditName,$shCreditDate,$shPO,$shOligoCard,$shQuote);

    $firstName = $values->{first_name};
    $lastName = $values->{last_name};
    $email = $values->{email};
    $company = $values->{company};
    $department = $values->{department};
    $address = $values->{address};
    $city = $values->{city};
    $province = $values->{province};
    $country = $values->{country};
    $phone = $values->{phone};
    $fax = $values->{fax};
    $ext = $values->{ext};
    $pi = $values->{investigator};
    if ($values->{'idt_header'} eq 'lgfus'){
        $shCompany = 'Universite de Sherbrooke - Finance';
        $shAddress = '2500, bld Universite';
        $shDepartment = $values->{department};
        $shCity = 'Sherbrooke, J1K 2R1';
        $shProvince = 'Quebec';
        $shCountry = 'Canada';
        $shPhone = '';
        $shExt = '';
        $shCredit = '';
        $shCreditName = '';
        $shCreditDate = '';
        $shPO = '';
        $shOligoCard = '';
        $shQuote = '4086';
    }
    else{
        $shCompany = 'Genome Quebec';
        $shAddress = '630, boul. Rene-Levesque Ouest';
        $shDepartment = 'Bureau 2660';
        $shCity = 'Montreal, H3B 1S6';
        $shProvince = 'Quebec';
        $shCountry = 'Canada';
        $shPhone = '(514) 398-0668';
        $shExt = '(514) 398-0883';
        $shCredit = '';
        $shCreditName = '';
        $shCreditDate = '';
        $shPO = '';
        $shOligoCard = '';
        $shQuote = '3633';   
    }
    
    $wSheet->write(2,0,'First Name: ' . $firstName,$self->getFormat('bold'));
    $wSheet->write(2,1,'Last Name: ' . $lastName,$self->getFormat('bold'));
    $wSheet->write(3,0,'Principal Investigator: ' . $pi,$self->getFormat('bold'));
    $wSheet->write(4,0,'Company/Institution: ' . $company,$self->getFormat('bold'));
    $wSheet->write(5,0,'Phone: ' . $phone,$self->getFormat('bold'));
    $wSheet->write(5,1,'Ext: ' . $ext,$self->getFormat('bold'));
    $wSheet->write(6,0,'Fax: ' . $fax,$self->getFormat('bold'));
    $wSheet->write(7,0,'Email Address: ' . $email,$self->getFormat('bold'));
    $wSheet->write(8,0,'Street Address: ' . $address,$self->getFormat('bold'));
    $wSheet->write(9,0,'Department: ' . $department,$self->getFormat('bold'));
    $wSheet->write(10,0,'City,State,Postal Code: ' . $city,$self->getFormat('bold'));
    $wSheet->write(11,0,'Province (outside U.S.): ' . $province,$self->getFormat('bold'));
    $wSheet->write(12,0,'Country: ' . 'Canada',$self->getFormat('bold'));
    
    $wSheet->write(2,2,'Company/Institution: ' . $shCompany,$self->getFormat('bold'));
    $wSheet->write(3,2,'Street Address: ' . $shAddress,$self->getFormat('bold'));
    $wSheet->write(4,2,'Department: ' . $shDepartment,$self->getFormat('bold'));
    $wSheet->write(5,2,'City,State,Postal Code: ' . $shCity,$self->getFormat('bold'));
    $wSheet->write(6,2,'Province (outside U.S.): ' . $shProvince,$self->getFormat('bold'));
    $wSheet->write(7,2,'Country: ' . $shCountry,$self->getFormat('bold'));
    $wSheet->write(8,2,'Billing Contact Phone: ' . $shPhone,$self->getFormat('bold'));
    $wSheet->write(9,2,'Billing Contact Fax: ' . $shExt,$self->getFormat('bold'));
    $wSheet->write(10,2,'Credit Card #: ' . $shCredit,$self->getFormat('bold'));
    $wSheet->write(11,2,'Name on card: ' . $shCreditName,$self->getFormat('bold'));
    $wSheet->write(12,2,'Expiration Date: ' . $shCreditDate,$self->getFormat('bold'));
    $wSheet->write(13,2,'Purchase Order Number: ' . $shPO,$self->getFormat('bold'));
    $wSheet->write(14,2,'OligoCard #: ' . $shOligoCard,$self->getFormat('bold'));
    $wSheet->write(15,2,'Quote Number: ' . $shQuote,$self->getFormat('bold'));
    
    $wSheet->write(16,0,'**************************SEQUENCE ENTRY SECTION***********************');
    $wSheet->merge_range(16,0,16,4,undef,$self->getFormat('small_bold_notice'));                    
    $wSheet->write(17,0,"Please write sequence 5' to 3'.  DNA = A, G, C, T and U, I;  RNA =  rA, rG, rC, rU;  Phosphorothioate bonds = *;  2'O-Methyl RNA = mA, mG, mC, mU");
    $wSheet->merge_range(17,0,17,4,undef,$self->getFormat('small_notice'));
    $wSheet->write(18,0,"Use this standard code for mixed base sites:  R = A,g; Y = C,T; M = A,C; K = g,T; S = g,C; W = A,T; H = A,C,T;  B = g,T,C; V = g,C,A; D = g,A,T; N = A,C,g,T");
    $wSheet->merge_range(18,0,18,4,undef,$self->getFormat('small_notice'));
    $wSheet->write(19,0,"AVAILABLE SYNTHESIS SCALES: 25nm, 100nm, 250nm, 1 micromole.  AVAILABLE ADDITIONAL PURIFICATIONS: HPLC and PAGE.");
    $wSheet->merge_range(19,0,19,4,undef,$self->getFormat('small_notice'));
    $wSheet->write(20,0,"PLEASE INQUIRE FOR LARGE SCALE SYNTHESIS.");
    $wSheet->merge_range(20,0,20,4,undef,$self->getFormat('small_notice'));
    $wSheet->write(21,0,"Please indicate internal modifications within the sequence.  ");
    $wSheet->merge_range(21,0,21,4,undef,$self->getFormat('small_bold_notice'));
    $wSheet->write(22,0,'Email as an attachment to orders@idtdna.com.  Please contact Customer Service or Technical Support at 800-328-2661 with any questions.');
    $wSheet->merge_range(22,0,22,4,undef,$self->getFormat('small_notice'));
    $wSheet->write(23,0,"**********************************************************************************");
    $wSheet->merge_range(23,0,23,4,undef,$self->getFormat('small_bold_notice'));
     
    $wSheet->write(24,0,"If you are wanting to add a modification please insert the modification where you are wanting it within the sequence. Here is an example:");
    $wSheet->merge_range(24,0,24,4,undef,$self->getFormat('gray_centered'));
    
    $wSheet->write(25,0,'Sequence Name',$self->getFormat('gray_no_line'));
    $wSheet->write(25,1,'Sequence',$self->getFormat('gray_no_line'));
    $wSheet->write(25,2,'Scale',$self->getFormat('gray_no_line'));
    $wSheet->write(25,3,'Note',$self->getFormat('gray_no_line'));
    $wSheet->write(25,4,'',$self->getFormat('gray_no_line'));
    
    $wSheet->write(26,0,'Test',$self->getFormat('gray_no_line'));
    $wSheet->write(26,1,'/56-FAM/AGTAGTAGTAGTAGTAAGTAGATGA/36-TAMTSp/',$self->getFormat('gray_no_line'));
    $wSheet->write(26,2,'25nmole',$self->getFormat('gray_no_line'));
    $wSheet->write(26,3,'',$self->getFormat('gray_no_line'));
    $wSheet->write(26,4,'',$self->getFormat('gray_no_line'));

    $wSheet->write(27,0,'',$self->getFormat('gray_no_line'));
    $wSheet->write(27,1,'',$self->getFormat('gray_no_line'));
    $wSheet->write(27,2,'',$self->getFormat('gray_no_line'));
    $wSheet->write(27,3,'',$self->getFormat('gray_no_line'));
    $wSheet->write(27,4,'',$self->getFormat('gray_no_line'));
    
    $wSheet->write(28,0,'Additional Comments/Special Instructions:',$self->getFormat('bold'));
    
    $wSheet->write(30,0,'Sequence Description',$self->getFormat('gray_underline'));
    $wSheet->write(30,1,'Sequence',$self->getFormat('gray_underline'));
    $wSheet->write(30,2,'Scale',$self->getFormat('gray_underline'));
    $wSheet->write(30,3,'Purification',$self->getFormat('gray_underline'));
    $wSheet->write(30,4,'Notes',$self->getFormat('gray_underline'));
    
    
}



##DOC

=head2 _writeDataSectionIDTFormat

DESC write the data section of the IDT product order form
ARGS oligoDesigns: list ref, the list of hash ref that contains names and sequences.

=cut

sub _writeDataSectionIDTFormat{
    my ($self,$oligoDesigns,$offset) = @_;
    $offset = 0 unless $offset;
    my $wSheet = $self->getWorkbook->sheets(0);
    
    my $row = DATA_START_ROW();
    foreach my $oligoDesign(sort {$a->{sort_name} cmp $b->{sort_name}} @$oligoDesigns){
        
        $wSheet->write_string($row,0,$oligoDesign->{name});
        $wSheet->write($row,1,$self->_getRowWellName($row + $offset,DATA_START_ROW()));
        $wSheet->write($row,2,$oligoDesign->{sequence});
        $row++;
 
    }
      
}

sub _writeDataSectionIDTTubeFormat{
    my ($self,$oligoDesigns,$offset,$values) = @_;
    $offset = 0 unless $offset;
    my $wSheet = $self->getWorkbook->sheets(0);
    
    my $row = DATA_TUBE_START_ROW();
    foreach my $oligoDesign(sort {$a->{sort_name} cmp $b->{sort_name}} @$oligoDesigns){
        my $scale = $values->{'scale'} . 'nmole';
        $scale = '1umole' if $scale eq '1000nmole';
        
        my $pur = $values->{'purification'};
        
        $wSheet->write_string($row,0,$oligoDesign->{name},$self->getFormat('small'));
        $wSheet->write($row,1,$oligoDesign->{sequence},$self->getFormat('small'));
        $wSheet->write($row,2,$scale,$self->getFormat('small'));
        $wSheet->write($row,3,$pur,$self->getFormat('small'));
        $wSheet->write($row,4,'',$self->getFormat('small'));
        
        $row++;
 
    }    
}

##DOC

=head2 _getRowWellName

DESC Retrived the well name coresponding to the row in IDT product Order Form
ARGS oligoPositionFile: String list, a list of filenames containing oligo Position
RETV string: an Excel file that is a product order form
NOTE will throw an exception if more than 96 experiments

=cut

sub _getRowWellName{
    my ($self,$pos,$startRow) = @_;
    
    $pos -= $startRow;
    
    my $row = int($pos / MICROPLATE_WIDTH());
    my $col = ($pos - ($row * MICROPLATE_WIDTH()));
    
    my $rowStr = chr($row + 65);
    my $colStr = sprintf("%02d",($col + 1));
    return ($rowStr . $colStr);
 
       
}

##DOC

=head2 addNewWellOnLayout

DESC Fill the cells coresponding to a specific well in a microplate with data about experiment.
ARGS experiment: hash ref, contains the two primers to use and the expected size
ARGS well: hash ref, contains the row and column of the well to fill
NOTE used by experimentDesignUtil

=cut

sub addNewWellOnLayout{
    my ($self,$experiment,$well) = @_;  
    
    my $wBook  = $self->getWorkbook();
    my $wSheet = $wBook->sheets(0);
    
    my $row = 0;
    my $expectedSize = '?';
    if ($experiment->{expected_size}){
        $experiment->{expected_size} =~ /^[Exp Size : ]*(.*)$/ ;
        $expectedSize = $1;
    }

     
   
    my $suffix = '_gray' if ($well->{row} % 2 == 1); # we are from 0 to 7 here
    $suffix = '' unless $suffix;
    if ($experiment->{nested_primers} && @{$experiment->{nested_primers}}){
        $wSheet->write(($well->{row} * 3),    $well->{col},$experiment->{primers}->[0] . '+' .
                                                           $experiment->{primers}->[1],
                        $self->getFormat('top_border' . $suffix));
        $wSheet->write(($well->{row} * 3) + 1,    $well->{col},$experiment->{nested_primers}->[0] . '+' .
                                                               $experiment->{nested_primers}->[1],
                        $self->getFormat('top_border' . $suffix));       
        if ($experiment->{cell_line}){
            $wSheet->write(($well->{row} * 3) + 2,$well->{col},'CL : ' . $experiment->{cell_line},
                            $self->getFormat('bottom_border' . $suffix));
        }
        else{
            $wSheet->write(($well->{row} * 3) + 2,$well->{col},'Exp Size : ' . $expectedSize,
                            $self->getFormat('bottom_border' . $suffix));
        }
    }
    else{
        if (scalar(@{$experiment->{primers}}) > 2){
                $wSheet->write(($well->{row} * 3),    $well->{col},$experiment->{primers}->[0] . '+' .
                                                        $experiment->{primers}->[1],
                        $self->getFormat('top_border' . $suffix));
                $wSheet->write(($well->{row} * 3) + 1,    $well->{col},$experiment->{primers}->[2],
                        $self->getFormat('center_border' . $suffix));                
        }
        elsif (scalar(@{$experiment->{primers}}) == 2){
            $wSheet->write(($well->{row} * 3),    $well->{col},$experiment->{primers}->[0],
                            $self->getFormat('top_border' . $suffix));
            $wSheet->write(($well->{row} * 3) + 1,$well->{col},$experiment->{primers}->[1],
                            $self->getFormat('center_border' . $suffix));
        }
        elsif (scalar(@{$experiment->{primers}}) == 1){
            my @primers = split(/\//,$experiment->{primers}->[0]);
            $wSheet->write(($well->{row} * 3),    $well->{col},$primers[0],
                            $self->getFormat('top_border' . $suffix));
            $wSheet->write(($well->{row} * 3) + 1,$well->{col},$primers[1],
                            $self->getFormat('center_border' . $suffix));
        }
        if ($experiment->{cell_line}){                        
            $wSheet->write(($well->{row} * 3) + 2,$well->{col},'CL : ' . $experiment->{cell_line},
                            $self->getFormat('bottom_border' . $suffix));
        }
        else{
            $wSheet->write(($well->{row} * 3) + 2,$well->{col},'Exp Size : ' . $expectedSize,
                            $self->getFormat('bottom_border' . $suffix));                            
        }
    }
}

##DOC

=head2 writeOligoPositionFormat

DESC Write the oligo position File.
ARGS oligoDesigns: List ref, a list of hash that contains information about oligos to order
ARGS values: hash ref, values given to the API when the call was made.

=cut

sub writeOligoPositionFormat{
    my ($self,$oligoDesigns) = @_;
    
    if ($oligoDesigns && @$oligoDesigns > 96){
           throw Error::Simple('Too Much Oligos');
    }
    
    my $wBook = $self->getWorkbook;
    
    my $wSheet = $self->getWorkbook->sheets(0);

    $wSheet->write(0,0,'Oligo Position File');
    $wSheet->write(1,0,'Barcode');
    $wSheet->write(1,1,'Plate Pos');
    $wSheet->write(1,2,'Sequence');
    $wSheet->write(1,3,'Name');
    
    my $row = 0;
    foreach my $oligoDesign(sort {$a->{sort_name} cmp $b->{sort_name}} @$oligoDesigns){
        $wSheet->write($row+2,0,$oligoDesign->{barcode});
        $wSheet->write_string($row+2,1,$self->_getRowWellName($row + DATA_START_ROW()));
        $wSheet->write($row+2,2,$oligoDesign->{sequence});
        $wSheet->write_string($row+2,3,$oligoDesign->{real_name});
        $row++;
    }      
}

##DOC

=head2 getBinaryContent

DESC Return the binary content of the excel file.
RETV string: a content of the file

=cut

sub getBinaryContent{
    my $self = shift;   
    my $fileContent = '';
    my $FH ;

    open (FH,$self->getFilePath());
    binmode(FH);
    
    while(<FH>){               # while we still have something to read
        $fileContent .= $_;   # write it into a variable
    }
    
    close FH;
    
    return $fileContent;
}

##DOC

=head2 closeFile

DESC Close the working wookbook. This help reduces problems with memory leak

=cut

sub closeFile{
    my $self = shift;
    my $workbook = $self->getWorkbook;
    
    $workbook->close();
        
}

'yatv';
