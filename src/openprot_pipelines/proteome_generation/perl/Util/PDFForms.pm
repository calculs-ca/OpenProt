## Pierre-Yves Rozon 2005

=head1 NAME

Util::PDFForms

=head1 DESCRIPTION

Class to generate PDF order forms using existing PDF files

These are the order forms that can be created with this class:
    - Product or antibody fax order form
    - Magasin order form
    - IDT Oligo fax order form

=head1 AUTHOR

Pierre-Yves Rozon

=head1 SEE ALSO

This module is based on PDF::Reuse

=cut

package Util::PDFForms;

use strict;
use warnings;

use PDF::Reuse;

use constant FONT             => 'C';  # Courier
use constant HEADER_FONT_SIZE => 10;
use constant BODY_FONT_SIZE   => 10;
use constant LINE_SPACE       => 10;

# Fax order
use constant FAX_COL_QTY       =>  40;
use constant FAX_COL_REF_NUM   => 110;
use constant FAX_COL_PRODUCT   => 180;
use constant FAX_COL_DESCR     => 220;
use constant FAX_COL_OUR_CAT   => 390;
use constant FAX_COL_PRICE     => 464;
use constant FAX_COL_TOT_PRICE => 516;
use constant FAX_COL_END       => 571;

use constant FAX_LINE_START => 410; # vertical position of the line to start with
use constant FAX_COL_SPACE  =>   8;

# Magasin order
use constant MAG_LINE_START => 408;
use constant MAG_PRODUCTS_PER_PAGE => 15;

use constant MAG_2ND_HEADER_START => 510;

use constant MAG_COL_CAT =>  78;
use constant MAG_COL_PRD => 205;
use constant MAG_COL_QTY => 397;
use constant MAG_COL_PRC => 473;
use constant MAG_COL_END => 534;

use constant MAG_COL_SPACE => 12;

# IDT Fax Order
use constant IDT_NOTE_FONT      => 'Times-Roman';
use constant IDT_NOTE_FONT_SIZE => 12;

use constant IDT_NOTE_COL_1ST_LINE => 160;
use constant IDT_NOTE_COL          =>  37;
use constant IDT_NOTE_END          => 575;
use constant IDT_NOTE_LINE_SPACE   =>  12;

sub new {
    my ($class, $path, $file, $form) = @_;
    my $self = {};
    $self = bless($self, $class);
    
    $self->_setPath($path);
    $self->_setFile($file);
    $self->_setForm($form);
    
    prDocDir($path);
    prFile($file);
    
    return $self;
}

##DOC

=head2 _setPath

DESC Setter
ARGS value: string, The path in wich the file will be created

=cut

sub _setPath {
    my ($self, $value) = @_;
    $self->{_Path} = $value;
}

##DOC

=head2 _getPath

DESC Getter
RETV string: The path in wich the file is created

=cut

sub _getPath {
    my ($self) = @_;
    return $self->{_Path};
}

##DOC

=head2 _setFile

DESC Setter
ARGS value: string, The name of the file that will be created

=cut

sub _setFile {
    my ($self, $value) = @_;
    $self->{_File} = $value;
}

##DOC

=head2 _getFile

DESC Getter
RETV string: The name of the file that will be created

=cut

sub _getFile {
    my ($self) = @_;
    return $self->{_File};
}

##DOC

=head2 _setForm

DESC Setter
ARGS value: string, The name of the file from wich we start creating the document

=cut

sub _setForm {
    my ($self, $value) = @_;
    $self->{_Form} = $value;
}

##DOC

=head2 _getForm

DESC Getter
RETV string: The name of the file from wich we start creating the document

=cut

sub _getForm {
    my ($self) = @_;
    return $self->{_Form};
}

##DOC

=head2 endFile

DESC Closes the current PDF file

=cut

sub endFile {
    prEnd();
}

##DOC

=head2 _drawLine

DESC Prints a line
ARGS x1: int, The start x coordinate of the line
ARGS x2: int, The end x coordinate of the line
ARGS y: int, The y coordinate of the line

=cut

sub _drawLine {
    my ($self, $x1, $x2, $y) = @_;
    
    #Stroke width
    prAdd("1.0 w");
    
    prAdd("$x1 $y m");
    prAdd("$x2 $y l");
    prAdd("s");
}

##DOC

=head2 _underlinedText

DESC Prints underlined text
ARGS text: string, The text to print
ARGS x1: int, The start x coordinate of the line
ARGS y: int, The y coordinate of the line
ARGS font: string, The font in which to print the text
ARGS fontSize: int, The font size in which to print the text

=cut

sub _underlinedText {
    my ($self, $text, $x1, $y, $font, $fontSize) = @_;
    
    prFont($font);
    prFontSize($fontSize);
    
    prText($x1, $y, $text);
    
    my $x2 = $x1 + prStrWidth($text, $font, $fontSize);
    $self->_drawLine($x1, $x2, $y - 1);
}

##DOC

=head2 _printTextInColumn

DESC Prints text in a column
ARGS text: Array ref, A reference to the array of lines
ARGS begin: int, The left coordinate of the column
ARGS vertPos: int, The vertical position where to print the first line of the text
ARGS space: int, The space between lines
ARGS diffVertPos: int (optional), How much higher the text will be printed if the text is more than
     one line (when we print in a rectangle)

=cut

sub _printTextInColumn {
    my ($self, $text, $begin, $vertPos, $space, $diffVertPos) = @_;
    
    $vertPos += $diffVertPos if ($diffVertPos && (@$text > 1));
    # Print the lines
    foreach my $line (@$text) {
        prText($begin, $vertPos, $line);
        $vertPos -= $space; # next line
    }
}

##DOC

=head2 _printTextCenteredInColumn

DESC Prints text centered in a column
ARGS text: string, The text to print
ARGS begin: int, The left coordinate of the column
ARGS colLength: int, The length of the column (in characters)
ARGS vertPos: int, The vertical position where to print the first line of the text
ARGS font: string, The font
ARGS fontSize: int, The font size

=cut

sub _printTextCenteredInColumn {
    my ($self, $text, $begin, $colLength, $vertPos, $font, $fontSize) = @_;
    
    my $textLength = prStrWidth($text, $font, $fontSize);
    my $carLength  = prStrWidth('A',   $font, $fontSize);   # length of one character in this font
    $colLength *= $carLength;   # length of the column, in pixels
    
    # Center the text
    my $diff = $colLength - $textLength;
    $diff /= 2;
    $begin += $diff;
    
    prText($begin, $vertPos, $text);
}

##DOC

=head2 _splitTextInLines

DESC Separate a text in lines to fit in a column
ARGS text: string, The text to separate
ARGS begin: int, The left coordinate of the column
ARGS end: int, The right coordinate of the column
ARGS font: string, The font
ARGS fontSize: int, The font size
ARGS maxLines: int (optional), If provided, returns only the first n lines
RETV Ref to a list of the lines if no maxLines

=cut

sub _splitTextInLines {
    my ($self, $text, $begin, $end, $font, $fontSize, $maxLines) = @_;
    
    my @lines = ();
    my $curLine = "";
    my $curLineLength = 0;
    my $maxLineLength = $end - $begin;  # width of the column
    my $spaceLength = prStrWidth(' ', $font, $fontSize);    # length of the space character
    
    if ($text) {
        my @textLines = split "\n", $text;   # get each line of the text
        TEXT:
        foreach my $textLine (@textLines) {
            
            my @words = split " ", $textLine;   # get each word of the text
            foreach my $word (@words) {
                my $wordLength = prStrWidth($word, $font, $fontSize);
                $curLineLength += $wordLength;
                
                # If the word is larger than the column, it will be displayed alone on his line, but
                # will be larger than the column
                if ($wordLength > $maxLineLength) {
                    push(@lines, $curLine) if ($curLine);   # push the last line
                    push(@lines, $word);
                    $curLine = "";
                    $curLineLength = 0;
                }
                # Add the word to the current line
                elsif ($curLineLength < $maxLineLength) {
                    if ($curLine) {
                        $curLine .= ' ';
                        $curLineLength += $spaceLength;
                    }
                    $curLine .= $word;
                }
                # Line too large: do a line break
                else {
                    push(@lines, $curLine);
                    $curLine = $word;
                    $curLineLength = $wordLength;
                }
                
                last TEXT if (defined($maxLines) && (@lines >= $maxLines));
            }
            
            # Push the last line
            push(@lines, $curLine) if ($curLine);
            $curLine = "";
            $curLineLength = 0;
            
            last TEXT if (defined($maxLines) && (@lines >= $maxLines));
        }
    }
    
    return \@lines;
}

##DOC

=head2 _getFirstLineOfText

DESC Gets the first line of a text that fits in a column
ARGS text: string, The text
ARGS begin: int, The left coordinate of the column
ARGS end: int, The right coordinate of the column
ARGS font: string, The font
ARGS fontSize: int, The font size
RETV (string, string), The first line of the text and the rest of the text

=cut

sub _getFirstLineOfText {
    my ($self, $text, $begin, $end, $font, $fontSize) = @_;
    
    my $lines = $self->_splitTextInLines($text, $begin, $end, $font, $fontSize, 1);
    my $firstLine = $lines->[0] || '';
    $text = substr($text, length($firstLine));
    
    return ($firstLine, $text);
}

##DOC

=head2 getBinaryContent

DESC Return the binary content of the PDF file.
RETV string: the content of the file

=cut

sub getBinaryContent {
    my ($self) = @_;
    
    my $file = $self->_getPath . '/' . $self->_getFile;
    my $fileContent = '';
    my $FH;
    
    open(FH, $file);
    binmode(FH);
    
    while (<FH>){             # while we still have something to read
        $fileContent .= $_;   # write it into a variable
    }
    
    close FH;
    
    return $fileContent;
}

##### PRODUCT FAX ORDER ##########

##DOC

=head2 getCurrentDate

DESC Returns the current date in this format : DD MMMM YYYY (in french)
RETV The current date

=cut

sub getProductCurrentDate {
    my ($self) = @_;
    
    my @dateInfo = localtime;
    my $day = $dateInfo[3];
    my @months = qw(janv fev mars avr mai juin juil aout sept oct nov dec);
    my $month = $months[$dateInfo[4]];
    my $year = $dateInfo[5] + 1900;
    my $date = join ' ', ($day, $month, $year);
    
    return $date;
}

##DOC

=head2 generateProductFaxOrder

DESC Generates a product fax order in pdf
ARGS date: string, The date to show on the order
ARGS company: string, The supplier name to show on the order
ARGS products: Array ref, Reference to the array of products information (each element is a hash ref)
ARGS requestedBy1: string, The name of the first person who requested the order
ARGS requestedBy2: string, The name of the second person who requested the order
ARGS budget: string, The budget number to show on the order
ARGS pageBreak: bool, If we have to do a page break

=cut

sub generateProductFaxOrder {
    my ($self, $date, $company, $products, $requestedBy1, $requestedBy2, $budget, $pageBreak,$comment) = @_;
    
    $comment = '*' . $comment if $comment;
    $comment =~ s/\n//g;
    prPage() if ($pageBreak);
    $self->_printProductFaxOrderHeader($date, $company, $requestedBy1, $requestedBy2, $budget);
    prFont(FONT());
    prFontSize(BODY_FONT_SIZE());
    my $curIndex = 1;
    my $commentLines =  $self->_splitTextInLines($comment, FAX_COL_PRODUCT(), 
                                                 FAX_COL_OUR_CAT() - FAX_COL_SPACE(), 
                                                 FONT(), BODY_FONT_SIZE());
    while (@$commentLines > 6){
        pop @$commentLines;
    }
    $self->_printTextInColumn($commentLines, FAX_COL_PRODUCT(),250, LINE_SPACE());
    # Body informations
    my $vertPos = FAX_LINE_START();
    foreach my $product (@$products) {
        # Check the number of lines needed for this product
        
        my ($quantity, $refNum, $productName, $description, $price, $totPrice, $nbLines,
            $nbLinesProduct,$newIndex) = $self->_faxProductInfosToLines($product,$comment,$curIndex);
        $curIndex = $newIndex;
        # Do a page break, if necessary
        my $nextPos = $vertPos - ($nbLines * LINE_SPACE());
        if ($nextPos <= 250) {
            # Line break
            prPage();
            $self->_printProductFaxOrderHeader($date, $company, $requestedBy1, $requestedBy2,
                                              $budget);
            prFont(FONT());
            prFontSize(BODY_FONT_SIZE());
            
            $vertPos = FAX_LINE_START();
            
        $self->_printTextInColumn($commentLines, FAX_COL_PRODUCT(),250, LINE_SPACE());
        }
        
        # Print the product infos
        my $descrPos = $vertPos - ($nbLinesProduct * LINE_SPACE());
        $self->_printTextInColumn($quantity,    FAX_COL_QTY(),       $vertPos,  LINE_SPACE());
        $self->_printTextInColumn($refNum,      FAX_COL_REF_NUM(),   $vertPos,  LINE_SPACE());
        $self->_printTextInColumn($productName, FAX_COL_PRODUCT(),   $vertPos,  LINE_SPACE());
        $self->_printTextInColumn($description, FAX_COL_DESCR(),     $descrPos, LINE_SPACE());
        $self->_printTextInColumn($price,       FAX_COL_PRICE(),     $vertPos,  LINE_SPACE());
        $self->_printTextInColumn($totPrice,    FAX_COL_TOT_PRICE(), $vertPos,  LINE_SPACE());
        
        # Line change
        $vertPos -= $nbLines * LINE_SPACE();
        $vertPos -= 20; # 20 = space between products
    }
}

##DOC

=head2 _printProductFaxOrderHeader

DESC Prints the header of the fax order
ARGS date: string, The date to show on the order
ARGS company: string, The supplier name to show on the order
ARGS requestedBy1: string, The name of the first person who requested the order
ARGS requestedBy2: string, The name of the second person who requested the order
ARGS budget: string, The budget number to show on the order

=cut

sub _printProductFaxOrderHeader {
    my ($self, $date, $company, $requestedBy1, $requestedBy2, $budget) = @_;
    
    prForm($self->_getForm);
    
    prFont(FONT());
    prFontSize(HEADER_FONT_SIZE());
    prText(505, 674, $date);
    prText(150, 618, $company);
    prText(116, 130, $requestedBy1);
    prText(116, 118, $requestedBy2);
    prText( 94,  93, $budget);
}

##DOC

=head2 _faxProductInfosToLines

DESC Separates the product information into lines to fit in the columns of the order
ARGS product: Hash ref, A reference to the hash of product informations
RETV Returns the product infos separate in lines (reference to the array of these lines)
RETV The number of lines taken by this product
RETV The number of lines taken by the product name

=cut

sub _faxProductInfosToLines {
    my ($self, $product,$comment,$curIndex) = @_;
    
    my $nbLines;
    my $maxNbLines = 0;
    my $suffix = '';
    $suffix .= '*' if $comment;

    # Quantity
    my $quantity = $self->_splitTextInLines($product->{Quantity}, FAX_COL_QTY(),
        FAX_COL_REF_NUM() - FAX_COL_SPACE(), FONT(), BODY_FONT_SIZE());
    $nbLines = @$quantity;
    $maxNbLines = $nbLines if ($maxNbLines < $nbLines);
    
    # Catalog number
    my $refNum = $self->_splitTextInLines($product->{CatNum} . $suffix, FAX_COL_REF_NUM(),
        FAX_COL_PRODUCT() - FAX_COL_SPACE(), FONT(), BODY_FONT_SIZE());
    $nbLines = @$refNum;
    $maxNbLines = $nbLines if ($maxNbLines < $nbLines);
    
    # Product
    my $productNameStr = $product->{Product};
    $productNameStr .= '(Q: ' . $product->{QuotationNo} . ')' if $product->{QuotationNo};
    
    my $productName = $self->_splitTextInLines($productNameStr, FAX_COL_PRODUCT(),
        FAX_COL_OUR_CAT() - FAX_COL_SPACE(), FONT(), BODY_FONT_SIZE());
    my $nbLinesProduct = @$productName;
    $nbLines = $nbLinesProduct;
    $maxNbLines = $nbLines if ($maxNbLines < $nbLines);
    
    # Description
    my $description = $self->_splitTextInLines($product->{Description}, FAX_COL_DESCR(),
        FAX_COL_OUR_CAT() - FAX_COL_SPACE(), FONT(), BODY_FONT_SIZE());
    # The description is shown under the product
    $nbLines += @$description;
    $maxNbLines = $nbLines if ($maxNbLines < $nbLines);
    
    # Price
    my $price = $self->_splitTextInLines($product->{Price}, FAX_COL_PRICE(),
        FAX_COL_TOT_PRICE() - FAX_COL_SPACE(), FONT(), BODY_FONT_SIZE());
    $nbLines = @$price;
    $maxNbLines = $nbLines if ($maxNbLines < $nbLines);
    
    # Total price
    my $totPrice = $self->_splitTextInLines($product->{TotalPrice}, FAX_COL_TOT_PRICE(),
        FAX_COL_END(), FONT(), BODY_FONT_SIZE());
    $nbLines = @$totPrice;
    $maxNbLines = $nbLines if ($maxNbLines < $nbLines);
    
    return ($quantity, $refNum, $productName, $description, $price, $totPrice, $maxNbLines,
            $nbLinesProduct,$curIndex);
}

##### PRODUCT MAGASIN ORDER ##########

##DOC

=head2 _generateProductMagasinOrder

DESC Generates a magasin order in pdf
ARGS director: string, The name of the director
ARGS date: string, The date to show on the order
ARGS department: string, The department name
ARGS tel: string, The phone number
ARGS dirNumber: string, The director's number
ARGS receivedBy: string, The receiver's name
ARGS number: string, The receiver's number
ARGS ubr: string, UBR
ARGS cbs: string, CBS
ARGS fds: string, FDS
ARGS count: string, count number
ARGS ua: string, UA
ARGS products: Array ref, Reference to the array of products information (each element is a hash ref)

=cut

sub generateProductMagasinOrder {
    my ($self, $director, $date, $department, $tel, $dirNumber, $receivedBy, $number, $ubr, $cbs,
        $fds, $count, $ua, $products) = @_;
    
    $self->_printMagasinOrderHeader($director, $date, $department, $tel, $dirNumber, $receivedBy,
                                    $number, $ubr, $cbs, $fds, $count, $ua);
    prFont(FONT());
    prFontSize(BODY_FONT_SIZE());
    
    # Body informations
    my $vertPos = MAG_LINE_START();
    my $nbProducts = 0;
    foreach my $product (@$products) {
        # Do a page break, if necessary
        if ($nbProducts == MAG_PRODUCTS_PER_PAGE()) {
            prPage();
            $self->_printMagasinOrderHeader($director, $date, $department, $tel, $dirNumber,
                                            $receivedBy, $number, $ubr, $cbs, $fds, $count, $ua);
            prFont(FONT());
            prFontSize(BODY_FONT_SIZE());
            $vertPos = MAG_LINE_START();
            $nbProducts = 0;
        }
        
        # Check the number of lines needed for this product
        
        my ($refNum, $productName, $quantity, $totPrice) =
            $self->_magasinProductInfosToLines($product, 2);
        
        # Print the product infos
        $self->_printTextInColumn($refNum,      MAG_COL_CAT(), $vertPos, LINE_SPACE(), 5);
        $self->_printTextInColumn($productName, MAG_COL_PRD(), $vertPos, LINE_SPACE(), 5);
        $self->_printTextInColumn($quantity,    MAG_COL_QTY(), $vertPos, LINE_SPACE(), 5);
        $self->_printTextInColumn($totPrice,    MAG_COL_PRC(), $vertPos, LINE_SPACE(), 5);
        
        # Line change
        $vertPos -= 24.6;
        
        $nbProducts++;
    }
    
}

##DOC

=head2 _printMagasinOrderHeader

DESC Prints the header of the magasin order
ARGS director: string, The name of the director
ARGS date: string, The date to show on the order
ARGS department: string, The department name
ARGS tel: string, The phone number
ARGS dirNumber: string, The director's number
ARGS receivedBy: string, The receiver's name
ARGS number: string, The receiver's number
ARGS ubr: string, UBR
ARGS cbs: string, CBS
ARGS fds: string, FDS
ARGS count: string, count number
ARGS ua: string, UA

=cut

sub _printMagasinOrderHeader {
    my ($self, $director, $date, $department, $tel, $dirNumber, $receivedBy, $number, $ubr, $cbs,
        $fds, $count, $ua) = @_;
    
    prForm($self->_getForm);
    
    prFont(FONT());
    prFontSize(HEADER_FONT_SIZE());
    prText(200, 681, $director);
    prText(460, 677, $date);
    prText(147, 647, $department);
    prText(470, 647, $tel);
    prText(190, 616, $dirNumber);
    prText(202, 572, $receivedBy);
    prText(442, 574, $number);
    $self->_printTextCenteredInColumn($ubr,   209, 13, MAG_2ND_HEADER_START(), FONT(),
        HEADER_FONT_SIZE());
    $self->_printTextCenteredInColumn($cbs,   288,  9, MAG_2ND_HEADER_START(), FONT(),
        HEADER_FONT_SIZE());
    $self->_printTextCenteredInColumn($fds,   342,  6, MAG_2ND_HEADER_START(), FONT(),
        HEADER_FONT_SIZE());
    $self->_printTextCenteredInColumn($count, 380, 12, MAG_2ND_HEADER_START(), FONT(),
        HEADER_FONT_SIZE());
    $self->_printTextCenteredInColumn($ua,    455, 14, MAG_2ND_HEADER_START(), FONT(),
        HEADER_FONT_SIZE());
}

##DOC

=head2 _magasinProductInfosToLines

DESC Separates the product information into lines to fit in the columns of the order
ARGS product: Hash ref, A reference to the hash of product informations
ARGS maxLine: int (optional), The maximum number of lines for the infos
RETV Returns the product infos separate in lines (reference to the array of these lines)

=cut

sub _magasinProductInfosToLines {
    my ($self, $product, $maxLine) = @_;
    
    # Catalog number
    my $refNum = $self->_splitTextInLines($product->{CatNum}, MAG_COL_CAT(),
        MAG_COL_PRD() - MAG_COL_SPACE(), FONT(), BODY_FONT_SIZE(), $maxLine);
    my $productName = $self->_splitTextInLines($product->{Product}, MAG_COL_PRD(),
        MAG_COL_QTY() - MAG_COL_SPACE(), FONT(), BODY_FONT_SIZE(), $maxLine);
    my $quantity = $self->_splitTextInLines($product->{Quantity}, MAG_COL_QTY(),
        MAG_COL_PRC() - MAG_COL_SPACE(), FONT(), BODY_FONT_SIZE(), $maxLine);
    my $totPrice = $self->_splitTextInLines($product->{TotalPrice}, MAG_COL_PRC(),
        MAG_COL_END(), FONT(), BODY_FONT_SIZE(), $maxLine);
    return ($refNum, $productName, $quantity, $totPrice);
}

##### OLIGO IDT FAX ORDER ##########

##DOC

=head2 getOligoIDTCurrentDate

DESC Returns the current date in two parts : 1) MMMM DDth, 2) YYYY (in english)
NOTE This is for IDT Fax Order Forms
RETV (string, string) The month and day, the year

=cut

sub getOligoIDTCurrentDate {
    my ($self) = @_;
    
    my @dateInfo = localtime;
    
    my @months = qw(January February March April May June July August Sept October Nov
                    Dec);
    my $month = $months[$dateInfo[4]];
    
    my $day = $dateInfo[3];
    if ($day == 1) {
        $day .= 'st';
    }
    elsif ($day == 2) {
        $day .= 'nd';
    }
    elsif ($day == 3) {
        $day .= 'rd';
    }
    else {
        $day .= 'th';
    }
    $day .= ',';
    
    my $year = $dateInfo[5] + 1900;
    my $date = join ' ', ($month, $day);
    
    return ($date, $year);
}

##DOC

=head2 generateOligoIDTFaxOrderForm

DESC Generates an IDT oligo fax order in pdf
ARGS date: string, The date to show on the order (month and day)
ARGS year: string, The current year
ARGS researcher: string, The researcher's name
ARGS placedBy: string, The name of the person who made the order
ARGS phone: string, The phone number of the person who made the order
ARGS ext: string, The phone extension of the person who made the order
ARGS fax: string, The fax number of the person who made the order
ARGS email: string, The email of the person who made the order
ARGS note: string, A note to print on the order
ARGS oligoNames: Array ref, A reference to an array of ordered oligo names
ARGS totCost: string, The total cost of the order
ARGS po: string, the purchase order number

=cut

sub generateOligoIDTFaxOrderForm {
    my ($self, $date, $year, $researcher, $placedBy, $phone, $ext, $fax, $email, $note, $oligoNames,
        $totCost,$po) = @_;
    
    prForm($self->_getForm);
    
    # Header informations
    prFont('Arial');
    prFontSize(12);
    prText( 64, 655, $date);
    prText( 34, 642, $year);
    prText(140, 627, $researcher);
    prText(130, 602, $placedBy);
    prText(315, 608, $po);
    
    prText( 74, 568, $phone);
    prText( 54, 552, $ext);
    prText( 58, 535, $fax);
    prText( 72, 518, $email);
    
    # Body informations
    my $vertPos = 360;
    
    # Note
    prFont(IDT_NOTE_FONT());
    prFontSize(IDT_NOTE_FONT_SIZE());
    
    # First line of note
    my $noteFirstLine;
    ($noteFirstLine, $note) =
        $self->_getFirstLineOfText($note, IDT_NOTE_COL_1ST_LINE(), IDT_NOTE_END(), IDT_NOTE_FONT(),
                                   IDT_NOTE_FONT_SIZE());
    $self->_printTextInColumn([$noteFirstLine], IDT_NOTE_COL_1ST_LINE(), $vertPos,
                              IDT_NOTE_LINE_SPACE());
    $vertPos -= IDT_NOTE_LINE_SPACE();
    
    # The rest of the note
    my $noteLines = $self->_splitTextInLines($note, IDT_NOTE_COL(), IDT_NOTE_END(), IDT_NOTE_FONT(),
                                             IDT_NOTE_FONT_SIZE());
    $self->_printTextInColumn($noteLines, IDT_NOTE_COL(), $vertPos, IDT_NOTE_LINE_SPACE());
    
    my $nbLines = @$noteLines;
    $vertPos -= ($nbLines * IDT_NOTE_LINE_SPACE() + 10);
    
    # Oligos
    prFont('Arial');
    prFontSize(10);
    
    my $x = 34;
    my $topPos = $vertPos;
    foreach my $name (@$oligoNames) {
        prText($x, $vertPos, $name);
        $vertPos -= 10;
        # Oligos are displayed by column
        if ($vertPos < 80) {
            $x += 80;
            $vertPos = $topPos;
        }
    }
    
    # Total cost
    $vertPos = 50;
    $self->_underlinedText('Total cost:', 34, $vertPos, 'Arial', 12);
    prText(94, $vertPos, $totCost);
}

1;
