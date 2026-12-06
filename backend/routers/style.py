from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models import orm
from models.schemas import StyleProfileSubmit, StyleProfileResponse, PromptsResponse
from services.style_profiler import get_prompts, analyze_style
from services.llm import LLMError
import json

router = APIRouter()


@router.get("/style/prompts", response_model=PromptsResponse)
def get_writing_prompts():
    """Returns the 3 writing prompts for the frontend's first-login flow."""
    return PromptsResponse(prompts=list(get_prompts().values()))


@router.post("/style/{story_id}", response_model=StyleProfileResponse)
def submit_style_responses(
    story_id: int,
    payload: StyleProfileSubmit,
    db: Session = Depends(get_db)
):
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    try:
        profile_json = analyze_style(
            continuation=payload.continuation,
            climax=payload.climax_resolution,
            character_voice=payload.character_voice
        )
    except LLMError as e:
        raise HTTPException(status_code=502, detail=f"Style analysis failed: {e}")

    existing = db.query(orm.StyleProfile).filter(
        orm.StyleProfile.story_id == story_id
    ).first()

    if existing:
        # re-submitting overwrites — one profile per story
        existing.continuation_response = payload.continuation
        existing.climax_response = payload.climax_resolution
        existing.character_voice_response = payload.character_voice
        existing.style_profile_json = json.dumps(profile_json)
        db.commit()
        db.refresh(existing)
        record = existing
    else:
        record = orm.StyleProfile(
            story_id=story_id,
            continuation_response=payload.continuation,
            climax_response=payload.climax_resolution,
            character_voice_response=payload.character_voice,
            style_profile_json=json.dumps(profile_json)
        )
        db.add(record)
        db.commit()
        db.refresh(record)

    return StyleProfileResponse(
        story_id=story_id,
        style_profile=profile_json
    )


@router.get("/style/{story_id}", response_model=StyleProfileResponse)
def get_style_profile(story_id: int, db: Session = Depends(get_db)):
    story = db.query(orm.Story).filter(orm.Story.id == story_id).first()
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    record = db.query(orm.StyleProfile).filter(
        orm.StyleProfile.story_id == story_id
    ).first()

    if not record:
        raise HTTPException(
            status_code=404,
            detail="No style profile yet for this story. POST to /style/{story_id} first."
        )

    return StyleProfileResponse(
        story_id=story_id,
        style_profile=json.loads(record.style_profile_json)
    )