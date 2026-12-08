"""
Scores the contradiction pipeline against stories with known, planted
contradictions. Runs the real pipeline in-process (NER -> relationships and
statements -> ChromaDB -> 3-stage detection) on each fixture in a throwaway
collection, then reports per-story hits, misses and false positives, plus
overall precision and recall.

Usage (from backend/):
    python scripts/eval_contradictions.py                  # default models
    python scripts/eval_contradictions.py --model openai/gpt-oss-120b --runs 3
"""
import argparse
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)
FIXTURES = os.path.join(BACKEND_DIR, "tests", "fixtures")

# Each planted contradiction is a pair of distinctive substrings, one from
# each sentence. Every other flagged pair counts as a false positive.
ANSWER_KEY = {
    "contra_GOT.txt": [
        ("visited King's Landing", "never left the Wall"),
        ("terrified of water", "swam across"),
    ],
    "contra_ember.txt": [
        ("never set foot outside", "led a raid"),
        ("allergic to moonpetal", "crown of fresh moonpetal"),
        ("died in the winter siege", "greeted the new recruits"),
    ],
    "GOT.txt": [],
}

EVAL_STORY_ID_BASE = 900000
CONFIDENCE_THRESHOLD = 0.85  # same as the store's default  # collection ids that can't clash with real stories


def matches(expected, a: str, b: str) -> bool:
    x, y = expected
    return (x in a and y in b) or (x in b and y in a)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="classifier model (sets GROQ_CLASSIFIER_MODEL)")
    parser.add_argument("--runs", type=int, default=1, help="repeat each story to measure stability")
    args = parser.parse_args()
    if args.model:
        os.environ["GROQ_CLASSIFIER_MODEL"] = args.model

    # imported after the env var is set: CLASSIFIER_MODEL is read at import
    from services.nlp import analyze
    from services.graph_builder import extract_relationships, extract_statements
    from services.vector_store import embed_chapter_facts, delete_story_facts
    from services.contradiction import CLASSIFIER_MODEL, check_pairs, find_candidates
    from services.llm import MODEL

    print(f"classifier model: {CLASSIFIER_MODEL or MODEL}\n")
    tp = fp = fn = errors = 0

    for i, (fname, expected) in enumerate(ANSWER_KEY.items()):
        story_id = EVAL_STORY_ID_BASE + i
        with open(os.path.join(FIXTURES, fname), encoding="utf-8") as f:
            text = f.read()

        entities, sentences = analyze(text)
        rels = extract_relationships(text, entities, sentences)
        stmts = extract_statements(entities, sentences, rels)
        delete_story_facts(story_id)
        n_facts = embed_chapter_facts(story_id, chapter_id=story_id, chapter_number=1,
                                      relationships=rels, statements=stmts)

        try:
            for run in range(args.runs):
                # every candidate, no budget cap: this measures detection quality
                candidates = find_candidates(story_id)
                checks = check_pairs(candidates)
                result = {
                    "pairs_checked": len(checks),
                    "pairs_skipped": 0,
                    "errors": [c["error"] for c in checks if c["error"]],
                }
                found = [
                    (c["pair"]["sentence_a"], c["pair"]["sentence_b"]) for c in checks
                    if c["result"] and c["result"]["is_contradiction"]
                    and c["result"]["confidence"] >= CONFIDENCE_THRESHOLD
                ]

                hits = [e for e in expected if any(matches(e, a, b) for a, b in found)]
                false_pos = [(a, b) for a, b in found if not any(matches(e, a, b) for e in expected)]
                misses = [e for e in expected if e not in hits]
                tp += len(hits); fp += len(false_pos); fn += len(misses)
                errors += len(result["errors"])

                print(f"{fname} run {run + 1}: {len(hits)}/{len(expected)} caught, "
                      f"{len(false_pos)} false positive(s), {n_facts} facts, "
                      f"{result['pairs_checked']} LLM checks, {len(result['errors'])} errors")
                for e in misses:
                    print(f"   MISSED  {e[0]!r} <> {e[1]!r}")
                for a, b in false_pos:
                    print(f"   FALSE+  {a!r} <> {b!r}")
        finally:
            delete_story_facts(story_id)

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    print(f"\nprecision {precision:.2f}  recall {recall:.2f}  (TP {tp}, FP {fp}, FN {fn}, LLM errors {errors})")


if __name__ == "__main__":
    main()
