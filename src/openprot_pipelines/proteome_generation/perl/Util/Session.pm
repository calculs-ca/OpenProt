
package Util::Session;

use Util::Class::Constr 'pre_process', 'initialization';
use Util::Class::Props ({name => dbixConnection});


my $__instance;

sub pre_process {
    my ($self, @args) = @_;
    
    return (
        dbixConnection  => $args[0]
    );
}

sub initialization {
    my ($self) = @_;
}

sub rawDbiConnection {
    my ($self) = @_;
    
    my $dbix = $self->dbixConnection();
    
    return $dbix->getDBIConnection();
}

sub instance {
    if(@_) {
        $__instance = shift;
    }
    else {    
        return $__instance;
    }
}

1;
