"""
Builds the training splits for Moirail's fantasy NER (Session 8) from the
cleaned annotations (tools/annotation_tool/dataset/cleaned.json).

Moirail reads *other people's* novels, full of names it has never seen, so
the honest test is on a book the model wasn't trained on. Three folds hold
one book out each:

    data/heldout_<book>/train.spacy   85% of the other two books
    data/heldout_<book>/dev.spacy     15% of the other two (early stopping)
    data/heldout_<book>/test.spacy    the held-out book, never seen in training

and one split for the model that ships, trained on all three books:

    data/all/train.spacy, data/all/dev.spacy   85/15 of every book

Run from the repo root:  python tools/ner_training/prepare.py
"""
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import spacy
from spacy.tokens import DocBin

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "annotation_tool" / "dataset" / "cleaned.json"
OUT = ROOT / "data"
SEED = 13
DEV_SHARE = 0.15


def load_docs(nlp):
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    by_book = defaultdict(list)
    dropped = 0
    for item in data:
        doc = nlp.make_doc(item["text"])
        spans = []
        for lab in item["labels"]:
            span = doc.char_span(lab["start"], lab["end"], label=lab["label"])
            if span is None:
                dropped += 1
                continue
            spans.append(span)
        doc.ents = spacy.util.filter_spans(spans)
        by_book[item["book"]].append(doc)
    return by_book, dropped


def split(docs, rng):
    docs = docs[:]
    rng.shuffle(docs)
    n_dev = max(1, round(len(docs) * DEV_SHARE))
    return docs[n_dev:], docs[:n_dev]


def save(path: Path, docs):
    path.parent.mkdir(parents=True, exist_ok=True)
    DocBin(docs=docs, store_user_data=False).to_disk(path)


def counts(docs):
    c = Counter(e.label_ for d in docs for e in d.ents)
    return {"docs": len(docs), **dict(sorted(c.items()))}


def main():
    nlp = spacy.blank("en")   # same tokenizer as en_core_web_trf
    by_book, dropped = load_docs(nlp)
    rng = random.Random(SEED)
    parts = {book: split(docs, rng) for book, docs in sorted(by_book.items())}
    summary = {"dropped_misaligned_spans": dropped, "splits": {}}

    for held in parts:
        train = [d for b, (tr, _) in parts.items() if b != held for d in tr]
        dev = [d for b, (_, dv) in parts.items() if b != held for d in dv]
        test = by_book[held]
        name = f"heldout_{held}"
        save(OUT / name / "train.spacy", train)
        save(OUT / name / "dev.spacy", dev)
        save(OUT / name / "test.spacy", test)
        summary["splits"][name] = {"train": counts(train), "dev": counts(dev), "test": counts(test)}

    train = [d for tr, _ in parts.values() for d in tr]
    dev = [d for _, dv in parts.values() for d in dv]
    save(OUT / "all" / "train.spacy", train)
    save(OUT / "all" / "dev.spacy", dev)
    summary["splits"]["all"] = {"train": counts(train), "dev": counts(dev)}

    (OUT / "splits.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
