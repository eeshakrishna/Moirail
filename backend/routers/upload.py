from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from models import orm
from models.database import get_db
from models.schemas import UploadResponse
from routers.common import read_upload_text
from services.ingest import create_chapter
from services.jobs import create_job, job_out, run_chapter_job

router = APIRouter()


@router.post("/upload", response_model=UploadResponse, status_code=202)
async def upload_story(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    scan: bool = Query(True, description="Check for contradictions after indexing"),
    db: Session = Depends(get_db),
):
    """
    One-step upload: creates a story titled after the file, with the file as
    chapter 1, and returns at once with the job that processes it (poll
    GET /jobs/{id}). To add more chapters use POST /stories/{id}/chapters.
    """
    text = await read_upload_text(file)

    story = orm.Story(title=file.filename or "Untitled")
    db.add(story)
    db.flush()
    chapter = create_chapter(db, story, text, number=1, filename=file.filename)
    job = create_job(db, story.id, "chapter", chapter)
    background.add_task(run_chapter_job, job.id, scan)

    return UploadResponse(
        id=story.id,
        chapter_id=chapter.id,
        filename=file.filename,
        word_count=chapter.word_count,
        job=job_out(job),
        message=f"Stored story #{story.id}; processing it as job {job.id}",
    )
