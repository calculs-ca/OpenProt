
package Util::Reporting::Reports::PlateWorksheet;
use strict;
use MixManip::Lims::MicroplateWrapper;
use MixManip::Lims::WellContentWrapper;
use Util::Reporting::SimpleExcelReport;
use MixManip::Pipette;
use monadb::Constants;
use Util::Session;
use PalaceDB;

use Util::Class::Constr;

sub createReport {
    my ($self, $barcodeOrId) = @_;    

    my $plate = MixManip::Lims::MicroplateWrapper::LoadIfExists($barcodeOrId);
    
    if(!defined($plate)) {
        die "plate not found $barcodeOrId";    
    }

    my $report = Util::Reporting::SimpleExcelReport->new();

    $report->writeTitle('Plate ' . $plate->getBarcode());

    $report->setWidthOfColumnsByPixelSize(
        [30, 3, 3, 3, 3, 2, 5, 5, 5, 13]);

    my $tableHeater = [
        'siRNA/TOSS/drogues',
        'conc. stock',
        'unite',
        'conc./puit',
        'unite',
        'N',
        'vol final puit (uL)',
        'vol oligo total',
        'vol OPTI-MEM',
        'puits'
    ];

    my $g0 = Util::Group::Build(
        $plate->getNonEmptyWells(),
        [sub {shift->getCellIngredient()}, 
         \&MixManip::Lims::MicroplateWrapper::exactWellContentSigner]);

    my $goElements = $g0->elements();
    
    while($goElements->hasNext()) {
        
        my $groupeLigneesCells = $goElements->getNext();

        my $ingredientCell = $groupeLigneesCells->identity();
        my $cName = $ingredientCell->getName();
        
        $report->writeSectionTitle($ingredientCell->getName() . " : " . $ingredientCell->getBarcode());
        
        $report->writeTableHeaders($tableHeater);
        
        my $ligneesCells = $groupeLigneesCells->elements();
        while($ligneesCells->hasNext()) {
            
            my $nPlica = $ligneesCells->getNext();
            
            my $row = _untreatedOrLipoOrOligo($nPlica->elements()->getNext(), $nPlica);
            
            $report->writeRow($row);
        }
    }
    
    return $report;
}

sub _nPlicaSignFunc {
    my ($wellContentW) = @_;

    my $suffix = MixManip::Lims::MicroplateWrapper::exactWellContentSigner($wellContentW);
        
    my $cell = $wellContentW->getCellIngredient();

    my $cisplatin = $wellContentW->getIngredientByDesignId(wct_CHEMICAL_CHEMICAL(), cd_CISPLATIN());

    if ($cisplatin) {
        return "B" . $suffix;
    }

    my $oligo = $wellContentW->getIngredients(wct_OLIGO());

    if (defined($oligo) && @$oligo) {
        return "D" . $oligo->[0]->getName() . $suffix; 
    }

    my $transfect = $wellContentW->getIngredientByDesignType(wct_CHEMICAL(), cd_TYPE_TRANSFECTIVE_AGENT());

    if ($transfect) {
        return "C" . $suffix;
    }
    
    return "A" . $suffix;
}

sub _untreatedOrLipoOrOligo {
    my ($wellContentW, $nPlica) = @_;

    my $n = $nPlica->count();

    my $cell = $wellContentW->getCellIngredient();

    my $cisplatin = $wellContentW->getIngredientByDesignId(wct_CHEMICAL_CHEMICAL(), cd_CISPLATIN());

    my $oligo = $wellContentW->getIngredients(wct_OLIGO());

    if ($oligo && @$oligo) {
        $oligo = $oligo->[0];
    }
    else {
        $oligo = undef;
    }

    if ($cisplatin && !defined($oligo)) {
        return [
            $cisplatin->getName(),
            0, 'nM',
            0, 'nM',
            $n,
            $cisplatin->getQuantity()->count(),
            0, 0,
            getWellPosList($nPlica)
        ];
    }

    if (defined($oligo)) {
        return _createOligoRow($oligo, $nPlica, $wellContentW);
    }

    my $transfect = $wellContentW->getIngredientByDesignType(wct_CHEMICAL_CHEMICAL(), cd_TYPE_TRANSFECTIVE_AGENT());

    if ($transfect) {
        return [
            $transfect->getName(),
            0, 'nM',
            0, 'nM',
            $n,
            $transfect->getQuantity()->count(),
            0, 0,
            getWellPosList($nPlica)
        ];
    }
    
    return ['untreated ' . $cell->getName(),
            0, 'nM', 
            0, 'nM',
            $n,
            $wellContentW->getQuantity()->count(),
            0, 0,
            getWellPosList($nPlica)
    ];
}

sub getWellPosList {
    my ($nPlica) = @_;

    my @coordList = ();
    
    my $it = $nPlica->elements();
    
    while($it->hasNext()) {
        
        my $wcw = $it->getNext();
        push(@coordList, $wcw->getAlphaCoordinate());
    }

    return join(',', @coordList);
}


sub _createOligoRow {
    my ($ingredient, $nPlica, $wcw) = @_;

    my $n = $nPlica->count();
    my $volPuit = $wcw->getQuantity()->count();
    my $nombreDePuitsAugmente = $n * 1.2;

    my $vfIngredient =
        ($ingredient->getQuantity()->count() * $nombreDePuitsAugmente * $volPuit) / 
        ($ingredient->getStockConcentration()->count() * 1000);  

    my $vOptiMEM = ($nombreDePuitsAugmente * 25) - $vfIngredient;

    return [
        $ingredient->getName(),
        $ingredient->getStockConcentration()->count(),
        $ingredient->getStockConcentration()->unit(),
        $ingredient->getQuantity()->count(),
        $ingredient->getQuantity()->unit(),
        $n,
        $volPuit,
        $vfIngredient,
        $vOptiMEM,
        getWellPosList($nPlica)
    ];
}

1;
