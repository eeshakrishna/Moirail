from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models import orm
from models.schemas import ContradictionResponse, Contradiction as ContradictionSchema
from services.vector_store import search_story_facts
from services.contradiction import find_contradictions
from services.recommendation import generate_recommendation
import json

router = APIRouter()


def _get_style_profile(db: Session, story_id: int):
    """Returns the parsed style profile dict for a story, or None if none exists."""
    record = db.query(orm.StyleProfile).filter(
        orm.StyleProfile.story_id == story_id
    ).first()
    if not record:
        return None
    return json.loads(record.style_profile_json)


@router.get("/contradictions/{story_id}", response_model=ContradictionResponse)
def get_contradictions(
    story_id: int,
    db: Session = Depends(get_db)
):
    # verify story exists
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    # fetch all embedded facts from ChromaDB for this story
    # NOTE: still using the broad-query approach here — this is flagged as
    # tech debt to replace with a real get_all_facts_for_story() in the
    # fix/optimization pass, not part of Session 7 scope.
    all_facts = search_story_facts(
        story_id,
        query="character location relationship event",
        n_results=50
    )

    if not all_facts:
        return ContradictionResponse(
            story_id=story_id,
            facts_checked=0,
            pairs_checked=0,
            pairs_skipped=0,
            llm_errors=0,
            contradictions=[],
            contradiction_count=0,
            style_profile_applied=False
        )

    # run contradiction detection, using the service defaults
    # (similarity > 0.35, confidence >= 0.85)
    result = find_contradictions(story_id=story_id, new_facts=all_facts)

    # If every LLM check failed, "0 contradictions" would be a lie. Fail loudly.
    if result["pairs_checked"] and len(result["errors"]) == result["pairs_checked"]:
        raise HTTPException(
            status_code=502,
            detail=f"All {result['pairs_checked']} LLM contradiction checks failed. "
                   f"First error: {result['errors'][0]}"
        )

    # Session 7 — attach recommendations, using style profile as voice
    # context if the writer has completed the writing prompts for this story
    style_profile = _get_style_profile(db, story_id)

    enriched = []
    for c in result["contradictions"]:
        rec = generate_recommendation(
            sentence_a=c["sentence_a"],
            sentence_b=c["sentence_b"],
            reason=c["reason"],
            style_profile=style_profile
        )
        enriched.append(ContradictionSchema(
            **c,
            fix_suggestion=rec["fix_suggestion"],
            plot_direction=rec["plot_direction"],
            recommendation_error=rec["error"]
        ))

    return ContradictionResponse(
        story_id=story_id,
        facts_checked=len(all_facts),
        pairs_checked=result["pairs_checked"],
        pairs_skipped=result["pairs_skipped"],
        llm_errors=len(result["errors"]),
        contradictions=enriched,
        contradiction_count=len(enriched),
        style_profile_applied=style_profile is not None
    )
