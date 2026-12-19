"""Postgres connection from the DATABASE_URL environment variable."""

import os

import psycopg
from dotenv import load_dotenv

DEFAULT_URL = "postgresql://coliziune:coliziune@127.0.0.1:5432/coliziune"


def database_url() -> str:
    load_dotenv()
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def connect(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or database_url())
