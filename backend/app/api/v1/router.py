from fastapi import APIRouter

from app.api.v1 import (
    agents,
    auth,
    conversations,
    dashboard,
    dev_seed,
    health,
    knowledge,
    ops,
    qa,
    rag,
    voice,
    ws,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(conversations.router)
api_router.include_router(knowledge.router)
api_router.include_router(rag.router)
api_router.include_router(qa.router)
api_router.include_router(agents.router)
api_router.include_router(ops.router)
api_router.include_router(voice.router)
api_router.include_router(dev_seed.router)
api_router.include_router(ws.router)
