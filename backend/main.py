import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers import upload, stories, graph, search, contradictions, style
from services.jobs import recover_interrupted_jobs

# The schema is managed by Alembic: run `alembic upgrade head` from backend/
# before starting the server (and after pulling changes to models/orm.py).



@asynccontextmanager
async def lifespan(app: FastAPI):
    # jobs run in-process, so any still queued/running belong to a dead process
    n = recover_interrupted_jobs()
    if n:
        logging.getLogger("moirail").warning("Marked %d interrupted job(s) as failed", n)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Moirail API",
    description="The AI that holds the thread of your story world together.",
    version="0.3.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router, prefix="/api/v1", tags=["upload"])
app.include_router(stories.router, prefix="/api/v1", tags=["stories"])
app.include_router(graph.router, prefix="/api/v1", tags=["graph"])
app.include_router(search.router, prefix="/api/v1", tags=["search"])
app.include_router(contradictions.router, prefix="/api/v1", tags=["contradictions"])
app.include_router(style.router, prefix="/api/v1", tags=["style"])


@app.get("/")
def root():
    return {"status": "Moirail API is running", "version": "0.3.0"}
