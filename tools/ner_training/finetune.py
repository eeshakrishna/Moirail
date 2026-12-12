"""
Fine-tunes en_core_web_trf's own entity recognizer on the fantasy data.

    python -u tools/ner_training/finetune.py heldout_beowulf_gummere
    python -u tools/ner_training/finetune.py all

Unlike train.py (a new head trained from random weights), this starts from
the stock model's trained NER layer: same architecture, same weights, same
18 labels. Four labels the stock model lacks are added (FACTION, TITLE,
CREATURE, ARTIFACT) and training continues from there. The transformer
underneath stays frozen, so its output is read from the feature cache
(features.py), exactly as in train.py.

Rehearsal: the fantasy annotations only cover six labels, and they have
gaps. Training on them alone teaches the model that whatever they leave out
is not an entity, so it forgets what it knew. A first run did exactly that:
it learned to skip places and organisations the annotations missed ("the
Wall", "the Night's Watch"), and FACTION recall on unseen books fell from
0.25 to 0.03. So each training snippet also carries the stock model's own
predictions wherever they overlap no annotation: dates, numbers, events and
so on as they are, and its places and organisations mapped onto our labels
(LOC/FAC -> GPE, ORG/NORP -> FACTION). Where the annotations say something,
they win; where they're silent, the stock model's answer stands.

Before training, the script checks that the copied stock weights reproduce
the stock model's entities exactly, so "epoch 0" really is en_core_web_trf.

Writes models/finetune_<split>/ner and training.json.
"""
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

import spacy
from spacy.tokens import DocBin
from spacy.training import Example
from spacy.training.batchers import minibatch_by_words
from thinc.api import fix_random_seed

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import base_predictions, score, spans, summarise  # noqa: E402
from features import load_cache, text_key  # noqa: E402
from train import CACHED_TOK2VEC  # noqa: E402  (registers the cached layer)

ROOT = Path(__file__).resolve().parent
SEED = 0
MAX_EPOCHS = 30
PATIENCE = 5
DROPOUT = 0.2
LEARN_RATE = 0.0005   # half the default: this continues training, it doesn't start it
BATCH_WORDS = 1500

NEW_LABELS = ["FACTION", "TITLE", "CREATURE", "ARTIFACT"]
# stock labels that overlap our scheme (scored as GPE / FACTION / PERSON)
SCHEME_STOCK = {"PERSON", "GPE", "LOC", "FAC", "ORG", "NORP"}
# how a prediction is scored against the six annotated labels
TO_SCHEME = {"PERSON": "PERSON", "GPE": "GPE", "LOC": "GPE", "FAC": "GPE",
             "ORG": "FACTION", "NORP": "FACTION", "FACTION": "FACTION",
             "TITLE": "TITLE", "CREATURE": "CREATURE", "ARTIFACT": "ARTIFACT"}


def ner_config(tok2vec: dict) -> dict:
    """en_core_web_trf's NER architecture, with a swappable tok2vec."""
    return {"model": {
        "@architectures": "spacy.TransitionBasedParser.v2",
        "state_type": "ner", "extra_state_tokens": False,
        "hidden_width": 64, "maxout_pieces": 2, "use_upper": False,
        "nO": None, "tok2vec": tok2vec,
    }}


def copy_weights(src_model, dst_model):
    src = [n for n in src_model.walk() if n.param_names]
    dst = [n for n in dst_model.walk() if n.param_names]
    assert [n.name for n in src] == [n.name for n in dst], "architectures differ"
    for s, d in zip(src, dst):
        for name in s.param_names:
            value = s.get_param(name)
            assert d.get_param(name).shape == value.shape, (s.name, name, value.shape)
            d.set_param(name, value.copy())


def moves(ner):
    return [ner.moves.get_class_name(i) for i in range(ner.moves.n_moves)]


def with_feats(nlp, text, cache):
    doc = nlp.make_doc(text)
    doc._.trf_feats = cache[text_key(text)]
    return doc


def to_scheme(pred):
    return [(s, e, TO_SCHEME[l]) for s, e, l in pred if l in TO_SCHEME]


def rehearsal_doc(gold, base):
    """The gold doc, plus stock predictions (scheme labels mapped) that overlap no gold span."""
    doc = gold.copy()
    ents = list(gold.ents)
    for s, e, label in base:
        label = TO_SCHEME.get(label, label)
        if any(s < g.end_char and e > g.start_char for g in ents):
            continue
        span = doc.char_span(s, e, label=label)
        if span is not None:
            ents.append(span)
    doc.ents = sorted((doc.char_span(x.start_char, x.end_char, label=x.label_) for x in ents),
                      key=lambda x: x.start)
    return doc


def build(cache, init_docs):
    """A cached-feature copy of the stock NER, checked, with our labels added."""
    stock_nlp = spacy.load("en_core_web_trf")
    stock = stock_nlp.get_pipe("ner")
    nlp = spacy.blank("en")
    ner = nlp.add_pipe("ner", config=ner_config(CACHED_TOK2VEC))
    ner.initialize(lambda: [Example(with_feats(nlp, d.text, cache), d) for d in init_docs[:20]],
                   nlp=nlp, labels=stock.label_data)
    assert moves(ner) == moves(stock), "transition set differs from the stock model's"
    copy_weights(stock.model, ner.model)
    del stock_nlp
    return nlp, ner


# The transformer's output shifts in the last decimal places with batch
# composition (padding), so a near-tie can flip on a rare document. A wrong
# weight copy would break far more than 1% of them.
MIN_IDENTICAL = 0.99


def check_stock(nlp, ner, docs, cache):
    """The copied weights must reproduce the stock model's cached entities."""
    base = base_predictions([d.text for d in docs])
    same = 0
    for d in docs:
        ours, stock = spans(ner(with_feats(nlp, d.text, cache))), list(base[d.text])
        if ours == stock:
            same += 1
        else:
            print("  differs:", [(d.text[s:e], l) for s, e, l in set(ours) ^ set(stock)])
    print(f"stock check: {same}/{len(docs)} documents identical to en_core_web_trf", flush=True)
    if same < MIN_IDENTICAL * len(docs):
        sys.exit("aborted: the copied NER doesn't reproduce the stock model")


def evaluate(nlp, ner, docs, cache) -> dict:
    """Scheme scores (gold labels) plus agreement with the stock model on rehearsed labels."""
    base = base_predictions([d.text for d in docs])
    gold, pred, keep_base, keep_pred = {}, {}, {}, {}
    for d in docs:
        p = spans(ner(with_feats(nlp, d.text, cache)))
        gold[d.text], pred[d.text] = spans(d), to_scheme(p)
        keep_base[d.text] = [x for x in base[d.text] if x[2] not in SCHEME_STOCK]
        keep_pred[d.text] = [x for x in p if x[2] not in TO_SCHEME]
    scheme = summarise(*score(gold, pred))
    tp, fp, fn = (sum(c.values()) for c in score(keep_base, keep_pred))
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    other = round(2 * p * r / (p + r), 3) if p + r else 0.0
    return {"f": scheme["ALL"]["f"], "p": scheme["ALL"]["p"], "r": scheme["ALL"]["r"],
            "per_type": scheme, "stock_agreement_other_labels": other}


def finetune(split: str):
    fix_random_seed(SEED)
    cache = load_cache()
    vocab = spacy.blank("en").vocab
    train_gold = list(DocBin().from_disk(ROOT / "data" / split / "train.spacy").get_docs(vocab))
    dev_gold = list(DocBin().from_disk(ROOT / "data" / split / "dev.spacy").get_docs(vocab))

    nlp, ner = build(cache, train_gold)
    check_stock(nlp, ner, train_gold[:100] + dev_gold, cache)
    for label in NEW_LABELS:
        ner.add_label(label)

    base = base_predictions([d.text for d in train_gold])
    train_ex = []
    rehearsed = Counter()
    for d in train_gold:
        ref = rehearsal_doc(d, base[d.text])
        gold_spans = set(spans(d))
        rehearsed.update(e.label_ for e in ref.ents if (e.start_char, e.end_char, e.label_) not in gold_spans)
        train_ex.append(Example(with_feats(nlp, d.text, cache), ref))
    print(f"{split}: {len(train_ex)} training snippets, {len(dev_gold)} dev; "
          f"rehearsal spans {dict(rehearsed.most_common())}", flush=True)

    optimizer = nlp.resume_training()
    optimizer.learn_rate = LEARN_RATE
    start = evaluate(nlp, ner, dev_gold, cache)
    print(f"{split} epoch  0  (stock weights)  dev P {start['p']:.3f} R {start['r']:.3f} "
          f"F {start['f']:.3f}", flush=True)

    rng = random.Random(SEED)
    best, best_bytes, history, stale = start["f"], ner.to_bytes(), [], 0
    history.append({"epoch": 0, "dev_f": start["f"], "dev_p": start["p"], "dev_r": start["r"],
                    "stock_agreement_other_labels": start["stock_agreement_other_labels"]})
    for epoch in range(1, MAX_EPOCHS + 1):
        t0 = time.time()
        rng.shuffle(train_ex)
        losses = {}
        for batch in minibatch_by_words(train_ex, size=BATCH_WORDS):
            nlp.update(batch, drop=DROPOUT, sgd=optimizer, losses=losses)
        with nlp.use_params(optimizer.averages):
            dev = evaluate(nlp, ner, dev_gold, cache)
            improved = dev["f"] > best
            if improved:
                best, best_bytes, stale = dev["f"], ner.to_bytes(), 0
        if not improved:
            stale += 1
        history.append({"epoch": epoch, "loss": round(losses["ner"], 1), "dev_f": dev["f"],
                        "dev_p": dev["p"], "dev_r": dev["r"],
                        "stock_agreement_other_labels": dev["stock_agreement_other_labels"],
                        "seconds": round(time.time() - t0, 1)})
        print(f"{split} epoch {epoch:2d}  loss {losses['ner']:8.1f}  dev P {dev['p']:.3f} "
              f"R {dev['r']:.3f} F {dev['f']:.3f}  other-labels {dev['stock_agreement_other_labels']:.2f}"
              f"{'  *' if improved else ''}  ({time.time() - t0:.0f}s)", flush=True)
        if stale >= PATIENCE:
            break

    ner.from_bytes(best_bytes)
    out = ROOT / "models" / f"finetune_{split}"
    out.mkdir(parents=True, exist_ok=True)
    ner.to_disk(out / "ner")
    final = evaluate(nlp, ner, dev_gold, cache)
    (out / "training.json").write_text(json.dumps(
        {"split": split, "start_dev": start, "best_dev": final, "epochs": history, "seed": SEED,
         "rehearsal_spans": dict(rehearsed),
         "config": {"from": "en_core_web_trf ner", "hidden_width": 64, "new_labels": NEW_LABELS,
                    "dropout": DROPOUT, "learn_rate": LEARN_RATE, "batch_words": BATCH_WORDS,
                    "patience": PATIENCE}}, indent=2, default=float), encoding="utf-8")
    print(f"{split}: dev F {start['f']:.3f} (stock) -> {final['f']:.3f} (fine-tuned)  -> {out / 'ner'}",
          flush=True)


def load_finetuned(split):
    nlp = spacy.blank("en")
    ner = nlp.add_pipe("ner", config=ner_config(CACHED_TOK2VEC))
    ner.from_disk(ROOT / "models" / f"finetune_{split}" / "ner")
    return nlp, ner


if __name__ == "__main__":
    for name in sys.argv[1:] or ["all"]:
        finetune(name)
