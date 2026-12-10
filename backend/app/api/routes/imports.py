from fastapi import APIRouter, UploadFile
from fastapi.responses import Response

from app.api.deps import BusinessUser, SessionDep
from app.domain.documents.files import MEDIA
from app.domain.imports.parser import template_bytes
from app.domain.imports.schemas import ConfirmInput, ImportPreview, ImportResult
from app.domain.imports.service import confirm_import, preflight_import
from app.domain.shipments.service import check_actor

router = APIRouter(prefix="/imports", tags=["imports"])


@router.get("/template")
def download_template(session: SessionDep, actor: BusinessUser):
    check_actor(session, actor)
    return Response(template_bytes(), media_type=MEDIA[".xlsx"], headers={
        "Content-Disposition": 'attachment; filename="shipment-v1.xlsx"'})


@router.post("/preflight", response_model=ImportPreview)
def preflight(session: SessionDep, actor: BusinessUser, file: UploadFile):
    return preflight_import(session, actor, file)


@router.post("/confirm", response_model=ImportResult)
def confirm(session: SessionDep, actor: BusinessUser, data: ConfirmInput):
    return confirm_import(session, actor, data.preflight_id)
