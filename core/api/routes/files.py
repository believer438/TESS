"""API de dépôt de fichiers utilisateur, sans analyse implicite."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile, status

from core.api.dependencies import UserDep
from core.files.service import FileRecord

router = APIRouter()


def _service(request: Request):
    service = getattr(getattr(request.app.state, "tess", None), "files", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Stockage de fichiers non initialisé")
    return service


@router.post("", response_model=FileRecord, status_code=201)
async def upload_file(request: Request, user: UserDep, file: UploadFile = File(...)) -> FileRecord:
    service = _service(request)
    try:
        content = await file.read(service.MAX_SIZE_BYTES + 1)
        return await service.save(
            user_id=user.user_id,
            filename=file.filename or "fichier",
            content_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=list[FileRecord])
async def list_files(request: Request, user: UserDep) -> list[FileRecord]:
    return await _service(request).list_for_user(user.user_id)


@router.get("/{file_id}", response_model=FileRecord)
async def get_file(file_id: str, request: Request, user: UserDep) -> FileRecord:
    record = await _service(request).get_for_user(user.user_id, file_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Fichier introuvable")
    return record


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(file_id: str, request: Request, user: UserDep) -> Response:
    deleted = await _service(request).delete(user.user_id, file_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Fichier introuvable")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
