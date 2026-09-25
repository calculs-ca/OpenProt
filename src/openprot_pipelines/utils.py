import argparse
import base64
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import textwrap
import zlib
import datetime
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from mmap import mmap
from timeit import default_timer

import logging

logger = logging.getLogger(__file__)



def batch_iterator(iterable, batch_size):
    iterator = iter(iterable)
    while batch := list(islice(iterator, batch_size)):
        yield batch

def zip_string_to_base64(s):
    return base64.b64encode(zlib.compress(s.encode('utf-8'))).decode('ascii')

def unzip_string_from_base64(base_64_string):
    return zlib.decompress(base64.b64decode(base_64_string)).decode("utf8")


validate_db_alias_regex = re.compile("^[A-Za-z][A-Za-z0-9_]*$")

class SqliteHelper:

    object_dict_row_factory = None

    def __init__(self, db_file=None, delete_if_exists=False, mode="bigwrite", row_factory=None, extensions=()):

        if db_file is not None:
            if delete_if_exists and os.path.exists(db_file):
                os.remove(db_file)
        else:
            db_file = ":memory:"

        valid_modes = ["bigwrite", "bigread", "normal"]
        if mode not in valid_modes:
            raise Exception(f"invalid mode {mode}, must be one of {valid_modes}")

        self.mode = mode
        self._db_file = db_file
        self._con = None
        self.row_factory = row_factory
        self._file_info_for_debug = [f"file: {db_file}"]
        self.extensions = extensions

    def __enter__(self):
        if self._con is None:
            self._open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._con.commit()
        self._con.close()

    def _open(self):

        logger.debug("will open sqlite %", self._db_file)
        try:
            c = sqlite3.connect(self._db_file)

            if self.row_factory is not None:
                c.row_factory = self.row_factory

            if self.mode == "bigwrite":
                # benchmarks with various settings:
                # no pragmas, defaults          :  00:03:11.62, 00:02:54.38
                # jour-off, lock-exl cacDEFAULT :  00:02:30.51
                # jour-off, lock-exl cac250k    :  00:02:33.84, 00:02:33.74
                # jour-off, lock-exl cac500k    :  00:02:24.88
                # jour-off, lock-exl cac1000k   :  00:02:38.82

                c.execute("PRAGMA journal_mode = OFF")
                #c.execute("PRAGMA locking_mode = EXCLUSIVE")
                #c.execute("PRAGMA cache_size = 250000")
                # small gains, not worth it:
                # c.execute("PRAGMA synchronous = 0")
            elif self.mode == "bigread":
                c.execute("PRAGMA query_only = ON")

            self._con = c

            if self.extensions:
                # python's sqlite3 refuses load_extension() as a SQL function
                self._con.enable_load_extension(True)
                for ext in self.extensions:
                    self._con.load_extension(str(ext))
                self._con.enable_load_extension(False)

        except Exception as ex:
            raise Exception(f"exception while opening sqlite file: {self._db_file}: {ex}")

    def execute(self, *args, **kwargs):
        try:
            return self._con.execute(*args, **kwargs)
        except Exception as ex:
            def f(s):
                if isinstance(s, str):
                    return f"{textwrap.dedent(s)}"
                else:
                    return f"{s}"

            args = ",".join([f(a) for a in args])
            print(f"query execution failed: {args}, {kwargs}, on db: {self._db_file}", file=sys.stderr)
            raise ex

    def execute_block(self, sql_block):
        for statement in sql_block.split(";"):
            # sqlite3 rejects a block of several statements, and tolerates blank ones
            if statement.strip() != "":
                self.execute(statement)

    def attach(self, **kwargs):
        """
        example:

        db.attach(a_db, 'a.db', other_db="the-file.db")

        will call the following on the underlying connection:

        attach database 'a.db' as a_db;
        attach database 'the-file.db' as other_db;

        database files must exist, otherwise use attach_new()
        """
        self._attach(True, kwargs)

    def attach_new(self, **kwargs):
        self._attach(False, kwargs)

    def _attach(self, should_exist, kwargs):
        for db_alias, db_file in kwargs.items():
            if not validate_db_alias_regex.match(db_alias):
                raise Exception(f"{db_alias} is not a valid alias")
            if should_exist and not os.path.exists(db_file):
                raise Exception(f"{db_file} not found")
            cmd = f"attach database '{db_file}' as {db_alias}"

            logger.debug(cmd)

            self._con.execute(cmd)
            self._file_info_for_debug.append(f"{cmd};")


    def debug_info(self):
        return "\n".join(self._file_info_for_debug)

    def reopen(self):
        self._con.commit()
        self._con.close()
        self._open()

    def vacuum(self):
        self.execute("vacuum")

    def __getattr__(self, name):
        a = self.__class__.__dict__.get(name)
        if a is None:
            return self._con.__getattribute__(name)
        else:
            return a

    def invoke_script(self, script_file, verbose=False):
        if verbose:
            print(f"will execute script: {script_file}")
        with open(script_file) as f:
            sc = f.read()
            if verbose:
                print("=============== script =============")
                print(sc)
                print(f"on: {self._db_file}")
                print("====================================")
            try:
                cursor = self._con.cursor()
                cursor.executescript(sc)
            except Exception as ex:
                print(
                    f"error in script {script_file} on db {self._db_file}\n"
                    f"  sqlite_errorname={getattr(ex, 'sqlite_errorname', None)} "
                    f"sqlite_errorcode={getattr(ex, 'sqlite_errorcode', None)}\n"
                    f"  libsqlite={sqlite3.sqlite_version} "
                    f"TMPDIR={os.environ.get('TMPDIR')} "
                    f"SQLITE_TMPDIR={os.environ.get('SQLITE_TMPDIR')}\n"
                    f"  {ex}"
                )
                raise ex

    def swallow_tsv_files(
            self, table_name, list_of_files,
            separator="\t",
            verbose=False, stdout=sys.stdout, stderr=sys.stderr
    ):

        def i():
            if separator == "\t":
                yield ".mode tabs"
            else:
                yield f".separator '{separator}'"

            for a in list_of_files:
                yield f".import '{a}' {table_name}"
            yield ".quit\n"

        con_was_open = False
        if self._con is not None:
            self._con.commit()
            self._con.close()
            con_was_open = True
        try:

            _script = "\n".join(i())

            if verbose:
                print(_script)

            result = subprocess.run(
                ["sqlite3", self._db_file],
                input=_script,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False # We handle the exception manually below
            )            

            
            if result.stdout:
                print(result.stdout, end="", file=stdout)
            if result.stderr:
                print(result.stderr, end="", file=stderr)

            if result.returncode != 0:
                raise RuntimeError(
                    f"sqlite3 commands failed with exit code {result.returncode}\n"
                    f"Script sent:\n{_script}\n"
                    f"Error output:\n{result.stderr}"
                )
                
            return result.stdout, result.stderr
        finally:
            if con_was_open:
                self._open()

def sqlite_connect(db_file, delete_if_exists=False):

    if delete_if_exists and os.path.exists(db_file):
        os.remove(db_file)

    c = sqlite3.connect(db_file)
    c.execute("PRAGMA journal_mode = OFF")
    c.execute("PRAGMA synchronous = 0")
    c.execute("PRAGMA cache_size = 1000000")
    c.execute("PRAGMA locking_mode = EXCLUSIVE")

    return c

def sqlite_insert_into(table_name, number_of_cols, col_list=None):

    if col_list is not None:
        col_list = ",".join(col_list)
        col_list = f"({col_list})"
    else:
        col_list = ""

    c = ','.join(['?' for i in range (0, number_of_cols)])
    return f"insert into {table_name} {col_list} values ({c})"


def sqlite_in_list(l):
    return f"({','.join(['?']*len(l))})"

class BashScript:

    class Writer:
        """
        Delegates everything to the underlying file writer, and adds code_block, line, etc
        """

        def __init__(self, writer):
            self._writer = writer

        def __getattr__(self, name):
            return getattr(self._writer, name)

        def code_block(self, s):
            self._writer.write(textwrap.dedent(s))
            self._writer.write("\n")

        def line(self, line):
            self._writer.write(f"{line}\n")
            

    @staticmethod
    @contextmanager
    def writer(script_file_path):
        """
        Writes an executable bash script: opens script_file_path, writes the shebang,
        yields a BashScript.Writer for the script body, then chmods it 0o764.
        """
        script_file_path = Path(script_file_path)
        with open(script_file_path, "w") as f:
            f.write("#!/bin/bash\n\n")
            yield BashScript.Writer(f)

        os.chmod(script_file_path, 0o764)


class TimeLogger:

    def __init__(self, action_msg, quiet=False):
        self.start = datetime.datetime.now()
        self.sub_timer_start = datetime.datetime.now()
        self.counter = 0
        self.action_msg = action_msg
        self.quiet = quiet
        if not quiet:
            print(f"start [{action_msg}]")

    def __enter__(self):
        return self

    def _format(self, i):
        hours, remainder = divmod(i.total_seconds(), 3600)
        minutes, seconds = divmod(remainder, 60)
        return '{:02}:{:02}:{:02}'.format(int(hours), int(minutes), round(seconds, 2))

    def time_since_last_call(self):
        now = datetime.datetime.now()
        i = now - self.sub_timer_start
        self.sub_timer_start = now
        return i

    def formated_time_since_last_call(self):
        return self._format(self.time_since_last_call())

    def log_once_every(self, msg, every_n=None):
        if not self.quiet:
            self.counter += 1
            if every_n is None or self.counter % every_n == 0:

                i = self.time_since_last_call()
                if every_n is None:
                    every_n = ""
                print(f"| - {every_n} {msg} [{self._format(i)}]")

    def __exit__(self, exc_type, exc_val, exc_tb):
        if not self.quiet:
            i = datetime.datetime.now() - self.start
            print(f"ended [{self.action_msg}] in [{self._format(i)}]")


@contextmanager
def time_logger(label, is_on=True):

    if not is_on:
        yield ""
        return
    start = default_timer()
    print(f"will start {label}")
    try:
        yield ""
    finally:
        print(f"{label} completed in {round(default_timer() - start, 2)}")


def env_var(name, default=None):
    value = os.environ.get(name)
    if value is not None:
        return value
    return default

def mandatory_env_var(name):
    v = env_var(name)
    if v is None:
        raise Exception(f"env var {name} must be set")
    return v


class BadTSVFormatException(Exception):
    def __init__(self, msg, col_count):
        super().__init__(msg)
        self.col_count = col_count



def pack_func(line_separated_file, offset_file):

    def gen():
        with open(line_separated_file) as f_in:
            start_pos = 0
            for line in f_in:
                end_pos = len(line)
                yield start_pos, end_pos - 1
                start_pos = end_pos

    with open(offset_file, "w") as f_out:
        for start, end in gen():
            f_out.write(str(start))
            f_out.write("\t")
            f_out.write(str(end))
            f_out.write("\n")

def de_pack(line_number, indexed_file, offset_file):

    def get_start_end():
        with open(offset_file) as of:
            c = 1
            for line in of:
                if c == line_number:
                    start, end = line.strip().split()
                    return int(start), int(end)
                c += 1

            raise Exception(f"!")

    start, end = get_start_end()

    with open(indexed_file) as f:
        f.seek(start)
        return f.read(end)



def test_pack_func():
    pack_func(
        "/home/maxou/dev/site-altorf/tmp/pac-funcs/topak.txt",
        "/home/maxou/dev/site-altorf/tmp/pac-funcs/topak.txt.offsets"
    )

    line = de_pack(
        2,
        "/home/maxou/dev/site-altorf/tmp/pac-funcs/topak.txt",
        "/home/maxou/dev/site-altorf/tmp/pac-funcs/topak.txt.offsets"
    )
    print(line)


class Counter:
    def __init__(self, c=0):
        self.c = c

    def next(self):
        self.c = self.c + 1
        return self.c


def get_mandatory_path_var(name, is_dir=True):
    v = os.environ.get(name)
    if v is None:
        raise Exception(f"env var {name} must be set and refer to a path")
    if not os.path.exists(v):
        raise Exception(f"env var {name} refers to non existing path {v}")
    if is_dir and not os.path.isdir(v):
        raise Exception(f"env var {name} refers to a file, should be a directory: {v}")
    return v

def get_file_block(fpath, start, end):
    with open(fpath, 'r+b') as f:
        mm = mmap(f.fileno(), 0)
        return mm[start:end]



class LocalizedFile:

    def __init__(self, remote_file):
        self.remote_file = remote_file
        self.local_copy = os.path.join(
            os.environ["__scratch_dir"],
            os.path.basename(remote_file)
        )

    def up_if_absent(self):
        if not os.path.exists(self.local_copy):
            self.up()

    def up(self):
        with TimeLogger(f"upload {self.remote_file}") as _:
            shutil.copyfile(self.remote_file, self.local_copy)

    def down(self):
        with TimeLogger(f"download {self.remote_file}") as _:
            shutil.copyfile(self.local_copy, self.remote_file)

    def __fspath__(self):
        return self.local_copy

    def __repr__(self):
        return f"{self.local_copy} <-> {self.remote_file}"

    def __str__(self):
        return self.__repr__()


class ArgParseEnvDefault(argparse.Action):
    def __init__(self, env_var_name, required=True, default=None, **kwargs):
        if env_var_name:
            if env_var_name in os.environ:
                default = os.environ[env_var_name]
        if required and default:
            required = False
        super(ArgParseEnvDefault, self).__init__(default=default, required=required, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)
