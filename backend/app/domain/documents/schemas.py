from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.domain.jobs.schemas import JobView

DocumentType = Literal[
    "invoice", "packing_list", "bill_of_lading", "customs_declaration"
]
Profile = Literal["small_parcel", "four_documents"]


class DocumentView(BaseModel):
    id: UUID
    shipment_id: UUID
    version: int
    profile: Profile
    document_type: DocumentType
    original_name: str
    media_type: str
    size: int
    sha256: str
    created_at: datetime
    job: JobView
