"""
API tests: real NLP, real Postgres (test DB), real ChromaDB (temp dir), fake LLM.
"""
from tests.helpers import fixture_text

API = "/api/v1"

JON_CH1 = ("Jon Snow is the Lord Commander of the Night's Watch.\n"
           "Jon Snow has never left the Wall and knows nothing of the South.\n")
JON_CH2 = "Jon Snow visited King's Landing last summer for the tournament.\n"
JON_CH2_FIXED = "Jon Snow dreamed of King's Landing last summer, but stayed at his post.\n"

JON_CONTRADICTION = ("never left the Wall", "visited King's Landing")
EMBER_CONTRADICTIONS = [
    ("never set foot outside", "led a raid"),
    ("allergic to moonpetal", "crown of fresh moonpetal"),
    ("died in the winter siege", "greeted the new recruits"),
]
CLASSIFIER = "narrative consistency checker"


def make_story(client, title="Westeros"):
    r = client.post(f"{API}/stories", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload_text(client, story_id, text, name="chapter.txt", params=None, **form):
    """Uploads without the automatic scan, so tests control scans themselves."""
    return client.post(f"{API}/stories/{story_id}/chapters", params={"scan": "false", **(params or {})},
                       files={"file": (name, text.encode(), "text/plain")}, data=form)


def scan(client, story_id, **params):
    r = client.post(f"{API}/stories/{story_id}/contradictions/scan", params=params)
    assert r.status_code == 200, r.text
    return r.json()


# ── stories and chapters ───────────────────────────────────────────────────

def test_chapters_number_automatically_and_conflicts_are_rejected(client):
    sid = make_story(client)
    assert upload_text(client, sid, JON_CH1).json()["chapter"]["number"] == 1
    assert upload_text(client, sid, JON_CH2).json()["chapter"]["number"] == 2

    r = upload_text(client, sid, JON_CH2, number=2)
    assert r.status_code == 409

    story = client.get(f"{API}/stories/{sid}").json()
    assert [c["number"] for c in story["chapters"]] == [1, 2]
    assert story["chapter_count"] == 2
    assert story["word_count"] == len(JON_CH1.split()) + len(JON_CH2.split())


def test_chapter_detail_has_text_and_entities(client):
    sid = make_story(client)
    upload_text(client, sid, JON_CH1, title="The Wall")
    chapter = client.get(f"{API}/stories/{sid}/chapters/1").json()
    assert chapter["title"] == "The Wall"
    assert chapter["raw_text"] == JON_CH1
    assert {"Jon Snow"} <= {e["text"] for e in chapter["entities"]}


def test_legacy_upload_creates_a_one_chapter_story(client):
    r = client.post(f"{API}/upload", params={"scan": "false"},
                    files={"file": ("GOT.txt", fixture_text("GOT.txt").encode(), "text/plain")})
    assert r.status_code == 202, r.text
    assert r.json()["job"]["kind"] == "chapter"
    story = client.get(f"{API}/stories/{r.json()['id']}").json()
    assert story["title"] == "GOT.txt"
    assert [c["number"] for c in story["chapters"]] == [1]


def test_upload_validation(client):
    sid = make_story(client)
    r = client.post(f"{API}/stories/{sid}/chapters", files={"file": ("x.pdf", b"%PDF", "application/pdf")})
    assert r.status_code == 400
    assert upload_text(client, sid, "   \n ").status_code == 400
    assert upload_text(client, 999, JON_CH1).status_code == 404
    assert client.post(f"{API}/stories", json={"title": "  "}).status_code == 400


def test_delete_story_removes_everything(client):
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    assert client.delete(f"{API}/stories/{sid}").status_code == 204
    assert client.get(f"{API}/stories/{sid}").status_code == 404
    assert client.get(f"{API}/search/{sid}", params={"q": "Jon"}).status_code == 404


# ── contradiction store: chapters, caching, review ─────────────────────────

def test_cross_chapter_contradiction_is_found_stored_and_not_rechecked(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    assert scan(client, sid, chapter=1)["new_contradictions"] == []

    upload_text(client, sid, JON_CH2)
    result = scan(client, sid, chapter=2)
    assert result["remaining"] == 0
    assert len(result["new_contradictions"]) == 1
    c = result["new_contradictions"][0]
    assert c["label"] == "Chapter 1 vs Chapter 2"
    assert "never left the Wall" in c["sentence_a"] and "visited" in c["sentence_b"]
    assert c["status"] == "detected"
    assert c["fix_suggestion"].startswith("fake fix") and c["suggestion_status"] == "pending"

    # nothing is checked twice: a second scan sends no classifier calls
    calls = fake_llm.count(CLASSIFIER)
    again = scan(client, sid)
    assert again["pairs_checked"] == 0 and again["new_contradictions"] == []
    assert fake_llm.count(CLASSIFIER) == calls

    listed = client.get(f"{API}/stories/{sid}/contradictions").json()
    assert listed["counts"]["detected"] == 1
    assert [x["id"] for x in listed["contradictions"]] == [c["id"]]


def test_recommendation_uses_surrounding_story_text_and_chapters(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    scan(client, sid)
    prompt = next(p for p in fake_llm.calls if "story consistency coach" in p)
    assert "chapter 1" in prompt and "chapter 2" in prompt
    assert "Lord Commander" in prompt  # a neighbouring sentence, not just the flagged one


def test_review_status_and_suggestion_lifecycle(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    cid = scan(client, sid)["new_contradictions"][0]["id"]

    r = client.patch(f"{API}/contradictions/{cid}", json={"suggestion_status": "accepted"})
    assert r.json()["suggestion_status"] == "accepted"

    regenerated = client.post(f"{API}/contradictions/{cid}/recommendation").json()
    assert regenerated["fix_suggestion"] == "fake fix 2"
    assert regenerated["suggestion_status"] == "pending"

    resolved = client.patch(f"{API}/contradictions/{cid}", json={"status": "resolved"}).json()
    assert resolved["status"] == "resolved" and resolved["resolved_at"]
    assert client.patch(f"{API}/contradictions/{cid}", json={"status": "detected"}).json()["resolved_at"] is None

    assert client.patch(f"{API}/contradictions/{cid}", json={"status": "bogus"}).status_code == 422
    assert client.patch(f"{API}/contradictions/{cid}", json={}).status_code == 400
    assert client.patch(f"{API}/contradictions/9999", json={"status": "ignored"}).status_code == 404

    only_open = client.get(f"{API}/stories/{sid}/contradictions", params={"status": ["detected", "confirmed"]})
    assert len(only_open.json()["contradictions"]) == 1


def test_failed_regeneration_keeps_the_old_suggestion(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    c = scan(client, sid)["new_contradictions"][0]
    fake_llm.fail = True
    assert client.post(f"{API}/contradictions/{c['id']}/recommendation").status_code == 502
    after = client.get(f"{API}/stories/{sid}/contradictions").json()["contradictions"][0]
    assert after["fix_suggestion"] == c["fix_suggestion"]


def test_replacing_a_chapter_clears_its_contradictions_and_rechecks(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    assert len(scan(client, sid)["new_contradictions"]) == 1

    r = upload_text(client, sid, JON_CH2_FIXED, number=2, params={"replace": "true"})
    assert r.status_code == 202, r.text
    assert client.get(f"{API}/stories/{sid}/contradictions").json()["contradictions"] == []

    result = scan(client, sid)
    assert result["new_contradictions"] == []
    assert client.get(f"{API}/stories/{sid}/chapters/2").json()["raw_text"] == JON_CH2_FIXED


def test_budget_batches_until_every_pair_is_checked(client, fake_llm):
    fake_llm.contradictions = EMBER_CONTRADICTIONS
    r = client.post(f"{API}/upload", params={"scan": "false"},
                    files={"file": ("ember.txt", fixture_text("contra_ember.txt").encode(), "text/plain")})
    sid = r.json()["id"]

    first = scan(client, sid, budget=2)
    assert first["pairs_checked"] == 2 and first["remaining"] > 0
    found = list(first["new_contradictions"])
    remaining = first["remaining"]
    while remaining:
        step = scan(client, sid, budget=5)
        assert step["remaining"] < remaining  # always makes progress
        remaining = step["remaining"]
        found += step["new_contradictions"]

    pairs = [(c["sentence_a"], c["sentence_b"]) for c in found]
    for x, y in EMBER_CONTRADICTIONS:
        assert any((x in a and y in b) or (x in b and y in a) for a, b in pairs), (x, y)
    assert len(found) == 3


def test_llm_outage_returns_502_and_stores_nothing(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    fake_llm.fail = True
    r = client.post(f"{API}/stories/{sid}/contradictions/scan")
    assert r.status_code == 502
    fake_llm.fail = False
    result = scan(client, sid)  # everything is still unchecked, so it's found now
    assert len(result["new_contradictions"]) == 1


def test_stats_per_chapter_and_timeline(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    cid = scan(client, sid)["new_contradictions"][0]["id"]
    client.patch(f"{API}/contradictions/{cid}", json={"status": "resolved"})

    stats = client.get(f"{API}/stories/{sid}/contradictions/stats").json()
    assert stats["by_status"]["resolved"] == 1 and stats["open"] == 0
    assert stats["pairs_checked"] >= 1
    assert [c["contradictions"] for c in stats["by_chapter"]] == [1, 1]
    assert stats["timeline"][-1]["detected"] == 1 and stats["timeline"][-1]["resolved"] == 1


# ── graph, search, style ───────────────────────────────────────────────────

def test_graph_can_be_limited_to_early_chapters(client):
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    full = {n["id"] for n in client.get(f"{API}/graph/{sid}").json()["nodes"]}
    early = {n["id"] for n in client.get(f"{API}/graph/{sid}", params={"up_to_chapter": 1}).json()["nodes"]}
    assert "King's Landing" in full and "King's Landing" not in early
    assert early < full


def test_search_reports_the_chapter(client):
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    upload_text(client, sid, JON_CH2)
    results = client.get(f"{API}/search/{sid}", params={"q": "trip to the capital", "n": 1}).json()["results"]
    assert results[0]["chapter_number"] == 2


def test_style_profile_flow(client):
    sid = make_story(client)
    payload = {"continuation": "a", "climax_resolution": "b", "character_voice": "c"}
    assert client.post(f"{API}/style/{sid}", json=payload).json()["style_profile"]["tone"] == "dark"
    assert client.get(f"{API}/style/{sid}").status_code == 200


def test_chapter_scan_finds_pairs_whose_match_only_shows_from_the_earlier_side(client, fake_llm):
    # regression: scanning chapter 2 only searched FROM chapter-2 facts and
    # missed "Garrick died" (ch 1) vs "Garrick greeted the recruits" (ch 2)
    fake_llm.contradictions = EMBER_CONTRADICTIONS
    lines = fixture_text("contra_ember.txt").splitlines(keepends=True)
    sid = make_story(client, "The Ember Guard")
    upload_text(client, sid, "".join(lines[:6]))
    scan(client, sid, chapter=1, budget=100)
    upload_text(client, sid, "".join(lines[6:]))
    result = scan(client, sid, chapter=2, budget=100)
    assert result["remaining"] == 0
    pairs = [(c["sentence_a"], c["sentence_b"]) for c in result["new_contradictions"]]
    for x, y in EMBER_CONTRADICTIONS:
        assert any(x in a and y in b for a, b in pairs), (x, y)
    assert all(c["label"] == "Chapter 1 vs Chapter 2" for c in result["new_contradictions"])
    # and a full rescan finds nothing new
    assert scan(client, sid)["new_contradictions"] == []


# ── background jobs ────────────────────────────────────────────────────────
# TestClient runs background tasks before returning the response, so a job
# has finished by the time the upload call returns.

def get_job(client, job_id):
    r = client.get(f"{API}/jobs/{job_id}")
    assert r.status_code == 200, r.text
    return r.json()


def test_upload_job_runs_every_stage_and_finds_contradictions(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    first = client.post(f"{API}/stories/{sid}/chapters",
                        files={"file": ("c1.txt", JON_CH1.encode(), "text/plain")})
    assert first.status_code == 202, first.text
    assert first.json()["job"]["status"] == "queued"

    r = client.post(f"{API}/stories/{sid}/chapters", files={"file": ("c2.txt", JON_CH2.encode(), "text/plain")})
    job = get_job(client, r.json()["job"]["id"])
    assert job["status"] == "succeeded" and job["error"] is None
    assert job["stages"] == ["entities", "relationships", "facts", "contradictions"]
    assert job["stage"] == "contradictions" and job["chapter_number"] == 2
    p = job["progress"]
    assert p["entities"] > 0 and p["facts"] > 0 and p["sentences"] == 1
    assert p["pairs_checked"] > 0 and p["remaining"] == 0 and p["contradictions_found"] == 1
    assert job["finished_at"]

    contradictions = client.get(f"{API}/stories/{sid}/contradictions").json()["contradictions"]
    assert len(contradictions) == 1
    assert contradictions[0]["title"] == "Fake title" and contradictions[0]["category"] == "location"

    story = client.get(f"{API}/stories/{sid}").json()
    assert story["active_jobs"] == [] and story["latest_job"]["id"] == job["id"]
    listed = client.get(f"{API}/stories/{sid}/jobs").json()
    assert [j["id"] for j in listed][:1] == [job["id"]]
    assert client.get(f"{API}/stories/{sid}/jobs", params={"active": "true"}).json() == []


def test_failed_indexing_removes_the_chapter(client, monkeypatch):
    import services.ingest

    def broken(text):
        raise RuntimeError("model exploded")
    monkeypatch.setattr(services.ingest, "analyze", broken)

    sid = make_story(client)
    r = client.post(f"{API}/stories/{sid}/chapters", files={"file": ("c1.txt", JON_CH1.encode(), "text/plain")})
    job = get_job(client, r.json()["job"]["id"])
    assert job["status"] == "failed" and "model exploded" in job["error"]
    assert job["stage"] == "entities"
    assert client.get(f"{API}/stories/{sid}").json()["chapters"] == []


def test_llm_outage_keeps_the_chapter_and_investigate_finishes_the_scan(client, fake_llm):
    fake_llm.contradictions = [JON_CONTRADICTION]
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    fake_llm.fail = True
    r = client.post(f"{API}/stories/{sid}/chapters", files={"file": ("c2.txt", JON_CH2.encode(), "text/plain")})
    job = get_job(client, r.json()["job"]["id"])
    assert job["status"] == "succeeded"            # the chapter itself is saved
    assert "stopped early" in job["error"]
    assert job["progress"]["remaining"] > 0 and job["progress"]["llm_errors"] > 0
    assert [c["number"] for c in client.get(f"{API}/stories/{sid}").json()["chapters"]] == [1, 2]

    # a scan job with the LLM still down fails
    failed = client.post(f"{API}/stories/{sid}/investigate")
    assert failed.status_code == 202
    assert get_job(client, failed.json()["id"])["status"] == "failed"

    fake_llm.fail = False
    inv = client.post(f"{API}/stories/{sid}/investigate").json()
    done = get_job(client, inv["id"])
    assert done["kind"] == "scan" and done["stages"] == ["contradictions"]
    assert done["status"] == "succeeded" and done["error"] is None
    assert done["progress"]["remaining"] == 0 and done["progress"]["contradictions_found"] == 1


def test_changes_are_refused_while_a_job_is_active(client, db):
    from models import orm
    sid = make_story(client)
    upload_text(client, sid, JON_CH1)
    db.add(orm.Job(story_id=sid, kind="scan", status="running", stage="contradictions"))
    db.commit()

    assert client.delete(f"{API}/stories/{sid}/chapters/1").status_code == 409
    assert client.delete(f"{API}/stories/{sid}").status_code == 409
    assert client.post(f"{API}/stories/{sid}/contradictions/scan").status_code == 409
    story = client.get(f"{API}/stories/{sid}").json()
    assert [j["status"] for j in story["active_jobs"]] == ["running"]


def test_restart_recovery_fails_stale_jobs_and_drops_unindexed_chapters(client, db):
    from models import orm
    from services.ingest import create_chapter
    from services.jobs import create_job, recover_interrupted_jobs

    sid = make_story(client)
    upload_text(client, sid, JON_CH1)                   # indexed, job finished
    story = db.get(orm.Story, sid)
    half = create_chapter(db, story, JON_CH2)          # stored, never indexed
    stuck = create_job(db, sid, "chapter", half)
    stuck.status, stuck.stage = "running", "relationships"
    scanning = create_job(db, sid, "scan")
    scanning.status = "running"
    db.commit()

    assert recover_interrupted_jobs() == 2
    assert get_job(client, stuck.id)["status"] == "failed"
    assert "upload it again" in get_job(client, stuck.id)["error"]
    assert get_job(client, scanning.id)["error"] == "Interrupted by a server restart."
    assert [c["number"] for c in client.get(f"{API}/stories/{sid}").json()["chapters"]] == [1]
