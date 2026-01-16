package Util::CasaHeatmap;
use strict;
use warnings;

use DBI;
use SQL::Abstract;
use File::Util;

use Util::SimplePivot;

# this class is a wrapper over the Util::SimplePivot class, see Util::SimplePivot for more
# details on the subroutines
use Util::Class::Constr;
use Util::Class::Props (
    {name => 'simple_pivot', default => ''},
);

sub connect {
    my ($class, $dbiConnectionString, $tableName, $username, $password) = @_;
    my $sp = Util::SimplePivot->connect($dbiConnectionString, $tableName, $username, $password)
        or die $DBI::errstr;
    
    return $class->new(simple_pivot => $sp);
}

sub change_table {
    my ($self, $new_table) = @_;
    if($new_table) {
        $self->simple_pivot->table_name($new_table);
    }
}

sub fields {
    my ($self) = @_;
    return $self->simple_pivot->fields;
}

sub get_field_values {
    my ($self, $field) = @_;
    
    return $self->simple_pivot->fieldValues($field)
        or die $DBI::errstr;
}

sub count_field_values {
    my ($self, $field) = @_;
    
    my ($count) = @{$self->simple_pivot->fieldValues($field, '1')}
        or die $DBI::errstr;
    return $count;
}

sub get_search_query_values {
    my ($self, $field, $begins_by, $count) = @_;
    my $connection = $self->simple_pivot->dbi_connection;
    
    my $sql = SQL::Abstract->new;
    my %where = (
       $field => { 'LIKE', $begins_by.'%' }
    );
    my ($stmt, @bind) = $sql->select($self->simple_pivot->table_name, $field, \%where, $field);
    
    if($count) {
        $stmt =~ s/^SELECT/SELECT count\(DISTINCT/i;
        $stmt =~ s/ FROM/\) FROM/i;
    } else {
        $stmt =~ s/^SELECT/SELECT DISTINCT/i;
    }
    $stmt =~ s/WHERE /WHERE upper\(/i;
    $stmt =~ s/ LIKE /\) LIKE upper\(/i;
    $stmt =~ s/ ORDER/\) ORDER/i;
    
    my $sth = $connection->prepare($stmt);
    
    $sth->execute(@bind) or
        die $DBI::errstr;
    my @values;
    while(my ($val) = $sth->fetchrow()) {
        push(@values, $val);
    }
    
    return \@values;
}

sub count_search_query_values {
    my ($self, $field, $begins_by) = @_;
    
    my ($count) = @{$self->get_search_query_values($field, $begins_by, '1')}
        or die $DBI::errstr;
    
    return $count;
}

sub query {
    my ($self, $row_fields, $column_fields, $data_sets, $filter, $data_sets_orientation) = @_;
    
    return $self->simple_pivot->query(
        $row_fields,
        $column_fields,
        $data_sets,
        $filter,
        $data_sets_orientation
    );
}

sub generate_temp_image {
    my ($self, $result, $temp_file_path, $width, $height, $heat_function) = @_;
    
    my($util) = File::Util->new();
    
    my $image = $result->heatmap($width,$height,'1',$heat_function)->png();
    $util->write_file(
        'file' => $temp_file_path,
        'content' => $image,
    );
}

sub generate_temp_imagemap {
    my ($self, $result, $temp_file_path, $id, $parse_function) = @_;
    
    my($util) = File::Util->new();
    
    my ($imagemap, $n) = $result->html_imagemap($id,$parse_function);
    
    $util->write_file(
        'file' => $temp_file_path,
        'content' => '" usemap="#values_map_'.$id.'" onload="generatetooltips('.$n.','.$id.')"/>'.
                        ${$imagemap},
    );
    return ($imagemap, $n);
}

sub get_existing_temp_imagemap {
    my ($self, $temp_file_path) = @_;
    
    my($util) = File::Util->new();
    $util->touch($temp_file_path.'.png');
    $util->touch($temp_file_path.'.imgmap');
    
    my($content) = $util->load_file($temp_file_path.'.imgmap');
    
    return \$content;
}

sub get_config_hashref {
    my ($self, $config_name) = @_;
    my %config;
    
    my $sql = SQL::Abstract->new;
    my %where = (
       config_name => { '=', $config_name }
    );
    my ($stmt, @bind) = $sql->where(\%where);
    my $sth = $self->simple_pivot->dbi_connection->prepare('SELECT DISTINCT parameter,value
        FROM request_config '.$stmt);
    $sth->execute(@bind) or die $DBI::errstr;
    
    my $end_reached = 0;
    while(!$end_reached) {
        my $row = $sth->fetchrow_arrayref;
        if($row) {
            $config{$row->[0]} = $row->[1];
        } else {
            $end_reached = 1;
        }
    }
    
    return \%config;
}

1;