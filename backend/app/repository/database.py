import psycopg
from psycopg.rows import dict_row

from app.config.settings import settings


def connect() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, autocommit=True, row_factory=dict_row)
