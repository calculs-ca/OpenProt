package Util::PPBlaster;

use strict;
use warnings;

use Util::ConstantHash;
use Util::Message;
use Util::FileUtil;

use Moose;
use MooseX::StrictConstructor;    # dies if constructor argument not in class definition

with 'Config::Role::EZConfigurable';

## query

has fwd_name =>
  (
    is                 => 'rw',
    default            => 'fwd',
    traits             => ['EZOption'],
    ezconf_description => 'Description of fwd_name',
  );
has fwd_seq =>
  (
    is                 => 'rw',
    default            => '',
    traits             => ['EZOption'],
    ezconf_description => 'Description of fwd_name',
  );
has rev_name =>
  (
    is                 => 'rw',
    default            => 'rev',
    traits             => ['EZOption'],
    ezconf_description => 'Description of fwd_name',
  );
has rev_seq =>
  (
    is                 => 'rw',
    default            => '',
    traits             => ['EZOption'],
    ezconf_description => 'Description of fwd_name',
  );

## output filtering

has amplicon_length_threshold =>
  (
    is                 => 'rw',
    isa                => 'Int',
    default            => 1000,
    traits             => ['EZOption'],
    ezconf_description => 'Maximal offtarget amplicon length to consider',
  );

has match_ratio_threshold =>
  (
    is                 => 'rw',
    isa                => 'Num',
    default            => 0.4,
    traits             => ['EZOption'],
    ezconf_description => 'Minimal base match ratio to consider offtarget priming',
  );

## program blastn

has bin =>
  (
    is                 => 'rw',
    isa                => 'Str',
    default            => '/home/jflucier/ncbi-blast-2.2.28+/bin/blastn',
    traits             => ['EZOption'],
    ezconf_description => 'Description of bin',
  );
has db =>
  (
    is                 => 'rw',
    isa                => 'Str',
    default            => 'nt',
    traits             => ['EZOption'],
    ezconf_description => 'Description of db',
  );
has args =>
  (
    is                 => 'rw',
    isa                => 'Str',
    default            => '-num_threads 8 -ungapped -evalue 1000 -word_size 7',
    traits             => ['EZOption'],
    ezconf_description => 'Description of args',
  );
has keep_temp_files =>
  (
    is                 => 'rw',
    isa                => 'Bool',
    default            => 0,
    traits             => ['EZOption'],
    ezconf_description => 'Keep all temporary I/0 blast files.',
    ezconf_synonyms    => [qw/keep/],
  );

## repo for external caching

has fwd_cache => (is => 'rw', default => undef);
has rev_cache => (is => 'rw', default => undef);

my @_columns = qw/nident evalue bitscore qstart qend sstart send sseqid qseq/;

sub set
{
    my ($self, $fname, $rname, $fseq, $rseq, $fcache, $rcache) = @_;
    $self->fwd_name  ($fname);
    $self->rev_name  ($rname);
    $self->fwd_seq   ($fseq);
    $self->rev_seq   ($rseq);
    $self->fwd_cache ($fcache);
    $self->rev_cache ($rcache);
}

sub blast
{
    my $self = shift;
    my %amp;

    ## allow external caching of blast hits

    $self->fwd_cache ($self->_blast ($self->fwd_seq, $self->fwd_name))
      unless $self->fwd_cache;

    $self->rev_cache ($self->_blast ($self->rev_seq, $self->rev_name))
      unless $self->rev_cache;

    #
    # Pair hits together: must be on the same sequence and on opposite
    # query/sequence strand match.
    # Using query/template strand XOR: 1 if opposite strand match (+/-,-/+),
    # 0 if same strand match (+/+ -/-)
    #

    foreach (@{ $self->fwd_cache }, @{ $self->rev_cache })
    {
        #require Data::Dump;
        #Data::Dump::dump ($_);

        push @{ $amp{ $_->{sseqid} }->[($_->{qend} - $_->{qstart} > 0) ^ ($_->{'send'} - $_->{sstart} > 0)] }, $_;
    }

    my $pphits = [];

    #
    # Create hit triples and validate the offtarget amplicon
    #

    while (my ($sseqid, $strand_ar) = each %amp)
    {
        foreach my $l (@{ $strand_ar->[0] })
        {
            foreach my $r (@{ $strand_ar->[1] })
            {
                if (my $amp_data = $self->_validate_amplicon ($l, $r))
                {
                    push @$pphits, [$l, $r, $amp_data];
                }
            }
        }
    }

    return $pphits;
}

sub _blast
{
    my ($self, $seq, $name) = @_;
    $name = 'primer' unless $name;

    my $query_fn = Util::FileUtil::createUniqueTempFile
      ("query.$$.XXXXXX", SUFFIX => '.fa');
    my $out_fn = Util::FileUtil::createUniqueTempFile
      ("blasted.$$.XXXXXX", SUFFIX => '.csv');

    open QUERY, ">$query_fn"
      or Util::Message->die ("failed to write to $query_fn: $!");
    print QUERY "> $name\n$seq\n";
    close QUERY;

    my $com = sprintf
      (
        '%s -query %s -db %s %s -outfmt \'10 %s\' -out %s',
        $self->bin,
        $query_fn,
        $self->db,
        $self->args,
        join (' ', @_columns),
        $out_fn,
      );

    system $com;
    Util::Message->die ("[$com] failed with status $?, $!")
      unless 0 == $?;

    my $hits = [];

    open RES, "$out_fn"
      or Util::Message->die ("failed to open $out_fn: $!");
    while (<RES>)
    {
        chomp;
        my @fields = split /,/, $_;
        Util::Message->die ("%d fields for %d column headers", scalar @fields, scalar @_columns)
          unless @fields == @_columns;
        my $h = {};
        tie %$h, 'Util::ConstantHash',
          {
            ## match rate
            identrate => undef,
            ## selected columns from ouput
            map { $_columns[$_] => $fields[$_] } (0 ... @fields - 1)
          };

        push @$hits, $h
          if $self->_validate_hit ($h, $seq);
    }
    close RES;

    unlink ($query_fn, $out_fn)
      unless $self->keep_temp_files;

    return $hits;
}

sub _validate_hit
{
    my ($self, $hit, $seq) = @_;

    my $identrate = $hit->{nident} / length ($seq);
    my $nident3p  = 0;
    my $qseq      = $hit->{qseq};

    while ($qseq and $seq and chop $qseq eq chop $seq)
    {
        ++$nident3p;
    }

    # not priming at 3p end
    return undef
      if $nident3p == 0;

    return undef
      if $identrate < $self->match_ratio_threshold;

    $hit->{identrate} = $identrate;

    return 1;
}

sub _validate_amplicon
{
    my ($self, $l, $r) = @_;

    my $len = $self->amplicon_length ($l, $r);
    return undef if $len > $self->amplicon_length_threshold;

    my $h = {};
    tie %$h, 'Util::ConstantHash',
      {
        amplen => $len
      };
    return $h;
}

sub report
{
    my ($self, $pphits, $fh) = @_;
    $fh = *STDOUT{IO} unless defined $fh;

    my @all_cols = ('identrate', @_columns);

    printf $fh "%s\n%s\n",
      (
        join ("\t", "qname", "amplen", @all_cols, @all_cols),
        join
          (
            "\n",
            map {
                my ($l, $r, $a) = @$_;
                join
                  (
                    "\t",
                    $self->fwd_name . ' ' . $self->rev_name,
                    $a->{amplen},
                    (map { $l->{$_} } @all_cols),
                    (map { $r->{$_} } @all_cols),
                  )
              } @$pphits
          )
      );

}

sub getBestHit
{
    my ($self, $pphits) = @_;

    my @h = sort {
        ($b->[0]->{identrate} + $b->[1]->{identrate})
          <=>
          ($a->[0]->{identrate} + $a->[1]->{identrate})
    } @$pphits;

    return $h[0];
}

sub exportForPrimerMap
{
    my ($self, $pphits) = @_;
    my $hit = $self->getBestHit ($pphits);
    my $gene = (split /:/, $hit->[0]->{sseqid})[0];
    return join
      (
        ',',
        $self->fwd_name,
        $self->rev_name,
        $self->fwd_seq,
        $self->rev_seq,
        $gene
      );
}

sub amplicon_length
{
    my ($self, $l, $r) = @_;
    my @c = sort { $a <=> $b } map { ($_->{sstart}, $_->{'send'}) } ($l, $r);
    return ($c[@c - 1] - $c[0] + 1);
}

sub fillConfiguration
{

}

sub loadFromConfiguration
{

}

no Moose;
__PACKAGE__->meta->make_immutable;
1;
