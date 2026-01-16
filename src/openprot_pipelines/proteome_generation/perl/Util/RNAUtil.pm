package Util::RNAUtil;
use strict;

sub getNBMismatch {
	my ($seq1,$seq2) = @_;
	my @seq1Arr= split(//,$seq1);
	my @seq2Arr= split(//,$seq2);
	my $nbMismatch = 0;
	for(my $i=0; $i<@seq1Arr; $i++){
		if(Util::RNAUtil::isMismatch( $seq2Arr[$i],$seq1Arr[$i])){
			$nbMismatch++;
		}
	}
	return $nbMismatch;
}

sub getNBWobble {
	my ($seq1,$seq2) = @_;
	my @seq1Arr= split(//,$seq1);
	my @seq2Arr= split(//,$seq2);
	my $nbWobble = 0;
	for(my $i=0; $i<@seq1Arr; $i++){
		if(Util::RNAUtil::isWobble( $seq2Arr[$i],$seq1Arr[$i])){
			$nbWobble++;
		}
	}
	return $nbWobble;
}

sub isWobble {
	my ($nucl1,$nucl2) = @_;
	if(($nucl1 eq "T" || $nucl1 eq "U") && $nucl2 eq "G"){
		return 1;
	}
	elsif($nucl1 eq "G" && ($nucl2 eq "T" || $nucl2 eq "U")){
		return 1;
	}
	else{
		return 0;
	}
}

sub isMismatch {
	my ($nucl1,$nucl2) = @_;
	if($nucl1 eq "A" && ($nucl2 eq "T" || $nucl2 eq "U")){
		return 0;
	}
	elsif(($nucl1 eq "T" || $nucl1 eq "U") && ($nucl2 eq "G" || $nucl2 eq "A")){
		return 0;
	}
	elsif($nucl1 eq "C" && $nucl2 eq "G"){
		return 0;
	}
	elsif($nucl1 eq "G" && ($nucl2 eq "C" || $nucl2 eq "T" || $nucl2 eq "U")){
		return 0;
	}
	else{
		return 1;
	}
}

sub rnatodna {
    my ($seq) = @_;
    $seq =~ s/U/T/g;
    return $seq;
}



1; 
