from fastapi import APIRouter

from app.api.routes import (
    audits,
    conversations,
    documents,
    drafts,
    imports,
    jobs,
    login,
    pending_changes,
    quotes,
    shipments,
    tracking,
    usage,
    users,
    utils,
)

api_router = APIRouter()
api_router.include_router(conversations.router)
api_router.include_router(pending_changes.router)
api_router.include_router(audits.router)
api_router.include_router(imports.router)
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)
api_router.include_router(shipments.router)
api_router.include_router(quotes.router)
api_router.include_router(tracking.router)
api_router.include_router(documents.router)
api_router.include_router(jobs.router)
api_router.include_router(usage.router)

api_router.include_router(drafts.router)
