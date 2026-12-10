from fastapi import APIRouter

from app.api.routes import (
    audits,
    documents,
    jobs,
    imports,
    login,
    quotes,
    shipments,
    tracking,
    usage,
    users,
    utils,
)

api_router = APIRouter()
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
