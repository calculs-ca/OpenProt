## Philippe C?t? 2004

=head1 NAME

Util::XMLDOM

=head1 DESCRIPTION

This module encapsulate all specific XML::DOM functions needed

=head1 IMPORTANT

*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
THIS MODULE IS DEPRECATED BECAUSE THERE IS CIRCULAR REFERENCES WITH XML::DOM
Use XML::LibXML and Util::LibXML instead

If you absolutely want to use XML::DOM, then you must destroy manually your
object like this :

my $doc = $parser->parsefile ("file.xml");
# Avoid memory leaks - cleanup circular references for garbage collection
$doc->dispose;

See XML::DOM documentation on CPAN
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************
*******************************************************************************

=cut

package Util::XMLDOM;
use strict;
use warnings;
use Util::Error::IOException;
use Exporter;
use XML::DOM;
use XML::XQL;
use XML::XQL::DOM;

our @ISA = qw(Exporter);

our @EXPORT      = qw();     #Export by default
our %EXPORT_TAGS = (
    element =>
      [qw(getItemByID getXMLElementAttribs getXMLFirstChildFromFile getXMLFirstNamedChildAttributes)
      ]                      #Export as group
);
Exporter::export_ok_tags(    #Export by request (into @EXPORT_OK)
    'element'
);

##DOC

=head2 getItemByID

DESC Find an item from a node having as parameter the specified id
ARGS elementRef: XML::DOM::Node ref, Node to search into
ARGS nodeName: String, Element name wanted
ARGS id: String, Id's value that the nodeName needs to be valid
ARGS recursive: Boolean, Search recursively into childs
RETV XML::DOM::Node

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
    
     if (defined(my $item = getItemByID(\$node, 'menuitem', 'post_doctoral_position', 1))) {
         my %i_attribs = getXMLElementAttribs(\$item);
         [...]
     }
    
     #This example will find the last element
    
=cut

sub getItemByID {
    my $elementRef = shift;
    my $nodeName   = shift;
    my $id          = shift;
    my $recursive   = shift;

    my @items;
    if ($recursive) {
        @items = $$elementRef->xql('//' . $nodeName . '[@id=\'' . $id . '\'][0]');
    } else {
        @items = $$elementRef->xql('/' . $nodeName . '[@id=\'' . $id . '\'][0]');
    }
    return $items[0];
}

##DOC

=head2 getXMLElementAttribs 

DESC Returns a hash containing attributes of the element
DESC Returns a specific field's value if defined
ARGS nodeRef: XML::DOM::Node ref, Node to get attributes
ARGS specifiecField: String, (Optional) To return only one attribute's value
RETV Hash { attrib => attribValue, attrib2 => attribValue2 }, When no specific field supplied
     String (Attribute's value), When there is a specific field supplied

=cut

sub getXMLElementAttribs {
    my $nodeRef       = shift;
    my $specificField = shift;    #(Optional) To specify the return of only one attribute

    my $attribs     = $$nodeRef->getAttributes;    #Get a NamedNodeMap
    my @attribNodes = $attribs->getValues;         #Get a list of Node(s)
    my %attribsRes  = ();
    foreach my $attribNode (@attribNodes) {
        $attribsRes{$attribNode->getNodeName} = $attribNode->getNodeValue;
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
RETV XML::DOM::Node:    First node of the document
NOTE will throw a Util::Error::IOException if the file doesn't exist

=cut

sub getXMLFirstChildFromFile {
    my $filename = shift;
    
    my $firstChild;
    if (-e $filename) {
        $firstChild = XML::DOM::Parser->new->parsefile($filename)->getFirstChild();
    } else {
        throw Util::Error::IOException("File unexists : $filename");
    }
    return $firstChild;
}

##DOC

=head2 getXMLFirstNamedChildAttributes

DESC Returns a hash containing attributes of the first named child of a node
DESC Returns a specific field's value if defined
ARGS nodeRef: XML::DOM::Node ref, Node to get attributes
ARGS subElementName: String, Element name to find
ARGS specifiecField: String, (Optional) To return only one attribute's value
RETV Hash ( attrib => attribValue, attrib2 => attribValue2 ), When no specific field supplied
     String (Attribute's value), When there is a specific field supplied

=cut

sub getXMLFirstNamedChildAttributes {
    my $nodeRef         = shift;
    my $subElementName = shift;
    my $specificField   = shift;    #(Optional) To specify the return of only one attribute

    my $childNode =
      @{$$nodeRef->getElementsByTagName($subElementName, 0)}[0];    #Get a Node from a NodeList
    if($childNode) {
        return getXMLElementAttribs(\$childNode, $specificField);
    }
    else {
        return ();
    }
}

1;
