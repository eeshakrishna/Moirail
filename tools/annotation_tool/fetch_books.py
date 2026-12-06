"""
Fetches public-domain books from Project Gutenberg and saves them as
clean .txt files into books/, ready for the annotation tool.

Uses gutenbergpy, which downloads via a Gutenberg mirror and strips the
boilerplate license header/footer automatically.

Usage:
    pip install gutenbergpy
    python fetch_books.py

Edit CURATED_BOOKS below to add/remove titles. Find more IDs by searching
https://www.gutenberg.org/ebooks/ and taking the number from the URL.
"""
import os
import gutenbergpy.textget
from config import BOOKS_DIR

# A starting spread across genres discussed for NER training data:
# political/faction-heavy fantasy, creature-heavy epic, an explicit
# world-rule-heavy fantasy, and a sci-fi stress test.
CURATED_BOOKS = {
    1251:  "le_morte_darthur_vol1.txt",       # Malory - factions, titles, artifacts (Round Table, Excalibur)
    1252:  "le_morte_darthur_vol2.txt",       # Malory - continued
    981:   "beowulf_gummere.txt",             # Beowulf - creatures (Grendel), artifacts, titles
    61077: "king_of_elflands_daughter.txt",   # Dunsany - explicit world rules, magic-system prose
    8748:  "a_princess_of_mars.txt",          # Burroughs - sci-fi genre stress test
}


def fetch_book(gutenberg_id: int, output_filename: str):
    os.makedirs(BOOKS_DIR, exist_ok=True)
    output_path = os.path.join(BOOKS_DIR, output_filename)

    if os.path.exists(output_path):
        print(f"  [skip] {output_filename} already exists")
        return

    print(f"  [fetching] id={gutenberg_id} -> {output_filename}")
    try:
        raw = gutenbergpy.textget.get_text_by_id(gutenberg_id)
        clean = gutenbergpy.textget.strip_headers(raw)
        text = clean.decode("utf-8", errors="ignore")

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(text)

        word_count = len(text.split())
        print(f"    saved, ~{word_count} words")

    except Exception as e:
        print(f"    FAILED: {e}")


if __name__ == "__main__":
    print(f"Fetching {len(CURATED_BOOKS)} books into {BOOKS_DIR}/ ...")
    for gid, fname in CURATED_BOOKS.items():
        fetch_book(gid, fname)
    print("Done. Run `streamlit run app.py` to start annotating.")