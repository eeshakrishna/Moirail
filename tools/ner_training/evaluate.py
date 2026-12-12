"""
Scores the fantasy NER on books it never saw, against the stock model.

For each held-out fold it compares, on that book's gold annotations
(exact span and label match):

  base     en_core_web_trf as Moirail used it before, its labels mapped
           onto ours (LOC/FAC count as GPE, ORG/NORP as FACTION)
  custom   the trained head alone
  merged      custom entities, plus base entities that don't overlap them
              (the custom head decides wherever it fires)
  base_first  base entities, plus custom TITLE/CREATURE/ARTIFACT entities
              that don't overlap them (the stock model keeps PERSON and
              places; the head only adds labels the stock model lacks)
  finetuned   en_core_web_trf's own NER, fine-tuned on the other two books
              (finetune.py), its labels mapped the same way as base

Writes results.json and prints the tables. Base predictions are cached in
data/base_predictions.json.

Run from the repo root:  python tools/ner_training/evaluate.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

import spacy
from spacy.tokens import DocBin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import load_cache, text_key  # noqa: E402
from train import CACHED_TOK2VEC, ner_config  # noqa: E402  (registers the cached layer)

ROOT = Path(__file__).resolve().parent
LABELS = ["PERSON", "GPE", "FACTION", "CREATURE", "TITLE", "ARTIFACT"]
BASE_MAP = {"PERSON": "PERSON", "GPE": "GPE", "LOC": "GPE", "FAC": "GPE", "ORG": "FACTION", "NORP": "FACTION"}
FOLDS = sorted(p.name for p in (ROOT / "data").glob("heldout_*"))
BASE_CACHE = ROOT / "data" / "base_predictions.json"


def spans(doc):
    return [(e.start_char, e.end_char, e.label_) for e in doc.ents]


def base_predictions(texts):
    cache = json.loads(BASE_CACHE.read_text(encoding="utf-8")) if BASE_CACHE.exists() else {}
    missing = [t for t in texts if text_key(t) not in cache]
    if missing:
        nlp = spacy.load("en_core_web_trf")
        for text, doc in zip(missing, nlp.pipe(missing, batch_size=8)):
            cache[text_key(text)] = spans(doc)
        BASE_CACHE.write_text(json.dumps(cache), encoding="utf-8")
    return {t: [tuple(s) for s in cache[text_key(t)]] for t in texts}


def load_custom(split):
    nlp = spacy.blank("en")
    ner = nlp.add_pipe("ner", config=ner_config(CACHED_TOK2VEC))
    ner.from_disk(ROOT / "models" / split / "ner")
    return nlp


def custom_predictions(split, docs, feats):
    nlp = load_custom(split)
    out = {}
    for gold in docs:
        doc = nlp.make_doc(gold.text)
        doc._.trf_feats = feats[text_key(gold.text)]
        out[gold.text] = spans(nlp.get_pipe("ner")(doc))
    return out


def finetuned_predictions(split, docs, feats):
    from finetune import load_finetuned, to_scheme, with_feats  # finetune imports this module
    nlp, ner = load_finetuned(split)
    return {d.text: to_scheme(spans(ner(with_feats(nlp, d.text, feats)))) for d in docs}


def map_base(pred):
    return [(s, e, BASE_MAP[l]) for s, e, l in pred if l in BASE_MAP]


def merge(custom, base):
    """Custom spans, plus mapped base spans that overlap none of them."""
    kept = list(custom)
    for s, e, l in base:
        if all(e <= cs or s >= ce for cs, ce, _ in custom):
            kept.append((s, e, l))
    return kept


# labels the stock model has no notion of: the only ones the head adds in base_first
NEW_LABELS = {"TITLE", "CREATURE", "ARTIFACT"}


def base_first(custom, base):
    """Mapped base spans, plus custom spans of the new labels that overlap none of them."""
    kept = list(base)
    for s, e, l in custom:
        if l in NEW_LABELS and all(e <= bs or s >= be for bs, be, _ in base):
            kept.append((s, e, l))
    return kept


def score(gold_by_text, pred_by_text):
    tp, fp, fn = Counter(), Counter(), Counter()
    for text, gold in gold_by_text.items():
        g, p = set(gold), set(pred_by_text[text])
        for _, _, l in g & p:
            tp[l] += 1
        for _, _, l in p - g:
            fp[l] += 1
        for _, _, l in g - p:
            fn[l] += 1
    return tp, fp, fn


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"p": round(p, 3), "r": round(r, 3), "f": round(f, 3), "support": tp + fn}


def summarise(tp, fp, fn):
    out = {l: prf(tp[l], fp[l], fn[l]) for l in LABELS}
    out["ALL"] = prf(sum(tp.values()), sum(fp.values()), sum(fn.values()))
    return out


def table(title, results):
    systems = list(results)
    lines = [f"\n{title}", f"{'label':10}" + "".join(f"{s:>22}" for s in systems)]
    for l in LABELS + ["ALL"]:
        row = f"{l:10}"
        for s in systems:
            r = results[s][l]
            row += f"   P {r['p']:.2f} R {r['r']:.2f} F {r['f']:.2f}"
        row += f"   (n={results[systems[0]][l]['support']})"
        lines.append(row)
    return "\n".join(lines)


def main():
    feats = load_cache()
    nlp = spacy.blank("en")
    systems = ("base", "custom", "merged", "base_first", "finetuned")
    totals = {s: (Counter(), Counter(), Counter()) for s in systems}
    report = {"folds": {}, "note": "exact span + label match on a book held out of training"}
    for fold in FOLDS:
        docs = list(DocBin().from_disk(ROOT / "data" / fold / "test.spacy").get_docs(nlp.vocab))
        gold = {d.text: spans(d) for d in docs}
        base = {t: map_base(p) for t, p in base_predictions(list(gold)).items()}
        custom = custom_predictions(fold, docs, feats)
        merged = {t: merge(custom[t], base[t]) for t in gold}
        first = {t: base_first(custom[t], base[t]) for t in gold}
        tuned = finetuned_predictions(fold, docs, feats)
        fold_res = {}
        for name, pred in (("base", base), ("custom", custom), ("merged", merged), ("base_first", first),
                           ("finetuned", tuned)):
            counts = score(gold, pred)
            for acc, c in zip(totals[name], counts):
                acc.update(c)
            fold_res[name] = summarise(*counts)
        report["folds"][fold] = fold_res
        print(table(f"held out: {fold.removeprefix('heldout_')}  ({len(docs)} snippets)", fold_res))
    report["all_folds"] = {name: summarise(*c) for name, c in totals.items()}
    print(table("all three held-out books, pooled", report["all_folds"]))
    (ROOT / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
