"""Persistent gallery + B2 settings (PostgreSQL on Render, SQLite locally)."""

from __future__ import annotations

import json
import os
from typing import Dict, Optional
from urllib.parse import urlparse

from sqlalchemy import delete
from sqlalchemy.orm import Session

from db import SessionLocal, init_db
from models import B2SettingsRow, GalleryRow

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_galleries_json_file(path: str) -> Dict[str, Dict[str, Optional[str]]]:
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    out: Dict[str, Dict[str, Optional[str]]] = {}
    if not isinstance(data, dict):
        return {}
    for code, meta in data.items():
        c = str(code).strip().upper()
        if isinstance(meta, str):
            out[c] = {"prefix": meta.strip(), "title": None}
        elif isinstance(meta, dict):
            p = str(meta.get("prefix", "")).strip()
            t = meta.get("title")
            title = str(t).strip() if t is not None else None
            out[c] = {"prefix": p, "title": title or None}
    return out


def _load_b2_json_file(path: str) -> Dict[str, str]:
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
    for k in ("endpoint_url", "key_id", "application_key", "bucket"):
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()
    return out


def load_galleries_from_db() -> Dict[str, Dict[str, Optional[str]]]:
    with SessionLocal() as s:
        rows = s.query(GalleryRow).all()
        return {
            r.code.upper(): {"prefix": str(r.prefix or ""), "title": r.title}
            for r in rows
        }


def replace_all_galleries(reg: Dict[str, Dict[str, Optional[str]]]) -> None:
    with SessionLocal() as s:
        s.execute(delete(GalleryRow))
        for code, meta in sorted(reg.items()):
            c = str(code).strip().upper()
            s.add(
                GalleryRow(
                    code=c,
                    prefix=str(meta.get("prefix") or ""),
                    title=meta.get("title"),
                )
            )
        s.commit()


def _migrate_galleries_json_if_empty(galleries_abs_path: str) -> None:
    with SessionLocal() as s:
        if s.query(GalleryRow).count() > 0:
            return
    data = _load_galleries_json_file(galleries_abs_path)
    if not data:
        return
    replace_all_galleries(data)


def _b2_row_nonempty(row: Optional[B2SettingsRow]) -> bool:
    if row is None:
        return False
    return bool(
        (row.endpoint_url or "").strip()
        or (row.key_id or "").strip()
        or (row.application_key or "").strip()
        or (row.bucket or "").strip()
    )


def _get_or_create_b2_row(s: Session) -> B2SettingsRow:
    row = s.get(B2SettingsRow, 1)
    if row is None:
        row = B2SettingsRow(id=1)
        s.add(row)
        s.flush()
    return row


def get_b2_settings_dict() -> Optional[Dict[str, str]]:
    """Returns full B2 dict if DB row has any value, else None."""
    with SessionLocal() as s:
        row = s.get(B2SettingsRow, 1)
        if not _b2_row_nonempty(row):
            return None
        assert row is not None
        return {
            "endpoint_url": (row.endpoint_url or "").strip(),
            "key_id": (row.key_id or "").strip(),
            "application_key": (row.application_key or "").strip(),
            "bucket": (row.bucket or "").strip(),
        }


def save_b2_settings(payload: Dict[str, str]) -> None:
    with SessionLocal() as s:
        row = _get_or_create_b2_row(s)
        row.endpoint_url = payload.get("endpoint_url") or None
        row.key_id = payload.get("key_id") or None
        row.application_key = payload.get("application_key") or None
        row.bucket = payload.get("bucket") or None
        s.commit()


def clear_b2_settings() -> None:
    with SessionLocal() as s:
        row = s.get(B2SettingsRow, 1)
        if row is not None:
            s.delete(row)
        s.commit()


def _migrate_b2_file_if_empty(b2_config_path: str) -> None:
    with SessionLocal() as s:
        row = s.get(B2SettingsRow, 1)
        if _b2_row_nonempty(row):
            return
    cfg = _load_b2_json_file(b2_config_path)
    if not cfg:
        return
    save_b2_settings(cfg)


def storage_label() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return f"SQLite ({os.path.join(_BACKEND_DIR, 'data', 'gallery.db')})"
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        if host:
            return f"PostgreSQL ({host})"
    except Exception:
        pass
    return "PostgreSQL (DATABASE_URL)"


def init_db_and_migrate(galleries_abs_path: str, b2_config_path: str) -> None:
    init_db()
    _migrate_galleries_json_if_empty(galleries_abs_path)
    _migrate_b2_file_if_empty(b2_config_path)
