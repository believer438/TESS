"""Service d'upload TESS : stockage local isolé, sans analyse implicite."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, Field


class FileRecord(BaseModel):
    file_id: str
    user_id: str
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    status: str = "STORED"
    analysis_available: bool = False
    created_at: datetime


class FileService:
    """Persistance de développement ; un worker d'analyse pourra consommer les IDs."""

    MAX_SIZE_BYTES = 10 * 1024 * 1024
    ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"}

    def __init__(self, *, root: str | Path | None = None) -> None:
        self.root = Path(root or os.getenv("TESS_FILES_PATH", "data/runtime/files"))
        self.root.mkdir(parents=True, exist_ok=True)
        self.metadata_path = self.root / "index.json"
        self._records: dict[str, FileRecord] = {}
        self._lock = asyncio.Lock()
        self._load()

    def _load(self) -> None:
        if not self.metadata_path.is_file():
            return
        try:
            raw = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            self._records = {key: FileRecord.model_validate(value) for key, value in raw.items()}
        except (OSError, ValueError):
            self._records = {}

    async def save(self, *, user_id: str, filename: str, content_type: str, content: bytes) -> FileRecord:
        if not user_id:
            raise ValueError("user_id requis")
        if content_type not in self.ALLOWED_TYPES:
            raise ValueError("Type de fichier non pris en charge")
        if not content:
            raise ValueError("Le fichier est vide")
        if len(content) > self.MAX_SIZE_BYTES:
            raise ValueError("Le fichier dépasse 10 Mo")
        safe_name = Path(filename or "fichier").name.strip()[:255] or "fichier"
        file_id = f"file_{uuid4().hex}"
        record = FileRecord(
            file_id=file_id,
            user_id=user_id,
            filename=safe_name,
            content_type=content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            created_at=datetime.now(UTC),
        )
        async with self._lock:
            temporary = self.root / f".{file_id}.tmp"
            target = self.root / f"{file_id}.bin"
            temporary.write_bytes(content)
            os.replace(temporary, target)
            self._records[file_id] = record
            await self._persist()
        return record

    async def list_for_user(self, user_id: str) -> list[FileRecord]:
        async with self._lock:
            return sorted(
                (item for item in self._records.values() if item.user_id == user_id),
                key=lambda item: item.created_at,
                reverse=True,
            )

    async def get_for_user(self, user_id: str, file_id: str) -> FileRecord | None:
        async with self._lock:
            item = self._records.get(file_id)
            if item is None or item.user_id != user_id:
                return None
            return item

    async def delete(self, user_id: str, file_id: str) -> bool:
        async with self._lock:
            item = self._records.get(file_id)
            if item is None or item.user_id != user_id:
                return False
            self._records.pop(file_id)
            target = self.root / f"{file_id}.bin"
            if target.is_file():
                target.unlink()
            await self._persist()
            return True

    async def _persist(self) -> None:
        temporary = self.metadata_path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({key: value.model_dump(mode="json") for key, value in self._records.items()}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(temporary, self.metadata_path)

