package Util::Plates::LayoutRandomizer;

use strict;
use monadb::Constants;
use MixManip::Lims::MicroplateWrapper;

use constant BOX_DESIGN_ROWS4  => 4;
use constant BOX_DESIGN_COLS4  => 6;
use constant VERT_DESIGN_ROWS4 => 2;
use constant VERT_DESIGN_COLS4 => 12;
use constant HON_DESIGN_ROWS4  => 8;
use constant HON_DESIGN_COLS4  => 3;

use constant VERT_DESIGN_ROWS3     => 2;
use constant VERT_DESIGN_COLS3     => 12;
use constant VERT_DESIGN_HON_ROWS3 => 2;
use constant VERT_DESIGN_HON_COLS3 => 4;
use constant HON_DESIGN_ROWS3      => 8;
use constant HON_DESIGN_COLS3      => 4;
use constant TOTAL_LOAD_NBR3       => 32;

use Util::Class::Constr 'pre_process', 'initialization';

sub pre_process {
    my ($self, @args) = @_;

    return ();
}

sub initialization {
    my ($self) = @_;
}
my @DESIGN_TYPE4 = ('box', 'horizontal', 'vertical');
my @DESIGN_TYPE3 = ('horizontal', 'vertical');

#my @ROW_LABEL = ('A','B','C','D','E','F','G','H');

sub _getShortestSublist {
    my ($list) = @_;

    my $n = 100000;

    map({   my $l = @{$_};
              $n = $l if ($l < $n);
    } @{$list});

    return $n;
}

sub _pseudoTriplicateSignFunc {
    my ($wellContentW) = @_;

    my $cell = $wellContentW->getCellIngredient();

    my $groupExpCondition = $wellContentW->getExperimentConditionValueById(expc_GROUP());

    if (defined($groupExpCondition)) {
        return $cell . ':GROUP' . $groupExpCondition;
    }

    my $oligo = $wellContentW->getIngredients(wct_OLIGO());

    if ($oligo && @$oligo) {

        $oligo = $oligo->[0]->getName();

        return $cell . ':OLIGO' . $oligo;
    }

    my $cisplatin = $wellContentW->getIngredientByDesignId(wct_CHEMICAL_CHEMICAL(), cd_CISPLATIN());

    if ($cisplatin) {
        return $cell . ':CISPLATIN_OR_TRANSFECTIVE_AGENT';
    }

    my $transfect =
      $wellContentW->getIngredientByDesignType(wct_CHEMICAL_CHEMICAL(), cd_TYPE_TRANSFECTIVE_AGENT());

    if ($transfect) {
        return $cell . ':CISPLATIN_OR_TRANSFECTIVE_AGENT';
    }

    return $cell . 'CELL';
}

sub _splitLipoNplicates {
    my ($assays, $n) = @_;

    my @newLipoAssays = ();

    for my $a (@$assays) {

        my $m = @{$a};

        if ($m == $n) {
            next;
        }

        Util::DC::assertScalarsEqual($m % $n, 0,
            "$m control wells are not a multiple of $n, cannot divide plate into $n plica.");

        my $newAssaysToCreate = ($m / $n) - 1;

        for (my $k = 0; $k < $newAssaysToCreate; $k++) {

            my @newAssay = ();

            for (my $i = 0; $i < $n; $i++) {

                push(@newAssay, pop(@$a));
            }

            push(@newLipoAssays, \@newAssay);
        }    
    }

    for my $la (@newLipoAssays) {
        push(@$assays, $la);
    }
}

sub shuffle {
    my ($self, $plateIdOrBarcode) = @_;

    my $plate = MixManip::Lims::MicroplateWrapper::LoadIfExists($plateIdOrBarcode);

    my $gNpl = Util::Group::Build($plate->getNonEmptyWells(), [\&_pseudoTriplicateSignFunc]);

    my $assays = $gNpl->asNestedLists();

    my $n = _getShortestSublist($assays);

    _splitLipoNplicates($assays, $n);

    my $nAssays = @{$assays};

    if ($plate->getRowCount() != 8 || $plate->getColCount() != 12) {
        die "only 8x12 plates can be shuffled.";
    }

    my $emptyWells      = $plate->getEmptyWells()->toArray();
    my $wellsToDisplace = $nAssays * $n;
    my $totWells        = @$emptyWells + $wellsToDisplace;

    if ($totWells != 96) {
        die "wellsToDisplace + empty wells = $totWells, 96 is expected.";
    }

    my $layoutPlan = $self->generateLayoutPlan($n);

    my $displacedWells = [];

    # reposition assays :
    for (my $i = 0; $i < @$assays; $i++) {

        my $assay       = $assays->[$i];
        my $coordinates = $layoutPlan->[$i];

        die "replica count, and coordinate list size differ " . @{$coordinates}
          unless @$coordinates == @$assay;

        for (my $j = 0; $j < @$assay; $j++) {
            _reposition($assay->[$j], $coordinates->[$j]);
            push(@$displacedWells, $assay->[$j]);
        }
    }

    # reposition empty wells :
    for (my $i = 0; $i < $plate->getRowCount(); $i++) {

        for (my $j = 0; $j < $plate->getColCount(); $j++) {

            my $w = _takeWell($i, $j, $displacedWells);

            if (!$w) {
                $w = shift(@$emptyWells);
                $w->well()->row($i);
                $w->well()->col($j);
            }
        }
    }

    my $nDisplacedWellsRemaining = @{$displacedWells};
    my $nEmptyWells              = @{$emptyWells};

    Util::DC::assertScalarsEqual($nDisplacedWellsRemaining, 0,
        "$nDisplacedWellsRemaining wells were not displaced.");
    Util::DC::assertScalarsEqual($nEmptyWells, 0, "$nEmptyWells empty wells were not displaced.");

    $plate->visitWells(
        sub {
            shift->well()->update();
        }
    );
}

sub _takeWell {
    my ($i, $j, $displacedWells) = @_;

    for (my $k = 0; $k < @$displacedWells; $k++) {

        my $w = $displacedWells->[$k];

        if ($w->well()->row() == $i && $w->well()->col() == $j) {
            splice(@$displacedWells, $k, 1);
            return $w;
        }
    }

    return undef;
}

sub _reposition {
    my ($wellContentWrapper, $coordinate) = @_;

    $wellContentWrapper->well()->row($coordinate->[0]);
    $wellContentWrapper->well()->col($coordinate->[1]);
}

sub generateLayoutPlan {
    my ($self, $n) = @_;

    my $m = $self->generateLayoutMatrix($n);

    my $plan = [];

    for (my $i = 0; $i < @$m; $i++) {

        my $row = $m->[$i];

        for (my $j = 0; $j < @$row; $j++) {

            my $replicaIdx = $row->[$j];

            $replicaIdx--;

            my $coordinates = $plan->[$replicaIdx];

            if (!defined($coordinates)) {
                $coordinates = [];
                $plan->[$replicaIdx] = $coordinates;
            }

            push(@$coordinates, [$i, $j]);
        }
    }

    return $plan;
}

sub generateLayoutMatrix {
    my ($self, $n) = @_;

    my $rc = $n;

    if ($rc == 3) {
        return $self->generate3WellRandomPlate();
    }
    elsif ($rc == 4) {
        return $self->generate4WellRandomPlate();
    }
    else {
        die __PACKAGE__ . " not supported for replica cout of $rc";
    }
}

sub generate4WellRandomPlate {
    my ($self, $msg) = @_;
    my $designType = $DESIGN_TYPE4[int(rand(3))];

    my $plateStruct;
    if ($designType eq 'box') {
        $plateStruct = $self->generateBoxDesignPlate4();
    }
    elsif ($designType eq 'vertical') {
        $plateStruct = $self->generateVerticalDesignPlate4();
    }
    else {
        $plateStruct = $self->generateHorizontalDesignPlate4();
    }

    return $plateStruct;
}

sub generate3WellRandomPlate {
    my ($self, $msg) = @_;
    my $designType = $DESIGN_TYPE3[int(rand(2))];

    my $plateStruct;
    if ($designType eq 'vertical') {
        $plateStruct = $self->generateVerticalDesignPlate3();
    }
    else {
        $plateStruct = $self->generateHorizontalDesignPlate3();
    }

    return $plateStruct;
}

sub generateHorizontalDesignPlate3 {
    my ($self) = @_;
    my @plate;
    my $totalPos = HON_DESIGN_ROWS3 * HON_DESIGN_COLS3;
    my @assignPos;
    for (my $currPos = 1; $currPos <= $totalPos; $currPos++) {
        my $row = int(rand(HON_DESIGN_ROWS3));
        my $col = int(rand(HON_DESIGN_COLS3));
        my $pos = $row . "_" . $col;
        while (!$self->isEmptyPosition(\@assignPos, $pos)) {
            $row = int(rand(HON_DESIGN_ROWS3));
            $col = int(rand(HON_DESIGN_COLS3));
            $pos = $row . "_" . $col;
        }
        push(@assignPos, $pos);

        # now we have position, lets assign microplate sample order
        $self->assignHonPlatePos3(\@plate, $row, $col, $currPos);
    }
    return \@plate;
}

sub generateVerticalDesignPlate3 {
    my ($self) = @_;
    my @plate;
    my @loadNbrAssigned;

    # we need to assign 2 complete lines first
    my @possibleRows = (0, 3, 6);
    my @assignedRows;
    my $rowNbr = $possibleRows[rand(3)];
    push(@assignedRows, $rowNbr++);
    push(@assignedRows, $rowNbr);
    my @assignPos;
    for (my $currPos = 1; $currPos <= VERT_DESIGN_HON_ROWS3 * VERT_DESIGN_HON_COLS3; $currPos++) {
        my $row = $assignedRows[int(rand(scalar(@assignedRows)))];
        my $col = int(rand(VERT_DESIGN_HON_COLS3));
        my $pos = $row . "_" . $col;
        while (!$self->isEmptyPosition(\@assignPos, $pos)) {
            $row = $assignedRows[int(rand(scalar(@assignedRows)))];
            $col = int(rand(VERT_DESIGN_HON_COLS3));
            $pos = $row . "_" . $col;
        }
        push(@assignPos, $pos);

        # now we have position, lets assign microplate sample order
        my $loadNbr = $self->_getLoadNbr(\@loadNbrAssigned);
        $self->assignHonPlatePos3(\@plate, $row, $col, $loadNbr);
    }

    # find out wich rows are not assigned loading position
    my @unassignedRows;
    for (my $i = 0; $i < 8; $i++) {
        my $isAssigned = 0;
        foreach my $assigned (@assignedRows) {
            if ($assigned == $i) {
                $isAssigned = 1;
            }
        }
        if (!$isAssigned) {
            push(@unassignedRows, $i);
        }
    }

    # select to initial row for horizontal loading
    my @rowUnassigned2 = ($unassignedRows[0], $unassignedRows[3]);

    # lets assign the rest of the plate
    for (my $currPos = 1; $currPos <= VERT_DESIGN_ROWS3 * VERT_DESIGN_COLS3; $currPos++) {
        my $row = $rowUnassigned2[int(rand(scalar(@rowUnassigned2)))];
        my $col = int(rand(VERT_DESIGN_COLS3));
        my $pos = $row . "_" . $col;
        while (!$self->isEmptyPosition(\@assignPos, $pos)) {
            $row = $row = $rowUnassigned2[int(rand(scalar(@rowUnassigned2)))];
            $col = int(rand(VERT_DESIGN_COLS3));
            $pos = $row . "_" . $col;
        }
        push(@assignPos, $pos);

        # now we have position, lets assign microplate sample order
        my $loadNbr = $self->_getLoadNbr(\@loadNbrAssigned);
        $self->assignVertPlatePos3(\@plate, $row, $col, $loadNbr);
    }
    return \@plate;
}

sub _getLoadNbr {
    my ($self, $loadNbrAssigned) = @_;
    my $loadNbr = int(rand(TOTAL_LOAD_NBR3)) + 1;
    my $isOk    = 0;
    while (!$isOk) {
        my $isAlreadyUsed = 0;
        foreach my $assignedload (@$loadNbrAssigned) {
            if ($loadNbr == $assignedload) {
                $isAlreadyUsed = 1;
                last;
            }
        }
        if ($isAlreadyUsed) {
            $loadNbr = int(rand(TOTAL_LOAD_NBR3)) + 1;
        }
        else {

            # load number not used
            $isOk = 1;
        }
    }
    push(@$loadNbrAssigned, $loadNbr);
    return $loadNbr;
}

sub _getLinesAssigned {
    my ($self, $assignedRows, $row) = @_;
    my $linesAssigned = 0;
    foreach my $r (@$assignedRows) {
        if ($r > $row) {
            $linesAssigned++;
        }
    }
    return $linesAssigned;
}

sub isNewRow {
    my ($self, $assignedRows, $currentRow) = @_;
    foreach my $r (@$assignedRows) {
        if ($r == $currentRow) {
            return 0;
        }
    }
    return 1;
}

sub generateHorizontalDesignPlate4 {
    my ($self) = @_;
    my @plate;
    my $totalPos = HON_DESIGN_ROWS4 * HON_DESIGN_COLS4;
    my @assignPos;
    for (my $currPos = 1; $currPos <= $totalPos; $currPos++) {
        my $row = int(rand(HON_DESIGN_ROWS4));
        my $col = int(rand(HON_DESIGN_COLS4));
        my $pos = $row . "_" . $col;
        while (!$self->isEmptyPosition(\@assignPos, $pos)) {
            $row = int(rand(HON_DESIGN_ROWS4));
            $col = int(rand(HON_DESIGN_COLS4));
            $pos = $row . "_" . $col;
        }
        push(@assignPos, $pos);

        # now we have position, lets assign microplate sample order
        $self->assignHonPlatePos4(\@plate, $row, $col, $currPos);
    }
    return \@plate;
}

sub generateVerticalDesignPlate4 {
    my ($self) = @_;
    my @plate;
    my $totalPos = VERT_DESIGN_ROWS4 * VERT_DESIGN_COLS4;
    my @assignPos;
    for (my $currPos = 1; $currPos <= $totalPos; $currPos++) {
        my $row = int(rand(VERT_DESIGN_ROWS4));
        my $col = int(rand(VERT_DESIGN_COLS4));
        my $pos = $row . "_" . $col;
        while (!$self->isEmptyPosition(\@assignPos, $pos)) {
            $row = int(rand(VERT_DESIGN_ROWS4));
            $col = int(rand(VERT_DESIGN_COLS4));
            $pos = $row . "_" . $col;
        }
        push(@assignPos, $pos);

        # now we have position, lets assign microplate sample order
        $self->assignVertPlatePos4(\@plate, $row, $col, $currPos);
    }
    return \@plate;
}

sub generateBoxDesignPlate4 {
    my ($self) = @_;
    my @plate;
    my $totalPos = BOX_DESIGN_ROWS4 * BOX_DESIGN_COLS4;
    my @assignPos;
    for (my $currPos = 1; $currPos <= $totalPos; $currPos++) {
        my $row = int(rand(BOX_DESIGN_ROWS4));
        my $col = int(rand(BOX_DESIGN_COLS4));
        my $pos = $row . "_" . $col;
        while (!$self->isEmptyPosition(\@assignPos, $pos)) {
            $row = int(rand(BOX_DESIGN_ROWS4));
            $col = int(rand(BOX_DESIGN_COLS4));
            $pos = $row . "_" . $col;
        }
        push(@assignPos, $pos);

        # now we have position, lets assign microplate sample order
        $self->assignBoxPlatePos4(\@plate, $row, $col, $currPos);
    }
    return \@plate;
}

sub assignBoxPlatePos4 {
    my ($self, $plate, $row, $col, $pos) = @_;

    # x o
    # o o
    $plate->[$row * 2]->[$col * 2] = $pos;

    # o o
    # x o
    $plate->[($row * 2) + 1]->[$col * 2] = $pos;

    # o x
    # o o
    $plate->[$row * 2]->[($col * 2) + 1] = $pos;

    # o o
    # o x
    $plate->[($row * 2) + 1]->[($col * 2) + 1] = $pos;
}

sub assignHonPlatePos4 {
    my ($self, $plate, $row, $col, $pos) = @_;

    # x o o o
    $plate->[$row]->[$col * 4] = $pos;

    # o x o o
    $plate->[$row]->[($col * 4) + 1] = $pos;

    # o o x o
    $plate->[$row]->[($col * 4) + 2] = $pos;

    # o o o x
    $plate->[$row]->[($col * 4) + 3] = $pos;
}

sub assignVertPlatePos4 {
    my ($self, $plate, $row, $col, $pos) = @_;

    # x
    # o
    # o
    # o
    $plate->[$row * 4]->[$col] = $pos;

    # o
    # x
    # o
    # o
    $plate->[($row * 4) + 1]->[$col] = $pos;

    # o
    # o
    # x
    # o
    $plate->[($row * 4) + 2]->[$col] = $pos;

    # o
    # o
    # o
    # x
    $plate->[($row * 4) + 3]->[$col] = $pos;
}

sub assignHonPlatePos3 {
    my ($self, $plate, $row, $col, $pos) = @_;

    # x o o
    $plate->[$row]->[$col * 3] = $pos;

    # o x o
    $plate->[$row]->[($col * 3) + 1] = $pos;

    # o o x
    $plate->[$row]->[($col * 3) + 2] = $pos;
}

sub assignVertPlatePos3 {
    my ($self, $plate, $row, $col, $pos) = @_;

    # x
    # o
    # o
    $plate->[$row]->[$col] = $pos;

    # o
    # x
    # o
    $plate->[$row + 1]->[$col] = $pos;

    # o
    # o
    # x
    $plate->[$row + 2]->[$col] = $pos;
}

sub isEmptyPosition {
    my ($self, $assignPos, $pos) = @_;
    foreach my $apos (@$assignPos) {
        if ($pos eq $apos) {
            return 0;
        }
    }
    return 1;
}

1;
