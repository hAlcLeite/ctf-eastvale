import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# SQLite DB path in instance/ (instance is gitignored)
DB_PATH = os.environ.get("UNIRECORDS_DB", os.path.join(BASE_DIR, "instance", "unirecords.db"))
SECRET_KEY = os.environ.get("SECRET_KEY", "a-very-strong-key")
ROBOTS_UA_TOKEN = os.environ.get("ROBOTS_UA_TOKEN", "Secure-Audit")
UPLOADS_DIR = os.environ.get("UPLOADS_DIR", os.path.join(BASE_DIR, "uploads"))
