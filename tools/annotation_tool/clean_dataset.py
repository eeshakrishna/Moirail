"""
Cleans the raw annotations into a spaCy-ready NER dataset.

Reads annotations/*_annotations.json (never modified) and writes dataset/:
    train.spacy, dev.spacy   DocBin files for `python -m spacy train`
    cleaned.json             the cleaned snippets, same {"text", "labels"} shape
    world_rules.json         WORLD_RULE spans, kept for a future classifier
    report.json              what each step changed

Steps, in order (see the 2026-12 dataset audit for why):
  1. Drop snippets with zero labels. Most are LLM failures that
     auto_annotate.py saved as empty, not truly entity-free text.
  2. Pull WORLD_RULE out of NER. The spans are 5–41-word clauses, which a
     token-level NER model can't learn from 25 examples.
  3. Split PERSON spans that start with a title ("King Ban", "Sir Kay")
     into TITLE + PERSON, as the labelling guideline says.
  4. Drop lowercase TITLE spans ("king", "knight") unless a name follows.
     The guideline is formal titles only; these are ordinary nouns.
  5. Make labels consistent: each string gets one label, by majority vote.
     A string split between GPE and FACTION ("Danes", "Geats") becomes
     FACTION, because the guideline puts tribes and peoples there.
  6. Fill in missing labels: every whole-word mention of a known entity
     string gets labelled. Strings are known if labelled consistently
     across the corpus (capitalised ones) or within the same snippet
     (lowercase creatures etc.). The tools only ever labelled the first
     mention of a name, so "Launcelot" was labelled 1% of the time.
  7. Resolve overlaps (longest span wins) and drop spans that don't line up
     with spaCy token boundaries.
  8. Split 80/20 into train/dev per book, with a fixed seed.

Usage:  python clean_dataset.py
"""
import json
import os
import random
import re
from collections import Counter, defaultdict

import spacy
from spacy.tokens import DocBin

from config import ANNOTATIONS_DIR, BASE_DIR

OUT_DIR = os.path.join(BASE_DIR, "dataset")
SEED = 13
DEV_FRACTION = 0.2

NER_LABELS = {"PERSON", "GPE", "CREATURE", "FACTION", "TITLE", "ARTIFACT"}
TITLE_WORDS = {"King", "Queen", "Sir", "Lord", "Lady", "Duke", "Earl", "Prince",
               "Princess", "Dame", "Bishop", "Archbishop", "Captain", "Master"}
PROPAGATE_TITLES = TITLE_WORDS - {"Lord", "Master", "Lady", "Captain"}

# a string must be labelled at least this many times, with at least this
# share of one label, before it gets filled in across the whole corpus
CORPUS_MIN_COUNT = 2
CORPUS_MIN_AGREEMENT = 0.8
MIN_PROPAGATE_LEN = 3


def load_raw():
    snippets = []
    for fname in sorted(os.listdir(ANNOTATIONS_DIR)):
        if not fname.endswith("_annotations.json"):
            continue
        book = fname[: -len("_annotations.json")]
        with open(os.path.join(ANNOTATIONS_DIR, fname), encoding="utf-8") as f:
            for entry in json.load(f):
                spans = [(l["start"], l["end"], l["label"]) for l in entry["labels"]]
                snippets.append({"book": book, "text": entry["text"], "spans": spans})
    return snippets


def split_titled_person(text, spans):
    out, n = [], 0
    for s, e, label in spans:
        if label == "PERSON":
            first, _, rest = text[s:e].partition(" ")
            if first in TITLE_WORDS and rest[:1].isupper():
                out.append((s, s + len(first), "TITLE"))
                out.append((s + len(first) + 1, e, "PERSON"))
                n += 1
                continue
        out.append((s, e, label))
    return out, n


def is_generic_title(text, s, e):
    return text[s:e][:1].islower() and not re.match(r"\s+[A-Z]", text[e:e + 3])


def majority_labels(snippets):
    votes = defaultdict(Counter)
    for sn in snippets:
        for s, e, label in sn["spans"]:
            votes[sn["text"][s:e]][label] += 1
    resolved = {}
    for string, counts in votes.items():
        if len(counts) > 1 and set(counts) <= {"GPE", "FACTION"}:
            resolved[string] = "FACTION"
        else:
            resolved[string] = counts.most_common(1)[0][0]
    return votes, resolved


def propagates_corpus_wide(string, counts, label):
    """Is this string safe to label at every mention across the corpus?"""
    if not string[:1].isupper() or len(string) < MIN_PROPAGATE_LEN:
        return False
    if label == "TITLE":
        # capitalised formal titles only. Not "Lord" or "Master": in Beowulf
        # "the Lord" usually means God, not a title
        return string in PROPAGATE_TITLES
    total = sum(counts.values())
    return total >= CORPUS_MIN_COUNT and max(counts.values()) / total >= CORPUS_MIN_AGREEMENT


def whole_word_matches(text, string):
    pattern = r"(?<![\w-])" + re.escape(string) + r"(?![\w-])"
    return [(m.start(), m.end()) for m in re.finditer(pattern, text)]


def resolve_overlaps(spans):
    """Longest span wins; ties keep the earlier span."""
    kept = []
    for s, e, label in sorted(spans, key=lambda x: (-(x[1] - x[0]), x[0])):
        if all(e <= ks or s >= ke for ks, ke, _ in kept):
            kept.append((s, e, label))
    return sorted(kept)


def main():
    nlp = spacy.blank("en")
    report = Counter()
    raw = load_raw()
    report["snippets_raw"] = len(raw)
    report["spans_raw"] = sum(len(sn["spans"]) for sn in raw)

    # 1. drop zero-label snippets
    snippets = [sn for sn in raw if sn["spans"]]
    report["dropped_empty_snippets"] = len(raw) - len(snippets)

    # 2. world rules out
    world_rules = []
    for sn in snippets:
        for s, e, label in sn["spans"]:
            if label == "WORLD_RULE":
                world_rules.append({"book": sn["book"], "text": sn["text"][s:e], "context": sn["text"]})
        sn["spans"] = [x for x in sn["spans"] if x[2] in NER_LABELS]
    report["world_rule_spans_moved"] = len(world_rules)

    # 3 + 4. title fixes
    for sn in snippets:
        sn["spans"], n = split_titled_person(sn["text"], sn["spans"])
        report["titled_person_split"] += n
        before = len(sn["spans"])
        sn["spans"] = [x for x in sn["spans"]
                       if not (x[2] == "TITLE" and is_generic_title(sn["text"], x[0], x[1]))]
        report["generic_titles_dropped"] += before - len(sn["spans"])

    # 5. one label per string
    votes, resolved = majority_labels(snippets)
    for sn in snippets:
        new = []
        for s, e, label in sn["spans"]:
            target = resolved[sn["text"][s:e]]
            report["relabelled_for_consistency"] += target != label
            new.append((s, e, target))
        sn["spans"] = new

    # 6. fill in missed mentions
    corpus_strings = {
        string: resolved[string]
        for string, counts in votes.items()
        if propagates_corpus_wide(string, counts, resolved[string])
    }
    for sn in snippets:
        text = sn["text"]
        local = {text[s:e]: label for s, e, label in sn["spans"]
                 if text[s:e][:1].islower() and label != "TITLE"}
        candidates = list(sn["spans"])
        for string, label in list(corpus_strings.items()) + list(local.items()):
            if string not in text:
                continue
            for s, e in whole_word_matches(text, string):
                candidates.append((s, e, label))
        before = len(set(sn["spans"]))
        # 7a. overlaps (existing spans compete equally; longest wins)
        sn["spans"] = resolve_overlaps(set(candidates))
        report["spans_added_by_propagation"] += max(0, len(sn["spans"]) - before)

    # 7b. token alignment
    docs = []
    for sn in snippets:
        doc = nlp.make_doc(sn["text"])
        ents = []
        for s, e, label in sn["spans"]:
            span = doc.char_span(s, e, label=label, alignment_mode="strict")
            if span is None:
                span = doc.char_span(s, e, label=label, alignment_mode="contract")
                report["spans_contracted_to_tokens"] += span is not None
            if span is None or not span.text.strip():
                report["spans_dropped_misaligned"] += 1
                continue
            ents.append(span)
        doc.ents = spacy.util.filter_spans(ents)
        sn["spans"] = [(x.start_char, x.end_char, x.label_) for x in doc.ents]
        docs.append((sn["book"], doc))

    # 8. split per book
    rng = random.Random(SEED)
    train, dev = DocBin(store_user_data=False), DocBin(store_user_data=False)
    by_book = defaultdict(list)
    for i, (book, doc) in enumerate(docs):
        by_book[book].append(i)
    dev_ids = set()
    for book, ids in sorted(by_book.items()):
        ids = ids[:]
        rng.shuffle(ids)
        dev_ids.update(ids[: max(1, round(len(ids) * DEV_FRACTION))])
    split_counts = defaultdict(Counter)
    for i, (book, doc) in enumerate(docs):
        part = "dev" if i in dev_ids else "train"
        (dev if part == "dev" else train).add(doc)
        split_counts[part]["snippets"] += 1
        for ent in doc.ents:
            split_counts[part][ent.label_] += 1

    os.makedirs(OUT_DIR, exist_ok=True)
    train.to_disk(os.path.join(OUT_DIR, "train.spacy"))
    dev.to_disk(os.path.join(OUT_DIR, "dev.spacy"))
    with open(os.path.join(OUT_DIR, "cleaned.json"), "w", encoding="utf-8") as f:
        json.dump([{"book": sn["book"], "text": sn["text"],
                    "labels": [{"start": s, "end": e, "label": l} for s, e, l in sn["spans"]]}
                   for sn in snippets], f, indent=1, ensure_ascii=False)
    with open(os.path.join(OUT_DIR, "world_rules.json"), "w", encoding="utf-8") as f:
        json.dump(world_rules, f, indent=1, ensure_ascii=False)

    report["snippets_final"] = len(docs)
    report["spans_final"] = sum(len(d.ents) for _, d in docs)
    full = {"steps": dict(report), "splits": {k: dict(v) for k, v in split_counts.items()},
            "corpus_strings_propagated": len(corpus_strings)}
    with open(os.path.join(OUT_DIR, "report.json"), "w", encoding="utf-8") as f:
        json.dump(full, f, indent=2)
    print(json.dumps(full, indent=2))


if __name__ == "__main__":
    main()
