from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from models.database import Base, engine
from models import orm  # noqa: F401  (registers ORM models on Base before create_all)
from routers import upload, stories, graph, search, contradictions, style

# only creates tables that don't exist yet: safe, won't touch existing data
Base.metadata.create_all(bind=engine)

app = FastAPI(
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
