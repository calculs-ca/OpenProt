package Util::ExperimentDesignUtil;

use strict;

use Spreadsheet::ParseExcel;
use Util::SpreadSheetUtil; # use to write the microplate Layout, 
use Util::ArrayUtil;
# use Util::OligoSequence;
use Util::Date;
use Error ':try';
use Util::Error::RecordValidation;
use Util::Error::IOException;
use base 'Exporter';

our @EXPORT = qw(getProductOrderFilesFromTabDelimitedFile
                 getOrderFileAndLayoutFromLIMS
                 getOrderFileAndLayoutFromTabDelimitedFiles);

use constant MICROPLATE_WIDTH       => 12;
use constant MICROPLATE_HEIGHT      => 8;
use constant ROBOT_PLATEHOLDER
    => ['P14','P15','P16',
        'P11','P12','P13',
        'P9','P10',
        'C01','C02','C03','C04','C05','C06','C07','C08','C09','C10',
        'D01','D02','D03','D04','D05','D06','D07','D08','D09','D10',]; # we cannot use the B caroussel
        
use constant STACKER_HOLDER         => ['P8','P4','P5','P6'];
use constant CAROUSSEL_ORDER        => {'A' => 'D','C' => 'A' ,'D' => 'C'}; # might be usefull.
##DOC

=head2 getProductOrderFileFromTabDelimitedFile

DESC Generate a product Order file from a tab delimited file (using jules's format)
ARGS path: a path to put the files in questions
ARGS oligoPositionFile: String list, a list of filenames containing oligo Position
RETV string: an Excel file that is a product order form
NOTE will throw an exception if more than 96 experiments

=cut

sub getProductOrderFilesFromTabDelimitedFile{
    my ($path,$oligoPositionFiles) = @_;
  
    my @orderFiles;
    my ($year,$month,$day) = Util::Date::getDate(1);
    
# values that will be sent to SpreadSheetUtil
    my $values = {      
        date             => $year . '-' . $month . '-' . $day,
        scale            => 25,
        purification     => 'std',
        plate            => 'deep',
        scheme           => 'row',
        shipping         => 'dry', 
        perwell          => 12 ,
        remainder        => 'plates',
        first_name       => 'Roscoe',
        last_name        => 'Klink',
        email            => 'roscoe.klink@usherbrooke.ca',
        company          => 'Universite de Sherbrooke',
        department       => 'Microbiologie',
        address          => '3001 12e Ave. Nord',
        city             => 'Sherbrooke, QC, J1H 5N4',
        province         => 'QC',
        contry           => 'Canada',
        investigator     => 'Abou Elela',
        ext              => '15873',
        phone            => '8193461110',
        fax              => '8195645392',
    };
    
    my @oligoPositions = _getOligoPositionsFromTabDelimitedFiles($oligoPositionFiles);
    my $splitOligosPosition = splitHashListByKey('plate_no',\@oligoPositions);
    
    foreach my $key(keys %$splitOligosPosition){
        my $productOrderFile = new Util::SpreadSheetUtil($path . '/IDT_Product_Order_' .$key .'.xls','IDT');
        $productOrderFile->writeIDTFormat($splitOligosPosition->{$key},$values);
        
        $productOrderFile->closeFile();

        push(@orderFiles,$productOrderFile->getBinaryContent);
    }
    
}

##DOC

=head2 getOrderFileAndLayoutFromLIMS

DESC Generates a list of input fields for the edit page
ARGS path: String, a path that can be used to store temporary files
ARGS oligoPositionFiles: String list, a list of filenames containing oligoPosition
ARGS experimentFiles: String list, a list of filenames containing experiment design
ARGS microplateLayout: String, a file name of a microplate layout file, Optional
RETV String, fileContent of the RO 
RETV String, fileContent of the new(or updated) microplate Layout
NOTE This takes filename and return file content. Reason is we never know if a specific directory is present in every computer that might need this API.
NOTE Throws a Util::Error::RecordValidation if the number of plates exceed 9

=cut

sub getOrderFileAndLayoutFromLIMS{
    my ($path,$nbPlates,$oligoPositionFiles,$experimentFiles,$microplateLayout) = @_;
    
    throw Util::Error::RecordValidation('Number of plates exceed physical limits of 9')
        if ($nbPlates + @$oligoPositionFiles) > @{ROBOT_PLATEHOLDER()};
    
    my @experiments    = _getExperimentsFromLIMS($experimentFiles);
    my @oligoPositions = _getOligoPositionsFromLIMS($oligoPositionFiles);

    return getOrderFileAndLayout($path,$nbPlates,\@experiments,\@oligoPositions,$microplateLayout);
}

##DOC

=head2 getOrderFileAndLayoutFromTabDelimitedFiles

DESC Generates a list of input fields for the edit page
ARGS path: String, a path that can be used to store temporary files
ARGS oligoPositionFiles: String list, a list of filenames containing oligoPosition
ARGS experimentFiles: String list, a list of filenames containing experiment design
RETV String, fileContent of the RO 
RETV String, fileContent of the new(or updated) microplate Layout
NOTE This takes filename and return file content. Reason is we never know if a specific directory is present in every computer that might need this API.
NOTE Throws a Util::Error::RecordValidation if the number of plates exceed 9

=cut

sub getOrderFileAndLayoutFromTabDelimitedFiles{
    my ($path,$nbPlates,$oligoPositionFiles,$experimentFiles) = @_;
    
    throw Util::Error::RecordValidation('Number of plates exceed physical limits of 9') 
        if ($nbPlates + @$oligoPositionFiles) > @{ROBOT_PLATEHOLDER()};
    
    my @experiments    = _getExperimentsFromTabDelimitedFiles($experimentFiles);
    my @oligoPositions = _getOligoPositionsFromTabDelimitedFiles($oligoPositionFiles);
    
    return getOrderFileAndLayout($path,$nbPlates,\@experiments,\@oligoPositions,undef);
}

##DOC

=head2 _getExperimentsFromLIMS

DESC Generate a hash list for the experiments
ARGS experimentFiles: String list, a list of filenames containing experiment design
RETV List, a list of experiments in Hash Ref format.
NOTE will throw a Util::Error::RecordValidation if no experiment file is provided
NOTE will throw a Util::Error::RecordValidation if more than 96 experiments
NOTE will throw a Util::Error::IOException if the experiment file can't be opened
NOTE will throw a Util::Error::RecordValidation if the experiment file is invalid

=cut

sub _getExperimentsFromLIMS{
    my ($experimentFiles) = @_;
    my @experiments;
    my $expCount = 0;
    my @expLines;
    my $fileFormat = 'old';
    
    throw Util::Error::RecordValidation('You need at least one experiment File') unless ($experimentFiles && @$experimentFiles);
    foreach my $experimentFile(@$experimentFiles){
        my $FH;
        my $fileContent;
        open (FH, $experimentFile) or throw Util::Error::IOException("Cannot open $experimentFile");
        while (my $content = <FH>) {
            
            $fileContent .= $content;
        }
        throw Util::Error::RecordValidation("Invalid experiment file") 
            if ($fileContent !~ /primer_pair/i);
        
        my @fileLines = split(/\n/,$fileContent);
        if ($fileContent =~ /Exp Summary/i){
            while ($fileLines[0] !~ /Exp Summary/i){
                shift(@fileLines);
            }
            $fileFormat = 'new';
        }
        
        shift(@fileLines); # remove the header line
        shift(@fileLines) if $fileFormat eq 'new'; # because it has 2 headers
        @expLines = (@expLines,@fileLines);
    }
    
    foreach my $expLine(@expLines){
        throw Util::Error::RecordValidation('Too many experiments. Maximum is 96') if ($expCount >= 96);
        
        unless (substr($expLine,0,1) eq '#'){
            my @values = split('\t',$expLine);
            my @primerPairs = split('->',$values[0]);
            next unless $values[0];
            my @primers = split('/',$primerPairs[0]);
            my @nestedPrimers;
            @nestedPrimers = split('/',$primerPairs[1]) if $primerPairs[1];
            
            push(@experiments,{primers        => \@primers,
                               expected_size  => $values[5]}) if ($fileFormat eq 'old');
            push(@experiments,{primers        => \@primers,
                               nested_primers => \@nestedPrimers,
                               expected_size  => $values[1]}) if ($fileFormat eq 'new');
            
            $expCount++;
        }
        
    }
    
    throw Util::Error::RecordValidation('No experiment found in experiment files') unless @experiments;
    return @experiments;
}

##DOC

=head2 _getExperimentsFromTabDelimitedFiles

DESC Generate a hash list for the experiments
ARGS experimentFiles: String list, a list of filenames containing experiment design
RETV List, a list of experiments in Hash Ref format.
NOTE will throw a Util::Error::RecordValidation if no experiment file is provided
NOTE will throw a Util::Error::RecordValidation if more than 96 experiments
NOTE will throw a Util::Error::IOException if the experiment file can't be opened
NOTE will throw a Util::Error::RecordValidation if the experiment file is invalid

=cut

sub _getExperimentsFromTabDelimitedFiles{
    my ($experimentFiles) = @_;
    my @experiments;
    my $expCount = 0;
    my @expLines;
    
    throw Util::Error::RecordValidation('You need at least one experiment File') unless ($experimentFiles && @$experimentFiles);
    foreach my $experimentFile(@$experimentFiles){
        my $FH;
        my $fileContent;
        open (FH, $experimentFile) or throw Util::Error::IOException("Cannot open $experimentFile");
        while (my $content = <FH>) {
            
            $fileContent .= $content;
        }
        throw Util::Error::RecordValidation("Invalid experiment file") 
            if ($fileContent !~ /pair/); # might change for something else
        
        my @fileLines = split(/\n/,$fileContent);
        shift(@fileLines); # remove the header line
        @expLines = (@expLines,@fileLines);
    }
    
    foreach my $expLine(@expLines){
        throw Util::Error::RecordValidation('Too many experiments. Maximum is 96') if ($expCount >= 96);
        
        unless (substr($expLine,0,1) eq '#'){
            my @values = split('\t',$expLine);
            my @primerPairs = split('/',$values[0]);
            my @primers = split('-',$primerPairs[0]);
            push(@experiments,{primers        => \@primers,
                               expected_size  => $values[1]});
            $expCount++;
        }
        
    }
    
    throw Util::Error::RecordValidation('No experiment found in experiment files') unless @experiments;
    return @experiments;
}

##DOC

=head2 _getOligoPositionsFromLIMS

DESC Generates a list of input fields for the edit page
ARGS experimentFiles: String list, a list of filenames containing experiment design
RETV List, a list of experiments in Hash Ref format.
NOTE will throw a Util::Error::RecordValidation if no file is provided
NOTE will throw a Util::Error::RecordValidation if the file is invalid

=cut

sub _getOligoPositionsFromLIMS{
    my ($oligoPositionFiles) = @_;
    my @oligoPositions;
    
    my $plateCount = 0;
    
    throw Util::Error::RecordValidation('You need at least one oligo position File') 
        unless ($oligoPositionFiles && @$oligoPositionFiles);
    foreach my $oligoPositionFile(@$oligoPositionFiles){
        throw Util::Error::RecordValidation('Too many primer Microplates') if ($plateCount >= 8); # arbitrary limit
        
        my $wBook = Spreadsheet::ParseExcel::Workbook->Parse($oligoPositionFile);
        throw Util::Error::RecordValidation('Invalid Oligo Position File') unless $wBook->{Worksheet};
        
        my $wSheet = $wBook->Worksheet(0); # get the first, and only, worksheet of the xls file
        
        my ($minRow,$maxRow) = $wSheet->RowRange();
        my $row = 1;
        my $plateName = $wSheet->Cell(0,0)->{Val} if $wSheet->Cell(0,0);
        
        while ($wSheet->Cell($row,2)->{Val} !~ /^[acgtuACGTU]+/){
            $row++;
        }# after we get through that
        
        while ($row <= $maxRow){
            push(@oligoPositions, { barcode    => $wSheet->Cell($row,0)->{Val},
                                    position   => $wSheet->Cell($row,1)->{Val},
                                    name       => $wSheet->Cell($row,3)->{Val},
                                    plate_no   => $plateCount,
                                    plate_name => $plateName,
                                  }) if($wSheet->Cell($row,0) && $wSheet->Cell($row,1) && $wSheet->Cell($row,3));
            $row++;
        } # we're done with one file once we are here

        $plateCount++;
    }
    
    throw Util::Error::RecordValidation('Could not find any oligo in position files') unless @oligoPositions;
    return @oligoPositions;
}

##DOC

=head2 _getOligoPositionsFromTabDelimitedFiles

DESC Generates a list of input fields for the edit page
ARGS experimentFiles: String list, a list of filenames containing experiment design
RETV List, a list of experiments in Hash Ref format.
NOTE will throw a Util::Error::RecordValidation if no file is provided
NOTE will throw a Util::Error::RecordValidation if the file is invalid
NOTE will throw a Util::Error::IOException if the file can't be opened

=cut

sub _getOligoPositionsFromTabDelimitedFiles{
    my ($oligoPositionFiles) = @_;
    my @oligoPositions;
    
    my $plateCount = 0;
    
    throw Util::Error::RecordValidation('You need at least one oligo position File') 
        unless ($oligoPositionFiles && @$oligoPositionFiles);
    foreach my $oligoPositionFile(@$oligoPositionFiles){
        throw Util::Error::RecordValidation('Too many primer Microplates') if ($plateCount >= 5); # arbitrary limit
        my $FH;
        my $fileContent;
        my $position = 0;
        
        open (FH, $oligoPositionFile) or throw Util::Error::IOException("Cannot open $oligoPositionFile");
        while (my $content = <FH>) {
            $fileContent .= $content;
        }
        throw Util::Error::RecordValidation("Invalid oligo Position file") 
            if ($fileContent !~ /primer/); # might change for something else
        
        my @fileLines = split(/\n/,$fileContent);
        shift(@fileLines); # remove the header line
        
        foreach my $fileLine(sort {$a cmp $b} @fileLines){
            my @values = split('\t',$fileLine);
#             my $seq = new Util::OligoSequence();
#             $seq->setSequence(uc($values[1]), Util::OligoSequence::basicFormat(),'D');
            push(@oligoPositions, { barcode    => 'unknown',
                                    position   => _getWellNameFromPosition($position),
#                                     sequence   => $seq->getSequence(Util::OligoSequence::IDTFormat()),
                                    name       => $values[0],
#                                     sort_name  => $values[0],
                                    plate_no   => $plateCount,
                                    plate_name => 'unknown',
                                  });
            
            $position++;
        }
        
        $plateCount++;
    }
    
    throw Util::Error::RecordValidation('Could not find any oligo in position files') unless @oligoPositions;
    return @oligoPositions;
}

##DOC

=head2 _getWellNameFromPosition

DESC Return the name of the well from a position number (from 0 to 95)
ARGS position: int, the file name of the file to analyse
RETV String, the name of the well

=cut

sub _getWellNameFromPosition{
    my ($position) = @_;
    
    my $letterIndex = int($position / 12);
    my $numberIndex = $position % 12;
    
    return chr($letterIndex + 65) . ($numberIndex + 1);
}

##DOC

=head2 _getAvailableWellsAndLayoutFile

DESC Generate the microplate Layout of available wells
ARGS microplateLayout: string, the file name of the file to analyse
RETV List, a list of sorted available wells 
NOTE will return everything is available if microplate Layout is undef
NOTE will throw a Util::Error::RecordValidation if the file is invalid
NOTE will throw a Util::Error::RecordValidation if layout is full

=cut


sub _getAvailableWellsAndLayoutFile{ 
    my ($microplateLayout,$path,$firstWell) = @_;
    my @wells;
    my $xlsLayout = new Util::SpreadSheetUtil($path . '/layout.xls','rogues_plate');
    
    if ($microplateLayout){
        my $wBook = Spreadsheet::ParseExcel::Workbook->Parse($microplateLayout);
        throw Util::Error::RecordValidation('Invalid Microplate Layout File') unless $wBook->{Worksheet};
        
        my $wSheet = $wBook->Worksheet(0);
        
        for (my $row = 0; $row < MICROPLATE_HEIGHT(); $row++){
            for (my $col = 0; $col < MICROPLATE_WIDTH(); $col++){
                if ($wSheet->Cell($row*3,$col) && $wSheet->Cell($row*3,$col)->{Val}){
                    my $primers = [$wSheet->Cell($row*3,$col)->{Val},
                                   $wSheet->Cell(($row*3)+1,$col)->{Val}];
                    my $experiment = {primers => $primers, 
                                      expected_size => $wSheet->Cell(($row*3)+2,$col)->{Val}};
                    my $well = {row => $row, col => $col};
                    
                    $xlsLayout->addNewWellOnLayout($experiment,$well);
                }
                else{
                    push(@wells, {row    =>    $row,
                                  col    =>    $col});
                }
            }
        }
    }
    else{
        $firstWell = [0,0] unless $firstWell;
        my ($firstRow,$firstCol) = @$firstWell;
       
        for (my $row = $firstRow;$row < 8;$row++){
            for (my $col = $firstCol; $col < 12; $col++){
                push(@wells, {row    =>    $row,
                              col    =>    $col});
            }
            $firstCol = 0
        }
    }
    
    throw Util::Error::RecordValidation('This microplate is already full') unless @wells;
    
    return (\@wells,$xlsLayout);
}

##DOC

=head2 getOrderFileAndLayout

DESC Generates a list of input fields for the edit page
ARGS experiments: String list, a list of filenames containing experiment design
ARGS oligoPositions: String list, a list of filenames containing oligoPosition
ARGS wellAvailable: String, a file name of a microplate layout file, Optional
RETV String, fileContent of the RO 
RETV String, fileContent of the new(or updated) microplate Layout
NOTE Once we are here, we already have all the oligo position in term of first, second, third plate, etc...

=cut

sub getOrderFileAndLayout{
    my ($path,$nbPlates,$experiments,$oligoPositions,$microplateLayout,$firstWell,$volume,$listOption,$preAirGap,$postAirGap) = @_;
    
    my @orders;
    $volume = 5 unless $volume;
    $preAirGap = 0 unless $preAirGap;
    $postAirGap = 0 unless $postAirGap;
    
    my ($availableWells,$xlsLayout) = _getAvailableWellsAndLayoutFile($microplateLayout,$path,$firstWell);
    
    my $caliperLayout = '';
    foreach my $experiment(@$experiments){
        my $well    = _getWellForExperiment($availableWells);

        $xlsLayout->addNewWellOnLayout($experiment,$well);
        $caliperLayout .= _createNewCaliperLayout($experiment,$well);
        
        unless ($experiment->{skip}){
            my $sources = _getSourcesForExperiment($oligoPositions,$experiment,$listOption);
            push(@orders, _createNewOrders($sources,$nbPlates,$well));
            
        }
    }
    my @sortedOrders = sort {(_sortOrders($a,$b))} @orders;
    $xlsLayout->closeFile();
    
    my $scicloneOrders = _convertOrdersToScicloneOrders(\@sortedOrders,$volume,$preAirGap,$postAirGap);
    
    return (_optimizeOrders(\@sortedOrders),$xlsLayout->getBinaryContent,_fillCaliperLayout($caliperLayout),$scicloneOrders);
}

##DOC

=head2 _getSourcesForExperiment

DESC Retrived the position of the oligos from the oligoPositions
ARGS oligoPositions, list ref, a list of available oligos
ARGS experiment, hash ref, the experiment we want to perform
RETV List: A list of oligos position that match the search
NOTE will throw an Util::Error::RecordValidation one of the oligos cannot be found.

=cut

sub _getSourcesForExperiment{
    my ($oligoPositions,$experiment,$listOption) = @_;
    my @matchedOligoPositions;
    
    my $match;
    my $oligosToFind = $experiment->{primers};
    if ($listOption eq 'product_microplate'){
        foreach my $oligoToFind(@$oligosToFind){
            foreach my $oligoPosition(@$oligoPositions){
                if ($oligoToFind eq $oligoPosition->{barcode} ||
                    $oligoToFind eq $oligoPosition->{name}){
                    $match = $oligoPosition;
                    last;
                }
            }
            throw Util::Error::RecordValidation('No Match For Oligo ' . $oligoToFind) unless $match;
            push (@matchedOligoPositions, $match);
        }
    }
    elsif($listOption eq 'primer_set_plate'){
        my $key = join('/', sort @$oligosToFind);;
        foreach my $oligoPosition(@$oligoPositions){
            if ($key eq $oligoPosition->{barcode} ||
                $key eq $oligoPosition->{name}){
                $match = $oligoPosition;
                last;
            }
        }
        throw Util::Error::RecordValidation('No Match For Oligo ' . $key) unless $match;
        push (@matchedOligoPositions, $match);

    }
    
    return \@matchedOligoPositions;
}

##DOC

=head2 _getWellForExperiment

DESC Retrived the position of the oligos from the oligoPositions
ARGS wellAvailables; the list of available wells
RETV hash ref, the next well available.
NOTE will throw a Util::Error::RecordValidation if no well are availables.

=cut

sub _getWellForExperiment{
    my ($availableWells) = @_;
    
    throw Util::Error::RecordValidation('Not enough well availables on this microplate') 
        unless $availableWells && @$availableWells;
    
    return shift(@$availableWells);
}

##DOC

=head2 _createNewOrders

DESC Create new robot orders for one well and many sources(usually 2)
ARGS sources: list ref, the list of sources
ARGS well: hash ref, the well to use as destination
RETV hlist: new orders

=cut

sub _createNewOrders{
    my ($sources,$nbPlates,$well) = @_;
    my @orders ;
    
    my @plateHolders = @{ROBOT_PLATEHOLDER()};
    my @expHolders;
    my $wellPos = _getWellPositionFromWell($well);
    for (my $i =0; $i < $nbPlates;$i++){
        $expHolders[$i] = $plateHolders[$i];
    }
    
    foreach my $source(@$sources){
        my $sourcePos = _getSourcePosition($source,$nbPlates);
            for (my $i = 0; $i < $nbPlates;$i++){
                my %source = %{$sourcePos};
                my $wellPos = {holder => $expHolders[$i], well => $wellPos};
                push(@orders, {source => \%source, destination => $wellPos, nbWell => 1});
            }
    }
    
    return @orders;
}


##DOC

=head2 _createNewCaliperLayout

DESC Create a caliper Layout line 
ARGS experiment, the oligos to insert and the expected sized
ARGS well: hash ref, the well to use as destination
RETV hlist: new orders

=cut

sub _createNewCaliperLayout{
    my ($experiment,$well) = @_;
    
    my @expectedSizes = $experiment->{expected_size} =~ /(\d+)/g;
    if ($experiment->{nested_primers} && @{$experiment->{nested_primers}}){
        return $experiment->{primers}->[0] . '+' . $experiment->{primers}->[1] . '/' . 
               $experiment->{nested_primers}->[0] . '+' . $experiment->{nested_primers}->[1] . ',,' . 
               join(';',@expectedSizes) . ",0,10\r\n";    
    }
    else{
        return $experiment->{primers}->[0] . '+' . $experiment->{primers}->[1] . ',,' . 
               join(';',@expectedSizes) . ",0,10\r\n";
    }
}

##DOC

=head2 _fillCaliperLayout

DESC Fill the caliper layout with empty well
ARGS caliperLayout: string, the file to finish
RETV string, the full caliper layout file

=cut

sub _fillCaliperLayout{
    my ($caliperLayout) = @_;
    
    my $nbLines = scalar(split(/\n/,$caliperLayout));
    
    for (my $i = $nbLines;$i < 96;$i++){
        $caliperLayout .= "EmptyWell,,,0,10\r\n";
    }
    return $caliperLayout;
}

##DOC

=head2 _getSourcePosition

DESC Create new robot orders for one well and many sources(usually 2)
ARGS sources: list ref, the list of sources
ARGS well: hash ref, the well to use as destination
RETV hlist: new orders

=cut

sub _getSourcePosition{
    my ($source,$nbPlates) = @_;
 
    my $plateHolder = ROBOT_PLATEHOLDER()->[$source->{plate_no} + $nbPlates];
    throw Util::Error::RecordValidation('Number of plates exceed physical limits')
        unless $plateHolder;
    my $wellPos = _getWellPositionFromSource($source);
    my %hash = (rawholder => $source->{plate_no} + $nbPlates, holder => $plateHolder, well => $wellPos);
    return \%hash;
}

##DOC

=head2 _getWellPositionFromWell

DESC Create new robot orders for one well and many sources(usually 2)
ARGS sources: list ref, the list of sources
ARGS well: hash ref, the well to use as destination
RETV hlist: new orders

=cut

sub _getWellPositionFromWell{
    my ($well) = @_;

    return ($well->{row} * MICROPLATE_WIDTH()) + 
            $well->{col} + 
            1; # we want from 1 to 96 and not from 0 to 95, hence the +1
    
}

##DOC

=head2 _getWellPositionFromSource

DESC Create new robot orders for one well and many sources(usually 2)
ARGS sources: list ref, the list of sources
ARGS well: hash ref, the well to use as destination
RETV hlist: new orders

=cut

sub _getWellPositionFromSource{
    my ($source) = @_;
    
    my $row = ord(substr($source->{position},0,1)) - 65;
    my $col = substr($source->{position},1);

    return ($row * MICROPLATE_WIDTH()) + 
            $col; # we already have the "+1" here somehow
    
}

##DOC

=head2 _convertOrdersToScicloneOrders

DESC Create a set or Robot Order for the Robotic Platform.
ARGS sources: list ref, the list of sources
RETV hlist: new orders
NOTE The new robotic platform orders are somewhat different from the Biomek one. They are much more flexible in term of what we could do, but in the end, it makes them more complex to manage.


=cut

sub _convertOrdersToScicloneOrders{
    my ($sortedOrders,$volume,$preAirGap,$postAirGap) = @_;
    
    my $tipColumn = 0;
    my $tipPlate = 0;
    my $str;
    my @aspirateCommands;
    my @dispenseCommands;
    for (my $i = 0; $i < @$sortedOrders; $i++){ # we must split eac
        if ($i && ($i % 8) == 0){ # once we get to a multiple or 8 (0 included) we must unload and load tips. Should we put the dispense here to? 
            $str .= _addLoadTips($tipPlate,$tipColumn);
            $str .= _addAspirate(\@aspirateCommands,$volume,$preAirGap,$postAirGap);
            $str .= _addDispense(\@dispenseCommands,$volume + $preAirGap + $postAirGap);
            $str .= _addUnloadTips();
            $tipColumn++;
            if ($tipColumn == 12){
                $tipPlate++;
                $tipColumn = 0;
            }
            @aspirateCommands = ();
            @dispenseCommands = ();
        }
        push(@aspirateCommands,$sortedOrders->[$i]);
        push(@dispenseCommands,$sortedOrders->[$i]);
    }
    if (@aspirateCommands && @dispenseCommands){
        $str .= _addLoadTips($tipPlate,$tipColumn);
        $str .= _addAspirate(\@aspirateCommands);
        $str .= _addDispense(\@dispenseCommands);
        $str .= _addUnloadTips();    
    }
    
    return $str;
}

sub _addLoadTips{
    my ($tipPlate,$tipColumns) = @_;
    my $str;
    $str .= "TL;FullLayout Tip" . ($tipPlate+1) . ';' . ($tipColumns+1) . ";\r\n";
    
    return $str;
}

sub _addUnloadTips{
    my $str;
    
    $str .= "TS;\r\n";
    return $str;
}

sub _addAspirate{
    my ($commands,$volume,$preAirGap,$postAirGap) = @_;
    my $str;
    #
    for (my $i = 0; $i < @$commands; $i++){
        $str .= "BCG;\r\n";
        my $command = $commands->[$i];
        $str .= "A;FullLayout " . _convertDeck($command->{source}->{rawholder}) . ';' . 
                _convertWell($command->{source}->{well}) . ';' . $volume . ';' . ';' .  
                '0;' . 'Default;' .
                $preAirGap . ';'  . $postAirGap . ';' . "0;0;" . ($i+1) . ";\r\n";
        $str .= "ECG;\r\n";                
    }
    #
    return $str;
}

sub _addDispense{
    my ($commands,$volume) = @_;
    my $str;
    #$str .= "BCG;\r\n";
    for (my $i = 0; $i < @$commands; $i++){
        $str .= "BCG;\r\n";
        my $command = $commands->[$i];
        $str .= "D;FullLayout Dest" . ';' . 
                _convertWell($command->{destination}->{well}) . ';' . $volume. ';' . ';' .  
                '0;' . 'Default;' . "0;0;" . ($i+1) . ";\r\n";
        $str .= "ECG;\r\n";                
    }
    #$str .= "ECG;\r\n";
    return $str;  
}

sub _convertDeck{
    my $holder = shift;
    my $deck = 'Src' . ($holder+1);
    
    return $deck;
    
}

sub _convertWell{
    my $wellNo = shift;
    my $newNo;
    
    my $row = int(($wellNo-1) / 12);
    my $col = ($wellNo-1) % 12;

    return (($col * 8) + $row +1);
}

##DOC

=head2 _optimizeOrders

DESC Create new robot orders for one well and many sources(usually 2)
ARGS sources: list ref, the list of sources
ARGS well: hash ref, the well to use as destination
RETV hlist: new orders

=cut

sub _optimizeOrders{
    my ($sortedOrders) = @_;
    
    my $str = "srcPlate,srcWell,desPlate,desWell,needReload,isPop,isMove,isPush\r\n";
    my $nbTips = 0;
    
    
    my @optOrders;
   
    for (my $i = 0; $i < (@$sortedOrders -1); $i++){
        my $cOrder = $sortedOrders->[$i];
        my $nOrder = $sortedOrders->[($i+1)];

        if ($cOrder->{destination}->{holder} eq $nOrder->{destination}->{holder} &&
            $cOrder->{destination}->{well} == $nOrder->{destination}->{well} &&
            $cOrder->{source}->{holder} eq $nOrder->{source}->{holder}){

            $nOrder->{source}->{well} = $cOrder->{source}->{well} . ',' . $nOrder->{source}->{well};
            $nOrder->{nbWell} = $cOrder->{nbWell} + $nOrder->{nbWell} ;
  
        }
        else{
            push(@optOrders, $cOrder);
        }
    }
    push(@optOrders,$sortedOrders->[@$sortedOrders -1]);
#add the last order

    addCarousselOrders(\@optOrders);

    foreach my $order(@optOrders){
        if ($order->{is_caroussel}){
            if ($order->{unstack}){
                $str .= $order->{stack_id} . ',,' . $order->{destination} . ',,false,true,false,false';
            }
            elsif ($order->{move}){ # we are returning into the caroussel ???
                $str .= $order->{source} . ',,' . $order->{destination} . ',,false,false,true,false';
            }
            elsif ($order->{restack}){
                $str .= $order->{source} . ',,' . $order->{stack_id} . ',,false,false,false,true';
            }
            $str .= "\r\n";
            
        }
        else{     
            my $needReload = 'false';
            if ($nbTips >= 96){
                $nbTips -= 96;
                $nbTips = 0 if $nbTips < 0;
                $needReload = 'true';
            }
            $nbTips += $order->{nbWell};
            
            $str .= $order->{source}->{holder}      . ',"' . $order->{source}->{well} . '",' . 
                    $order->{destination}->{holder} . ',' . $order->{destination}->{well} . ','; 
            $str .= "$needReload,false,false,false\r\n";
        }
        
    }

    return $str;
}

sub addCarousselOrders{ # this iwll have to change for the new caroussel ordering..
    my ($optOrders) = @_;

    my $stackerHolder = STACKER_HOLDER();
    my @carousselOrders;
    my @newOrders;

    my $i = 0;
    
    while ($i < @$optOrders){
        if ($optOrders->[$i]->{source}->{holder} =~ /^[A|B|C|D]\d+$/){
            push(@carousselOrders, splice(@$optOrders,$i,1));
        }
        else{
            $i++;
        }
    }
    
    my @sortedCaroussel = sort {(_sortCarousselOrder($a,$b))} @carousselOrders;
    #push(@sortedCaroussel, {exitCaroussel => 1 });
    my $curLetter = '';
    my $curNumber = 0;

    foreach my $order(@sortedCaroussel){
        my ($let,$num);
        
        $order->{source}->{holder} =~ /([A-D])(\d+)/;
        $let = $1;
        $num = $2;
       
        #if ($curLetter ne $let || $order->{exitCaroussel}){ # this mean we're over, will have to remove that
        #    if ($curLetter){
        #        push(@newOrders, {is_caroussel      => 1,
        #                          restack           => 1,
        #                          source            => $stackerHolder->[0],
        #                          stack_id          => $curLetter});
        #        for (my $i = $curNumber-1; $i > 0; $i--){
        #            push(@newOrders, {is_caroussel      => 1,
        #                             restack           => 1,
        #                             source            => $stackerHolder->[$i],
        #                             stack_id          => $curLetter});
        #        }
        #    }
        #    last if $order->{exitCaroussel};
        #    $curLetter = $let;
        #    $curNumber = 0;
        #} 

        if ($curLetter ne $let || $curNumber != $num){ # we need to unstack a plate from the caroussel and move any other in the way
            push(@newOrders, {is_caroussel      => 1,
                              restack           => 1,
                              source            => $stackerHolder->[0],
                              stack_id          => CAROUSSEL_ORDER()->{$curLetter}}) if $curNumber;
            $curNumber = $num;
            $curLetter = $let;
            push(@newOrders, {is_caroussel     => 1,
                              unstack          => 1,
                              stack_id         => $curLetter,
                              destination      => $stackerHolder->[0]});

        }

        my $newOrder = {source      => {holder => $stackerHolder->[0],
                                        well   => $order->{source}->{well}},
                        destination => $order->{destination},
                        nbWell      => $order->{nbWell}}; # this is the cherry picking part so we'll have to keep it
        push(@newOrders,$newOrder);                         
        
    }

    
    push(@$optOrders,@newOrders);

}

sub _sortCarousselOrder{
    my ($a,$b) = @_;

    return (($a->{source}->{holder}) cmp ($b->{source}->{holder}));
    
}

##DOC

=head2 _sortOrders

DESC Function used in the sorting of orders
ARGS a : hash ref, the first order to sort
ARGS b : hash ref, the second order to sort
RETV int, a sorting index.

=cut

sub _sortOrders{
    my ($a,$b) = @_;
    
    return (($a->{destination}->{holder}) cmp ($b->{destination}->{holder})) 
        if (($a->{destination}->{holder}) cmp ($b->{destination}->{holder}));
    return (($a->{destination}->{well})   <=> ($b->{destination}->{well}))
        if (($a->{destination}->{well})   <=> ($b->{destination}->{well}));
    
    return (($a->{source}->{holder}) cmp ($b->{source}->{holder})) 
        if (($a->{source}->{holder}) cmp ($b->{source}->{holder}));
    return (($a->{source}->{well})   <=> ($b->{source}->{well})); 
#         if (($a->{source}->{well})   <=> ($b->{source}->{well}));
    
    return 0;
    
}

1;