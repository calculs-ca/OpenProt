package Util::FileUtil;

use strict;
use warnings;

use Util::Error::IOException;
use Util::ClassUtil;

use File::Temp;
use Class::CSV;
use Text::CSV::Separator;
use Text::Trim;

use base 'Exporter';

our @EXPORT = qw(getFileContent
  createTempFile);

use constant U_HIDDEN_FILE => 'hf';

##DOC

=head2 getFileContent

DESC return the content of the file 
ARGS filename: string, A file name that point to the data hidden in the multipart
RETV string, the content of the file.

=cut

sub getFileContent {
	my ($domain, $filename, $key) = @_;

	my $fileContent;

	if (-e $filename) {
		while (my $fileByteRead = read ($filename, my $fileBuffer, 1024)) {
			$fileContent .= $fileBuffer;
		}
	}
	else {
		$fileContent = $domain->fetchHiddenDataFile ($domain->getQueryParam ($key . U_HIDDEN_FILE()));
	}

	return $fileContent;
}

##DOC

=head2 createTempFile

DESC create a temp file with a certain content and return its file name 
ARGS fileContent: string, The content of the file to create
ARGS ext: string, the extension to give to the file
ARGS str: string, some text to put in the name.
RETV string, the content of the file.
NOTE will throw a Util::Error::IOException if the file can't be opened

=cut

sub createTempFile {
	my ($tmpFolder, $tmplHtmlFolder, $fileContent, $str, $ext) = @_;
	$fileContent ||= '';    # avoid a warning

	my $TMPFILE;
	my $tmpFilename = "$str." . $ext;
	my $tmpFile     = $tmpFolder . '/' . $tmpFilename;

	open (TMPFILE, '>' . $tmpFile) or throw Util::Error::IOException ("Cannot open $tmpFile");

	print TMPFILE $fileContent;
	close TMPFILE;

	return $tmplHtmlFolder . '/' . $tmpFilename if ($tmplHtmlFolder);
	return $tmpFile;        # if we do not give the html folder, we return the real file path
}

##DOC

=head2 createUniqueTempFile

DESC create a unique empty temp file using File::Temp
ARGS template: string, the filename template; 'X' sequence replaced by a unique digit string 
ARGS opth:     hash, option hash passed to File::Temp::tempfile (UNLINK set to 0 by default)
RETV string, the created filename

=cut

sub createUniqueTempFile
{
	my ($template, %opth) = @_;

	$template = "tmp.$$.XXXXXX" unless $template;
	$template =~ tr|/'";(){}*?$|_|;

	$opth{UNLINK} = 0;

	my ($fh, $fn) = File::Temp::tempfile ($template, %opth);
	close $fh;

	return $fn;
}

sub generateUniqueName {
	my ($dir, $baseName, $ext) = @_;

	if (-e $dir . $baseName . ".$ext") {
		my $counter    = 0;
		my $resultName = "";
		while ($resultName eq "") {
			my $tmpName = $baseName . $counter;
			if (!-e $dir . $tmpName . ".$ext") {
				$resultName = $tmpName;
			}
			$counter++;
		}
		$baseName = $resultName . ".$ext";
	}
	else {
		$baseName = $baseName . ".$ext";
	}
	return $baseName;
}

##DOC

=head2 readCSV

DESC Reads a CSV file using Class::CSV. Guesses the separator using Text::CSV::Separator. 
Last element can be an hashref that will be used as optional arguments:
  sep_char: force separator character (won't be guessed)
  skip: number of heading line to skip
  crop: crop leading and trailing whitespaces in each field
  get_separator_options: option hashref passed to Text::CSV::Separator::get_separator
  cvs_xs_options: option hashref passed to Class::CSV->parse.
ARGS filename: The CSV filename.
ARGS fields_and_opth: An array of CSV fields. 
RETV a Class::CSV instance.

=cut

sub readCSV
{
	my ($filename, @fields_and_opth) = @_;

	require Util::Message;

	my $opth = {};

	if ('HASH' eq ref $fields_and_opth[$#fields_and_opth])
	{
		$opth = pop @fields_and_opth;
	}

	my $options = Util::ClassUtil::optionalArguments
	  (
		$opth,
		{
			sep_char       => undef,    # auto or forced
			skip           => 0,        # no. of heading lines to skip
			crop           => 1,        # crop whitespaces around field
			comma_float    => 0,        # expect comma floating point (implies crop)
			cvs_xs_options => {},       # passed to Text::CSV_XS->new
		},
	  );

	$options->{crop} = 1 if $options->{comma_float};

	# trigger data formatting
	my $need_formatting =
	  $options->{crop} ||
	  $options->{comma_float};

	# overrides cvs_xs_options
	$options->{cvs_xs_options}->{binary}   = 1;
	$options->{cvs_xs_options}->{sep_char} = $options->{sep_char}
	  if $options->{sep_char};

	my $undef_cmp = sub
	{
		my ($a, $b) = @_;
		return $a <=> $b if defined $a     and defined $b;
		return 0         if not defined $a and not defined $b;
		return -1        if not defined $a;
		return 1;
	};

	unless (exists $options->{cvs_xs_options}->{sep_char})
	{
		my %std_seps =
		  (
			','  => 1,
			'\t' => 2,
			';'  => 3,
			':'  => 4,
			'|'  => 5,
		  );
		my @seps = Text::CSV::Separator::get_separator
		  (path => $filename, include => [keys %std_seps]);

		if (0 == @seps)    # fallback to comma
		{
			@seps = (',');
		}
		elsif (@seps > 1)
		{
			@seps = sort { &$undef_cmp ($std_seps{$a}, $std_seps{$b}) } @seps;
		}

		$options->{cvs_xs_options}->{sep_char} = $seps[0];
	}

	if (0 == @fields_and_opth)
	{
		## returns raw lines with Text::CSV_XS

		my $csv = Text::CSV_XS->new ($options->{cvs_xs_options});
		open my $fh, $filename
		  or Util::Message->die ("Failed to open '$filename': $!");
		my $lines = $csv->getline_all ($fh, $options->{skip});
		close $fh;
		splice @$lines, 0, $options->{skip};

		if ($need_formatting)
		{
			my $crop        = $options->{crop};
			my $comma_float = $options->{comma_float};

			$lines =
			  [
				map {
					my $row = $_;
					[
						map {
							$_ = Text::Trim::trim ($_)
							  if $crop;
							$_ = _comma_float_format ($_)
							  if $comma_float;
							$_;
						  } @$row
					];
				  } @$lines
			  ];
		}

		return $lines;
	}

	## embed in Class::CSV

	my $csv = Class::CSV->parse
	  (
		filename       => $filename,
		fields         => \@fields_and_opth,
		csv_xs_options => $options->{cvs_xs_options},
	  );

	my $lines = $csv->lines;
	splice @$lines, 0, $options->{skip};

	if ($need_formatting)
	{
		my $crop        = $options->{crop};
		my $comma_float = $options->{comma_float};

		foreach my $csv_line (@$lines)
		{
			foreach my $field_name (@fields_and_opth)
			{
				my $field = $csv_line->get ($field_name);
				$field = Text::Trim::trim ($field)
				  if $crop;
				$field = _comma_float_format ($field)
				  if $comma_float;
				$csv_line->set ($field_name => $field);
			}
		}
	}

	return $lines;
}
sub _comma_float_format
{
	## yes we could wrongly change a single ',' to '.' ... too complex for its worth
	my $changed = ($_[0] =~ s/^(\d*),(\d*)$/$1.$2/);
	return $changed ? $_[0] + 0 : $_[0];
}

1;
