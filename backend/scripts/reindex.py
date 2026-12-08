"""
Re-runs the NLP pipeline over stored chapters and rebuilds each story's
ChromaDB collection from scratch.

Run it:
  - after `alembic upgrade head` to the chapters migration, so stored facts
    carry chapter metadata
  - after swapping in a new NER model (e.g. the Session 8 fine-tuned one),
    so entities, graph and facts reflect it

Contradiction verdicts are kept: the sentences are unchanged.

Usage (from backend/):
    python scripts/reindex.py              # every story
    python scripts/reindex.py --story 12   # one story
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--story", type=int, help="only this story id")
    args = parser.parse_args()

    from models import orm
    from models.database import SessionLocal
    from services.ingest import reindex_chapter
    from services.vector_store import delete_story_facts

    db = SessionLocal()
    try:
        query = db.query(orm.Story).order_by(orm.Story.id)
        if args.story:
            query = query.filter(orm.Story.id == args.story)
        stories = query.all()
        if not stories:
            print("No stories found.")
        for story in stories:
            delete_story_facts(story.id)  # also clears facts stored before chapters existed
            for chapter in story.chapters:
                entities, facts = reindex_chapter(db, chapter)
                print(f"story {story.id} ({story.title!r}) chapter {chapter.number}: "
                      f"{len(entities)} entities, {facts} facts")
    finally:
        db.close()


if __name__ == "__main__":
    main()
