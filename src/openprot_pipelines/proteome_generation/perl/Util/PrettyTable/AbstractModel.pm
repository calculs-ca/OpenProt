
package Util::PrettyTable::AbstractModel;

use strict;
use Moose;
use JSON;

has _dbhSqlite       => (is => 'rw');
has _sqlitePath      => (is => 'ro', isa => 'Str');
has _insertMainTable => (is => 'rw');
has _insertAuxTable  => (is => 'rw');

sub BUILD {
    my ($self) = @_;

    my $sqliteFilePath = $self->_sqlitePath;

    my $dbh = DBI->connect("dbi:SQLite:dbname=$sqliteFilePath", "", "");

    $dbh->{AutoCommit} = 0;
    $dbh->{RaiseError} = 1;

    $self->_dbhSqlite($dbh);
}

sub _createSchema {
    my ($self) = @_;

    my $sqliteFilePath = $self->_sqlitePath;
    unlink $sqliteFilePath;

    my $dbh = DBI->connect("dbi:SQLite:dbname=$sqliteFilePath", "", "");

    $dbh->{AutoCommit} = 0;
    $dbh->{RaiseError} = 1;

    $self->_dbhSqlite($dbh);

    # create tables :

    my $createMainTableStmt =
      $self->_getCreateTableStmt($self->getTableName(), "", $self->getMainColDefs());

    $self->_dbhSqlite()->do($createMainTableStmt);

    my $createAuxTableStmt = $self->_getCreateTableStmt($self->getAuxTableName() . " USING fts2",
        "virtual", $self->getSearchableColDef());

    $self->_dbhSqlite()->do($createAuxTableStmt);

    $self->_dbhSqlite()->do('create table FormatDefinitionCode (className varchar(255), code text)');

    my $thisClass = ref($self);
    
    my $ptCodeFile =  $self->_getThisClassFilePath();
     #'/home/maxime/workspace/lib_inhouse/Casa/PrettyTable/MeansSTDevImageSprot.pm';

    open FH_IN, $ptCodeFile;
    my @lines = <FH_IN>;
    my $ptCode = join("", @lines);
    
    
    $self->_dbhSqlite()->do(
        'insert into FormatDefinitionCode (className, code) values (?, ?)', 
        undef, $thisClass, $ptCode);
    
    # prepare insert statments :

    my $s = $self->_createInsertStmt($self->getTableName(), $self->getMainColDefs);

    my $sthInsertMainTable = $dbh->prepare($s);

    $self->_insertMainTable($sthInsertMainTable);

    $s = $self->_createInsertStmt($self->getAuxTableName(),
        $self->_augment4VirtualTable($self->getSearchableColDef(), 'rowid', 'last_insert_rowid()'));

    my $sthInsertAuxTable = $dbh->prepare($s);

    $self->_insertAuxTable($sthInsertAuxTable);
}

#    my $ptCodeFile = '/home/maxime/workspace/lib_inhouse/Casa/PrettyTable/MeansSTDevImageSprot.pm';

sub CREATE_INSTANCE {
    my ($dbPath) = @_;

    my $dbh = DBI->connect("dbi:SQLite:dbname=$dbPath", "", "");

    $dbh->{RaiseError} = 1;

    my $s0 =  $dbh->prepare('select className, code from FormatDefinitionCode');
    $s0->execute();
    my $res = $s0->fetchrow_arrayref();
    
    my ($ptClassName, $ptCode) = @$res;
    
    #open FH_IN, $ptCodeFile;
    
    #my @lines = <FH_IN>;
    #my $ptCode = join("\n", @lines);
    
    eval $ptCode;
    
    if($@) {
        die "compilation error in $@ \n $ptCode";
    }
    
    my $pt = $ptClassName->new(_sqlitePath => $dbPath);
    
    return $pt;
}

sub _getThisClassFilePath {

    my $inc_ = \%INC;
    my $pak = ref(shift);
    $pak =~ s/::/\//gi;
    my $packagePath = $inc_->{$pak . '.pm'};

    return $packagePath;    
}

sub getAuxTableName {
    my ($self) = @_;

    return $self->getTableName() . "_AUX";
}

sub _getCreateTableStmt {
    my ($self, $tableName, $tableModifier, $colDefs) = @_;

    my $colsRef = $self->_getCols4CreateTable($colDefs);
    my $cols = join(",", @$colsRef);

    my $res = "create $tableModifier table $tableName (" . $cols . ")";

    return $res;
}

sub _createInsertStmt {
    my ($self, $tableName, $colDefs) = @_;

    my @list  = ();
    my @list2 = ();

    for (my $i = 0; $i < @{$colDefs}; $i += 2) {

        push(@list, $colDefs->[$i]);

        if ($colDefs->[$i + 1] eq 'last_insert_rowid()') {
            push(@list2, $colDefs->[$i + 1]);
        }
        else {
            push(@list2, '?');
        }
    }

    "insert into $tableName (" . join(",", @list) . ") values (" . join(",", @list2) . ")";
}

sub _getCols4CreateTable {
    my ($self, $cols) = @_;

    my $list = [];

    for (my $i = 0; $i < @{$cols}; $i += 2) {

        push(@$list, $cols->[$i] . " " . $cols->[$i + 1]);
    }

    return $list;
}

sub _isSearcheableCol {
    my ($self, $colName) = @_;
    
    my $searchableColName = $self->getSearchableColDef()->[0];
    
    return $colName eq $searchableColName;
}

sub _augment4VirtualTable {
    my ($self, $colDefs, $col, $val) = @_;

    push(@$colDefs, $col);
    push(@$colDefs, $val);

    return $colDefs;
}

sub executePagedQuery {
    my ($self, $searchExpr, $offset, $pageSize, $orderCol, $orderDir) = @_;

    my $tableName         = $self->getTableName();
    my $auxTableName      = $self->getAuxTableName();
    my $colDefs           = $self->getMainColDefs();
    my $searchableColName = $self->getSearchableColDef()->[0];

    my @list = ();

    for (my $i = 0; $i < @{$colDefs}; $i += 2) {

        push(@list, $colDefs->[$i]);
    }

    push(@list, $searchableColName);

    my $q =
        "select "
      . join(',', @list)
      . " from  $tableName t, $auxTableName atn"
      . " where t.rowid = atn.rowid ";
      
    if(defined($searchExpr)) {
      $q .= " and $searchableColName match ?";
    }
    
    if ($orderCol) {
        if ($orderDir) {
            $q .= " order by $orderCol $orderDir";
        }
        else {
            $q .= " order by $orderCol";
        }
    }

    $q .= " limit $offset, $pageSize";

    my $dbh    = $self->_dbhSqlite();
    my $countQ = $self->_getCountQuery();

    my $st = $dbh->prepare($countQ);
    
    if(defined($searchExpr)) {
        $st->execute($searchExpr);
    }
    else {
        $st->execute();
    }
    
    my $count = $st->fetchrow_arrayref()->[0];

    $st = $dbh->prepare($q);

    my $r;
    
    if(defined($searchExpr)) {
        $r = $st->execute($searchExpr);
    }
    else {
        $r = $st->execute();
    }

    my $res = $st->fetchall_arrayref();

    $dbh->disconnect();

    my $jsResult = {
        rows  => $res,
        count => $count        
    };

    return $jsResult;    
}

sub _getCountQuery {
    my ($self, $searchExpr) = @_;

    my $tableName         = $self->getTableName();
    my $auxTableName      = $self->getAuxTableName();
    my $colDefs           = $self->getMainColDefs();
    my $searchableColName = $self->getSearchableColDef()->[0];

    my @list = ();

    for (my $i = 0; $i < @{$colDefs}; $i += 2) {

        push(@list, $colDefs->[$i]);
    }

    "select count(*) from $auxTableName atn where  $searchableColName match ?";
}

sub getMainColDefs {
    my ($self) = @_;

    my $tf = $self->getTableFormat();

    my $res = [];

    for my $col (@$tf) {

        if(! $self->_isSearcheableCol($col->{dataIndex})) {
            
            push(@$res, $col->{dataIndex});
            push(@$res, $col->{dbtype});
        }
    }

    return $res;
}

sub getClientUISpecs {
    my ($self) = @_;

    my $tf = $self->getTableFormat();

    my $recordDefinition = [];
    my $columnModel      = [];
    my $c                = 0;

    for my $col (@$tf) {

        push(
            @$recordDefinition,
            {   name    => $col->{dataIndex},
                mapping => $c
            }
        );

        my $col_i = {
            dataIndex => $col->{dataIndex},
            header    => $col->{header},
            width     => $col->{width}
        };

        if ($col->{sortable}) {
            $col_i->{sortable} = JSON::true;
        }
        
        if ($col->{hidden}) {
            $col_i->{hidden} = JSON::true;
        }
        
        push(@$columnModel, $col_i);

        $c++;
    }

    return {
        recordDefinition => $recordDefinition,
        columnModel      => $columnModel,
        rowItemName => $self->getRowItemName()
    };
}

1;
