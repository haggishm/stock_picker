import os
from dataclasses import dataclass
from typing import Optional, List

# Will hold the path of the loaded .env file, if any
LOADED_ENV_PATH: Optional[str] = None


def _detect_encoding(path: str) -> str:
    """Detect encoding by BOM; default to utf-8.

    Supports UTF-8 (with/without BOM) and UTF-16 LE/BE which are common on Windows.
    """
    try:
        with open(path, "rb") as f:
            start = f.read(4)
        if start.startswith(b"\xff\xfe"):
            return "utf-16-le"
        if start.startswith(b"\xfe\xff"):
            return "utf-16-be"
        if start.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"
    except Exception:
        pass
    return "utf-8"


def load_env_file(path: str, override: bool = False) -> Optional[str]:
    """Load environment variables from a .env path or directory.

    - If a directory is provided, appends ".env".
    - Returns resolved file path if loaded, else None.
    - Detects encoding to avoid UnicodeDecodeError on Windows.
    """
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:
        return None

    env_path = path
    if os.path.isdir(env_path):
        env_path = os.path.join(env_path, ".env")
    if not os.path.isfile(env_path):
        return None
    encoding = _detect_encoding(env_path)
    load_dotenv(env_path, override=override, encoding=encoding)
    global LOADED_ENV_PATH
    LOADED_ENV_PATH = env_path
    return env_path


# Auto-load a .env from the current working directory (if present)
try:
    from dotenv import find_dotenv  # type: ignore

    _auto_env = find_dotenv(filename=".env", usecwd=True)
    if _auto_env:
        load_env_file(_auto_env, override=False)
except Exception:
    pass


@dataclass
class Settings:
    """Typed configuration snapshot read from environment variables."""
    openai_api_key: str | None
    openai_model: str
    serper_api_key: str | None
    sendgrid_api_key: str | None
    sendgrid_from: str | None
    sendgrid_to: str | None
    # Defaults for CLI options (all optional)
    default_db_path: str | None
    default_max_results: int | None
    default_include_sectors: List[str] | None
    default_exclude_sectors: List[str] | None
    default_avoid_last: int | None
    default_sequential: bool
    default_add_to_watchlist: bool
    default_email_to: str | None

    @staticmethod
    def from_env() -> "Settings":
        def _parse_list(val: Optional[str]) -> list[str] | None:
            if not val:
                return None
            parts = [p.strip() for p in val.split(",") if p.strip()]
            return parts or None

        def _parse_int(val: Optional[str]) -> int | None:
            try:
                return int(val) if val is not None and val != "" else None
            except Exception:
                return None

        def _parse_bool(val: Optional[str], default: bool = False) -> bool:
            if val is None:
                return default
            return str(val).strip().lower() in {"1", "true", "yes", "on"}

        return Settings(
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            serper_api_key=os.getenv("SERPER_API_KEY"),
            sendgrid_api_key=os.getenv("SENDGRID_API_KEY"),
            sendgrid_from=os.getenv("SENDGRID_FROM"),
            sendgrid_to=os.getenv("SENDGRID_TO"),
            default_db_path=os.getenv("STOCKPICKER_DB"),
            default_max_results=_parse_int(os.getenv("STOCKPICKER_MAX_RESULTS")),
            default_include_sectors=_parse_list(os.getenv("STOCKPICKER_INCLUDE_SECTORS")),
            default_exclude_sectors=_parse_list(os.getenv("STOCKPICKER_EXCLUDE_SECTORS")),
            default_avoid_last=_parse_int(os.getenv("STOCKPICKER_AVOID_LAST")),
            default_sequential=_parse_bool(os.getenv("STOCKPICKER_SEQUENTIAL"), default=False),
            default_add_to_watchlist=_parse_bool(os.getenv("STOCKPICKER_ADD_TO_WATCHLIST"), default=False),
            default_email_to=os.getenv("STOCKPICKER_EMAIL_TO"),
        )


def ensure_env_vars(settings: Settings, allow_missing_openai: bool = False) -> None:
    """Validate required keys are present.

    - OPENAI_API_KEY is required for most commands unless explicitly allowed.
    - SERPER_API_KEY is required for web search.
    - SendGrid keys are optional and only used when emailing.
    """
    missing: list[str] = []
    if not allow_missing_openai and not settings.openai_api_key:
        missing.append("OPENAI_API_KEY")
    if not settings.serper_api_key:
        missing.append("SERPER_API_KEY")
    if not settings.sendgrid_api_key:
        # Only warn at runtime when we try to send email; not required to run core.
        pass
    """
    Configuration loading and .env handling.

    - Loads environment variables from a .env file when present (with BOM/encoding detection).
    - Provides a typed Settings object used across the app.
    - Exposes helpers to validate required keys and to load an explicit .env path.
    """
    if missing:
        hint = (
            " Ensure they are set in your environment or in a .env file at the project root."
        )
        raise RuntimeError(
            "Missing required environment variables: " + ", ".join(missing) + "." + hint
        )
