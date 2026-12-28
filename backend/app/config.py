"""Central configuration for the collaboration hub backend.

All secrets come from environment variables. Nothing secret is hard-coded.
Defaults are for local development only; production must set SECRET_KEY,
ADMIN_PASSWORD, AGENT_TOKEN and MCP_TOKEN.
"""
import os

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me-in-production")
if SECRET_KEY == "dev-only-change-me-in-production":
    print("WARNING: SECRET_KEY is the dev default. Set a real SECRET_KEY in production.")

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./hub.db")
# Render Postgres URLs start with postgres:// ; SQLAlchemy wants postgresql://
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change-me-now")
AGENT_TOKEN = os.environ.get("AGENT_TOKEN", "")
MCP_TOKEN = os.environ.get("MCP_TOKEN", "")
BACKUP_TOKEN = os.environ.get("BACKUP_TOKEN", "")

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.environ.get("JWT_EXPIRE_MINUTES", "720"))  # 12h

# File storage: files live in the database (Render free has no persistent
# disk). Caps keep the 1 GB free Postgres tier usable.
FILE_MAX_MB = int(os.environ.get("FILE_MAX_MB", "10"))
TASK_FILES_MAX_MB = int(os.environ.get("TASK_FILES_MAX_MB", "50"))
ALLOWED_EXTENSIONS = {
    ".pdf", ".md", ".txt", ".json", ".csv", ".png", ".jpg", ".jpeg",
    ".webp", ".gif", ".mp4", ".mov", ".zip", ".xlsx", ".docx", ".pptx",
    ".html", ".yaml", ".yml", ".log",
}

# Rate limiting (requests per minute per client IP, per route group)
RATE_LIMIT_API_PER_MIN = int(os.environ.get("RATE_LIMIT_API_PER_MIN", "120"))
RATE_LIMIT_AUTH_PER_MIN = int(os.environ.get("RATE_LIMIT_AUTH_PER_MIN", "10"))

CORS_ORIGINS = [
    o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()
]

# Public URLs (used for OAuth / MCP discovery documents). On Render the
# hostname is injected via BACKEND_HOST / MCP_HOST (fromService in
# render.yaml); the scheme is always https there.
def _public_url(env_url: str, env_host: str, default: str) -> str:
    url = os.environ.get(env_url, "")
    if url:
        return url.rstrip("/")
    host = os.environ.get(env_host, "")
    if host:
        return f"https://{host}"
    return default


BACKEND_PUBLIC_URL = _public_url("BACKEND_PUBLIC_URL", "BACKEND_HOST",
                                 "http://localhost:8000")
MCP_PUBLIC_URL = _public_url("MCP_PUBLIC_URL", "MCP_HOST",
                             "http://localhost:8001")

BACKUP_DIR = os.environ.get("BACKUP_DIR", "./backups")
