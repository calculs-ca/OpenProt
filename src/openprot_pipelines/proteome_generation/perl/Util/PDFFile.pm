## David Brunelle 2005

=head1 NAME

Util::PDFFile

=head1 DESCRIPTION

This module let you create simple PDF files 
The module use PDF::API2 as its core.

NOTE For Texts, the following fonts are supported by PDF::API2

"Adobe Font"
  Courier
  Courier-Bold
  Courier-BoldOblique
  Courier-Oblique
  Helvetica
  Helvetica-Bold
  Helvetica-BoldOblique
  Helvetica-Oblique
  Symbol
  Times-Bold
  Times-BoldItalic
  Times-Italic
  Times-Roman
  ZapfDingbats
"Windows Fonts"
  Georgia
  Georgia,Bold
  Georgia,BoldItalic
  Georgia,Italic
  Verdana
  Verdana,Bold
  Verdana,BoldItalic
  Verdana,Italic
  Webdings
  Wingdings
  
  
Color Available in text format : 

    aliceblue, antiquewhite, aqua, aquamarine, azure, beige, bisque, black, blanchedalmond,
    blue, blueviolet, brown, burlywood, cadetblue, chartreuse, chocolate, coral, cornflowerblue,
    cornsilk, crimson, cyan, darkblue, darkcyan, darkgoldenrod, darkgray, darkgreen, darkgrey,
    darkkhaki, darkmagenta, darkolivegreen, darkorange, darkorchid, darkred, darksalmon,
    darkseagreen, darkslateblue, darkslategray, darkslategrey, darkturquoise, darkviolet,
    deeppink, deepskyblue, dimgray, dimgrey, dodgerblue, firebrick, floralwhite, forestgreen,
    fuchsia, gainsboro, ghostwhite, gold, goldenrod, gray, grey, green, greenyellow, honeydew,
    hotpink, indianred, indigo, ivory, khaki, lavender, lavenderblush, lawngreen, lemonchiffon,
    lightblue, lightcoral, lightcyan, lightgoldenrodyellow, lightgray, lightgreen, lightgrey,
    lightpink, lightsalmon, lightseagreen, lightskyblue, lightslategray, lightslategrey,
    lightsteelblue, lightyellow, lime, limegreen, linen, magenta, maroon, mediumaquamarine,
    mediumblue, mediumorchid, mediumpurple, mediumseagreen, mediumslateblue, mediumspringgreen,
    mediumturquoise, mediumvioletred, midnightblue, mintcream, mistyrose, moccasin, navajowhite,
    navy, oldlace, olive, olivedrab, orange, orangered, orchid, palegoldenrod, palegreen,
    paleturquoise, palevioletred, papayawhip, peachpuff, peru, pink, plum, powderblue, purple,
    red, rosybrown, royalblue, saddlebrown, salmon, sandybrown, seagreen, seashell, sienna,
    silver, skyblue, slateblue, slategray, slategrey, snow, springgreen, steelblue, tan, teal,
    thistle, tomato, turquoise, violet, wheat, white, whitesmoke, yellow, yellowgreen
    
It is also possible to use the #RRGGBB notation

=cut

package Util::PDFFile;

use Error qw(:try);
use Util::Error::RecordValidation;
use strict;
use warnings;
use PDF::API2;

use constant PI => 4 * atan2(1, 1);

##DOC

=head2 new

DESC Constructor. Create the default object for this package
ARGS filePath: string, the location of the temp file.
ARGS templateFile: string (opt), if starting from an already existing pdf file, the file path of this file
RETV Util::PDFFile, a reference to itself

=cut

sub new {
    my ($class,$filePath,$templateFile) = @_;
    my $self = {};
    $self = bless($self, $class);
    
    my $PDF;
    
    if ($templateFile){
        $PDF = PDF::API2->open($templateFile);
    }
    else{
        $PDF = PDF::API2->new(-file => $filePath);
    }
    
    $self->setPDF($PDF);
    $self->setFilePath($filePath); # for retrieval when we'll want its content
    
    return $self;
}

##DOC

=head2 setPDF

DESC Setter 
ARGS value: PDF::API2 Object

=cut

sub setPDF{
    my ($self,$value) = @_;
    $self->{_PDF} = $value;
    
}

##DOC

=head2 getPDF

DESC Getter 
RETV PDF::API2 Object
NOTE If you want to use the PDF::API2 directly, you just have to use this function to get the PDF::API2 object

=cut 

sub getPDF{
    my $self = shift;
    return $self->{_PDF};
}

##DOC

=head2 setFilePath

DESC Setter 
ARGS value: string

=cut

sub setFilePath{
    my ($self,$value) = @_;
    $self->{_file_path} = $value;
}

##DOC

=head2 getFilePath

DESC Getter 
RETV string

=cut 

sub getFilePath{
    my $self = shift;
}

##DOC

=head2 addNewPage

DESC Add a new page to the PDF file
ARGS PageNo : int, the page index
NOTE -1 inserted before the last page, 0 append to the file,  n will insert before the Nth page
NOTE Throws a Util::Error::RecordValidation if the page number is invalid

=cut

sub addNewPage{
    my ($self,$pageNo) = @_;
    $pageNo = 0 unless $pageNo;
    my $PDF = $self->getPDF();
    
    throw Util::Error::RecordValidation('Page Number is invalid')
        if $pageNo > $PDF->pages ||
           $pageNo < 0;
    
    $PDF->page($pageNo);
    $self->_setCurPage($pageNo);
    
    return $pageNo;
}

##DOC

=head2 _getPage

DESC Getter 
ARGS PageNo: int, the index of the page to fetch
RETV PDF::API2::Page
NOTE 0 will return the last page
NOTE INTERNAL FUNCTION, do not use outside scope

=cut 

sub _getPage{
    my ($self,$pageNo) = @_;
    return $self->getPDF->openpage($pageNo);
    
}

##DOC

=head2 _setCurPage

DESC Setter 
ARGS value: int Object
NOTE INTERNAL FUNCTION, do not use outside scope

=cut

sub _setCurPage{
    my ($self,$value) = @_;
    $self->{_cur_page} = $value;   
}

##DOC

=head2 _getCurPage

DESC Getter : return the currently used page
RETV int
NOTE INTERNAL FUNCTION, do not use outside scope

=cut 

sub _getCurPage{
    my $self = shift;
    return $self->{_cur_page};
}

##DOC

=head2 changePage

DESC Change the value of the current Page
ARGS PageNo: int, the page index that we want to use now.
NOTE Will throw a Util::Error::RecordValidation if the page does not exist
NOTE 0 will return the last page

=cut 


sub changePage{
    my ($self,$pageNo) = @_;
    
    my $PDF = $self->getPDF;
    
    throw Util::Error::RecordValidation('Page Number is invalid')
        if $pageNo > $PDF->pages ||
           $pageNo < 0;
    
    $self->_setCurPage($pageNo);
}

##DOC

=head2 _setFonts

DESC Setter 
ARGS value: Hash ref
NOTE INTERNAL FUNCTION, do not use outside scope

=cut

sub _setFonts{
    my ($self,$value) = @_;
    $self->{_fonts} = $value;
}

##DOC

=head2 _getFonts

DESC Getter 
RETV Hash ref
NOTE INTERNAL FUNCTION, do not use outside scope

=cut 

sub _getFonts{
    my $self = shift;
    return $self->{_fonts};
}

##DOC

=head2 _getFont

DESC Getter: return one specific element of the hash
ARGS value: string, the font to fetch
RETV PDF::API2::CoreFont
NOTE Look at the file header of Util::PDFFile for a list of available fonts
NOTE INTERNAL FUNCTION, do not use outside scope.

=cut 

sub _getFont{
    my ($self,$value) = @_;
    my $fonts = $self->_getFonts;
    my $font;
    
    if ($fonts->{$value}){ # if the font object already exist, then we have no need to recreate it.
        $font = $fonts->{$value};
    }
    else{   
        my $PDF = $self->getPDF;
        $font = $PDF->corefont($value);
        $fonts->{$value} = $font;
    }
    
    return $font;
}

##DOC

=head2 setRotation

DESC Setter 
ARGS value: float

=cut

sub setRotation{
    my ($self,$rotation) = @_;

    $self->{_rotation} = $rotation;
}

##DOC

=head2 _getRotation

DESC Getter 
RETV float
NOTE INTERNAL FUNCTION, do not use outside scope

=cut 

sub _getRotation{
    my $self = shift;
    return $self->{_rotation};
}

##DOC

=head2 setSkew

DESC Setter 
ARGS value: [int,int]

=cut

sub setSkew{
    my ($self,$x,$y) = @_;
    
    $self->{_skew} = [$x,$y];
}

##DOC

=head2 _getSkew

DESC Getter 
RETV [int,int]
NOTE INTERNAL FUNCTION, do not use outside scope

=cut 

sub _getSkew{
    my $self = shift;
    
    return $self->{_skew};   
}

##DOC

=head2 resetTransformations

DESC Reset both rotation and skewness

=cut 

sub resetTransformations{
    my ($self) = @_;    
    
    $self->setRotation(0);
    $self->setSkew(0,0);
    
}

##DOC

=head2 getBinaryContent

DESC Return the binary content of the file.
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

DESC Close the working PDF. This must be called in order to get the complete file

=cut

sub closeFile{
    my $self = shift;
    my $PDF = $self->getPDF;
    my $filePath = $self->getFilePath;
    
    $PDF->saveas($filePath);
    $PDF->end;
        
}

##DOC

=head2 _applyTransformation

DESC Apply the translation, rotation and skewness to the internal transformation matrix.
ARGS gfx: PDF::API2::Content
ARGS x: the x of the object to draw
ARGS y: the y of the object to draw
NOTE Translation is essential when drawing because rotation and skewness is done from the origin. Therefore, in order to rotate and skew object from their 'center' (or left point depending of the object), we must draw the object at the origin and then translate it to its rightfull position. 
NOTE the move function is there for some drawing function which do not take source coordinates but only destination
NOTE The order of the transformation are important, first the skew then the rotation, and finally the translation. In order to do that, the matrix must be multiplied in reversed order.
NOTE Must always be used in pair with _resetTransformation
NOTE INTERNAL FUNCTION, do not use outside scope

=cut

sub _applyTransformation{
    my ($self,$gfx,$x,$y) = @_;   
 
    my $rotation = $self->_getRotation;
    my $skew = $self->_getSkew;

    $gfx->move(0,0);
    
    $gfx->translate($x,$y);
    $gfx->rotate($rotation) if $rotation;
    $gfx->skew($skew->[0],$skew->[1]) if $skew;
       
}

##DOC

=head2 _resetTransformation

DESC Resset the transformation matrix to the identity matrix.
ARGS gfx: PDF::API2::Content
ARGS x: the x of the object to draw
ARGS y: the y of the object to draw
NOTE The best way to reset the transformation matrix is to inversed the different transformation and multiply them in reversed order.
NOTE Must always be used in pair with _applyTransformation
NOTE INTERNAL FUNCTION, do not use outside scope.

=cut

sub _resetTransformation{
    my ($self,$gfx,$x,$y) = @_;  

    my $rotation = $self->_getRotation;
    my $skew = $self->_getSkew;
       
    $gfx->skew(-($skew->[0]),-($skew->[1])) if $skew;    
    $gfx->rotate(-$rotation) if $rotation;
    $gfx->translate(-$x,-$y);   

}

### Drawing Functions

##DOC

=head2 drawLine

DESC Draw a line at the specified coordinates
ARGS x1: int
ARGS y1: int
ARGS x2: int
ARGS y2: int
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS pageNo (opt): int, the page to work on

=cut

sub drawLine{ 
    my ($self,$x1,$y1,$x2,$y2,$lineWidth,$strokecolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,$x1,$y1);
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    $gfx->line($x2 - $x1,$y2 - $y1);
    $gfx->stroke;    
    
    $self->_resetTransformation($gfx,$x1,$y1);
}

##DOC

=head2 drawCurve

DESC Draw a curve at the specified coordinates
ARGS x1: int
ARGS y1: int
ARGS x2: int
ARGS y2: int
ARGS fx:int, the point that the curve will strech to 
ARGS fy:int, the point that the curve will strech to 
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS pageNo (opt): int, the page to work on

=cut

sub drawCurve{ 
    my ($self,$x1,$y1,$x2,$y2,$fx,$fy,$lineWidth,$strokecolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,$x1,$y1);
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    
    $gfx->curve(0,0,$fx-$x1,$fy-$y1,$x2-$x1,$y2-$y1);
    $gfx->stroke;    
    
    $self->_resetTransformation($gfx,$x1,$y1);
}

##DOC

=head2 drawGrid

DESC Draw a grid according to the list of points specified 
ARGS xs: int
ARGS ys: int
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for the liens
ARGS pageNo (opt): int, the page to work on
NOTE for speed reason, this function do not call drawLine, which would have been ok if the grid were all of differente colors

=cut

sub drawGrid{
    my ($self,$xs,$ys,$lineWidth,$strokecolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my @xs = sort {$a <=> $b} @$xs;
    my @ys = sort {$a <=> $b} @$ys;
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    my ($minX,$maxX,$minY,$maxY) = ($xs[0],$xs[-1],$ys[0],$ys[-1]);
    
    for (my $i = 0; $i < @xs; $i++){
        $gfx->move($xs[$i],$minY);
        $gfx->vline($maxY);
    }
    
    for (my $j = 0; $j < @ys; $j++){
        $gfx->move($minX,$ys[$j]);
        $gfx->hline($maxX);    
    }
    
    $gfx->stroke; 
}

##DOC

=head2 drawRectangle

DESC Draw a rectangle at the specified coordinates
ARGS x1: int
ARGS y1: int
ARGS x2: int
ARGS y2: int
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on

=cut

sub drawRectangle{
    my ($self,$x1,$y1,$x2,$y2,$lineWidth,$strokecolor,$fillcolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,($x1+$x2)/2,($y1+$y2)/2);
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    $gfx->fillcolor($fillcolor) if $fillcolor;
    
    $gfx->rectxy(-(($x2-$x1)/2),-(($y2-$y1)/2),($x2-$x1)/2,($y2-$y1)/2);
    
    if ($fillcolor){
        $gfx->fillstroke;    
    }
    else{
        $gfx->stroke;
    }
    
    $self->_resetTransformation($gfx,($x1+$x2)/2,($y1+$y2)/2);
}

##DOC

=head2 drawSquare

DESC Draw a square at the specified coordinates
ARGS x: int
ARGS y: int
ARGS size:int, the lenght and width of the square
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on
NOTE just a specification of drawRectangle;

=cut

sub drawSquare{
    my ($self,$x,$y,$size,$lineWidth,$strokecolor,$fillcolor,$pageNo) = @_;
    $self->drawRectangle($x,$y,$x+$size,$y+$size,$lineWidth,$strokecolor,$fillcolor,$pageNo);  
}

##DOC

=head2 drawCircle

DESC Draw a rectangle at the specified coordinates
ARGS x: int
ARGS y: int
ARGS r : float, the radius of the circle
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on

=cut

sub drawCircle{
    my ($self,$x,$y,$r,$lineWidth,$strokecolor,$fillcolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,$x,$y);
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    $gfx->fillcolor($fillcolor) if $fillcolor;
    $gfx->circle(0,0,$r);
    
    if ($fillcolor){
        $gfx->fillstroke;    
    }
    else{
        $gfx->stroke;
    }    
    
    $self->_resetTransformation($gfx,$x,$y);
}

##DOC

=head2 drawArc

DESC Draw an arc(ellipse) at the specified coordinates
ARGS x: int, position of the center
ARGS y: int, position of the center
ARGS a: float, the 'horizontal radius' of the arc
ARGS b: float, the 'vertical radius' of the arc
ARGS alpha : float, the starting angle(degree) of the arc 
ARGS beta : float, the ending angle(degree) of the arc
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on

=cut

sub drawArc{
    my ($self,$x,$y,$a,$b,$alpha,$beta,$lineWidth,$strokecolor,$fillcolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,$x,$y);
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    $gfx->fillcolor($fillcolor) if $fillcolor;
    $gfx->arc(0,0,$a,$b,$alpha,$beta,1);
    
    if ($fillcolor){
        $gfx->fillstroke;    
    }
    else{
        $gfx->stroke;
    }        
    
    $self->_resetTransformation($gfx,$x,$y);
}

##DOC

=head2 drawEllipse

DESC Draw an ellipse at the specified coordinates
ARGS x: int, position of the center
ARGS y: int, position of the center
ARGS r1: float, the 'horizontal radius' of the arc
ARGS r2: float, the 'vertical radius' of the arc
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on
NOTE just a specification of the drawArc

=cut

sub drawEllipse{
    my ($self,$x,$y,$r1,$r2,$lineWidth,$strokecolor,$fillcolor,$pageNo) = @_;
    $self->drawArc($x,$y,$r1,$r2,0,360,$lineWidth,$strokecolor,$fillcolor,$pageNo);   
}

##DOC

=head2 drawPie

DESC Draw a pie at the specified coordinates
ARGS x: int, position of the center
ARGS y: int, position of the center
ARGS a: float, the 'horizontal radius' of the arc
ARGS b: float, the 'vertical radius' of the arc
ARGS alpha : float, the starting angle(degree) of the arc 
ARGS beta : float, the ending angle(degree) of the arc
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on
NOTE unlike arc, the function drawPie will draw line that reach the center of the ellipse,making the filling more like a real pie than the arc does

=cut

sub drawPie{
    my ($self,$x,$y,$a,$b,$alpha,$beta,$lineWidth,$strokecolor,$fillcolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,$x,$y);
    
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    $gfx->fillcolor($fillcolor) if $fillcolor;
    $gfx->pie(0,0,$a,$b,$alpha,$beta);
    
    if ($fillcolor){
        $gfx->fillstroke;    
    }
    else{
        $gfx->stroke;
    }        
    
    $self->_resetTransformation($gfx,$x,$y);
}

##DOC

=head2 drawPieChart

DESC Draw a pie chart at the specified coordinates
ARGS x: int, position of the center
ARGS y: int, position of the center
ARGS r1: float, the 'horizontal radius' of the arc
ARGS r2: float, the 'vertical radius' of the arc
ARGS values: list float, list of values to put into the pie chart (in format {String,float,color})
ARGS showString: boolean, whether or not we show the string in the pie
ARGS showValue: boolean, whether or not we show the values in the pie
ARGS pageNo (opt): int, the page to work on
NOTE a specification of the drawPie

=cut

sub drawPieChart{
    my ($self,$x,$y,$r1,$r2,$values,$showString,$showValue,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    my $sum = 0;
    
    foreach my $value(@$values){
        $sum += $value->{value};
    }
  
    my $curValue = 0;
    foreach my $value(@$values){
        my $ratio = ($value->{value} / $sum) * 360;
        
        $self->drawPie($x,$y,$r1,$r2,$curValue,$curValue + $ratio,1,$value->{color},$value->{color},$pageNo);    
        $curValue += $ratio;
    }
    
    if ($showString || $showValue){
        my $totalRad = 2 * PI();
        my $rotation = $self->_getRotation();
        $rotation = 0  unless $rotation;
        my $page = $self->_getPage($pageNo);
        my $gfx = $page->gfx;
        $self->_applyTransformation($gfx,$x,$y);
        
        my $curRad = 0;
        $gfx->fillcolor('black');
        my $font = $self->_getFont('Times-Roman');
        $gfx->font($font,15);
        foreach my $value(@$values){ 
            my $ratio = ($value->{value} / $sum) * $totalRad;
            my $newX = ($r1 * (cos(($ratio/2) + $curRad))) * 1.07;
            my $newY = ($r2 * (sin(($ratio/2) + $curRad))) * 1.07;
            
            my $align = 0;
            $align = 2 if (($ratio/2) + $curRad) >= ($totalRad / 4) && 
                          (($ratio/2) + $curRad) <= (3 * ($totalRad / 4));
            my $string = $value->{string} if $showString && !$showValue;
            $string = $value->{value} if !$showString && $showValue;
            $string = $value->{string} . '(' . $value->{value}  . ')' if $showString && $showValue;
# we use this instead of drawText so that we can rotate the text the right way.
            $gfx->move($newX,$newY);       
            $gfx->text($string)        if $align == 0;
            $gfx->text_center($string) if $align == 1;
            $gfx->text_right($string)  if $align == 2;           
 
            $curRad += $ratio;
        }     
        $self->_resetTransformation($gfx,$x,$y);
    }   
}

##DOC

=head2 drawPolygon

DESC Draw a polygon using the specified points.
ARGS points: list ref, a list of x and y value (x1,y1,x2,y2,x3,y3,....,xn,yn)
ARGS lineWidth: float, the thickness of the lines
ARGS strokecolor : string, the color to use for stroking
ARGS fillcolor : string, the color to use for filling ('',0 or undef will use no filling)
ARGS pageNo (opt): int, the page to work on
NOTE Since finding the center point of a polygon is an expensive work in term of cpu and time, we will center from the first given point.

=cut

sub drawPolygon{
    my ($self,$points,$strokecolor,$lineWidth,$fillcolor,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx = $page->gfx;
    
    $self->_applyTransformation($gfx,$points->[0],$points->[1]);
    my $nPoints = $self->_reformatPoints($points);
        
    $gfx->strokecolor($strokecolor);
    $gfx->linewidth($lineWidth);
    $gfx->fillcolor($fillcolor) if $fillcolor;
    
    $gfx->poly((@$nPoints,$nPoints->[0],$nPoints->[1])); # that way we know for sure it will close
    
    if ($fillcolor){
        $gfx->fillstroke;    
    }
    else{
        $gfx->stroke;
    }    
    
    $self->_resetTransformation($gfx,$points->[0],$points->[1]);
}        

##DOC

=head2 _reformatPoints

DESC Reformat the points in order to mbe able to apply transformation is needed.
ARGS points: list ref, a list of x and y value (x1,y1,x2,y2,x3,y3,....,xn,yn)
NOTE INTERNAL FUNCTION, do not use outside scope.

=cut

sub _reformatPoints{
    my ($self,$points) = @_;
    my @nPoints;
    
    for (my $i = 0; $i < @$points; $i++){
        if ($i % 2){
            push(@nPoints, $points->[$i] -$points->[1]);
        }
        else{
            push(@nPoints, $points->[$i] -$points->[0]);
        }    
    }
    
    return \@nPoints;
}

##DOC

=head2 drawImage

DESC Draw an imported image using the specified arguments
ARGS imagePath : string, the path to the image to inserted
ARGS x : int, position of the image
ARGS y : int, position of the image
ARGS scale:  float, the size modifier(size X scale) of the image, default is 1 
ARGS h: int, (opt), the height of the image
ARGS pageNo (opt): int, the page to work on
NOTE if scale only is defined, then scale IS a scaling factor. If h is defined too,scale is in fact the width to use

=cut

sub drawImage{
    my ($self,$imagePath,$x,$y,$scale,$h,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    
    my $page = $self->_getPage($pageNo);
    my $gfx  = $page->gfx;
       
    $imagePath =~ /^(.+)\.(\w+)$/;
    my ($name,$ext) = ($1,$2);
    my $imgObj = $self->_getImageObject($imagePath,$ext);
    
    my ($mw,$mh) = $self->_getCenterPointForImage($imgObj,$scale,$h);

    $self->_applyTransformation($gfx,$x + $mw,$y + $mh);
    
    unless ($h){
        $gfx->image($imgObj, -$mw,-$mh,$scale);
    }
    else{
        my $w = $scale;
        $gfx->image($imgObj, -$mw,-$mh,$w,$h);   
    }
    
    $self->_resetTransformation($gfx,$x + $mw,$y + $mh);
}

##DOC

=head2 _getImageObject

DESC Return the Image in PDF::Image Object
ARGS imagePath : string, the path to the image to inserted
ARGS ext : string, the extension of the file
NOTE INTERNAL FUNCTION: do not use outside of scope
NOTE Throws a Util::Error::RecordValidation if the file is not an image

=cut

sub _getImageObject{
    my ($self,$imagePath,$ext) = @_;
    
    my $PDF = $self->getPDF;
    if ($ext eq 'tiff'){
        return $PDF->image_tiff($imagePath);
    }
    elsif ($ext eq 'jpg' || $ext eq 'jpeg'){
        return $PDF->image_jpeg($imagePath);
    }
    elsif ($ext eq 'png'){
        return $PDF->image_png($imagePath);
    }
    elsif ($ext eq 'pnm'){
        return $PDF->image_pnm($imagePath);
    }
    elsif ($ext eq 'gif'){
        return $PDF->image_gif($imagePath);
    }
    else
    {
        throw Util::Error::RecordValidation('Unknown image Type');
    }
}

##DOC

=head2 _getCenterPointForImage

DESC Return the center point of the image depending of the modification 
ARGS imagePath : string, the path to the image to inserted
ARGS ext : string, the extension of the file
NOTE if the image has defined width and height, we just have to return the center of those coordinates. However, if if the coordinated are not forced, we must ask the image itself to give use its width and height
NOTE INTERNAL FUNCTION: do not use outside of scope


=cut

sub _getCenterPointForImage{
    my ($self,$imgObj,$scale,$h) = @_;
    
    if ($scale && $h){
        return ($scale/2,$h/2);
    }
    else{
        $scale = 1 unless $scale;
        return (($imgObj->width * $scale)/2, ($imgObj->height * $scale)/2);
    }    
}

##DOC

=head2 drawText

DESC Draw Text on the file according to the argument specified
ARGS text: string, the text to write.
ARGS font: string, the name of the font (must be within the list of available font
ARGS align: int, 0 or undef is left align, 1 is center and 2 if right
ARGS fontSize: int, the size of the font to use
ARGS x: int,
ARGS y: int,
ARGS pageNo (opt): int, the page to work on
NOTE if scale is defined, then neither w nor h must be defined

=cut

sub drawText{
    my ($self,$text,$font,$fontSize,$x,$y,$color,$align,$pageNo) = @_;
    $pageNo = $self->_getCurPage unless $pageNo; 
    $align = 0 unless $align;
        
    my $fontObj = $self->_getFont($font);
    my $page    = $self->_getPage($pageNo);
    my $gfx     = $page->gfx;
    
    $self->_applyTransformation($gfx,$x,$y);
    $gfx->fillcolor($color);
    $gfx->font($fontObj,$fontSize);
    
    if ($align == 1){
        $gfx->text_center($text); # centered
    }
    elsif($align == 2){
        $gfx->text_right($text);  #right aligned
    }
    else{
        $gfx->text($text); # left aligned
    }
    $self->_resetTransformation($gfx,$x,$y);
 
}

##DOC

=head2 importPage

DESC Import a page from another pdf file into this one
ARGS sourcepdfPath: string, the path of the source file
ARGS sourceIndex: int, the index of the page to take from the source (0 for last)
ARGS pageNo : int, position of the new page (before the PageNo'th page)
NOTE If the source PDF file have only one page, just leave sourceindex at 0. By leaving the soruceindex at 0, it automatically takes the last page (or the only one is this case)
NOTE Throws a Util::Error::RecordValidation if the page number is invalid

=cut

=cut

sub importPage{
    my ($self,$sourcepdfPath,$sourceindex,$pageNo) = @_;
    
    my $PDF = $self->getPDF;
    
    throw Util::Error::RecordValidation('Page Number is invalid')
        if $pageNo > $PDF->pages ||
           $pageNo < 0;
    
    my $sourcePDF = PDF::API2->open($sourcepdfPath);
    throw Util::Error::RecordValidation('Wrong source page number')
        if $sourceindex > $sourcePDF->pages || $sourceindex < 0;
    
    $PDF->importpage($sourcePDF, $sourceindex, $pageNo);
    $self->_setCurPage($pageNo);
    
    $sourcePDF->end;
}

'yatv';