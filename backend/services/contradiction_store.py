"""
The contradiction store (Session 10) and its link to chapters (Session 9).

A scan finds candidate sentence pairs across the whole story, skips any
pair already judged (contradiction_checks), sends at most `budget` new pairs
to the LLM, and saves every verdict. Repeat scans continue where the last
one stopped, and a new chapter only creates pairs involving its own
sentences. So the old "everything against everything, 20 calls, start over"
behaviour becomes incremental, and reading results costs no LLM calls.
"""
import json
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from models import orm
from services.context import surrounding_text
from services.contradiction import CLASSIFIER_MODEL, check_pairs, find_candidates
from services.llm import MODEL
from services.recommendation import generate_recommendation


def _fallback_title(pair: Dict) -> str:
    """If the model gave no title, name it after the shared entity and chapters."""
    who = (pair["shared"] or "Story").split(", ")[0]
    a, b = pair["chapter_a_number"], pair["chapter_b_number"]
    return f"{who}: chapter {a}" + ("" if a == b else f" vs chapter {b}")


def _style_profile(db: Session, story_id: int) -> Optional[Dict]:
    record = db.query(orm.StyleProfile).filter(orm.StyleProfile.story_id == story_id).first()
    return json.loads(record.style_profile_json) if record else None


def recommend(db: Session, contradiction: orm.Contradiction) -> None:
    """
    (Re)generates the fix suggestion and plot direction for one contradiction,
    in the author's voice if they have a style profile, using the story text
    around both sentences. Stores the result and resets the accept/reject state.
    Doesn't commit.
    """
    rec = generate_recommendation(
        sentence_a=contradiction.sentence_a,
        sentence_b=contradiction.sentence_b,
        reason=contradiction.reason or "",
        style_profile=_style_profile(db, contradiction.story_id),
        chapter_a=contradiction.chapter_a.number,
        chapter_b=contradiction.chapter_b.number,
        context_a=surrounding_text(contradiction.chapter_a.raw_text, contradiction.sentence_a),
        context_b=surrounding_text(contradiction.chapter_b.raw_text, contradiction.sentence_b),
    )
    contradiction.fix_suggestion = rec["fix_suggestion"]
    contradiction.plot_direction = rec["plot_direction"]
    contradiction.recommendation_error = rec["error"]
    contradiction.suggestion_status = "pending"


def scan(
    db: Session,
    story_id: int,
    budget: int = 20,
    chapter_number: Optional[int] = None,
    confidence_threshold: float = 0.85,
) -> Dict:
    """
    Checks up to `budget` unchecked candidate pairs. Returns:
      pairs_checked    LLM calls that returned a verdict (now stored)
      errors           messages for calls that failed (those pairs stay unchecked)
      remaining        candidate pairs still unchecked after this scan
      new              Contradiction rows created by this scan
    """
    candidates = find_candidates(story_id, chapter_number=chapter_number)
    checked = {key for (key,) in db.query(orm.ContradictionCheck.pair_key)
               .filter(orm.ContradictionCheck.story_id == story_id)}
    pending = [c for c in candidates if c["pair_key"] not in checked]
    batch = pending[:max(0, budget)]

    results = check_pairs(batch)
    errors: List[str] = []
    new: List[orm.Contradiction] = []
    for r in results:
        if r["error"]:
            errors.append(r["error"])
            continue
        pair, verdict = r["pair"], r["result"]
        positive = verdict["is_contradiction"] and verdict["confidence"] >= confidence_threshold
        db.add(orm.ContradictionCheck(
            story_id=story_id, pair_key=pair["pair_key"],
            chapter_a_id=pair["chapter_a_id"], chapter_b_id=pair["chapter_b_id"],
            is_contradiction=positive, confidence=verdict["confidence"],
            model=CLASSIFIER_MODEL or MODEL,
        ))
        if positive:
            c = orm.Contradiction(
                story_id=story_id, pair_key=pair["pair_key"],
                chapter_a_id=pair["chapter_a_id"], chapter_b_id=pair["chapter_b_id"],
                sentence_a=pair["sentence_a"], sentence_b=pair["sentence_b"],
                fact_a=pair["fact_a"], fact_b=pair["fact_b"], shared_entities=pair["shared"],
                title=verdict["title"] or _fallback_title(pair), category=verdict["category"],
                confidence=verdict["confidence"], reason=verdict["reason"],
                severity=verdict["severity"], similarity=pair["similarity"],
            )
            db.add(c)
            new.append(c)
    db.commit()  # verdicts are saved even if a suggestion call fails below

    for c in new:
        db.refresh(c)
        recommend(db, c)
    db.commit()

    return {
        "pairs_checked": len(results) - len(errors),
        "errors": errors,
        "remaining": len(pending) - (len(results) - len(errors)),
        "new": new,
    }


def unchecked_count(db: Session, story_id: int, chapter_number: Optional[int] = None) -> int:
    """Candidate pairs not yet checked. Costs embedding lookups, no LLM calls."""
    checked = {key for (key,) in db.query(orm.ContradictionCheck.pair_key)
               .filter(orm.ContradictionCheck.story_id == story_id)}
    return sum(c["pair_key"] not in checked
               for c in find_candidates(story_id, chapter_number=chapter_number))
