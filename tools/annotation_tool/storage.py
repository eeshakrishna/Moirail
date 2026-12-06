"""
Handles saving/resuming annotation progress, and exporting the final
verified dataset in spaCy-ready format.
"""
import os
import json
from config import PROGRESS_FILE, ANNOTATIONS_DIR, EXPORT_FILE


def load_progress() -> dict:
    """
    Returns the saved progress dict, or a fresh empty one.
    Shape: {"book_filename": str, "snippet_index": int}
    """
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"book_filename": None, "snippet_index": 0}


def save_progress(book_filename: str, snippet_index: int):
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump({"book_filename": book_filename, "snippet_index": snippet_index}, f)


def _annotation_path(book_filename: str) -> str:
    os.makedirs(ANNOTATIONS_DIR, exist_ok=True)
    base = os.path.splitext(book_filename)[0]
    return os.path.join(ANNOTATIONS_DIR, f"{base}_annotations.json")


def load_book_annotations(book_filename: str) -> list:
    """Returns previously verified annotations for a book, or an empty list."""
    path = _annotation_path(book_filename)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_snippet_annotation(book_filename: str, snippet_text: str, verified_labels: list):
    """
    Appends (or overwrites, if this snippet was already saved before) one
    verified snippet's annotations to that book's annotation file.
    verified_labels: list of {"start": int, "end": int, "label": str}
    """
    path = _annotation_path(book_filename)
    existing = load_book_annotations(book_filename)

    # overwrite if this exact snippet text was already saved (re-review case)
    existing = [e for e in existing if e["text"] != snippet_text]
    existing.append({"text": snippet_text, "labels": verified_labels})

    with open(path, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)


def export_full_dataset():
    """
    Combines every book's annotation file in ANNOTATIONS_DIR into one
    spaCy-ready JSON file: a list of {"text": ..., "labels": [...]}.
    """
    combined = []
    if os.path.isdir(ANNOTATIONS_DIR):
        for fname in sorted(os.listdir(ANNOTATIONS_DIR)):
            if fname.endswith("_annotations.json"):
                with open(os.path.join(ANNOTATIONS_DIR, fname), "r", encoding="utf-8") as f:
                    combined.extend(json.load(f))

    with open(EXPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(combined, f, indent=2)

    return len(combined), EXPORT_FILE


def label_counts() -> dict:
    """Quick tally of how many instances of each label exist across all saved annotations so far."""
    counts = {}
    if os.path.isdir(ANNOTATIONS_DIR):
        for fname in sorted(os.listdir(ANNOTATIONS_DIR)):
            if fname.endswith("_annotations.json"):
                with open(os.path.join(ANNOTATIONS_DIR, fname), "r", encoding="utf-8") as f:
                    for entry in json.load(f):
                        for lab in entry["labels"]:
                            counts[lab["label"]] = counts.get(lab["label"], 0) + 1
    return counts