package Util::SimplePivot;
use strict;
use warnings;

use DBI;
use SQL::Abstract;

use Util::SimplePivot::Result;

use Util::Class::Constr;
use Util::Class::Props (
    {name => 'dbi_connection', default => ''},
    {name => 'table_name', default => ''},
);

# example of generating a heatmap using Util::SimplePivot :
#   simplePivot.pl :
#     my $sp = Util::SimplePivot->connect("DBI:SQLite:delta_psi.db",'delta_psi');
#     my $result = $sp->query(
#         ['event_genes',{field=>"primer_forward",label=>"Primer"},'primer_reverse'],
#         ['isi_names','cell_line'],
#         [{field=>'delta_psi',function=>'avg'}],
#         {'isi_genes' => 'RBM9'}
#     );
#     print($result->heatmap(1024,960)->jpeg());
#
#   shell command :
#     perl simplePivot.pl > output.jpg
#
sub connect {
    my ($class, $dbiConnectionString, $tableName, $username, $password) = @_;
    my $dbiConnection = DBI->connect($dbiConnectionString, $username, $password)
        or die $DBI::errstr;
    
    return $class->new(dbi_connection => $dbiConnection, table_name => $tableName);
}

sub DESTROY {
    my ($self) = @_;
    if($self->dbi_connection) {
        $self->dbi_connection->disconnect();
    }
}

sub fields {
    my ($self) = @_;
    my $queryString = 'SELECT * FROM '.$self->table_name.' WHERE 1 == 0';
    my $sth = $self->dbi_connection->prepare($queryString);
    $sth->execute
        or die $DBI::errstr;
    return $sth->{NAME};
}

sub fieldValues {
    my ($self, $field, $count) = @_;
    
    my $sql = SQL::Abstract->new;
    my ($stmt, @bind) = $sql->select($self->table_name, $field, undef, $field);
    
    if($count) {
        $stmt =~ s/^SELECT/SELECT count\(DISTINCT/i;
        $stmt =~ s/ FROM/\) FROM/i;
    } else {
        $stmt =~ s/^SELECT/SELECT DISTINCT/i;
    }
    
    my $sth = $self->dbi_connection->prepare($stmt);
    
    $sth->execute(@bind) or
        die $DBI::errstr;
    
    my @values;
    while(my ($val) = $sth->fetchrow()) {
        push(@values, $val);
    }
    return \@values;
}

# query subroutine parameters :
#   $row_fields
#       reference to an array of field names to be used as rows
#       example: ['event_genes',
#                 {
#                     field=>"primer_forward",  # name of the field in the database
#                     label=>"Primer"           # name that will be visible in the result output
#                 },
#                 'primer_reverse']
#
#   $column_fields
#       reference to an array of field names to be used as columns
#       example: ['isi_names','cell_line']      # see $row_fields for using a hash as field name
#
#   $data_sets
#       reference to an array of hashes with the folowing format :
#       {
#           field   => "name of the field in the database",
#           function=> "name of the database function or reference to a function to use",
#           label   => "name that will be visible in the result output for that dataset",
#       }
#       example :
#           [
#               {
#                   field   =>'delta_psi',
#                   function=>'avg'
#               },
#               {
#                   field   => 'psi',
#                   function=> sub {join(' ',@_)},
#                   label   => 'psi - CONCAT',
#               },
#           ]
#
#   $filter
#       reference to a filter formatted according to the SQL::Abstract documentation
#         see : http://search.cpan.org/~mstrout/SQL-Abstract-1.24/lib/SQL/Abstract.pm#WHERE_CLAUSES
#         for more informations
#
#   $data_sets_orientation
#       Use the value 'columns' to have the data sets displayed as columns, use 'row' to have
#       them displayed as 'rows'. Default value is 'rows' if nothing is passed as parameter.
#
sub query {
    my ($self, $row_fields, $column_fields, $data_sets, $filter, $data_sets_orientation) = @_;
    if(!defined($data_sets_orientation)) {
        $data_sets_orientation = 'rows';
    }
    my $rows_ary_ref = [];  # array ref containing the SQL query of the selected rows
    my $cols_ary_ref = [];  # array ref containing the SQL query of the selected columns
    my $results = {};       # hash ref of hashes of hashes containing the data corresponding to the
                            #  rows, columns and functions selected
    my $errors = {};        # hash ref used to store the error codes
    
    _remove_nonref_fields($row_fields);
    _remove_nonref_fields($column_fields);
    
    foreach my $row (@{$row_fields}){
        $row->{link_field} = _get_field_with_suffix($row, $self->fields,'__link');
    }
    foreach my $col (@{$column_fields}){
        $col->{link_field} = _get_field_with_suffix($col, $self->fields,'__link');
    }
    foreach my $data_set (@{$data_sets}){
        $data_set->{error_field} = _get_field_with_suffix($data_set, $self->fields,'__error');
        $data_set->{link_field} = _get_field_with_suffix($data_set, $self->fields,'__link');
    }
    
    
#   SELECT rows WHERE filter GROUP BY rows ORDER BY rows
    my($stmt, @bind) = _get_select_statement_and_bind($self->table_name, $row_fields, $filter);

    my $sth = $self->dbi_connection->prepare($stmt);
    $sth->execute(@bind);
    if(($data_sets_orientation eq 'rows') == 0 && @$data_sets > 1) {
        $self->_fetch_fields_ary_ref($row_fields, $rows_ary_ref, $sth, $data_sets);
    }
    else {
        $self->_fetch_fields_ary_ref($row_fields, $rows_ary_ref, $sth);
    }
    
#   SELECT columns WHERE filter GROUP BY columns ORDER BY columns
    ($stmt, @bind) = _get_select_statement_and_bind($self->table_name, $column_fields, $filter);

    $sth = $self->dbi_connection->prepare($stmt);
    $sth->execute(@bind);
    if(($data_sets_orientation eq 'rows') == 0 || @$data_sets < 2) {
        $self->_fetch_fields_ary_ref($column_fields, $cols_ary_ref, $sth);
    }
    else {
        $self->_fetch_fields_ary_ref($column_fields, $cols_ary_ref, $sth, $data_sets);
    }
    
    my @row_column_fields = (@$row_fields,@$column_fields);
#   build result table as a hash of hashes of hashes
    my $set_index = 0;
    foreach my $row (@$rows_ary_ref) {
        foreach my $column (@$cols_ary_ref) {
            my $data_set = $data_sets->[$set_index];
#   SELECT fct(data_set) WHERE rows == row AND cols == col GROUP BY rows, cols ORDER BY rows, cols
            my $temp_name = $data_set->{field};
            if(!ref($data_set->{function})) {
                $temp_name = "$data_set->{function} ($temp_name)";
            }
            
            my %temp_filter = %{$filter};
            for(my $index = 0; $index<scalar(@row_column_fields); ++$index) {
                my $temp_value;
                my $offset;
                if(($data_sets_orientation eq 'rows') == 0 && @$data_sets > 1) {
                    $offset = scalar(@$row)-1;
                }
                else {
                    $offset = scalar(@$row);
                }
                if($index<$offset) {
                    $temp_value = $row->[$index]->{field};
                }
                else {
                    $temp_value = $column->[$index-$offset]->{field};
                }
                if(defined($temp_value)) {
                    $temp_filter{$row_column_fields[$index]->{field}} = {'=', $temp_value};
                }
                else {
                    $temp_filter{$row_column_fields[$index]->{field}} = {'=', undef};
                }
            }
            
            my $sql = SQL::Abstract->new;
            ($stmt, @bind) = $sql->select($self->table_name, $temp_name, \%temp_filter);
            
            $sth = $self->dbi_connection->prepare($stmt);
            $sth->execute(@bind);
            if(!ref($data_set->{function})) {
                my $temp_ary_ref = $sth->fetchall_arrayref;
                if(defined(${$temp_ary_ref->[0]}[0])) {
                    $results->{$row}->{$column}->{value} = ${$temp_ary_ref->[0]}[0];
                }
                else {
                    $self->_add_error_to_results($row, $column, $data_set, \%temp_filter,
                                                 $results, $errors);
                }
            }
            else {
                my @values;
                while(my ($val) = $sth->fetchrow()) {
                    if(defined($val)) {
                        push(@values, $val);
                    }
                }
                if(scalar(@values)) {
                    $results->{$row}->{$column}->{value} = $data_set->{function}(@values);
                }
                else {
                    $self->_add_error_to_results($row, $column, $data_set, \%temp_filter,
                                                 $results, $errors);
                }
            }
            $self->_add_link_to_results($row,$column,$data_set,\%temp_filter,$results);
            if(($data_sets_orientation eq 'columns') == 0) {
                if(++$set_index == scalar(@{$data_sets})) {
                    $set_index = 0;
                }
            }
        }
        if(($data_sets_orientation eq 'rows') == 0) {
            if(++$set_index == scalar(@{$data_sets})) {
                $set_index = 0;
            }
        }
    }
    
    my $r = Util::SimplePivot::Result->new(row_fields => [map($_->{field},@$row_fields)],
            col_fields => [map($_->{field},@$column_fields)],data_sets => $data_sets,
            rows_table => $rows_ary_ref,cols_table => $cols_ary_ref,data_hash => $results,
            cache_errors => $errors);
    return $r;
}

sub _remove_nonref_fields {
    my ($fields) = @_;
    foreach my $field (@$fields) {
        if(!ref($field)) {
            my %temp_hash = (
                field => $field,
                label => $field,
            );
            $field = \%temp_hash;
        }
    }
}

sub _get_select_statement_and_bind {
    my ($table_name, $fields, $filter) = @_;
    
    my $sql = SQL::Abstract->new;
    
#   SELECT rows WHERE filter GROUP BY rows ORDER BY rows
    my($stmt, @bind) = $sql->select($table_name, [map($_->{field},
                                  @$fields)], $filter);
    my @group_and_order_by = map($_->{field}, @$fields);
    my ($temp_stmt, @temp_bind) = $sql->where(undef, \@group_and_order_by);
    $stmt = $stmt.$temp_stmt;
    #SQL::Abstract cant generate 'group by' clause so we use a modified 'order by' clause
    $stmt =~ s/ORDER /GROUP /i;
    $stmt = $stmt.$temp_stmt;
    
    return ($stmt, @bind);
}

sub _add_data_set_to_fields {
    my ($fields, $ary_ref, $data_sets, $sth) = @_;
    my %temp_hash = (
        field => 'Data sets',
        label => 'Data sets',
    );
    push(@{$fields},\%temp_hash);
    for(my $ref = $sth->fetch; defined($ref); $ref = $sth->fetch) {
        foreach my $data_set (@$data_sets) {
            if(defined($data_set->{label})) {
                push(@{$ary_ref},_add_data($ref,$data_set->{label}));
            }
            else {
                push(@{$ary_ref},_add_data($ref,$data_set->{field}));
            }
        }
    }
}

sub _fetch_fields_ary_ref {
    my ($self, $fields, $ary_ref, $sth, $data_sets) = @_;
    my $sql = SQL::Abstract->new;
    my $has_link_tbl;
#    select tbl_name from sqlite_master where tbl_name == $self->table_name.'__link'
    my ($stmt, @bind) = $sql->select('sqlite_master', 'DISTINCT tbl_name',
                                     [{tbl_name => {'=', $self->table_name.'__link'}}] );
    my $temp_sth = $self->dbi_connection->prepare($stmt);
    $temp_sth->execute(@bind);
    if(defined($temp_sth->fetch)) {
        $has_link_tbl = '1';
    }
    
    for(my $ref = $sth->fetch; defined($ref); $ref = $sth->fetch) {
        for(my $i = 0; $i < @{$fields}; ++$i){
            my $link;
            if(defined($has_link_tbl)) {
                my %filter = (
                    column_name => {'=', $fields->[$i]->{field}},
                    column_value => {'=', $ref->[$i]},
                );
                ($stmt, @bind) = $sql->select($self->table_name.'__link', 'DISTINCT '.'link',
                                             \%filter);
                $temp_sth = $self->dbi_connection->prepare($stmt);
                $temp_sth->execute(@bind);
                my @values;
                while(my ($val) = $temp_sth->fetchrow()) {
                    push(@values, $val);
                }
                if(@values == 1) {
                    $link = $values[0];
                }
            }
            my %temp_hash = (
                field => $ref->[$i],
                href => $link,
            );
            $ref->[$i] = \%temp_hash;
        }
        if(defined($data_sets)) {
            foreach my $data_set (@$data_sets) {
                push(@{$ary_ref},_add_data($ref,$data_set));
            }
        }
        else {
            my @temp_array;
            push(@temp_array, @{$ref});
            push(@{$ary_ref}, \@temp_array);
        }
    }
    if(defined($data_sets)) {
        my %temp_hash = (
            field => 'Data sets',
            label => 'Data sets',
        );
        push(@{$fields},\%temp_hash);
    }
}

sub _add_error_to_results {
    my ($self, $row, $column, $data_set, $filter, $results, $errors) = @_;
    if(defined($data_set->{error_field})){
        my $sql = SQL::Abstract->new;
        
        my ($stmt, @bind) = $sql->select($self->table_name, 'DISTINCT '.$data_set->{error_field},
                                         $filter);
        my $sth = $self->dbi_connection->prepare($stmt);
        $sth->execute(@bind);
        my @values;
        while(my ($val) = $sth->fetchrow()) {
            if(defined($val)){
                push(@values, $val);
            }
        }
        if(scalar(@values) ) {
            $results->{$row}->{$column}->{value} = join(',',@values);
            $errors->{$results->{$row}->{$column}->{value}} = $results->{$row}->{$column}->{value};
        }
    }
}

sub _add_link_to_results {
    my ($self, $row, $column, $data_set, $filter, $results) = @_;
    if(defined($data_set->{link_field})){
        my $sql = SQL::Abstract->new;
        
        my ($stmt, @bind) = $sql->select($self->table_name, 'DISTINCT '.$data_set->{link_field},
                                         $filter);
        my $sth = $self->dbi_connection->prepare($stmt);
        $sth->execute(@bind);
        my @values;
        while(my ($val) = $sth->fetchrow()) {
            if(defined($val)){
                push(@values, $val);
            }
        }
        if(scalar(@values) == 1) {
            $results->{$row}->{$column}->{href} = join(',',@values);
        }
    }
}

sub _get_field_with_suffix {
    my ($data_set, $fields, $suffix) = @_;
    my $expected_name = $data_set->{field}.$suffix;
    foreach my $field (@{$fields}){
        if($expected_name eq $field){
            return $field;
        }
    }
    return undef;
}

sub _add_data {
    my ($ref,$data) = @_;
    my @result;
    push(@result,@{$ref},$data);
    return \@result;
}

1;