"""
Exports the fine-tuned "all" model as the entity recognizer Moirail loads.

Training used cached transformer features (features.py). Moirail instead
runs the recognizer on the live transformer, through spaCy's listener. Both
feed it the same numbers, so the fine-tuned weights carry over unchanged.
This script takes en_core_web_trf's own NER, adds the four new labels,
copies the fine-tuned weights in, and refuses to export unless the result
predicts the same entities as the cached-feature model on the dev documents
(at least 99% of documents identical; see MIN_IDENTICAL in finetune.py).

Writes backend/ner/ner_finetuned/ (about 1 MB), plus the evaluation results.

Run from the repo root:  python tools/ner_training/export.py
"""
import shutil
import sys
from pathlib import Path

import spacy
from spacy.tokens import DocBin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import spans  # noqa: E402
from features import load_cache  # noqa: E402
from finetune import MIN_IDENTICAL, NEW_LABELS, copy_weights, load_finetuned, moves, with_feats  # noqa: E402

ROOT = Path(__file__).resolve().parent
BACKEND_NER = ROOT.parents[1] / "backend" / "ner"
TARGET = BACKEND_NER / "ner_finetuned"


def main():
    trained_nlp, trained = load_finetuned("all")

    nlp = spacy.load("en_core_web_trf")
    ner = nlp.get_pipe("ner")
    for label in NEW_LABELS:
        ner.add_label(label)
    assert moves(ner) == moves(trained), "label order differs from the fine-tuned model"
    copy_weights(trained.model, ner.model)
    # spaCy masks labels added with add_label until training sees them
    # ("unseen_classes"). Training saw them all; the copy must know that too.
    ner.model.attrs["unseen_classes"] = set(trained.model.attrs.get("unseen_classes", set()))

    # check: live listener version == cached-feature version, entity for entity
    cache = load_cache()
    dev = list(DocBin().from_disk(ROOT / "data" / "all" / "dev.spacy").get_docs(nlp.vocab))
    mismatches = 0
    with nlp.select_pipes(enable=["transformer", "ner"]):
        for d, live in zip(dev, nlp.pipe([d.text for d in dev], batch_size=8)):
            cached = spans(trained(with_feats(trained_nlp, d.text, cache)))
            if cached != spans(live):
                mismatches += 1
                print("  differs:", [(d.text[s:e], l) for s, e, l in set(cached) ^ set(spans(live))])
    print(f"listener vs cached predictions: {len(dev) - mismatches}/{len(dev)} documents identical")
    if mismatches > (1 - MIN_IDENTICAL) * len(dev):
        sys.exit("export aborted: the live recognizer doesn't reproduce the fine-tuned one")

    if TARGET.exists():
        shutil.rmtree(TARGET)
    old_head = BACKEND_NER / "fantasy_ner"   # the earlier from-scratch head, now replaced
    if old_head.exists():
        shutil.rmtree(old_head)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    ner.to_disk(TARGET)
    if (ROOT / "results.json").exists():
        shutil.copy(ROOT / "results.json", BACKEND_NER / "results.json")
    shutil.copy(ROOT / "models" / "finetune_all" / "training.json", BACKEND_NER / "training.json")
    print(f"exported to {TARGET}")


if __name__ == "__main__":
    main()
