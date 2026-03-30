"""
Gallery API for the ClientGallery iOS app + Backblaze B2 (S3-compatible).

B2 credentials never go to the phone — only this server talks to B2.

--- Backblaze / S3 (set once per deployment) ---

  B2_ENDPOINT_URL       S3 endpoint from Backblaze bucket “App keys” / B2 Cloud Storage
                        e.g. https://s3.us-west-004.backblazeb2.com
  B2_KEY_ID             Application Key ID (restrict to this bucket + prefix if possible)
  B2_APPLICATION_KEY    Application Key secret
  B2_BUCKET             Bucket name

--- Auth for clients (JWT) ---

  JWT_SECRET            Long random string (32+ chars)

--- How galleries are defined ---

  Option A — Database (default):
    Galleries are stored in SQLite (local dev) or PostgreSQL when DATABASE_URL is set
    (e.g. Render Postgres). On first startup, ./galleries.json is imported if the DB is empty.
    Use GET/POST/DELETE /admin/v1/galleries with X-Admin-Key (see below).

  Option B — Environment only:
    GALLERY_CODES_JSON    {"CODE": "folder/prefix/", ...}  (no custom titles)

  Option C — Open mode (testing):
    Leave both empty: any code maps to DEFAULT_GALLERY_PREFIX/<CODE>/

  DEFAULT_GALLERY_PREFIX  Base folder when not using explicit registry (default: deliveries/)

--- Admin API ---

  ADMIN_API_KEY         If set, required header: X-Admin-Key: <value>
                        If unset, /admin/* returns 503 (configure before exposing publicly).

--- Admin web UI (browser) ---

  Visit /admin/ after setting ADMIN_API_KEY.
  Log in with ADMIN_PASSWORD if set, otherwise use the same value as ADMIN_API_KEY.
  SESSION_SECRET        Optional; defaults to JWT_SECRET (used to sign the login cookie).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

JWT_SECRET = os.environ.get("JWT_SECRET", "")
JWT_ALG = "HS256"
TOKEN_TTL = timedelta(hours=24)
PRESIGN_TTL = 3600

B2_ENDPOINT = os.environ.get("B2_ENDPOINT_URL", "").rstrip("/")
B2_KEY_ID = os.environ.get("B2_KEY_ID", "")
B2_APP_KEY = os.environ.get("B2_APPLICATION_KEY", "")
B2_BUCKET = os.environ.get("B2_BUCKET", "")
B2_CONFIG_FILE = os.environ.get("B2_CONFIG_FILE", "b2_config.json")
DEFAULT_BASE = os.environ.get("DEFAULT_GALLERY_PREFIX", "deliveries/")

ADMIN_API_KEY = os.environ.get("ADMIN_API_KEY", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SESSION_SECRET = os.environ.get("SESSION_SECRET") or os.environ.get("JWT_SECRET") or ""
if (not SESSION_SECRET or len(SESSION_SECRET) < 16) and ADMIN_API_KEY:
    SESSION_SECRET = hashlib.sha256(ADMIN_API_KEY.encode()).hexdigest()
GALLERIES_FILE = os.environ.get("GALLERIES_FILE", "galleries.json")

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))

_B2_CONFIG_PATH = os.path.join(_BACKEND_DIR, B2_CONFIG_FILE)
_b2_lock = threading.Lock()


def _load_b2_config_file(path: str) -> Dict[str, str]:
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}

    out: Dict[str, str] = {}
    endpoint_url = data.get("endpoint_url")
    key_id = data.get("key_id")
    application_key = data.get("application_key")
    bucket = data.get("bucket")

    if isinstance(endpoint_url, str) and endpoint_url.strip():
        out["endpoint_url"] = endpoint_url.strip()
    if isinstance(key_id, str) and key_id.strip():
        out["key_id"] = key_id.strip()
    if isinstance(application_key, str) and application_key.strip():
        out["application_key"] = application_key.strip()
    if isinstance(bucket, str) and bucket.strip():
        out["bucket"] = bucket.strip()
    return out


def _apply_b2_dict(cfg: Dict[str, str]) -> None:
    global B2_ENDPOINT, B2_KEY_ID, B2_APP_KEY, B2_BUCKET
    with _b2_lock:
        if "endpoint_url" in cfg:
            B2_ENDPOINT = cfg["endpoint_url"].rstrip("/")
        if "key_id" in cfg:
            B2_KEY_ID = cfg["key_id"]
        if "application_key" in cfg:
            B2_APP_KEY = cfg["application_key"]
        if "bucket" in cfg:
            B2_BUCKET = cfg["bucket"]


import store  # noqa: E402

store.init_db_and_migrate(os.path.abspath(GALLERIES_FILE), _B2_CONFIG_PATH)


def _hydrate_b2_globals() -> None:
    cfg = store.get_b2_settings_dict()
    if cfg:
        _apply_b2_dict(cfg)
        return
    file_cfg = _load_b2_config_file(_B2_CONFIG_PATH)
    if file_cfg:
        _apply_b2_dict(file_cfg)


_hydrate_b2_globals()

_registry_lock = threading.Lock()
# Env-only (GALLERY_CODES_JSON); not written by admin.
_env_registry: Dict[str, Dict[str, Optional[str]]] = {}
# galleries.json; admin CRUD persists this only.
_file_registry: Dict[str, Dict[str, Optional[str]]] = {}
# Effective registry: merge(env, file); file wins on duplicate keys.
_registry: Dict[str, Dict[str, Optional[str]]] = {}


def _load_env_codes_flat() -> Dict[str, Dict[str, Optional[str]]]:
    raw = os.environ.get("GALLERY_CODES_JSON", "{}")
    if not raw.strip():
        return {}
    try:
        flat: Dict[str, str] = json.loads(raw)
    except json.JSONDecodeError as e:
        raise SystemExit(f"Invalid GALLERY_CODES_JSON: {e}") from e
    out: Dict[str, Dict[str, Optional[str]]] = {}
    for code, prefix in flat.items():
        c = str(code).strip().upper()
        out[c] = {"prefix": str(prefix).strip(), "title": None}
    return out


def _merge_registries(
    *parts: Dict[str, Dict[str, Optional[str]]],
) -> Dict[str, Dict[str, Optional[str]]]:
    merged: Dict[str, Dict[str, Optional[str]]] = {}
    for p in parts:
        for k, v in p.items():
            merged[k] = dict(v)
    return merged


def _persist_gallery_store() -> None:
    store.replace_all_galleries(_file_registry)


def _recompute_merged() -> None:
    global _registry
    _registry = _merge_registries(_env_registry, _file_registry)


def _init_registry() -> None:
    global _env_registry, _file_registry
    _env_registry = _load_env_codes_flat()
    _file_registry = store.load_galleries_from_db()
    _recompute_merged()


_init_registry()

app = FastAPI(title="Client Gallery API", version="1.1.0")
bearer = HTTPBearer(auto_error=False)

templates = Jinja2Templates(directory=os.path.join(_BACKEND_DIR, "templates"))

if SESSION_SECRET and len(SESSION_SECRET) >= 16:
    app.add_middleware(
        SessionMiddleware,
        secret_key=SESSION_SECRET,
        session_cookie="clientgallery_admin",
        same_site="lax",
        https_only=os.environ.get("ADMIN_SESSION_HTTPS_ONLY", "0").lower() in ("1", "true", "yes"),
        max_age=60 * 60 * 24 * 14,
    )


def _login_password_expected() -> str:
    return ADMIN_PASSWORD or ADMIN_API_KEY


def _check_login_password(password: str) -> bool:
    expected = _login_password_expected()
    if not expected:
        return False
    try:
        return secrets.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))
    except Exception:
        return False


def _random_gallery_code(length: int = 8) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _s3():
    import boto3
    from botocore.config import Config

    if not all([B2_ENDPOINT, B2_KEY_ID, B2_APP_KEY, B2_BUCKET]):
        raise HTTPException(
            status_code=500,
            detail="Server missing B2 configuration (B2_ENDPOINT_URL, B2_KEY_ID, B2_APPLICATION_KEY, B2_BUCKET).",
        )
    return boto3.client(
        "s3",
        endpoint_url=B2_ENDPOINT,
        aws_access_key_id=B2_KEY_ID,
        aws_secret_access_key=B2_APP_KEY,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def _normalize_prefix(p: str) -> str:
    p = p.strip().strip("/")
    return p + "/" if p else ""


def _explicit_mode() -> bool:
    return bool(_registry)


def _lookup(code: str) -> Optional[Tuple[str, str]]:
    """Returns (normalized prefix, display title) or None if unknown in explicit mode."""
    c = code.strip().upper()
    if not c:
        return None
    with _registry_lock:
        meta = _registry.get(c)
    if not meta:
        return None
    prefix = _normalize_prefix(str(meta.get("prefix") or ""))
    title = meta.get("title")
    display = str(title).strip() if title else ""
    if not display:
        display = prefix.rstrip("/").split("/")[-1].replace("-", " ").title() or "Your gallery"
    return prefix, display


def _prefix_for_code(code: str) -> str:
    c = code.strip().upper()
    if not c:
        raise HTTPException(status_code=400, detail="Code is required.")
    hit = _lookup(code)
    if hit:
        return hit[0]
    if _explicit_mode():
        raise HTTPException(status_code=401, detail="Invalid gallery code.")
    base = DEFAULT_BASE.strip().strip("/")
    return _normalize_prefix(f"{base}/{c}" if base else c)


def _title_for_session(code: str, prefix: str) -> str:
    hit = _lookup(code)
    if hit:
        return hit[1]
    gallery_id = prefix.rstrip("/") or "gallery"
    return gallery_id.split("/")[-1].replace("-", " ").title() or "Your gallery"


class SessionRequest(BaseModel):
    code: str


class SessionResponse(BaseModel):
    token: str
    galleryTitle: str
    expiresAt: Optional[datetime] = None


class GalleryItem(BaseModel):
    id: str
    filename: str
    contentType: Optional[str] = None
    sizeBytes: Optional[int] = None
    thumbnailUrl: Optional[str] = None
    downloadUrl: str


class FileListResponse(BaseModel):
    items: List[GalleryItem]


class GalleryRecord(BaseModel):
    code: str
    prefix: str
    title: Optional[str] = None


class GalleryListResponse(BaseModel):
    galleries: List[GalleryRecord]
    explicit_mode: bool
    galleries_file: str


class ConfigStatusResponse(BaseModel):
    b2_configured: bool
    b2_endpoint_host: Optional[str] = None
    b2_bucket: Optional[str] = None
    jwt_configured: bool
    admin_enabled: bool
    galleries_file: str
    explicit_mode: bool
    gallery_count: int


def _issue_token(gallery_id: str, title: str) -> Tuple[str, datetime]:
    if not JWT_SECRET or len(JWT_SECRET) < 32:
        raise HTTPException(
            status_code=500,
            detail="Set JWT_SECRET (at least 32 characters) on the server.",
        )
    now = datetime.now(timezone.utc)
    exp = now + TOKEN_TTL
    payload = {
        "sub": gallery_id,
        "title": title,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)
    return token, exp


def _decode_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except JWTError as e:
        raise HTTPException(status_code=401, detail="Invalid or expired session.") from e


def _safe_filename(key: str, prefix: str) -> str:
    rel = key[len(prefix) :] if key.startswith(prefix) else key
    return rel.split("/")[-1] or rel


def _content_type(key: str) -> Optional[str]:
    lower = key.lower()
    if lower.endswith(".jpg") or lower.endswith(".jpeg"):
        return "image/jpeg"
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".heic"):
        return "image/heic"
    if lower.endswith(".webp"):
        return "image/webp"
    if lower.endswith(".gif"):
        return "image/gif"
    if lower.endswith(".mp4"):
        return "video/mp4"
    if lower.endswith(".mov"):
        return "video/quicktime"
    if lower.endswith(".m4v"):
        return "video/x-m4v"
    return None


@app.post("/v1/gallery/session", response_model=SessionResponse)
def create_session(body: SessionRequest):
    prefix = _prefix_for_code(body.code)
    gallery_id = prefix.rstrip("/") or "gallery"
    title = _title_for_session(body.code, prefix)
    token, exp = _issue_token(gallery_id=gallery_id, title=title)
    return SessionResponse(token=token, galleryTitle=title, expiresAt=exp)


def _auth_payload(creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> Dict[str, Any]:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=401, detail="Missing bearer token.")
    return _decode_token(creds.credentials)


@app.get("/v1/gallery/files", response_model=FileListResponse)
def list_files(claims: Dict[str, Any] = Depends(_auth_payload)):
    gallery_id = str(claims.get("sub", ""))
    prefix = _normalize_prefix(gallery_id)

    s3 = _s3()
    items: List[GalleryItem] = []
    paginator = s3.get_paginator("list_objects_v2")
    try:
        for page in paginator.paginate(Bucket=B2_BUCKET, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                if key.endswith("/"):
                    continue
                name = _safe_filename(key, prefix)
                if not name or name.startswith("."):
                    continue
                ct = _content_type(key)
                size = int(obj.get("Size") or 0)
                url = s3.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": B2_BUCKET, "Key": key},
                    ExpiresIn=PRESIGN_TTL,
                )
                thumb = url if ct and ct.startswith("image/") else None
                items.append(
                    GalleryItem(
                        id=re.sub(r"[^a-zA-Z0-9_-]", "_", key)[:128],
                        filename=name,
                        contentType=ct,
                        sizeBytes=size,
                        thumbnailUrl=thumb,
                        downloadUrl=url,
                    )
                )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"B2 list failed: {e!s}") from e

    items.sort(key=lambda x: x.filename.lower())
    return FileListResponse(items=items)


@app.get("/health")
def health():
    return {"ok": True}


def _require_admin(x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key")) -> None:
    if not ADMIN_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Admin API disabled: set ADMIN_API_KEY on the server.",
        )
    if not x_admin_key or x_admin_key != ADMIN_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Admin-Key.")


@app.get("/admin/v1/status", response_model=ConfigStatusResponse)
def admin_status(_: None = Depends(_require_admin)):
    host = None
    if B2_ENDPOINT:
        host = B2_ENDPOINT.replace("https://", "").replace("http://", "").split("/")[0]
    with _registry_lock:
        count = len(_registry)
        explicit = _explicit_mode()
    return ConfigStatusResponse(
        b2_configured=bool(B2_ENDPOINT and B2_KEY_ID and B2_APP_KEY and B2_BUCKET),
        b2_endpoint_host=host,
        b2_bucket=B2_BUCKET or None,
        jwt_configured=bool(JWT_SECRET and len(JWT_SECRET) >= 32),
        admin_enabled=True,
        galleries_file=store.storage_label(),
        explicit_mode=explicit,
        gallery_count=count,
    )


@app.post("/admin/v1/b2/ping")
def admin_b2_ping(_: None = Depends(_require_admin)):
    """Lists at most one object to verify credentials and bucket (no data returned)."""
    s3 = _s3()
    try:
        s3.list_objects_v2(Bucket=B2_BUCKET, MaxKeys=1)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"B2 error: {e!s}") from e
    return {"ok": True, "bucket": B2_BUCKET}


@app.get("/admin/v1/galleries", response_model=GalleryListResponse)
def admin_list_galleries(_: None = Depends(_require_admin)):
    rows: List[GalleryRecord] = []
    with _registry_lock:
        for code in sorted(_registry.keys()):
            m = _registry[code]
            rows.append(
                GalleryRecord(
                    code=code,
                    prefix=str(m.get("prefix") or ""),
                    title=m.get("title"),
                )
            )
    return GalleryListResponse(
        galleries=rows,
        explicit_mode=_explicit_mode(),
        galleries_file=store.storage_label(),
    )


class GalleryUpsertBody(BaseModel):
    code: str = Field(..., min_length=1)
    prefix: str = Field(..., min_length=1)
    title: Optional[str] = None


@app.post("/admin/v1/galleries", response_model=GalleryRecord)
def admin_upsert_gallery(body: GalleryUpsertBody, _: None = Depends(_require_admin)):
    c = body.code.strip().upper()
    prefix = body.prefix.strip()
    title = body.title.strip() if body.title else None
    if not c or not prefix:
        raise HTTPException(status_code=400, detail="code and prefix are required.")
    with _registry_lock:
        _file_registry[c] = {"prefix": prefix, "title": title}
        _persist_gallery_store()
        _recompute_merged()
    return GalleryRecord(code=c, prefix=prefix, title=title)


@app.delete("/admin/v1/galleries/{code}")
def admin_delete_gallery(code: str, _: None = Depends(_require_admin)):
    c = code.strip().upper()
    with _registry_lock:
        if c in _env_registry and c not in _file_registry:
            raise HTTPException(
                status_code=400,
                detail="This code exists only in GALLERY_CODES_JSON. Remove it from the server environment and restart.",
            )
        if c not in _file_registry:
            raise HTTPException(status_code=404, detail="Unknown code in the gallery store.")
        del _file_registry[c]
        _persist_gallery_store()
        _recompute_merged()
    return {"ok": True, "deleted": c}


@app.post("/admin/v1/reload")
def admin_reload(_: None = Depends(_require_admin)):
    """Reload gallery registry from the database + env; re-apply B2 settings from DB/file."""
    with _registry_lock:
        _init_registry()
    _hydrate_b2_globals()
    return {"ok": True, "count": len(_registry)}


# --- Web admin UI (browser) ---


def _admin_session_ok(request: Request) -> bool:
    try:
        return bool(request.session.get("admin"))
    except Exception:
        return False


@app.get("/admin")
def admin_root_no_slash():
    return RedirectResponse(url="/admin/", status_code=307)


@app.get("/admin/")
def admin_root(request: Request):
    if not ADMIN_API_KEY:
        return RedirectResponse("/admin/login", status_code=302)
    if _admin_session_ok(request):
        return RedirectResponse("/admin/ui", status_code=302)
    return RedirectResponse("/admin/login", status_code=302)


@app.get("/admin/login")
def admin_login_get(request: Request):
    if not ADMIN_API_KEY:
        return templates.TemplateResponse(
            "admin/disabled.html",
            {"request": request, "title": "Admin disabled"},
            status_code=503,
        )
    if _admin_session_ok(request):
        return RedirectResponse("/admin/ui", status_code=302)
    return templates.TemplateResponse(
        "admin/login.html",
        {"request": request, "error": None},
    )


@app.post("/admin/login")
def admin_login_post(request: Request, password: str = Form("")):
    if not ADMIN_API_KEY:
        return templates.TemplateResponse(
            "admin/disabled.html",
            {"request": request, "title": "Admin disabled"},
            status_code=503,
        )
    if _check_login_password(password):
        request.session["admin"] = True
        return RedirectResponse("/admin/ui", status_code=303)
    return templates.TemplateResponse(
        "admin/login.html",
        {"request": request, "error": "Incorrect password."},
        status_code=401,
    )


@app.get("/admin/logout")
def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)


@app.get("/admin/ui")
def admin_ui_get(request: Request, msg: Optional[str] = None, b2err: Optional[str] = None):
    if not ADMIN_API_KEY:
        return templates.TemplateResponse(
            "admin/disabled.html",
            {"request": request, "title": "Admin disabled"},
            status_code=503,
        )
    if not _admin_session_ok(request):
        return RedirectResponse("/admin/login", status_code=302)

    rows: List[Dict[str, Any]] = []
    with _registry_lock:
        for code in sorted(_registry.keys()):
            m = _registry[code]
            rows.append(
                {
                    "code": code,
                    "prefix": str(m.get("prefix") or ""),
                    "title": m.get("title") or "",
                    "deletable": code in _file_registry,
                    "env_only": code in _env_registry and code not in _file_registry,
                }
            )

    b2_ok = bool(B2_ENDPOINT and B2_KEY_ID and B2_APP_KEY and B2_BUCKET)
    b2_host = None
    if B2_ENDPOINT:
        b2_host = B2_ENDPOINT.replace("https://", "").replace("http://", "").split("/")[0]

    return templates.TemplateResponse(
        "admin/dashboard.html",
        {
            "request": request,
            "rows": rows,
            "default_base": DEFAULT_BASE,
            "galleries_path": store.storage_label(),
            "explicit": _explicit_mode(),
            "b2_ok": b2_ok,
            "b2_endpoint_url": B2_ENDPOINT,
            "b2_key_id": B2_KEY_ID,
            "b2_bucket": B2_BUCKET,
            "b2_host": b2_host,
            "jwt_ok": bool(JWT_SECRET and len(JWT_SECRET) >= 32),
            "msg": msg,
            "b2err": b2err,
        },
    )


@app.get("/admin/ui/api/new-code")
def admin_new_code(request: Request):
    if not ADMIN_API_KEY or not _admin_session_ok(request):
        raise HTTPException(status_code=401, detail="Login required.")
    return {"code": _random_gallery_code()}


@app.post("/admin/ui/galleries")
def admin_ui_create_gallery(
    request: Request,
    title: str = Form(""),
    code: str = Form(""),
    prefix: str = Form(""),
):
    if not ADMIN_API_KEY or not _admin_session_ok(request):
        return RedirectResponse("/admin/login", status_code=302)

    c = code.strip().upper() or _random_gallery_code()
    t = title.strip() or None
    p = prefix.strip()
    if not p:
        base = DEFAULT_BASE.strip().strip("/")
        p = f"{base}/{c}/" if base else f"{c}/"

    with _registry_lock:
        _file_registry[c] = {"prefix": p, "title": t}
        _persist_gallery_store()
        _recompute_merged()

    return RedirectResponse("/admin/ui?msg=created", status_code=303)


@app.post("/admin/ui/galleries/delete")
def admin_ui_delete_gallery(request: Request, code: str = Form(...)):
    if not ADMIN_API_KEY or not _admin_session_ok(request):
        return RedirectResponse("/admin/login", status_code=302)

    c = code.strip().upper()
    with _registry_lock:
        if c in _env_registry and c not in _file_registry:
            return RedirectResponse("/admin/ui?msg=envonly", status_code=303)
        if c not in _file_registry:
            return RedirectResponse("/admin/ui?msg=missing", status_code=303)
        del _file_registry[c]
        _persist_gallery_store()
        _recompute_merged()
    return RedirectResponse("/admin/ui?msg=deleted", status_code=303)


@app.post("/admin/ui/b2/save")
def admin_ui_save_b2(
    request: Request,
    endpoint_url: str = Form(""),
    key_id: str = Form(""),
    application_key: str = Form(""),
    bucket: str = Form(""),
):
    global B2_ENDPOINT, B2_KEY_ID, B2_APP_KEY, B2_BUCKET
    if not ADMIN_API_KEY or not _admin_session_ok(request):
        return RedirectResponse("/admin/login", status_code=302)

    endpoint_url = endpoint_url.strip().rstrip("/")
    key_id = key_id.strip()
    application_key = application_key.strip()
    bucket = bucket.strip()

    # Allow clearing by submitting an empty form.
    if not endpoint_url and not key_id and not application_key and not bucket:
        with _b2_lock:
            B2_ENDPOINT = ""
            B2_KEY_ID = ""
            B2_APP_KEY = ""
            B2_BUCKET = ""
        store.clear_b2_settings()
        try:
            if os.path.exists(_B2_CONFIG_PATH):
                os.remove(_B2_CONFIG_PATH)
        except Exception:
            pass
        return RedirectResponse("/admin/ui?msg=b2cleared", status_code=303)

    # application_key can be left blank to keep the existing one.
    with _b2_lock:
        next_application_key = application_key or B2_APP_KEY

    if not endpoint_url or not key_id or not bucket or not next_application_key:
        return RedirectResponse("/admin/ui?msg=b2error_missing", status_code=303)

    if not (endpoint_url.startswith("https://") or endpoint_url.startswith("http://")):
        return RedirectResponse("/admin/ui?msg=b2error_endpoint", status_code=303)

    payload = {
        "endpoint_url": endpoint_url,
        "key_id": key_id,
        "application_key": next_application_key,
        "bucket": bucket,
    }
    store.save_b2_settings(payload)
    _apply_b2_dict(payload)

    return RedirectResponse("/admin/ui?msg=b2saved", status_code=303)


@app.post("/admin/ui/b2/test")
def admin_ui_test_b2(request: Request):
    if not ADMIN_API_KEY or not _admin_session_ok(request):
        return RedirectResponse("/admin/login", status_code=302)

    # Test connection without returning secrets.
    try:
        s3 = _s3()
        s3.list_objects_v2(Bucket=B2_BUCKET, MaxKeys=1)
    except Exception as e:
        # Keep details concise and URL-safe for troubleshooting in the UI.
        detail = str(e).strip().replace("\n", " ")
        if len(detail) > 220:
            detail = detail[:220] + "..."
        return RedirectResponse(f"/admin/ui?msg=b2testfail&b2err={quote_plus(detail)}", status_code=303)

    return RedirectResponse("/admin/ui?msg=b2testok", status_code=303)
