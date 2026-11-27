"""项目路径与表范围常量。"""
import os

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(PACKAGE_DIR))
DEFAULT_DB = os.path.join(
    os.environ.get("APPDATA", ""),
    "Trae CN",
    "ModularData",
    "ai-agent",
    "database.db",
)
DEFAULT_KEY_FILE = os.path.join(PROJECT_ROOT, "db_key.json")
TOKEN_FILE = os.path.join(
    os.path.expanduser("~"), ".trae-cn", "trae-jwt-token"
)
EXPORT_DIR = os.path.join(PROJECT_ROOT, "exports")
UPDATE_TABLES = ("project", "local_artifact", "scheduled_tasks")
