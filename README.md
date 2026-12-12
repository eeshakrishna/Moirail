# Moirail
The AI that holds the thread of your story world together.

Upload a story chapter by chapter. Moirail extracts every character, place and
faction into a knowledge graph, catches contradictions between chapters, and
suggests fixes in your own voice.

**[Read the case study](docs/CASE_STUDY.md)** for how it works, what was
measured, and what went wrong on the way.

## Backend setup

Requires Python 3.11, PostgreSQL and a Groq API key.

```bash
cd backend
python -m venv ../venv && ../venv/Scripts/activate      # or source ../venv/bin/activate
pip install -r requirements-dev.txt
python -m spacy download en_core_web_trf
```

`backend/.env`:

```
DATABASE_URL=postgresql://user:password@localhost/moirail
GROQ_API_KEY=...
# optional
GROQ_MODEL=openai/gpt-oss-20b              # suggestions, style analysis
GROQ_CLASSIFIER_MODEL=openai/gpt-oss-120b  # contradiction checks
LLM_MAX_CONCURRENCY=4
```

```bash
alembic upgrade head            # create / update the schema (required; the app doesn't create tables)
uvicorn main:app --reload       # API docs at http://localhost:8000/docs
```

After pulling a migration that changes how facts are stored, or after
swapping the NER model, rebuild the vector store with `python scripts/reindex.py`.

## Frontend

The web app lives in `frontend/` (Next.js). With the API running:

```bash
cd frontend
npm install
npm run dev        # http://localhost:3000
```

See `frontend/README.md` for the screens.

## API overview (`/api/v1`)

| | |
|---|---|
| `POST /stories` · `GET /stories` · `GET/DELETE /stories/{id}` | stories (a book or world) |
| `POST /stories/{id}/chapters` (file, optional `number`, `title`; `?replace=true`, `?scan=false`) | store a chapter; returns 202 with a job that indexes and checks it |
| `GET/DELETE /stories/{id}/chapters/{n}` | one chapter with its entities |
| `POST /upload` | shortcut: new one-chapter story from a file (202 with a job) |
| `GET /jobs/{id}` | a job's status, its real stages, the current stage and counts |
| `GET /stories/{id}/jobs?active=true` | a story's jobs, newest first |
| `POST /stories/{id}/investigate?chapter=N` | background scan of every unchecked pair (202 with a job) |
| `GET /graph/{id}?up_to_chapter=N` | knowledge graph |
| `GET /search/{id}?q=` | semantic search over facts |
| `POST /stories/{id}/contradictions/scan?chapter=N&budget=20` | check unchecked sentence pairs; repeat while `remaining > 0` |
| `GET /stories/{id}/contradictions?status=&chapter=` | stored contradictions (no LLM calls) |
| `GET /stories/{id}/contradictions/stats` | open/resolved counts, density per chapter, timeline |
| `PATCH /contradictions/{cid}` | `status`: detected / confirmed / resolved / ignored; `suggestion_status`: accepted / rejected |
| `POST /contradictions/{cid}/recommendation` | regenerate the fix suggestion |
| `GET /style/prompts` · `POST/GET /style/{id}` | Story Coach style profile |

Every sentence pair the LLM judges is stored, so a pair is never checked twice.
Scanning chapter N checks it against itself and earlier chapters only.

Uploads return immediately. The job then runs the stages `entities → relationships → facts → contradictions`
and records counts as it goes; poll `GET /jobs/{id}`. Jobs of one story run one at a time, and deleting or
replacing chapters is refused (409) while one is active. If indexing fails, the chapter is removed again.
Jobs run in the API process: on startup, any left over from a previous run are marked failed.

## Tests and evaluation

```bash
python -m pytest                          # uses <db>_test, a temp ChromaDB and a fake LLM
python scripts/eval_contradictions.py     # live LLM: precision/recall on planted contradictions
```

## NER training data

`tools/annotation_tool/` holds the annotation tool and raw annotations.
`python clean_dataset.py` there builds `dataset/train.spacy` and `dev.spacy`.

`tools/ner_training/` fine-tunes en_core_web_trf's entity recognizer on that
data (adding FACTION, TITLE, CREATURE and ARTIFACT) and evaluates it on whole
books held out of training. Results and the full pipeline are in its README.
The fine-tuned recognizer ships in `backend/ner/` and loads automatically; set
`MOIRAIL_FINETUNED_NER=0` to run the stock model alone.
Stories indexed before it existed keep their old entities until
`python scripts/reindex.py` is run from `backend/`.
