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
    done = {e["text"] for e in storage.load_book_annotations(book_filename) if e["labels"]}
    print(f"Auto-annotating {len(snippets)} snippets from {book_filename} — NO REVIEW. "
          f"Skipping {len(done)} already annotated.")

    failed = 0
    for i, snippet in enumerate(snippets):
        if snippet in done:
            continue
        suggestions = llm_suggestor.suggest_entities(snippet)

        # A failed LLM call must NOT be saved: an empty label list reads as
        # "this snippet has no entities" and teaches the model that real
        # names aren't entities. Skip it so a re-run can retry it.
        errors = [s for s in suggestions if s.get("is_error")]
        if errors:
            failed += 1
            print(f"  [{i+1}/{len(snippets)}] LLM error, NOT saved (re-run to retry): {errors[0].get('error')}")
            continue

        # label every occurrence, not just the first: an unlabelled repeat
        # mention is a training example saying "this is not an entity".
        # Hallucinated suggestions (no occurrences) are skipped.
        labels = [
            {"start": start, "end": end, "label": s["label"]}
            for s in suggestions
            for start, end in s["occurrences"]
        ]
        labels = llm_suggestor.drop_overlapping(labels)

        storage.save_snippet_annotation(book_filename, snippet, labels)
        storage.save_progress(book_filename, min(i + 1, len(snippets) - 1))
        print(f"  [{i+1}/{len(snippets)}] saved {len(labels)} entities")

    if failed:
        print(f"{failed} snippet(s) failed and were not saved. Re-run to retry them.")
    print("Done. Run `streamlit run app.py` if you want to spot-check any snippets afterward.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python auto_annotate.py <book_filename.txt>")
        sys.exit(1)
    auto_annotate_book(sys.argv[1])