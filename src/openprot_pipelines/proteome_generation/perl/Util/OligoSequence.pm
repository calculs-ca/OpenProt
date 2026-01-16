package Util::OligoSequence;
use strict;
use warnings;
use Error qw(:try);
use Util::Error::RecordValidation;
use Util::ArrayUtil;

use constant JUNCTION_MOD => 'j';
use constant JUNCTION_BASE => 'J';
use constant JUNC_OLIGO_NB_OF_BASE_PER_PART => 20;


#m for 2'Ome
#D for DNA
#R for RNA
#N for LNA
#d for Phosphorothioate DNA
#p for PNA
#P for amino acids
#f for FANA
#F for Phosphorothioate FANA
#a for ANA
#l for linker
#j for junction (for oligos targetting the junction between exons)

my %_modsInternal = (
    'm' => "2'0Me",
    'M' => "Phosphorothioate 2'OMe",
    'D' => "DNA",
    'd' => "Phosphorothioate DNA",
    'N' => 'LNA',
    'R' => "RNA",
    'r' => "Phosphorothioate RNA",
    'p' => "PNA",
    'P' => "Peptide",
    'f' => "FANA",
    'F' => "Phosphorothioate FANA",
    'a' => "ANA",
    'l' => "Linker",
    'j' => 'Junction',
    'X' => "Catalog Number",
);
my %_modsInternalReverse;    #Filled on first use

# yes they are useful ...
my %_iupac_bases = 
(
    R => 1, # A or G
    Y => 1, # C or T
    S => 1, # G or C
    W => 1, # A or T
    K => 1, # G or T
    M => 1, # A or C
    B => 1, # C or G or T (not A)
    D => 1, # A or G or T (not C)
    H => 1, # A or C or T (not G)
    V => 1, # A or C or G (not T)
    N => 1, # any base
);

my %_dnaMods = ('d' => 1, 'D' => 1, 'L' => 1);
my %_dnaBases = ('A' => 1, 'C' => 1, 'G' => 1, 'T' => 1, %_iupac_bases);

my %_peptideMods = ('P' => 1);
my %_peptideBases = (
    'A' => 1,
    'C' => 1,
    'D' => 1,
    'E' => 1,
    'F' => 1,
    'G' => 1,
    'H' => 1,
    'I' => 1,
    'K' => 1,
    'L' => 1,
    'M' => 1,
    'N' => 1,
    'P' => 1,
    'Q' => 1,
    'R' => 1,
    'S' => 1,
    'T' => 1,
    'V' => 1,
    'W' => 1,
    'Y' => 1
);

my %_rnaMods = ('m' => 1, 'R' => 1, 'M' => 1, 'r' => 1);
my %_rnaBases = ('A' => 1, 'C' => 1, 'G' => 1, 'U' => 1, %_iupac_bases);

my %_drnaMods = ('p' => 1, 'f' => 1, 'a' => 1, 'F' => 1);
my %_drnaBases = ('A' => 1, 'C' => 1, 'G' => 1, 'U' => 1, 'T' => 1);

my %_linkerMods  = ('l' => 1);
my %_linkerBases = ('L' => 1);

my %_junctionMods  = ('j' => 1);
my %_junctionBases = ('J' => 1);

my %_mods5Prime = ('FAM'   => "6-FAM",
                    'HEX'   => 'HEX',
                   'TAMRA' => "TAMRA",
                   'JOE'   => "JOE",
                   'Alexa488' => 'Alexa488',
                   'Amino Modifier C6' => 'Amino Modifier C6');
                   
my %_mod5sPrimeCoded = ('FAM'    => '56-FAM',
                        'HEX'   => '5HEX',
                       'TAMRA'  => '56TAMN', # really not sure...
                       'JOE'    => '56-JOEN',
                       'Alexa488' => '5Alex488',
                       'Amino Modifier C6' => '5AmMC6');
                       
my %_mods5PrimeReverse;    #Filled on first use

my %_mods3Prime = ('iDT'     => "Inverted deoxythymidine",
                   'dabcyl'  => "Dabcyl",
                   'FAM'     => "FAM",
                   'MGBNFQ'      => 'Molecular-Groove Binding Non-fluorescence Quencher',
                   'IABlkFQ'    => "3' Iowa Black FQ",
                   'TAMRA'   => "TAMRA",
                   "3'-hexanediol" => "3'-hexanediol");
                   
my %_mods3PrimeCoded = ('iDT'     => "3InvdT",
                        'dabcyl'  => "3Dab",
                        'FAM'     => "36-FAM",
                        'MGBNFQ'      => 'MGBNFQ',
                        'IABlkFQ'    => "3IABlkFQ",
                        'TAMRA'   => "36-TAMSP",
                        "3'-hexanediol" => '3C6');
                   
my %_mods3PrimeReverse;    #Filled on first use
my @_statuses = ('to_order', 'ordered', 'received', 'cancelled');

##DOC

=head2 

DESC 
ARGS 
RETV 
NOTE 

=cut

sub new {
    my ($class) = @_;
    my $self = {};
    $self = bless($self, $class);
    return $self;
}

sub modsInternal {
    return \%_modsInternal;
}

sub statuses {
    return \@_statuses;
}

sub mods5Prime {
    return \%_mods5Prime;
}

sub mods3Prime {
    return \%_mods3Prime;
}

sub IDTFormat{
    return 'IDT';   
}

sub CodedFormat{
    return 'Coded';
}

sub humanFormat {
    return 'human';
}

sub fullFormat {
    return 'full';
}

sub basicFormat {
    return 'basic';
}

sub modInternalFromName {
    my ($self, $name) = @_;
    %_modsInternalReverse = reverse(%_modsInternal)
      unless %_modsInternalReverse;
    return $_modsInternalReverse{$name};
}

sub mod5PrimeFromName {
    my ($self, $name) = @_;
    %_mods5PrimeReverse = reverse(%_mods5Prime)
      unless %_mods5PrimeReverse;
    return $_mods5PrimeReverse{$name};
}

sub mod3PrimeFromName {
    my ($self, $name) = @_;
    %_mods3PrimeReverse = reverse(%_mods3Prime)
      unless %_mods3PrimeReverse;
    return $_mods3PrimeReverse{$name};
}

sub isValidEnum {
    my $value   = shift;
    my $enumRef = shift;

    foreach my $enumValue (@$enumRef) {
        return 1 if ($enumValue eq $value);
    }
    return 0;
}

sub isValidMod5Prime {
    my $mod5Prime = shift;
    
    return 1 if (!$mod5Prime);
    return defined($_mods5Prime{$mod5Prime});
}

sub isValidMod3Prime {
    my $mod3Prime = shift;
    return 1 if !$mod3Prime;
    return defined($_mods3Prime{$mod3Prime});
}

sub isValidInternalMod {
    my $self = shift;
    my $mod = shift;
    return 1 if $mod =~ /(\[|\])/;
    return defined($_modsInternal{$mod});
}

sub isValidBase {
    my $base = shift;
    my $mod  = shift;
    return 1 if $mod =~ /(\[|\])/;
    if ($_dnaMods{$mod}) {
        return $_dnaBases{$base};
    }
    elsif ($_rnaMods{$mod}) {
        return $_rnaBases{$base};
    }
    elsif ($_drnaMods{$mod}) {
        return $_drnaBases{$base};
    }
    elsif ($_peptideMods{$mod}) {
        return $_peptideBases{$base};
    }
    elsif ($_linkerMods{$mod}) {
        return $_linkerBases{$base};
    }
    elsif ($_junctionMods{$mod}) {
        return $_junctionBases{$base};
    } 
    else {
        return $base ne '.' && $base ne ':';
    }
}

##DOC

=head2 isJunction

DESC verifies if a mod and base corresponds to a junction
ARGS mod: string, 
ARGS base: string, 
RETV boolean, 1 if it is a junction, 0 otherwise

=cut

sub isJunction {
    my ($mod, $base) = @_;
    
    if ($_junctionMods{$mod}){
        return $_junctionBases{$base};
    }
    else {return 0;}
}

##DOC

=head2 setSequence

DESC set the sequence of the Util::OligoSequence object
ARGS sequence: string, the sequence to give to the object
ARGS format: string, the format the sequence to set should have
ARGS mod: char, the baseMod to use for the whole sequence when using basicFormat

=cut

sub setSequence {
    my ($self, $sequence, $format,$mod) = @_;
    
    my ($mod5Prime, $mod3Prime, @baseMods, @bases);
    
    if ($sequence && ($format eq fullFormat)) {
        my @modsAndBases = split(/\./, $sequence);
        
        my $i = 0;                #ordinary base iterator
        my $n = @modsAndBases;    #ordinary base limit

        #if we have a 5' mod
        if (substr($modsAndBases[0], -1, 1) eq '-') {
            chop($modsAndBases[0]);
            $mod5Prime = $modsAndBases[0];
            $i++;
        }
        
        #if we have a 3' mod
        if (substr($modsAndBases[$n - 1], 0, 1) eq '-') {
            $mod3Prime = substr($modsAndBases[$n - 1], 1);
            $n--;
        }

        #the rest of the bases
        for ($i = $i; $i < $n; $i++) {
            if ($modsAndBases[$i] =~ /(\[|\])/){
                push(@baseMods, $modsAndBases[$i]);
                push(@bases,    $modsAndBases[$i]);
            }
            else{
                my @modAndbase = split(":", $modsAndBases[$i]);
                push(@baseMods, $modAndbase[0]);
                push(@bases,    $modAndbase[1]);
            }
        }
    }
    elsif ($sequence && ($format eq basicFormat)) {
        for (my $i = 0; $i < length($sequence);$i++){
            push(@baseMods, $mod);
            push(@bases,    substr($sequence,$i,1));
        }
        
    }
    
    if ($self->isComponentsValid($mod5Prime, $mod3Prime, \@bases, \@baseMods)) {
        $self->{_mod5Prime} = $mod5Prime;
        $self->{_mod3Prime} = $mod3Prime;
        $self->{_tail_seq} = $mod3Prime;
        $self->{_tail_mod} = $mod3Prime;
        $self->{_baseMods}  = \@baseMods;
        $self->{_bases}     = \@bases;
    }
}

sub getBaseMods {
    my $self = shift;
    return $self->{_baseMods} if defined $self->{_baseMods};
    return undef;
}

sub getBases {
    my $self = shift;
    return $self->{_bases} if defined $self->{_bases};
    return undef;
}

##DOC

=head2 

DESC 
ARGS 
RETV 
NOTE 

=cut

sub setSequenceInParts {
    my ($self, $mod5Prime, $modsRef, $seqsRef, $mod3Prime,$tailMod,$tailSeq) = @_;
    my @bases;
    my @baseMods;
    
    $mod3Prime = $self->mod3PrimeFromName($mod3Prime) if $mod3Prime;
    $mod5Prime = $self->mod5PrimeFromName($mod5Prime) if $mod5Prime;
    
    #this for will put a junction base if, in the sequence, a junction part did not have a corresponding junction base
    for (my $k=0; $k<@$modsRef; $k++){
        if ($modsRef->[$k] eq $_modsInternal{JUNCTION_MOD()}  &&
            substr($seqsRef->[$k], 0, 1) eq ''                  ){
            
            splice(@$seqsRef, $k, 1);   #remove the '' (empty string) at index $k
            insertAt(JUNCTION_BASE(), $seqsRef, $k);
        }
    }
    throw Util::Error::RecordValidation('You need to specify both the sequence and mod for the tail') 
        if ($tailMod && !$tailSeq) || (!$tailMod && $tailSeq); 
        
    if ($tailMod && $tailSeq){
        my $mod = $self->modInternalFromName($tailMod);
        if ($_dnaMods{$mod}){ # if DNA instead of RNA
            $tailSeq =~ s/U/T/g;        
        }
        push(@bases,'[');
        push(@baseMods,'[');
        for (my $j = 0; $j < length($tailSeq); $j++) {
            
            push(@bases, substr($tailSeq, $j, 1));
            push(@baseMods, $mod);
        }
        push(@bases,']');
        push(@baseMods,']');
    }
    for (my $i = 0; $i < @$modsRef; $i++) {
        my $mod = $self->modInternalFromName($modsRef->[$i]);
        for (my $j = 0; $j < length($seqsRef->[$i]); $j++) {
            push(@bases, substr($seqsRef->[$i], $j, 1));
            push(@baseMods, $mod);
        }
    }
    
    if ($self->isComponentsValid($mod5Prime, $mod3Prime, \@bases, \@baseMods)) {
        $self->{_mod5Prime} = $mod5Prime;
        $self->{_mod3Prime} = $mod3Prime;
        $self->{_baseMods}  = \@baseMods;
        $self->{_bases}     = \@bases;
    }
    
    if ($self->hasJunction()){
        #this methods is kind of a filter it throws errors if the oligo with a junction is not well designed
        #if you get through it ... then you're golden
        $self->verifyForWellFormedJunctionOligo();
    }
}

##DOC

=head2 verifyForWellFormedJunctionOligo

DESC verifies if an Util::OligoSequence object sequence(that contains a junction in it)
     is adequately designed, builded, formed .... If not a descriptive exception is thrown.
     The exceptions will explicitly indiquate the problem in the Util::OligoSequence object.
NOTE The method has no return value
NOTE However it will throw Util::Error::RecordValidation exceptions if the Util::OligoSequence object is not well designed

=cut

sub verifyForWellFormedJunctionOligo {
    my ($self) = @_;
    my ($fivePrime, $mods, $seqs, $ThreePrime) = $self->getSequenceInParts();
    
    #verify that the oligo has exactly 3 parts
    throw Util::Error::RecordValidation("An oligo that sports a junction must have exactly 3 parts")
        if (@$mods != 3);
    
    #verify if there is only one junction part in the oligo
    my $nbOfJuncParts = $self->nbOfPartOfSomeType($_modsInternal{JUNCTION_MOD()}, $mods);
    throw Util::Error::RecordValidation("An oligo that sports a junction must have exactly 1 junction part")
        if ($nbOfJuncParts >= 2);
    
    #verify if the junction is the second part
    throw Util::Error::RecordValidation("In an oligo that sports a junction, the latter must be in the second part")
        if ($mods->[1] ne $_modsInternal{JUNCTION_MOD()});
        
    #make sure the user putted only one juction base in the junction part
    #assertion : now we are sure that the junction bases stored in the second element of $seqs
    my $nbrOfjunctionBases = length($seqs->[1]);
    if ($nbrOfjunctionBases != 1){
        my $error = "The junction part of the oligo must have only one base. \n" .
                    "It currently have $nbrOfjunctionBases junction bases. ";
        throw Util::Error::RecordValidation($error)
    }
    
    #verify if there is exactly 20 bases in the first part
    my $nbOfBasesInFirstPart = length($seqs->[0]);
    if ($nbOfBasesInFirstPart != JUNC_OLIGO_NB_OF_BASE_PER_PART()){
        my $error = "The first part of an oligo with a junction must have " .
                     JUNC_OLIGO_NB_OF_BASE_PER_PART() . " bases \n" .
                     "It currently contains $nbOfBasesInFirstPart bases";
        throw Util::Error::RecordValidation($error);
    }
    
    #verify if there is exactly 20 bases in the third (and last) part
    my $nbOfBasesInThirdPart = length($seqs->[2]);
    if ($nbOfBasesInThirdPart != JUNC_OLIGO_NB_OF_BASE_PER_PART()){
        my $error = "The third part of an oligo with a junction must have " .
                     JUNC_OLIGO_NB_OF_BASE_PER_PART() . " bases \n" .
                     "It currently contains $nbOfBasesInThirdPart bases";
        throw Util::Error::RecordValidation($error);
    }
    return;
}

##DOC

=head2 nbOfPartOfSomeType

DESC yields the number of part of a same kind in a sequence
ARGS modType: string, the type of part for which we want to know how many part there is in the oligo
ARGS mods: lisr ref of strings, a list that contains in order the different type of mods of this sequence
RETV integer, the number of occurences of modType kind of part

=cut

sub nbOfPartOfSomeType {
    my ($self, $modType, $mods) = @_;
    
    my $nbOfSamePart = 0;
    foreach my $part (@$mods){
        if ($part eq $modType){$nbOfSamePart++;}
    }
    return $nbOfSamePart;
}

##DOC

=head2 isComponentsValid

DESC 
ARGS 
RETV 
NOTE Throws a Util::Error::RecordValidation if the sequence is invalid

=cut

sub isComponentsValid {
    my ($self, $mod5Prime, $mod3Prime, $basesRef, $baseModsRef) = @_;
    
    throw Util::Error::RecordValidation("Invalid 5' sequence mod $mod5Prime")
      if (!isValidMod5Prime($mod5Prime));
    
    throw Util::Error::RecordValidation("Invalid 3' sequence mod $mod3Prime")
      if (!isValidMod3Prime($mod3Prime));
    
    throw Util::Error::RecordValidation("Missing sequence")
      if (scalar(@$basesRef) < 1);
    
    for (my $i = 0; $i < @$basesRef; $i++) {
        my $chemNum = $i + 1;
        throw Util::Error::RecordValidation("You need to specify Chemistry $chemNum")
          if (!$baseModsRef->[$i]);
        
        throw Util::Error::RecordValidation("Invalid internal sequence mod " . $baseModsRef->[$i])
          if (!$self->isValidInternalMod($baseModsRef->[$i]));
        
        throw Util::Error::RecordValidation("Invalid base \""
              . $basesRef->[$i]
              . "\" for sequence of type "
              . $_modsInternal{$baseModsRef->[$i]})
          if (!isValidBase($basesRef->[$i], $baseModsRef->[$i]));
        
    }
    
    return 1;
}

sub getMod5Prime {
    return $_[0]->{_mod5Prime};
}

sub getMod3Prime {
    return $_[0]->{_mod3Prime};
}

##DOC

=head2 getSequenceInParts

DESC used to retrieve the 5' mod,  3'mod,  baseMods and their corresponding base sequences
RETV list, the first element is the 5'mod, the 2nd elem is an array ref of strings which are the mods
           the 3rd elem is an array ref of base sequences in corresponding order to the arry ref of mods
           the last element is the 3'mod

=cut

sub getSequenceInParts {
    my ($self,$useModName) = @_;
    return undef unless defined $self->getBaseMods();

    my $mod5Prime = $self->{_mod5Prime};
    my $mod3Prime = $self->{_mod3Prime};
    $mod5Prime = $_mods5Prime{$mod5Prime}  if $useModName && $mod5Prime;
    $mod3Prime = $_mods3Prime{$mod3Prime}  if $useModName && $mod3Prime;
    
    my @baseMods  = @{$self->getBaseMods()};
    my @bases     = @{$self->getBases()};

    my @mods;
    my @seqs;
    my $tailSeq = '';
    my $tailMod;
    my $isTail = 0;
    
    for (my $i = 0; $i < @bases; $i++) {
        if ($bases[$i] eq '['){
            $isTail = 1;
        }
        elsif ($bases[$i] eq ']'){
            $isTail = 0;
        }
        else{
            if ($isTail){
                $tailMod = $_modsInternal{$baseMods[$i]};
                $tailSeq .= $bases[$i];
                
            }
            else{
                if ($i == 0 || $_modsInternal{$baseMods[$i]} ne $mods[@mods - 1]) {
                    push(@mods, $_modsInternal{$baseMods[$i]});
                    push(@seqs, "");
                }
                $seqs[@seqs - 1] .= $bases[$i];
            }
        }
    }
    if ($tailSeq){
        $tailSeq =~ s/T/U/g;
    }
    my @returnValues = ($mod5Prime, \@mods, \@seqs, $mod3Prime,$tailSeq,$tailMod);
    return @returnValues;
}

##DOC

=head2 getSequence

DESC 
ARGS 
RETV 
NOTE 

=cut

sub getSequence {
    my ($self, $format,$revComSeq) = @_;
    return undef unless defined $self->getBaseMods();

    my $bases;
    my $baseMods;
    
    if ($revComSeq){
        $bases = $self->getReverseComplementSequence;
        @$baseMods = reverse(@{$self->getBaseMods});
    }
    else{
        $bases = $self->getBases;
        $baseMods = $self->getBaseMods;   
    }
    
    if ($format eq fullFormat) {
        my @bases;
        for (my $i = 0; $i < scalar(@$bases); $i++) {
            if ($bases->[$i] =~ /(\[|\])/){
                push(@bases,$bases->[$i]);
            }
            else{
                push(@bases, $baseMods->[$i] . ":" . $bases->[$i]);
            }
        }
        my $sequence = "";
        $sequence .= $self->{_mod5Prime} . "-." if $self->{_mod5Prime};
        $sequence .= join(".", @bases);
        $sequence .= ".-" . $self->{_mod3Prime} if $self->{_mod3Prime};
        return $sequence;
    }
    elsif ($format eq basicFormat) {
        my @sequence;
        my $i = 0;
        foreach my $mod (@$baseMods) {
            if ($mod =~ /(\[|\])/){
            }
            else{
                if($mod eq 'X') {
                    #Unknown sequence, we don't want to return a catalog number!
                    return '';
                }
                if($mod eq JUNCTION_MOD()){push @sequence, "\t";}
                else {push @sequence, $bases->[$i];}
            }
            $i++;
        }
        
        return join('', @sequence);

    }
    elsif ($format eq IDTFormat){
        my @bases;
        for (my $i = 0; $i < scalar(@$bases); $i++) {
            next if $baseMods->[$i] =~ /(\[|\])/;
            return '' if $baseMods->[$i] eq 'X';           
            my $seqPart = $bases->[$i];
            $seqPart = lc($seqPart) if $seqPart eq 'G';
            $seqPart = lc($baseMods->[$i]) . $seqPart if lc($baseMods->[$i]) =~ /m|r/;
            push(@bases, $seqPart);
        }
        my $sequence = "";
        
        $sequence .= join("", @bases);
        
        return $sequence; 
    }
    elsif ($format eq CodedFormat){
        my @bases;
        my $mod5Prime = $self->{_mod5Prime};
        my $mod3Prime = $self->{_mod3Prime};
        my $sequence = "";
        if ($mod5Prime) {
            $sequence .= "/" . $_mod5sPrimeCoded{$mod5Prime} . "/";
        }
        for (my $i = 0; $i < scalar(@$bases); $i++) {
            next if $baseMods->[$i] =~ /(\[|\])/;
            return '' if $baseMods->[$i] eq 'X';        
            
            my $seqPart = $bases->[$i];
            $seqPart = 'r' . $seqPart if $baseMods->[$i] eq 'R';
            $seqPart = '*r' . $seqPart  if $baseMods->[$i] eq 'r';
            $seqPart = 'm' . $seqPart  if $baseMods->[$i] eq 'm';
            $seqPart = 'm*' . $seqPart  if $baseMods->[$i] eq 'M';
            $seqPart = '*' . $seqPart  if $baseMods->[$i] eq 'd';          
            $seqPart = '+' . $seqPart  if $baseMods->[$i] eq 'N';          
            push(@bases, $seqPart);
        }     
        $sequence .= join("", @bases);
        if ($mod3Prime) {
            $sequence .= "/" . $_mods3PrimeCoded{$mod3Prime} . "/";
        }
        return $sequence; 
    }
    elsif ($format eq humanFormat) {
        my $mod5Prime = $self->{_mod5Prime};
        my $mod3Prime = $self->{_mod3Prime};
        my @baseMods  = @$baseMods;
        my @bases     = @$bases;

        my $seq       = "";

        if ($mod5Prime) {
            $seq .= "(" . $_mods5Prime{$mod5Prime} . ")";
        }

        my $lastMod = "";

        my $mod3 = 0;
        for (my $i = 0; $i < @bases; $i++) {
            next if $baseMods[$i] =~ /(\[|\])/;
            if ($baseMods[$i] ne $lastMod) {
                $mod3    = 0;
                $lastMod = $baseMods[$i];
                if ($i > 0 || $mod5Prime) {
                    $seq .= " ";
                }
                $seq .= "(" . $_modsInternal{$lastMod} . "):";
            }
            $seq .= $bases[$i];
            $seq .= " " if ($mod3 == 2);
            $mod3++;
            $mod3 %= 3;
        }
        if ($mod3Prime) {
            $seq .= " (" . $_mods3Prime{$mod3Prime} . ")";
        }
        return $seq;
    }
}


sub getReverseComplementSequence{
    my $self = shift;
    my $bases = $self->getBases;
    my $baseMods = $self->getBaseMods;
    my @revComBases;
    
    my @reverseBases = reverse(@$bases);
    my @reverseBaseMods = reverse(@$baseMods);
    
    for (my $i = 0 ; $i < @reverseBases; $i++){
        my $comBase;
        
        $comBase = 'A' if (uc($reverseBases[$i]) eq 'T' || uc($reverseBases[$i]) eq 'U');
        $comBase = 'C' if (uc($reverseBases[$i]) eq 'G');
        $comBase = 'G' if (uc($reverseBases[$i]) eq 'C');
        $comBase = 'T' if (uc($reverseBases[$i]) eq 'A' && uc($reverseBaseMods[$i]) eq 'D');
        $comBase = 'U' if (uc($reverseBases[$i]) eq 'A' && uc($reverseBaseMods[$i]) ne 'D');
        $comBase = $reverseBases[$i] unless $comBase; # in case we have something else???
        
        push(@revComBases,$comBase);   
    }
    
    
    return \@revComBases;
}


##DOC

=head2 hasJunction

DESC verifies if an Util::OligoSequence object sequence(in full format) contains a junction in it
RETV boolean, 1 if there is a junction in this sequence, 0 otherwise

=cut

sub hasJunction {
    my $self = shift;
    my ($mod5Prime, $mod3Prime);
    my $isThereAJunction = 0;
    my @modsAndBases = split(/\./, $self->getSequence(Util::OligoSequence::fullFormat));

    my $i = 0;                #ordinary base iterator
    my $n = @modsAndBases;    #ordinary base limit

    #if we have a 5' mod, get rid of it
    if (substr($modsAndBases[0], -1, 1) eq '-') {
        chop($modsAndBases[0]);
        $mod5Prime = $modsAndBases[0];
        $i++;
    }
    
    #if we have a 3' mod we get rid of it
    if (substr($modsAndBases[$n - 1], 0, 1) eq '-') {
        $mod3Prime = substr($modsAndBases[$n - 1], 1);
        $n--;
    }
    
    #the rest of the bases
    for ($i = $i; $i < $n; $i++) {
        my @modAndbase = split(":", $modsAndBases[$i]);
        if (isJunction($modAndbase[0], $modAndbase[1])){
            $isThereAJunction = 1;
            last;
        }
    }
    return $isThereAJunction;
}


1;
