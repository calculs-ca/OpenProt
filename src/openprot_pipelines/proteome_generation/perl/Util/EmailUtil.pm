package Util::EmailUtil;
use strict;
use Net::SMTP;
#use Error::Simple;
use Error qw(:try);
use CAM::EmailTemplate::SMTP;

use constant LOGFILE => "/var/log/emailUtil.log";

sub getDate{
	my @time = gmtime(time);
	my $date = ($time[5] + 1900) . "-" . ($time[4] + 1) . "-". $time[3] ;
	my $timeOfDay = $time[2] . ":" . $time[1] . ":" . $time[0];
	return "$date at $timeOfDay";
}

sub sendEmailTo {
	my($to,$from,$subject,$message) = @_;

	my $smtp = Net::SMTP->new("smtpim.usherbrooke.ca");
	
	die "Couldn't connect to server smtpim.usherbrooke.ca" unless $smtp;
	
	$smtp->mail($from);
	$smtp->to($to);
	
	# Start the mail  
	$smtp->data(); 
	
	# Send the header  
	# This address will appear in the message  
	$smtp->datasend("To:  $to\n"); 
	
	# So will this one  
	$smtp->datasend("From:  $from\n");  
	$smtp->datasend("Subject: $subject\n"); 
	$smtp->datasend("\n"); 
	
	# Send the body.  
	$smtp->datasend($message);
	
# 	open(my $log, ">>" . LOGFILE);
# 	print $log getDate() . ": ";
    print STDERR getDate() . ": ";
	if(!$smtp->dataend()){
# 		print $log "ERROR: could not send " . $subject . " email to: " . $to . " \n";
        print STDERR "ERROR: could not send " . $subject . " email to: " . $to . " \n";
		return -1;
	}
	else{
# 		print $log "Send " . $subject . " to: " . $to . "\n";
        print STDERR "Send " . $subject . " to: " . $to . "\n";
		$smtp->quit();
 	}
# 	close $log;
	return 1;
}

 sub sendEmailToArr {
 	my($to,$from,$subject,$message) = @_;
 	my $smtp = Net::SMTP->new("smtpim.usherbrooke.ca");
 	
 	die "Couldn't connect to server smtpim.usherbrooke.ca" unless $smtp;
 	
 	$smtp->mail($from);
 	$smtp->to(@$to);
 	
 	# Start the mail  
 	$smtp->data(); 
 	
 	# Send the header  
 	# This address will appear in the message  
 	my $toStr = join(",",@$to);
 	$smtp->datasend("To:  $toStr\n"); 
 	
 	# So will this one  
 	$smtp->datasend("From:  $from\n");  
 	$smtp->datasend("Subject: $subject\n"); 
 	$smtp->datasend("\n"); 
 	# Send the body.  
 	$smtp->datasend($message);
 	
	open(my $log, ">>" . LOGFILE);
	print $log getDate() . ": ";
	# Send the termination string 
	if(!$smtp->dataend()){
		print $log "ERROR: could not send " . $subject . " email to: " . $to . " \n";
		return -1;
	}
	else{
		print $log "Send " . $subject . " to: " . $to . "\n";
		$smtp->quit();
 	}
	#close $log;

 	$smtp->quit();
 }

sub sendHTMLEmailTo {
	my($to,$toName,$from,$fromName,$subject,$message) = @_;
	
	CAM::EmailTemplate::SMTP->setHost("smtpim.usherbrooke.ca");
	my $template;
	my $perl5lib = $ENV{"PERL5LIB"};
    my @perlPaths = split(/:/,$perl5lib);
    foreach my $path (@perlPaths) {
		my $confPath = $path . "/Util/htmlEmailTmpl.tmpl";
		if (-e $confPath) {
			$template = new CAM::EmailTemplate::SMTP( $confPath);
			last();
		}
    }
	if(!defined($template)){
		die("Unable to load Html template file in sendHTMLEmailTo()");
	}
	
	$template->setParams(
			recipient => $to,
			toName => $toName,
			from => $from,
			fromName => $fromName,
			subject => $subject,
			message => $message
	);
	open(my $log, ">>" . LOGFILE);
	print $log getDate() . ": ";
	if ($template->send()) {
		print $log 'Sent: ' . $subject . ' to: ' . $to . "\n";
	} else {
		print $log 'Doh!  ' . $template->{sendError} . "\n";
	}
	#close $log;
	return 1;
}

1; 