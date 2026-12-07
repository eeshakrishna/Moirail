"""
Test setup. Everything here runs BEFORE any app module is imported, so the
app connects to the test database and a throwaway ChromaDB directory, never
to your real data.

- Database: TEST_DATABASE_URL, or DATABASE_URL with "_test" appended to the
  database name (moirail -> moirail_test). The schema is rebuilt with Alembic
  at the start of the run, so migrations are tested too.
- ChromaDB: a fresh temp directory per run.
- LLM: replaced by FakeLLM (no network, deterministic). Live-model accuracy
  is measured separately by scripts/eval_contradictions.py.

Run from backend/:  python -m pytest
"""
import json
import os
import sys
import tempfile

import pytest
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES_DIR = os.path.join(BACKEND_DIR, "tests", "fixtures")
sys.path.insert(0, BACKEND_DIR)
load_dotenv(os.path.join(BACKEND_DIR, ".env"))

_url = make_url(os.environ.get("TEST_DATABASE_URL") or os.environ["DATABASE_URL"])
if not os.environ.get("TEST_DATABASE_URL"):
    _url = _url.set(database=f"{_url.database}_test")
if "test" not in (_url.database or ""):
    raise RuntimeError(f"Refusing to run tests against non-test database {_url.database!r}")
os.environ["DATABASE_URL"] = _url.render_as_string(hide_password=False)
os.environ["CHROMA_PATH"] = tempfile.mkdtemp(prefix="moirail_test_chroma_")


# ── fake LLM ───────────────────────────────────────────────────────────────

class FakeLLM:
    """
    Stands in for services.llm.chat_json. Recognises the three prompt types
    by their wording. A pair of sentences is a contradiction if it contains
    one of the `contradictions` keyword pairs (one keyword in each sentence).
    """

    def __init__(self):
        self.contradictions = []   # list of (keyword_a, keyword_b)
        self.calls = []            # every prompt received
        self.fail = False          # make every call raise LLMError

    def __call__(self, prompt, max_tokens=300, temperature=0.2, model=None):
        from services.llm import LLMError
        self.calls.append(prompt)
        if self.fail:
            raise LLMError("fake failure")
        if "narrative consistency checker" in prompt:
            a = prompt.split("Statement A:", 1)[1].split("\n", 1)[0]
            b = prompt.split("Statement B:", 1)[1].split("\n", 1)[0]
            hit = any((x in a and y in b) or (x in b and y in a) for x, y in self.contradictions)
            return {"is_contradiction": hit, "confidence": 0.95 if hit else 0.1,
                    "reason": "fake reason" if hit else "", "severity": "high"}
        if "story consistency coach" in prompt:
            n = sum("story consistency coach" in c for c in self.calls)
            return {"fix_suggestion": f"fake fix {n}", "plot_direction": f"fake plot {n}"}
        if "literary style analyst" in prompt:
            return {"tone": "dark", "pacing": "fast", "vocabulary": "sparse",
                    "sentence_style": "short", "dialogue_style": "terse",
                    "recurring_themes": ["loss"], "summary": "fake summary"}
        raise AssertionError(f"FakeLLM got an unrecognised prompt: {prompt[:80]!r}")

    def count(self, marker):
        return sum(marker in c for c in self.calls)


@pytest.fixture
def fake_llm(monkeypatch):
    llm = FakeLLM()
    import services.contradiction, services.recommendation, services.style_profiler
    for module in (services.contradiction, services.recommendation, services.style_profiler):
        monkeypatch.setattr(module, "chat_json", llm)
    return llm


# ── database + app ─────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def migrated_db():
    """Rebuilds the test schema from scratch with Alembic (tests the migrations too)."""
    from alembic import command
    from alembic.config import Config
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture
def db(migrated_db):
    """Empty tables and Chroma collections for each test."""
    from sqlalchemy import text
    from models.database import Base, SessionLocal, engine
    from models import orm  # noqa: F401
    from services.vector_store import chroma_client
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    for c in chroma_client.list_collections():
        chroma_client.delete_collection(c.name)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture(scope="session")
def app_client(migrated_db):
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(app_client, db, fake_llm):
    return app_client


def fixture_text(name):
    with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as f:
        return f.read()


def upload_file(client, url, name, **form):
    return client.post(url, files={"file": (name, fixture_text(name).encode(), "text/plain")}, data=form)


def pretty(obj):
    return json.dumps(obj, indent=2)
