from fastapi import FastAPI

from .matching import router as matching_router

app = FastAPI(
    title="Jobdam recommendation",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    redirect_slashes=False,
)

app.include_router(matching_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "jobdam-recommendation"}
