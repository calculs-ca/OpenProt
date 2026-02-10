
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
    db_uri = str(db_uri)

    if db_uri is None:
        raise Exception("La variable d'environement SQLALCHEMY_DATABASE_URI doit être définie")

    return create_engine(db_uri, poolclass=NullPool,isolation_level=isolation_level)




def open_db_session_and_connection(isolation_level=None):
    engine = create_db_engine(isolation_level)

    connection = engine.connect()


    Session = sessionmaker(bind=engine)
    session = Session(bind=connection)
    Session.configure(bind=engine)

    return session, connection, engine
