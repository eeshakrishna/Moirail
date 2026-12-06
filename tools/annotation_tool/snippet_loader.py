"""
Loads .txt books from BOOKS_DIR, splits them into snippets of
MIN_SNIPPET_WORDS - MAX_SNIPPET_WORDS, and caches the split so re-running
the app doesn't re-split every time.
"""
import os
import json
import re
from config import BOOKS_DIR, SNIPPETS_CACHE_DIR, MIN_SNIPPET_WORDS, MAX_SNIPPET_WORDS


def list_books():
    """Returns a list of .txt filenames found in BOOKS_DIR."""
    if not os.path.isdir(BOOKS_DIR):
        return []
    return sorted(f for f in os.listdir(BOOKS_DIR) if f.endswith(".txt"))


def _cache_path(book_filename: str) -> str:
    base = os.path.splitext(book_filename)[0]
    return os.path.join(SNIPPETS_CACHE_DIR, f"{base}.json")


def split_into_snippets(text: str) -> list:
    """
    Splits text into paragraph-respecting chunks between
    MIN_SNIPPET_WORDS and MAX_SNIPPET_WORDS. Doesn't split mid-sentence
    where avoidable — builds up snippets paragraph by paragraph.
    """
    # normalize whitespace, split on blank-line paragraph breaks
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    snippets = []
    current_words = []

    for para in paragraphs:
        para_words = para.split()
        current_words.extend(para_words)

        if len(current_words) >= MIN_SNIPPET_WORDS:
            # cut here if we're within range, or force-cut if we've overshot max
            if len(current_words) >= MAX_SNIPPET_WORDS:
                # take exactly up to MAX_SNIPPET_WORDS worth, carry remainder forward
                snippet_words = current_words[:MAX_SNIPPET_WORDS]
                snippets.append(" ".join(snippet_words))
                current_words = current_words[MAX_SNIPPET_WORDS:]
            else:
                snippets.append(" ".join(current_words))
                current_words = []

    # leftover text shorter than MIN_SNIPPET_WORDS — attach to last snippet
    # rather than discarding it or shipping a too-short snippet
    if current_words:
        if snippets:
            snippets[-1] = snippets[-1] + " " + " ".join(current_words)
        else:
            snippets.append(" ".join(current_words))

    return snippets


def load_snippets_for_book(book_filename: str) -> list:
    """
    Returns cached snippets for a book if they exist, otherwise splits
    the book and caches the result.
    """
    os.makedirs(SNIPPETS_CACHE_DIR, exist_ok=True)
    cache_path = _cache_path(book_filename)

    if os.path.exists(cache_path):
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)

    book_path = os.path.join(BOOKS_DIR, book_filename)
    with open(book_path, "r", encoding="utf-8", errors="ignore") as f:
        raw_text = f.read()

    snippets = split_into_snippets(raw_text)

    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(snippets, f, indent=2)

    return snippets