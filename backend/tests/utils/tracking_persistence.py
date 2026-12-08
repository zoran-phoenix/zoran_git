"""Run with prepare/verify around an explicit Task6 Compose restart."""

import json
import sys
from pathlib import Path
from uuid import UUID, uuid4

from sqlmodel import Session

from app import crud
from app.core.db import engine
from app.domain.quotes.service import create_quote, get_quotes, select_quote
from app.domain.shipments.cases import copy_case
from app.domain.shipments.service import get_shipment
from app.domain.tracking.service import advance_demo, get_tracking
from app.models import User, UserCreate

state = Path("/app/uploads/task6-persistence.json")
with Session(engine) as session:
    if sys.argv[1] == "prepare":
        actor = crud.create_user(
            session=session,
            user_create=UserCreate(
                email=f"restart-{uuid4()}@example.com", password=str(uuid4())
            ),
        )
        actor.must_change_password = False
        session.add(actor)
        session.commit()
        task = copy_case(session, actor, "delayed")
        quote = create_quote(session, actor, task.id)
        select_quote(session, actor, quote.id, 1, "standard")
        request_id = uuid4()
        tracked = advance_demo(session, actor, task.id, 193, request_id)
        assert len([a for a in tracked.alerts if a.closed_at is None]) == 4
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(
            json.dumps(
                {
                    "owner_id": str(actor.id),
                    "shipment_id": str(task.id),
                    "request_id": str(request_id),
                    "tracking": tracked.model_dump(mode="json"),
                    "shipment": get_shipment(session, actor, task.id).model_dump(
                        mode="json"
                    ),
                    "quotes": [
                        q.model_dump(mode="json")
                        for q in get_quotes(session, actor, task.id)
                    ],
                }
            )
        )
        print(  # noqa: T201
            "PREPARED: 2 packages, 4 active alerts, quote selection and idempotent request"
        )
    elif sys.argv[1] == "verify":
        saved = json.loads(state.read_text())
        actor = session.get(User, UUID(saved["owner_id"]))
        task_id = UUID(saved["shipment_id"])
        assert (
            get_tracking(session, actor, task_id).model_dump(mode="json")
            == saved["tracking"]
        )
        assert (
            get_shipment(session, actor, task_id).model_dump(mode="json")
            == saved["shipment"]
        )
        assert [
            q.model_dump(mode="json") for q in get_quotes(session, actor, task_id)
        ] == saved["quotes"]
        session.rollback()
        replay = advance_demo(session, actor, task_id, 193, UUID(saved["request_id"]))
        assert replay.model_dump(mode="json") == saved["tracking"]
        print(  # noqa: T201
            "VERIFIED: identical tracking/shipment/quotes after DB/API/frontend restart; request replay unchanged"
        )
    else:
        raise ValueError("expected prepare or verify")
