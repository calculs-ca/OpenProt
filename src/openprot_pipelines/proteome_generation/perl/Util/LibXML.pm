## Philippe C?t? 2004

=head1 NAME

Util::LibXML

=head1 DESCRIPTION

This module encapsulate all additional XML::LibXML functions needed

=head1 DOCUMENTATION

See http://search.cpan.org/dist/XML-LibXML/ for LibXML modules
See http://www.w3schools.com/xpath/default.asp for XPath tutorial/syntax reference

=cut

package Util::LibXML;
use strict;
use warnings;
use Util::Error::IOException;
use Exporter;
use XML::LibXML;

our @ISA = qw(Exporter);

our @EXPORT      = qw();     #Export by default
our %EXPORT_TAGS = (
    element =>
      [qw(getElementByID getFirstElementByAttribute getElementsByTagName getUniqueElementByTagName getXMLElementAttribs getXMLFirstChildFromFile getXMLFirstNamedChildAttributes)
      ]                      #Export as group
);
Exporter::export_ok_tags(    #Export by request (into @EXPORT_OK)
    'element'
);

##DOC

=head2 getElementByID

See getFirstElementByAttribute

=cut

sub getElementByID {
    my $elementRef = shift;
    my $nodeName   = shift;
    my $id          = shift;
    my $recursive   = shift;
    return getFirstElementByAttribute($elementRef,$nodeName,'id',$id,$recursive);
}

##DOC

=head2 getFirstElementByAttribute

DESC Find an item from a node having the specified value for an attribute
ARGS elementRef: XML::LibXML::Element ref, Node to search into
ARGS nodeName: String, Element name wanted
ARGS attribName: String, attribute to validate
ARGS attribValue: String, attribute's value to validate
ARGS recursive: Boolean, Search recursively into children
RETV XML::LibXML::Element

EXMP <menuitem id="positions_available"
               name="Positions available"
               domain="generic"
               action="generic_data"
               desc="List currently available job offers"
               minRights="1"
               private="0"
               public="1">
         <params textname="positions" />
        
         <menuitem id="research_assistant"
                   name="Research assistant"
                   domain="displaytext"
                   action="display"
                   desc=""
                   minRights="1">
             <params textname="researchassistant_job" />
         </menuitem>
        
         <menuitem id="post_doctoral_position"
                   name="Post Doctoral position"
                   domain="displaytext"
                   action="display"
                   desc=""
                   minRights="1">
             <params textname="postdoc_job" />
         </menuitem>
     </menuitem>
    
     if (defined(my $item = getFirstElementByAttribute(\$node, 'menuitem', 'id', 'post_doctoral_position', 1))) {
         my %i_attribs = getXMLElementAttribs(\$item);
         [...]
     }
    
     #This example will find the last element
    
=cut

sub getFirstElementByAttribute {
    my $elementRef  = shift;
    my $nodeName    = shift;
    my $attribName = shift;
    my $attribValue = shift;
    my $recursive   = shift;

	my @items;
    if ($recursive) {
        @items = $$elementRef->findnodes('descendant::' . $nodeName . "[\@$attribName=\"" . $attribValue . '"][1]');
    } else {
        @items = $$elementRef->findnodes('child::' . $nodeName . "[\@$attribName=\"" . $attribValue . '"][1]');
    }
    return $items[0];
}

##DOC

=head2

DESC Retrieve all children with the specified element name
ARGS elementRef: XML::LibXML::Element ref, Node to search into
ARGS nodeName: String, Element name wanted
ARGS recursive: Boolean, Search recursively into children
RETV XML::LibXML::Element

=cut

sub getElementsByTagName {
    my $elementRef = shift;
    my $nodeName   = shift;
    my $recursive   = shift;

    my @items;
    if ($recursive) {
        @items = $$elementRef->findnodes('descendant::' . $nodeName);
    } else {
        @items = $$elementRef->findnodes('child::' . $nodeName);
    }
    return @items;
}

sub getUniqueElementByTagName{
	my $elementRef = shift;
    my $nodeName   = shift;
	
	my @items = getElementsByTagName($elementRef, $nodeName, 0);
	
	return $items[0];
}
##DOC

=head2 getXMLElementAttribs 

DESC Returns a hash containing attributes of the element
DESC Returns a specific field's value if defined
ARGS nodeRef: XML::LibXML::Element ref, Node to get attributes
ARGS specifiecField: String, (Optional) To return only one attribute's value
RETV Hash { attrib => attribValue, attrib2 => attribValue2 }, When no specific field supplied
     String (Attribute's value), When there is a specific field supplied

=cut

sub getXMLElementAttribs {
    my $nodeRef       = shift;
    my $specificField = shift;    #(Optional) To specify the return of only one attribute

    my @attribNodes = $$nodeRef->findnodes('attribute::*');  #Get of list of XML::LibXML::Element which 
                                                             #inherit from XML::LibXML::Node
    my %attribsRes  = ();
    foreach my $attribNode (@attribNodes) {    
        $attribsRes{$attribNode->nodeName} = $attribNode->nodeValue;
    }

    if (defined($specificField)) {
        return $attribsRes{$specificField};
    }
    else {
        return %attribsRes;
    }
}

##DOC

=head2 getXMLFirstChildFromFile

DESC Retrieve the first child of a xml document
ARGS filename:          XML Filename
RETV XML::LibXML::Element:    First node of the document
NOTE will throw a Util::Error::IOException if the file doesn't exist

=cut

sub getXMLFirstChildFromFile {
    my $filename = shift;

    my $firstChild;
    if (-e $filename) {
        use XML::LibXML;
        my $parserLibXML = XML::LibXML->new();
        my $tree = $parserLibXML->parse_file($filename);
        $firstChild = $tree->getDocumentElement;
    } else {
        throw Util::Error::IOException("File unexists : $filename");
    }
    return $firstChild;
}

##DOC

=head2 getXMLFirstNamedChildAttributes

DESC Returns a hash containing attributes of the first named child of a node
DESC Returns a specific field's value if defined
ARGS nodeRef: XML::LibXML::Element ref, Node to get first named child attributes
ARGS subElementName: String, Element name to find
ARGS specifiecField: String, (Optional) To return only one attribute's value
RETV Hash ( attrib => attribValue, attrib2 => attribValue2 ), When no specific field supplied
     String (Attribute's value), When there is a specific field supplied

=cut

sub getXMLFirstNamedChildAttributes {
    my $nodeRef         = shift;
    my $subElementName = shift;
    my $specificField   = shift;    #(Optional) To specify the return of only one attribute

    my @childNodes = getElementsByTagName($nodeRef, $subElementName, 0);
    my $childNode = $childNodes[0];    #Get a Node from a NodeList
    if($childNode) {
        return getXMLElementAttribs(\$childNode, $specificField);
    }
    else {
        return ();
    }
}

1;
