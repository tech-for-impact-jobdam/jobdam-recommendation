from fastapi import FastAPI

app = FastAPI(
    title="Jobdam recommendation",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    redirect_slashes=False,
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "jobdam-recommendation"}
