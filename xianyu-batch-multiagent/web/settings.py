from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = APP_ROOT.parent
DATA_DIR = APP_ROOT / "data"
UPLOADS_DIR = DATA_DIR / "tasks"
DATABASE_PATH = DATA_DIR / "app.db"
RESULTS_DIR = REPO_ROOT / "results"
FRONTEND_DIST = APP_ROOT / "frontend" / "dist"
DEFAULT_CONFIG_PATH = REPO_ROOT / "xianyu-image-workflow" / "config.local.json"


def ensure_runtime_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
