package Util::Parser::IDTOligoSpecParser;

use Spreadsheet::ParseExcel;
use Util::DC;
use Util::PlateCoordinate;
use Util::Session;
use Util::OligoSequence;
use MixManip::Lims::MicroplateWrapper;
use monadb::Constants;
use PalaceDB;
use Moose;


sub TEST {
    
    my $dsn = "dbi:mysql:monadb:dev.riboclub.org";
    my $username = 'mona';
    my $password = 'm0n@Rib0';

    my $db = PalaceDB->connect($dsn, $username, $password, {RaiseError => 1});

    Util::Session::instance(Util::Session->new($db));

    my $files = [
        #'/home/maxime/idt-hit-expression-detection-take-2/CaroleRichard_4792567_1848453.XLS',
        #'/home/maxime/idt-hit-expression-detection-take-2/CaroleRichard_4792567_1848454.XLS',  
        '/home/maxime/idt-hit-expression-detection-take-2/CaroleRichard_4792567_1848455.XLS',  
        '/home/maxime/idt-hit-expression-detection-take-2/CaroleRichard_4792567_1848478.XLS'];

    my $experimentListBarcode = 'LI000419';

    #my $p = Util::Parser::IDTOligoSpecParser->new();
    #my $plates = $p->createPlatesForBSP($files, 156, 24);
    #my @plateIds = map {$_->{PSEUDO_COMMIT}->(); $_->microplate_id()} @$plates;

    #my @plateIds = (16066, 15214, 16067, 16068);

    #my $platePairs = matchPlates(\@plateIds, $experimentListBarcode);
}


=doc
  returns a DBIX microplate object, with a closure in PSEUDO_COMMIT hash entry,
  the object has no microplate_id (until PSEUDO_COMMIT is called) but has a barcode. 
=cut

sub createMotherPlate {
    my ( $self, $file, $operatorId, $wantedConcentrationPerWell ) = @_;


    printf STDERR "#############\nparsing $file\n###########\n";

    my $idtCompanyId = 26;
    my $rowCount = 8;
    my $colCount = 12;
    my $concentration_unit = 'uM';
    my $finalWellVolUnit = 'uL';

    if(! -r $file) {
        die "file $file not found or not readable.";        
    }

    my $workbook = Spreadsheet::ParseExcel::Workbook->Parse($file);
    print STDERR "got wbook\n";
#    require Data::Dump;
#    Data::Dump::dump ($workbook);

    my $sheet = $workbook->Worksheet('Worksheet');
#     print "got wsheet\n";

#     print "-- dumping\n";
#     require Data::Dump;
#     Data::Dump::dump ($sheet);
#     print "-- dumped\n";
    

    $sheet->{MaxRow} ||= $sheet->{MinRow};
    $sheet->{MaxCol} ||= $sheet->{MinCol};
#     print "-- dumping ref= ".$sheet->{Cells}[8][0]->{Val}."\n";
    Util::DC::assertScalarsEqual( $sheet->{Cells}[8][0]->{Val}, "Ref #" );
    Util::DC::assertScalarsEqual( $sheet->{Cells}[8][1]->{Val}, "Name" );
    Util::DC::assertScalarsEqual( $sheet->{Cells}[8][2]->{Val}, "Pos" );
# die();
    my $title      = $sheet->{Cells}[1][5]->{Val};
    my $idtBarCode = $sheet->{Cells}[2][8]->{Val};
    
    my $plateMatrix = [];
    
    for(my $i = 0; $i < $rowCount; $i++ ) {
        my $r = [];
        push(@$plateMatrix, $r);        
        for(my $j = 0; $j < $colCount; $j++ ) {            
            push(@$r, 0);    
        }
    }
            
    my $connection   = Util::Session::instance()->dbixConnection();
    
    my $_parserCallBack = sub {
        my ( $oligoBarcode, $wellPos, $sequence, $concentrationInNM ) = @_;                

        my $od = $connection->resultset('PalaceDB::Ingredients::OligoDesign')
          ->single( { barcode => $oligoBarcode } );

        my $oSeq = new Util::OligoSequence();
        $oSeq->setSequence($od->full_seq(), Util::OligoSequence::fullFormat);
        my $seqInDb = $oSeq->getSequence(Util::OligoSequence::basicFormat);

        if ( $seqInDb ne $sequence ) {
            die "sequences of oligo $oligoBarcode, differs with that of oligo design";
        }

        my $oo = $connection->resultset('PalaceDB::Ingredients::OligoOrder')->single(
            {
                company_id      => $idtCompanyId,
                oligo_design_id => $od->oligo_design_id()
            }
        );

        if ( !$oo ) {
            die "oligo order for oligo design "
              . $od->oligo_design_id()
              . " not found";
        }

        my $well = $connection->resultset('PalaceDB::Wells::Well')->new(
            {
                row          => $wellPos->row(),
                col          => $wellPos->col(),
                contaminated => 0,
                project_id   => 1,
                type         => 'empty'
            }
        );

        $plateMatrix->[$well->row()]->[$well->col()] = 1;
        
        my $finalWellVol = $concentrationInNM / $wantedConcentrationPerWell;
        $finalWellVol *= 1000; #en uL

        my $ob = _getOrCreateOligoBatch( $oo, $wantedConcentrationPerWell, $concentration_unit, $finalWellVol,  $finalWellVolUnit, $operatorId );

        my $wc = $connection->resultset('PalaceDB::Wells::WellContent')->new(
            {
                well_content_type_id => $od->getWellContentTypeId(),
                #volume_unit         => $finalWellVolUnit,
                volume               => $finalWellVol,           #
                concentration_unit   => $concentration_unit,     # aberation du lims : volume + concentration_unit ...
            }
        );

        return sub {
            my ($microplateId) = @_;

            $well->microplate_id($microplateId);
            $well->insert();
            my $wellId = $well->well_id();
            $ob->insert();
            $wc->well_id($wellId);
            my $obId = $ob->oligo_batch_id();
            $wc->distant_id($obId);
            $wc->insert();
        }
    };
    
    my @insertFuncs = ();
    
    my $concentrationInNM;
    
    foreach my $row ( 9 .. $sheet->{MaxRow} ) {
        $sheet->{MaxCol} ||= $sheet->{MinCol};

        my $oligoBarcode = $sheet->{Cells}[$row][1]->{Val};
        my $wellPos =
          Util::PlateCoordinate->new( $sheet->{Cells}[$row][2]->{Val} );                
        
        my $sequence = $sheet->{Cells}[$row][3]->{Val};
        
        $sequence =~ s/\ //g;
        
        my $tmpConcentrationInNM = $sheet->{Cells}[$row][12]->{Val};

        if($concentrationInNM) {
            if($tmpConcentrationInNM != $concentrationInNM) {
                my $rowMinusone = $row - 1;
                die "concentration row $row, col 12 is different than in row $rowMinusone, ".
                    "all wells must have the same concentration";
            }
        }
        
        $concentrationInNM = $tmpConcentrationInNM;
        
        my $insertFunc = $_parserCallBack->( $oligoBarcode, $wellPos, $sequence, $concentrationInNM );
        
        push( @insertFuncs, $insertFunc );
    }

    my $mp = $connection->resultset('PalaceDB::Microplate')->new(
        {
            barcode                     => "$idtBarCode", # on doit s'assurer de generer une string $idtBarCode 
                                                          # sinon MySql va faire la conversion ... wouach...
            content_default_volume_qty  => 100,
            content_default_volume_unit => 'ul',
            date                        => \'now()',
            deleted                     => 0,
            height                      => $rowCount,
            people_id                   => $operatorId,
            status                      => 'worked',
            title                       => $title,
            type                        => 'product',
            width                       => $colCount
        }
    );

    # le commit du BS :
    
    my $pseudoCommit = sub {
        
        eval {
        
            $mp->insert();
        };
        if($@) {
            my $msg = $@;
            print $msg;
            die $msg;
        }        
        
        my $mpId = $mp->microplate_id();
    
        # créer les puits vides :
        for(my $i = 0; $i < $rowCount; $i++ ) {                
            for(my $j = 0; $j < $colCount; $j++ ) {            
                if(! $plateMatrix->[$i]->[$j]) {
                    my $well = $connection->resultset('PalaceDB::Wells::Well')->new(
                        {   microplate_id => $mpId,
                            row           => $i,
                            col           => $j,
                            contaminated  => 0,
                            project_id    => 1,
                            type          => 'empty'
                        }
                    );
                    $well->insert();
                }
            }
        }
    
        map {$_->($mpId)} @insertFuncs;
    };
    
    $mp->{PSEUDO_COMMIT} = $pseudoCommit;
    
    return $mp;
}

=doc
sub _stuffDatabaseToColorWells {
    
    ->resultset('Wells::WellContentType');
    
    foreach my $wellContentType (@$wellContentTypes){
        
        
        PalaceDB::RedundORama::MicroplateDesignHasWellContentType
        
        push (@microplate_design_has_well_contents,
             $mdhwcAdaptor->getNewMicroplateDesignHasWellContentType(
                    WellContentTypeId         => $wellContentType->getId(),
                    Color                     => DFLT_WCT_COLORS()->[$wellContentType->getId()],
                    ObjRelatedByMicroplateId  => $microplate,
                    Included                  => 1,
                    Position                  => 'well'
                ));
    }
}
=cut

sub _getOrCreateOligoBatch {
    my ( $oligoOrder, $concentration, $concentration_unit, $finalWellVol, $finalWellVolUnit, $peopleId ) = @_;

    my $connection = Util::Session::instance()->dbixConnection();

    my $ob = $connection->resultset('PalaceDB::Ingredients::OligoBatch')->single(
        {
            oligo_order_id     => $oligoOrder->oligo_order_id(),
            concentration      => $concentration,
            concentration_unit => $concentration_unit,
            volume             => $finalWellVol,     # <-critere pas dans le lims
            volume_unit        => $finalWellVolUnit, # <-critere pas dans le lims
            deleted            => 0                  # <-critere pas dans le lims 
        }
    );

    return $ob if ($ob);

    my $oligoBarcode = $connection->createLimsBarcode('oligo_batch');

    $ob = $connection->resultset('PalaceDB::Ingredients::OligoBatch')->new(
        {
            oligo_order_id     => $oligoOrder->oligo_order_id(),
            concentration      => $concentration,
            concentration_unit => $concentration_unit,
            volume             => $finalWellVol,
            volume_unit        => $finalWellVolUnit,
            date      => \'now()',
            people_id => $peopleId,
            deleted   => 0,
            barcode => $oligoBarcode
        }
    );

    return $ob;
}
=z
package Util::Parser::IDTOligoSpecParser_SetOfPrimerPairs;
use Moose;

has '_forwardPLookup' => (is => 'ro');
has '_reversePLookup' => (is => 'ro');

sub BUILD {    
    my $self = shift;
    
    $self->_forwardPLookup({});
    $self->_reversePLookup({});
}

sub addHash4OligoIdPair {
    my ($self, $oligoDesignIdF, $oligoDesignIdR) = @_;
    my $o = {};
    $self->_forwardPLookup()->{$oligoDesignIdF} = $o;
    $self->_reversePLookup()->{$oligoDesignIdR} = $o;  
} 

sub getHash4OligoId {
    my ($self, $oligoDesignId) = @_;

    my $o = $self->_forwardPLookup()->{$oligoDesignId};
    return $o if($o);
    $o = $self->_reversePLookup()->{$oligoDesignId};
    return $o;
}

sub populateFromDB {
    my ($self, $experimentListBarcode) = @_;

    my $connection = Util::Session::instance()->dbixConnection();
 
    my $q = '
        select odF.oligo_design_id, odR.oligo_design_id
        from 
          list li,
          list_element le,
          list_element_type let,
          oligo_experiment_uses_oligo_design oeuodF,
          oligo_experiment_uses_oligo_design oeuodR,
          oligo_design odF,
          oligo_design odR     
        where 
          le.distant_id = oeuodF.oligo_experiment_id and
          le.distant_id = oeuodR.oligo_experiment_id and
          le.list_element_type_id = let.list_element_type_id and
          li.list_id = le.list_id and  
          oeuodF.oligo_design_id = odF.oligo_design_id and
          oeuodR.oligo_design_id = odR.oligo_design_id and
          odF.type = \'pcr_forward\' and
          odR.type = \'pcr_reverse\' and
          li.barcode = ?';

    my $dbh = $connection->getDBIConnection();
    
    my $res = $dbh->selectall_arrayref($q, undef, $experimentListBarcode);
    
    for my $r (@$res) {
        
        $self->addHash4OligoIdPair($r->[0], $r->[1]);
    }
}
=cut
# TEST();

1;
