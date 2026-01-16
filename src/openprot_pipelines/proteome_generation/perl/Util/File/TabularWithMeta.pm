package Util::File::TabularWithMeta;

use strict;
use warnings;

use Text::Trim;
use Class::CSV;
use Spreadsheet::WriteExcel;

=head1 NAME

Util::File::TabularWithMeta - searching and editing flat tabular files, with meta information

=head1 SYNOPSIS

  use Util::File::TabularWithMeta;
  
  my $filename = 'meta.csv';
  my $f = Util::File::TabularWithMeta->new(
      '>',
      $filename,
      {
          meta => {
              title => 'Vlad',
              type  => {Foo => 'num', Bar => 'alpha', Baz => 'unsortable'}
          },
          headers => ['Foo','Bar','Baz']
      }
  );
  
  $f->append({Foo => 1, Bar => 'one', Baz => '<b>One</b>'});
  
  $f = Util::File::TabularWithMeta->new($filename);
  
  my $title = $f->meta->{title};
  my $baz_type = $f->meta->{type}->{Baz};
  my $baz = $f->fetchrow->{Baz};

=head1 DESCRIPTION

Implements all of File::Tabular, and adds the ability to store/read meta data in the file

=head1 METHODS

=over

=item C<< new (open1, open2, ..., {opt1 => v1, opt2 => v2, ...}) >>

Same as File::Tabular, except that a new parameter is available

=over

=item meta

reference to an hash of meta keys and values. A meta value can be a reference to a hash.
If not present, meta will be read from the lines of the file following the header.

=back

=cut

use base 'File::Tabular';

sub new {
    my $class = shift;

    my $self = File::Tabular->new (@_);
    my $args = ref $_[-1] eq 'HASH' ? $_[-1] : {};
    bless ($self, $class);
    $self->_printMeta ($args->{meta}) if $args->{meta};
    $self->{meta} = $args->{meta} || $self->_getMeta ();
    return $self;
}

=item C<< meta >>

returns the meta values as an hash

=cut

sub meta {
    my ($self) = @_;
    return $self->{meta};
}

#Returns hashref of meta information like {
#       title => 'Foo',
#       column_type => {
#           'Bar' => 'alpha',
#           'Baz' => 'num'
#       }
#   }
sub _getMeta {
    my ($self) = @_;

    my %metas;

    while (1) {

        #get line
        my @data = split ($self->{rxFieldSep}, $self->_getLine, -1);
        if ($data[0] eq '##META##') {
            if (@data > 3) {
                $metas{ $data[1] }->{ $data[2] } = $data[3];
            }
            else {
                $metas{ $data[1] } = $data[2];
            }
        }
        else {
            $self->rewind;
            last;
        }

        #save pos as start of data (from constructor)
        $self->{dataStart} = tell ($self->{FH});
        $. = 0;    # setting line counter to zero for first dataline
    }
    return \%metas;
}

#param:
#   metas: hashref of meta information. the value of a meta info can also be an hashref
sub _printMeta {
    my ($self, $metas) = @_;
    foreach my $meta_key (keys (%$metas)) {
        my $value = $metas->{$meta_key};
        if (ref ($value) eq 'HASH') {
            foreach my $value_key (keys (%$value)) {
                $self->_printRow ('##META##', $meta_key, $value_key, $value->{$value_key});
            }
        }
        else {
            $self->_printRow ('##META##', $meta_key, $value);
        }
    }

    #Copied from the constructor
    $self->{dataStart} = tell ($self->{FH});
    $. = 0;    # setting line counter to zero for first dataline
}

#
# export options:
#  separator:    separating character (default: ',')
#  with_headers: add header row (default: yes)
sub exportAsCSV
{
    my ($self, $file, $opth) = @_;

    my %defaults =
      (
        separator    => ',',
        with_headers => 1,
      );

    foreach my $opt (keys %defaults)
    {
        $opth->{$opt} = $defaults{$opt} unless exists $opth->{$opt};
    }

    my $csv = Class::CSV->new
      (
        fields => [$self->headers],
        csv_xs_options =>
          {
            always_quote => 0,
            sep_char     => $opth->{separator},
          }
      );

    $csv->add_line ([$self->headers]) if $opth->{with_headers};

    while (my $row = $self->fetchrow)
    {
        $csv->add_line ($row);
    }

    my $fout = $file;
    my $closeme;

    if (ref $file eq 'SCALAR')
    {
        print "write to scvalar $fout\n";

        open FOUT, ">$file" or die "failed to create '$file': !";
        $fout    = *FOUT{IO};
        $closeme = 1;
    }

    print "write to $fout\n";

    print $fout $csv->string;
    close $fout if $closeme;
}

# Some beautyfying needed for the Tabular not to go insane (at least when sorting)
#
# Known as of now:
#
# - no leading/trailing whitespaces
# - some special character are getting the %number html thingy
#
# Returns the modified field list along with the from=>to mapping hash
#
sub fieldMapper
{
    my ($self, @fields) = @_;
    
    my $mod = [];
    my $map = {};
    
    foreach my $from (@fields)
    {
        my $to = Text::Trim::trim ($from);
        $to =~ s/[\/\\()%\$^`'"#|?!{}~]/ /g;
        push @$mod, ($map->{$from} = $to);
    }
    
    return ($mod, $map);
}

1;
