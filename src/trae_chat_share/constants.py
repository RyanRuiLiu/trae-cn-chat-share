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
LOG_DIR = os.path.join(
    os.environ.get("APPDATA", ""), "Trae CN", "logs"
)
EXPORT_DIR = os.path.join(PROJECT_ROOT, "exports")
UPDATE_TABLES = ("project", "local_artifact", "scheduled_tasks")
LIST_SYNC_TABLES = ("list_projection_payload", "list_change_log")
LARGE_CONTEXT_TOKENS = 50000
