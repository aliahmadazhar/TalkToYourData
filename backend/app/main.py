from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.routes import chat, connections, profiling, semantic_layer

app = FastAPI(title="TalkToYourData")


@app.exception_handler(RuntimeError)
async def runtime_error_handler(request: Request, exc: RuntimeError) -> JSONResponse:
    # Config/setup errors (e.g. missing ANTHROPIC_API_KEY) — surface the real
    # message instead of a bare "Internal Server Error". This is a local-dev
    # tool; there's no sensitive detail in these messages to hide.
    return JSONResponse(status_code=500, content={"detail": str(exc)})


app.include_router(chat.router, prefix="/api")
app.include_router(connections.router, prefix="/api")
app.include_router(profiling.router, prefix="/api")
app.include_router(semantic_layer.router, prefix="/api")

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
