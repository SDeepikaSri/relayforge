from fastapi import FastAPI

from app.api.organizations import router as organizations_router
from app.api.events import router as events_router

app = FastAPI(
    title="RelayForge",
    description="Reliable Webhook Delivery and Event Processing Platform",
    version="0.1.0",
)

app.include_router(organizations_router)
app.include_router(events_router)


@app.get("/health")
def health_check():
    return {"status": "healthy"}