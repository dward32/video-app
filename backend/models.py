"""SQLAlchemy models for persistent gallery + B2 settings."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class GalleryRow(Base):
    __tablename__ = "galleries"

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    prefix: Mapped[str] = mapped_column(Text)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class B2SettingsRow(Base):
    """Singleton row id=1 — Backblaze S3-compatible settings."""

    __tablename__ = "b2_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    endpoint_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    key_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    application_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bucket: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
