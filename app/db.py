import os
from importlib.resources import files

import psycopg
from psycopg.rows import dict_row


def connect():
    connection = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5)
    connection.execute("SET statement_timeout = '10s'")
    return connection


def initialize():
    with connect() as connection:
        # Only one service should run initialization at a time.
        connection.execute("SELECT pg_advisory_xact_lock(73112026)")
        connection.execute(files("app").joinpath("schema.sql").read_text())
