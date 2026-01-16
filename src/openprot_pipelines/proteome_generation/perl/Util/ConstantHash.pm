package Util::ConstantHash;

use Util::Message;

require Tie::Hash;

@ISA = qw(Tie::StdHash);

sub TIEHASH
{
	my $storage = bless {}, shift;

	if (@_)
	{
		while (my ($k, $v) = each %{ $_[0] })
		{
			$storage->{$k} = $v;
		}
	}

	$storage
}

sub FETCH
{
	Util::Message->die (__PACKAGE__ . ": no such key '$_[1]'")
	  unless exists $_[0]->{ $_[1] };
	return $_[0]->{ $_[1] };
}

sub STORE
{
	Util::Message->die (__PACKAGE__ . ": no such key '$_[1]'")
	  unless exists $_[0]->{ $_[1] };
	$_[0]->{ $_[1] } = $_[2];
}

1;
