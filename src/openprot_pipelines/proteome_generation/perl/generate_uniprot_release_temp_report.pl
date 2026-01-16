#! /usr/bin/perl

use strict;
use warnings;
# use Bio::SeqIO;
use Data::Dump qw(dump);

# PE code should be change to this:
# 1. Experimental evidence at protein level
# 2. Experimental evidence at transcript level
# 3. Protein inferred from homology
# 4. Protein predicted
# 5. Protein uncertain

my @PE_CODES = (
    '',
    'Experimental evidence at protein level',
    'Experimental evidence at transcript level',
    'Protein inferred from homology',
    'Protein predicted',
    'Protein uncertain'
);

my @UNIPROT_DB_TAGS = (
    'ID',
    'GENENAME',
    'ENSEMBL_ID',
    'ENSEMBL_TRS_ID',
    'ENSEMBL_PRO_ID',
    'P_ENTREZGENEID',
    'P_REFSEQ_AC',
    'UNIGENE_ID',
    'existence'
);

my $HEADER_PRINTED = 0;


my $taxon = $ARGV[0]; # Taxonomy identifier of organism.
my $fasta_file = $ARGV[1]; # fasta
my $idmap_file = $ARGV[2]; # fasta

if(!defined($fasta_file)){
    die("A fasta file must be provided.");
}

if(!defined($idmap_file)){
    die("An idmapping file must be provided.");
}


print STDERR "Taxon is $taxon\n";
print STDERR "Fasta  file is $fasta_file\n";
print STDERR "idmap file is $idmap_file\n";

print STDERR "reading fasta\n";
my $fa_existence = parse_fasta($fasta_file);

print STDERR "reading idmapping\n";
my $mappings = parse_id_mapping($idmap_file);

print STDERR "ouputting uniprot release temp report\n";
output_report($fa_existence,$mappings);

print STDERR "done\n";

sub output_report {
    my($fa_existence,$mappings) = @_;

    print "ACC\tID\tGENENAME\tPE\tP_ENTREZGENEID\tP_REFSEQ_AC\tNCBI-taxon\tUniGene\tEnsembl\tEnsembl_TRS\tEnsembl_PRO\n";

    foreach my $acc (keys(%$fa_existence)){
        # print STDERR "acc=$acc\n";
        # print STDERR dump($fa_existence->{$acc}) . "\n";
        my $id = exists($mappings->{$acc}->{"UniProtKB-ID"}) ? $mappings->{$acc}->{"UniProtKB-ID"} : "";
        if($id eq ""){
            $id = exists($fa_existence->{$acc}->{"UniProtKB-ID"}) ? $fa_existence->{$acc}->{"UniProtKB-ID"} : "";
        }

        my $gn = "";
        $gn = exists($mappings->{$acc}->{"Gene_Name"}) ? $mappings->{$acc}->{"Gene_Name"} : "";
        if($gn eq ""){
            $gn = exists($mappings->{$acc}->{"Gene_ORFName"}) ? $mappings->{$acc}->{"Gene_ORFName"} : "";
            if($gn eq ""){
                $gn = exists($fa_existence->{$acc}->{"Gene_Name"}) ? $fa_existence->{$acc}->{"Gene_Name"} : "";
            }
        }

        my $ex = exists($fa_existence->{$acc}->{"existence"}) ? $fa_existence->{$acc}->{"existence"} : "";
        my $gi = exists($mappings->{$acc}->{"GeneID"}) ? $mappings->{$acc}->{"GeneID"} : "";
        my $rs = exists($mappings->{$acc}->{"RefSeq"}) ? $mappings->{$acc}->{"RefSeq"} : "";
        my $tx = exists($mappings->{$acc}->{"NCBI_TaxID"}) ? $mappings->{$acc}->{"NCBI_TaxID"} : "";

        my $ensembl_tag = "Ensembl";
        if(!exists($mappings->{$acc}->{"Ensembl"})){
            $ensembl_tag = "EnsemblGenome";
        }

        # print STDERR $ensembl_tag . "\n";
        #
        # print STDERR dump($mappings->{$acc}) . "\n";
        my $eg = exists($mappings->{$acc}->{$ensembl_tag}) ? $mappings->{$acc}->{$ensembl_tag} : "";
        my $et = exists($mappings->{$acc}->{$ensembl_tag . "_TRS"}) ? $mappings->{$acc}->{$ensembl_tag . "_TRS"} : "";
        my $ep = exists($mappings->{$acc}->{$ensembl_tag . "_PRO"}) ? $mappings->{$acc}->{$ensembl_tag . "_PRO"} : "";

        if(!defined($gn)){
            $gn="";
        }

        print "$acc\t"
            . "$id\t"
            . "$gn\t"
            . "$ex\t"
            . "$gi\t"
            . "$rs\t"
            . "$tx\t"
            . "\t"
            . "$eg\t"
            . "$et\t"
            . "$ep\n";

        # die();

    }
}

sub parse_id_mapping {
    my($mapping_file) = @_;

    open(my $MAP_IN, '<' . $mapping_file) or die("Unable to open mapping file: $mapping_file $!");
    my $struct;

    while (my $l = <$MAP_IN>) {
        chomp $l;
        my @values = split("\t",$l);

        # 1. UniProtKB-AC
        # 2. UniProtKB-ID
        # 3. GeneID (EntrezGene)
        # 4. RefSeq
        # 5. GI
        # 6. PDB
        # 7. GO
        # 8. UniRef100
        # 9. UniRef90
        # 10. UniRef50
        # 11. UniParc
        # 12. PIR
        # 13. NCBI-taxon
        # 14. MIM
        # 15. UniGene
        # 16. PubMed
        # 17. EMBL
        # 18. EMBL-CDS
        # 19. Ensembl
        # 20. Ensembl_TRS
        # 21. Ensembl_PRO
        # 22. Additional PubMed

        $struct->{$values[0]}->{uniprot_acc} = $values[0];
        $struct->{$values[0]}->{'UniProtKB-ID'} = $values[1];
        $struct->{$values[0]}->{Gene_Name} = $values[2];
        $struct->{$values[0]}->{GeneID} = $values[2];
        $struct->{$values[0]}->{RefSeq} = $values[3];
        $struct->{$values[0]}->{NCBI_TaxID} = $values[12];
        $struct->{$values[0]}->{unigene} = $values[14];
        $struct->{$values[0]}->{Ensembl} = !defined($values[18]) ? "" : $values[18];
        $struct->{$values[0]}->{Ensembl_TRS} = !defined($values[19]) ? "" : $values[19];
        $struct->{$values[0]}->{Ensembl_PRO} = !defined($values[20]) ? "" : $values[20];
        # print STDERR "$l\n";

        # keep from idmapping:
        # uniprot_acc
        # UniProtKB-ID
        # Gene_Name
        # GeneID
        # RefSeq
        # NCBI_TaxID
        # unigene: not there anymore
        # Ensembl
        # Ensembl_TRS
        # Ensembl_PRO
        # if($db eq "UniProtKB-ID" or $db eq "Gene_Name" or $db eq "GeneID"
        #     or $db eq "RefSeq" or $db eq "NCBI_TaxID"
        #     or $db eq "Ensembl" or $db eq "Ensembl_TRS" or $db eq "Ensembl_PRO"
        #     or $db eq "EnsemblGenome" or $db eq "EnsemblGenome_TRS" or $db eq "EnsemblGenome_PRO" ){
        #
        #         $struct->{$uniprot_acc}->{$db} = $value;
        # }
    }

    return $struct;
}

sub parse_fasta {
    my($fasta_file) = @_;

    open(my $FA_IN, '<' . $fasta_file) or die("Unable to open fasta file: $fasta_file $!");
    my $struct;

    while (my $l = <$FA_IN>) {
        chomp $l;
        if($l =~ /^>/){
            # print STDERR "$l\n";
            # header
            #>tr|A0A2R8Y2A8|A0A2R8Y2A8_HUMAN Isoform of Q13367, AP-3 complex subunit beta OS=Homo sapiens (Human) OX=9606 GN=AP3B2 PE=1 SV=1
            my @tokens = split(" ",$l);

            my($uniprot_acc,$id,$gn,$pe);
            foreach my $t (@tokens){
                if($t =~ /^>\w\w\|.*\|.*\_.*$/){
                    ($uniprot_acc,$id) = $t =~ /^>\w\w\|(.*)\|(.*\_.*)$/;
                }
                elsif($t =~ /^GN=/){
                    ($gn) = $t =~ /^GN=(.*)$/;
                }
                elsif($t =~ /^PE=/){
                    ($pe) = $t =~ /^PE=(\d)$/;
                }
            }

            # print STDERR "$l\n";
            # print STDERR "uniprot_acc=$uniprot_acc\n";
            # print STDERR "id=$id\n";
            # print STDERR "gn=$gn\n";
            # print STDERR "pe=$pe\n";
            # die();

            if(exists($struct->{$uniprot_acc})){
                die("$uniprot_acc is already defined with existence code " . $struct->{$uniprot_acc}->{existence})
            }

            if(!defined($pe)){
                $pe = 0;
            }

            $struct->{$uniprot_acc}->{existence} = $PE_CODES[$pe];
            $struct->{$uniprot_acc}->{"UniProtKB-ID"} = $id;
            $struct->{$uniprot_acc}->{"Gene_Name"} = $gn;


        }
    }
    # print STDERR dump($struct) . "\n";
    # die();
    return $struct;
}
