from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.api.deps import BusinessUser, SessionDep
from app.core.config import settings
from app.domain.documents.files import list_documents, owned_document, store_document
from app.domain.documents.schemas import DocumentType, DocumentView, Profile

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/excel/templates/{document_type}", response_class=StreamingResponse)
def download_document_template(_actor: BusinessUser, document_type: DocumentType):
    from app.domain.documents.excel import VERSIONS, template_bytes

    content = template_bytes(document_type)
    return StreamingResponse(iter([content]), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{VERSIONS[document_type]}.xlsx"'})


@router.post("/excel/shipments/{shipment_id}", response_model=DocumentView, status_code=201)
def upload_excel_document(
    session: SessionDep, actor: BusinessUser, shipment_id: UUID, upload: UploadFile,
    document_type: Annotated[DocumentType, Form()], profile: Annotated[Profile, Form()],
):
    return store_document(session, actor, shipment_id, upload, document_type, profile, fixed_excel=True)


@router.post("/shipments/{shipment_id}", response_model=DocumentView, status_code=202)
def upload_document(
    session: SessionDep,
    actor: BusinessUser,
    shipment_id: UUID,
    upload: UploadFile,
    document_type: Annotated[DocumentType, Form()],
    profile: Annotated[Profile, Form()],
):
    return store_document(session, actor, shipment_id, upload, document_type, profile)


@router.get("/shipments/{shipment_id}", response_model=list[DocumentView])
def get_documents(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return list_documents(session, actor, shipment_id)


@router.get("/{document_id}/original", response_class=StreamingResponse)
def download_original(session: SessionDep, actor: BusinessUser, document_id: UUID):
    document = owned_document(session, actor, document_id)
    # Only server-generated keys participate in a path, never a supplied filename.
    if len(document.storage_key) != 32 or any(
        c not in "0123456789abcdef" for c in document.storage_key
    ):
        raise HTTPException(404, "原件不可用")
    path = Path(settings.UPLOAD_DIR) / document.storage_key
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        raise HTTPException(404, "原件不可用")
    session.rollback()  # Release account/source locks before streaming bytes.

    def chunks():
        with stream:
            while chunk := stream.read(65536):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type=document.media_type,
        headers={
            "Content-Length": str(document.size),
            "Content-Disposition": "inline; filename*=UTF-8''"
            + quote(document.original_name, safe=""),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{document_id}/extractions")
def extraction_history(session: SessionDep, actor: BusinessUser, document_id: UUID):
    from uuid import uuid5

    from app.domain.documents.schemas import ExtractionRevisionView
    from app.domain.jobs.models import Job
    from app.domain.jobs.service import is_current

    document = owned_document(session, actor, document_id)
    job = session.get(Job, document.job_id, populate_existing=True)
    records = []
    for entry in job.payload.get("_structure_history", []):
        result = entry["result"]
        revision = ExtractionRevisionView(id=uuid5(job.id, str(entry["attempt"])),
            document_id=document.id, document_type=document.document_type,
            document_version=result["document_version"], version=entry["attempt"],
            modified_by=None, origin="automatic", fields=result["fields"], details=result["details"])
        records.append({"attempt": entry["attempt"], "reservation_id": entry["reservation_id"],
            "input_versions": entry["input_versions"], "revision": revision.model_dump(mode="json"),
            "is_current": is_current(session, job) and job.attempt == entry["attempt"]
                and job.stage_results.get("structure") == result})
    return records
