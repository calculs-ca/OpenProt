package Util::ListSearch;

#
# Returns a tuple (index, match):
#
# match = 0 => target found at index
# match < 0 => target not found, fit before index (maybe before list starts)
# match > 0 => target not found, fit after index (matbe after list ends)
#
sub bin_search
{
	my $class = shift if $_[0] eq __PACKAGE__;
	my ($target, $list, $cmp) = @_;

	my $start = 0;
	my $end   = @$list - 1;
	my $mid;

	## warning-less empty list special case
	return (0, 1) if 0 == @$list;

    ## unitary list special case doesn't fit in this algo ...
	if ($start == $end)
	{
		my $res = &$cmp ($target, $list->[$start]);

		if ($res == 0)
		{
			return ($start, 0);
		}
		elsif ($res < 0)
		{
			return ($start, -1);
		}
		else
		{
			return ($start, 1);
		}
	}

	while (1)
	{
		if ($start + 1 == $end) ## end-case
		{
			if (0 == &$cmp ($target, $list->[$start]))
			{
				return ($start, 0);
			}
			elsif (0 == &$cmp ($target, $list->[$end]))
			{
				return ($end, 0);
			}
			else
			{
				return ($start, 1);
			}
		}

		$mid = $start + int (($end - $start) / 2);
		my $res = &$cmp ($target, $list->[$mid]);

		if (0 == $res)
		{
			return ($mid, 0);
		}
		elsif ($res < 0)
		{
			$end = $mid;
		}
		else
		{
			$start = $mid;
		}
	}
}

1;
