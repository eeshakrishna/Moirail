"""
Bulk-accepts ALL LLM suggestions for a book with zero human review.

WARNING: this defeats the point of the human-in-the-loop design in this
project's spec ("never trust the LLM blindly"). Any hallucinated entity
or wrong label the LLM produces goes straight into your training set
unchecked. Only use this if you've accepted that tradeoff for speed —
consider spot-checking a sample of the output afterward before you
actually fine-tune on it.

Usage:
    python auto_annotate.py <book_filename.txt>
"""
import sys
import snippet_loader
import llm_suggestor
import storage


def auto_annotate_book(book_filename: str):
    snippets = snippet_loader.load_snippets_for_book(book_filename)
    print(f"Auto-annotating {len(snippets)} snippets from {book_filename} — NO REVIEW.")

    for i, snippet in enumerate(snippets):
        suggestions = llm_suggestor.suggest_entities(snippet)

        # skip anything flagged as an error, and anything hallucinated
        # (no real occurrence in the text) — even in auto mode, don't
        # write in obviously-fake spans
        labels = []
        for s in suggestions:
            if s.get("is_error"):
                print(f"  [{i+1}/{len(snippets)}] LLM error, skipping snippet: {s.get('error')}")
                continue
            if not s["occurrences"]:
                continue
            start, end = s["occurrences"][0]  # auto mode: always take the first occurrence
            labels.append({"start": start, "end": end, "label": s["label"]})

        storage.save_snippet_annotation(book_filename, snippet, labels)
        storage.save_progress(book_filename, min(i + 1, len(snippets) - 1))
        print(f"  [{i+1}/{len(snippets)}] saved {len(labels)} entities")

    print("Done. Run `streamlit run app.py` if you want to spot-check any snippets afterward.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python auto_annotate.py <book_filename.txt>")
        sys.exit(1)
    auto_annotate_book(sys.argv[1])