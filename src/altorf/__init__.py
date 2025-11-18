
import os
import zlib

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.orm.exc import NoResultFound
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import text



def create_db_engine(isolation_level="READ_COMMITTED"):

    def read_config_dict():

        with open("/saltorf_venv/settings.py", encoding="utf-8") as f:

            for l in f.read().split("\n"):

                if l.startswith("SQLALCHEMY_DATABASE_URI"):

                    v = l.split("=")[1].strip()
                    v = eval(v)

                    yield "SQLALCHEMY_DATABASE_URI", v

    db_uri = os.environ.get('SQLALCHEMY_DATABASE_URI')

    if os.path.exists("/saltorf_venv/settings.py"):
        config_dict = dict(read_config_dict())

        db_uri = config_dict["SQLALCHEMY_DATABASE_URI"]
    else:
        db_uri = str(db_uri)

    if db_uri is None:
        raise Exception("La variable d'environement SQLALCHEMY_DATABASE_URI doit être définie")

    return create_engine(db_uri, poolclass=NullPool,isolation_level=isolation_level)


class AltorfDbConnection:

    def __init__(self, isolation_level=None):
        self.connection = None
        self.isolation_level = isolation_level

    def __enter__(self):
        _, c, _ = open_db_session_and_connection(self.isolation_level)

        if os.environ.get("SQLALCHEMY_DATABASE_URI") is None:
            raise Exception("env var SQLALCHEMY_DATABASE_URI not set")

        self.connection = c
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.connection.close()

    def execute(self, *argparams, **kwparams):
        return self.connection.execute(*argparams, **kwparams)

    def commit(self):
        return self.connection.connection.commit()

    def rollback(self):
        return self.connection.connection.rollback()


class AltorfDbSession:

    def __init__(self, isolation_level=None, plv8_enabled=True):
        self.session = None
        self.plv8_enabled = plv8_enabled
        self.isolation_level = isolation_level
        url = os.environ.get('SQLALCHEMY_DATABASE_URI')
        if url is None:
            raise Exception(f"env variable SQLALCHEMY_DATABASE_URI must be set")

    def __enter__(self):
        s, _, _ = open_db_session_and_connection(self.isolation_level)

        if os.environ.get("SQLALCHEMY_DATABASE_URI") is None:
            raise Exception("env var SQLALCHEMY_DATABASE_URI not set")

        self.session = s
        if self.plv8_enabled:
            self.session.execute(text("select altorf_init()"))
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.session.close()

    def execute(self, *argparams, **kwparams):
        if isinstance(argparams[0], str):
            l1 = text(argparams[0])
            l2 = argparams[1:]
            x = l1, l2
            return self.session.execute(*x, **kwparams)
        else:
            return self.session.execute(*argparams, **kwparams)

    def commit(self):
        return self.session.commit()

    def rollback(self):
        return self.session.rollback()

    def get_multi_nextval(self, seq_name, n):

        lock_id = zlib.crc32(seq_name.encode("utf8")) + 10000000000

        for i in [0, 1, 2, 3]:

            (next_id,) = \
                self.session.execute(
                    f"select multi_nextval_ng('{seq_name}', :l, :n)",
                    {"l": lock_id, "n": n}
                ).fetchone()

            if next_id >= 0:
                return next_id

        raise Exception(f"could not get pg_advisory_lock for {seq_name}, {lock_id}")



def open_db_session_and_connection(isolation_level=None):
    engine = create_db_engine(isolation_level)

    connection = engine.connect()


    Session = sessionmaker(bind=engine)
    session = Session(bind=connection)
    Session.configure(bind=engine)

    return session, connection, engine


def get_git_revision_hash():

    import os
    current_file = os.path.dirname(os.path.abspath(__file__))

    if current_file.startswith("/vagrant"):
        return "vagrant-dev-code"

    import subprocess
    stdout = subprocess.check_output(
        "cd {0};git rev-parse HEAD".format(os.path.dirname(current_file)),
        shell=True
    )


    return stdout

def get_one_or_create(session,
                      model,
                      create_method='',
                      create_method_kwargs=None,
                      **kwargs):
    try:
        return session.query(model).filter_by(**kwargs).one(), True
    except NoResultFound:
        kwargs.update(create_method_kwargs or {})
        created = getattr(model, create_method, model)(**kwargs)
        try:
            session.add(created)
            session.commit()
            return created, False
        except IntegrityError:
            session.rollback()
            return session.query(model).filter_by(**kwargs).one(), True
