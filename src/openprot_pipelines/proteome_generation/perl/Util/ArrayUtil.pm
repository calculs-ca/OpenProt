#
# Module for Util::ArrayUtil
#
# Cared for by Louis Marchand: <louis.marchand@usherbrooke.ca
#
# Copyright Louis Marchand
#
# You may distribute this module under the same terms as perl itself

# POD documentation - main docs before the code

=head1 NAME

Util::ArrayUtil - General utility class used to manipulate array.

=head1 SYNOPSIS

    # class provides

  # This is to search a value in a array
    my $index = Util::ArrayUtil::searchString($str,@arr);


=head1 DESCRIPTION

This utility class was created to help all array utility. All functions in this class should be called statically. No constructor was created for this class.

=head1 CONTACT

Post questions to Louis Marchand: <louis.marchand@USherbrooke.ca>

=head1 APPENDIX

The rest of the documentation details each of the object methods. Internal methods are usually preceded with a _

=cut

package Util::ArrayUtil;
use strict;

use base 'Exporter';

our @EXPORT = qw(inListNb
                 inListStr
                 inListObject
                 hasDuplicateNb
                 hasDuplicateStr
                 hasDuplicateObject
                 union
                 intersection
                 difference
                 insertAt
                 createPairsFromTwoLists
                 splitHashListByKey);

=head2 inListNb

DESC return true if the value is found in the list
ARGS list: ref, the list of element
ARGS object: ref, any object that can be found in a list
RETV int, wheter or not the object was found.
NOTE works with numbers

=cut

sub inListNb{
    my ($list,$object) = @_;
    
    foreach my $element(@$list){
        if ($element == $object){
            return 1;
        }   
    }
    return 0;
}

=head2 inListStr

DESC return true if the value is found in the list
ARGS list: ref, the list of element
ARGS object: ref, any object that can be found in a list
RETV int, wheter or not the object was found.
NOTE works with string

=cut

sub inListStr{
    my ($list,$object) = @_;
    
    foreach my $element(@$list){
        if ($element eq $object){
            return 1;
        }   
    }
    return 0;
}

=head2 inListObject

DESC return true if the value is found in the list
ARGS list: ref, the list of element
ARGS object: ref, any object that can be found in a list
RETV int, wheter or not the object was found.
NOTE works with objects of the same type with an Id

=cut

sub inListObject{
    my ($list,$object) = @_;
    
    foreach my $element(@$list){
        if ($element->getId == $object->getId){
            return 1;
        }   
    }
    return 0;
}

=head2 hasDuplicateStr

DESC return true if any value is duplicated in the list, false if all element are unique
ARGS list: ref, the list of element
RETV true if any value is duplicated in the list, false if all element are unique
NOTE works with string

=cut

sub hasDuplicateStr{
    my $list = shift;
    
    my @tmpList = ();
    my (@strList) = (@$list);
    
    while (@strList){
        return 1 if inListStr(\@tmpList,$strList[0]);
        push (@tmpList,$strList[0]);
        splice(@strList,0,1);
    }
    return 0;
}

=head2 hasDuplicateNb

DESC return true if any value is duplicated in the list, false if all element are unique
ARGS list: ref, the list of element
RETV true if any value is duplicated in the list, false if all element are unique
NOTE works with numbers

=cut

sub hasDuplicateNb{
    my $list = shift;
    
    my @tmpList = ();
    my (@nbList) = (@$list);
    
    while (@nbList){
        return 1 if inListNb(\@tmpList,$nbList[0]);
        push (@tmpList,$nbList[0]);
        splice(@nbList,0,1);
    }
    return 0;
}

=head2 hasDuplicateObject

DESC return true if any value is duplicated in the list, false if all element are unique
ARGS list: ref, the list of element
RETV true if any value is duplicated in the list, false if all element are unique
NOTE works with Object with the getId method

=cut

sub hasDuplicateObject{
    my $list = shift;
    
    my @tmpList = ();
    my (@objList) = (@$list);
    
    while (@objList){
        return 1 if inListObject(\@tmpList,$objList[0]);
        push (@tmpList,$objList[0]);
        splice(@objList,0,1);
    }
    return 0;
}

=head2 union

DESC return the union of two list
ARGS array1: ref, the first array
ARGS array2: ref, the seconde array
RETV true if any value is duplicated in the list, false if all element are unique
NOTE Taken from the net (source = I don't remember :s)

=cut

sub union{
    my ($array1, $array2) = @_;
    my @union = (); 
    my %count = ();
    foreach my $element (@$array1, @$array2) { $count{$element}++ }
    foreach my $element (keys %count) {
        push @union, $element;
    }
    
    return \@union;
}

=head2 intersection

DESC return the intersection of two list
ARGS array1: ref, the first array
ARGS array2: ref, the seconde array
RETV true if any value is duplicated in the list, false if all element are unique
NOTE Taken from the net (source = I don't remember :s)

=cut

sub intersection{
    my ($array1, $array2) = @_;
    my @intersection = ();
    my %count = ();
    foreach my $element (@$array1, @$array2) { $count{$element}++ }
    foreach my $element (keys %count) {
        push (@intersection, $element) if ($count{$element} > 1);
    }   
    
    return \@intersection;
}

=head2 difference

DESC return the difference of two list
ARGS array1: ref, the first array
ARGS array2: ref, the seconde array
RETV true if any value is duplicated in the list, false if all element are unique
NOTE Taken from the net (source = I don't remember :s)

=cut

sub difference{
    my ($array1, $array2) = @_;
    my @union = (); 
    my @intersection = ();
    my @difference = ();
    my %count = ();
    foreach my $element (@$array1, @$array2) { $count{$element}++ }
    foreach my $element (keys %count) {
        push (@difference,$element) unless ($count{$element} > 1);
    }   
    
    return \@difference;
}

##DOC

=head2 insertAt

DESC inserts a given element in a given list at a given index of that list
ARGS elem: any native or user defined type, the element to insert at the specified index
ARGS array: list ref, the ref to the list in which we want to do the insertion
ARGS index: integer, the index of the insertion
NOTE no return value but as a side effect, the list will now contain the new element at the good place

=cut

sub insertAt {
    my ($elem, $array, $index) = @_;
    return if ($index > @$array  ||  $index < 0);
    
    my @afterIndexElem = splice(@$array, $index, @$array-$index, ($elem));
    foreach my $elem (@afterIndexElem){
        push @$array, $elem;
    }
}

=head2 searchString

  Arg [1]    : string str: The string to search
  Arg [2]    : array arr: The array where the search is perform
  Example    : my $ind = Util::ArrayUtil::searchString($str,@arr);
  Description: This is a convenience static method. It should be used to search a string in an array
  Returntype : string
  Exceptions : none
  Caller     : general

=cut
          
sub searchString {
  my ($str,@arr) = @_;
  my $ind=-1;
  my $i=0;

  while ($i!=scalar(@arr)) {
    if (($arr[$i] eq $str) && ($ind==-1)){
      $ind= $i;
    }
    $i++;
  }

  return $ind;
}

sub addUniqueVal {
    my ($val,$arr) = @_;
    foreach my $arrVal (@$arr){
        if($arrVal eq $val){
            return;
        }
    }
    push(@$arr,$val);
    return;
}

#create a list of pairs for in this fashing
# list1 = (a,b)
# list2 = (1,2,3)
# pairs = ((a,1),(a,2),(a,3),(b,1),(b,2),(b,3))
#
sub createPairsFromTwoLists{
    my ($list1,$list2) = @_;
    my @pairs;

    foreach my $element1(@$list1){
        foreach my $element2(@$list2){
            push (@pairs,[$element1,$element2]);
        }
    }
    
    return \@pairs;
}

sub splitHashListByKey{
    my ($key,$arr) = @_;
     
    my $nArr;
      
    foreach my $element(@$arr){
        
        $nArr->{$element->{$key}} = [] unless defined($nArr->{$element->{$key}});
        push(@{$nArr->{$element->{$key}}},$element);
    }
    
    return $nArr;
}

=head2 arraySameElementCountToHash

DESC return an hash with keys = to element array. Each keys value is the frequence of the element in initial array
ARGS arr: ref, The array to count same elements from
RETV the hash ref with key,value = array element,frequence of element 
NOTE This method work for string and numbers

=cut
sub arraySameElementCountToHash{
    my($arr) = @_;
    my %hsh;
    foreach my $val (@$arr){
        if(!exists($hsh{$val})){
            $hsh{$val} = 1;
        }
        else{
            $hsh{$val}++;
        }
    }
    return \%hsh;
}

1;
