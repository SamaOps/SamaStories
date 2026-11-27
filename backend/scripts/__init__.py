"""Command-line tools that never use the database. Outside Docker the Postgres driver may be missing, so
point the app at an in-memory SQLite database in that case; importing the app then works anywhere."""
import importlib.util
import os

if importlib.util.find_spec("psycopg") is None and not os.environ.get("DATABASE_URL", "").startswith("sqlite"):
    os.environ["DATABASE_URL"] = "sqlite://"
