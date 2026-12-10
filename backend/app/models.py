import uuid
from datetime import UTC, datetime

from pydantic import ConfigDict, EmailStr, StrictInt
from sqlmodel import Field, SQLModel


def get_datetime_utc() -> datetime:
    return datetime.now(UTC)


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(UserBase):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=8, max_length=128)


# Properties to receive via API on update, all are optional
class UserUpdate(SQLModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# Database model, database table inferred from class name
class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    must_change_password: bool = True
    credential_version: int = 0
    created_at: datetime | None = Field(default_factory=get_datetime_utc)


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID
    must_change_password: bool
    created_at: datetime | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


# Generic message
class Message(SQLModel):
    message: str


# JSON payload containing access token
class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(SQLModel):
    sub: uuid.UUID
    credential_version: StrictInt


# Domain tables register metadata without importing account models back.
from app.domain.assistant.models import (  # noqa: E402,F401
    AssistantTool,
    AssistantTurn,
    Conversation,
    PendingChange,
)
from app.domain.audits.models import AuditRun, ExtractionRevision, ItemMatch  # noqa: E402,F401
from app.domain.budget.models import BudgetMonth, UsageReservation  # noqa: E402,F401
from app.domain.documents.models import Document  # noqa: E402,F401
from app.domain.drafts.models import (  # noqa: E402,F401
    DraftRequest,
    NotificationConfirmation,
    NotificationDraft,
)
from app.domain.imports.models import ImportPreflight  # noqa: E402,F401
from app.domain.jobs.models import Job  # noqa: E402,F401
from app.domain.quotes.models import (  # noqa: E402,F401
    QuoteSelection,
    QuoteSelectionHistory,
    QuoteSnapshot,
)
from app.domain.shipments.models import (  # noqa: E402,F401
    Package,
    PackingAllocation,
    Shipment,
    ShipmentItem,
    ShipmentRevision,
)
from app.domain.tracking.models import (  # noqa: E402,F401
    TrackingAdvance,
    TrackingAlert,
    TrackingClock,
    TrackingEvent,
)
