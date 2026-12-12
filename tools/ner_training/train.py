"""
Trains the fantasy NER head on cached transformer features (see features.py).

    python tools/ner_training/train.py heldout_beowulf_gummere
    python tools/ner_training/train.py all

Writes models/<split>/ner (the spaCy component, cached-feature version) and
models/<split>/training.json (dev scores per epoch). export.py turns the
"all" model into the component Moirail loads.

The head is the same TransitionBasedParser that en_core_web_trf's own NER
uses (hidden width 128 here). Only its tok2vec differs: a parameter-free
layer that hands it the cached vectors instead of listening to the live
transformer, which is what makes the weights transferable afterwards.
"""
import json
import random
import sys
import time
from pathlib import Path

import spacy
from spacy.tokens import Doc, DocBin
from spacy.training import Example
from spacy.training.batchers import minibatch_by_words
from thinc.api import Model, fix_random_seed

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import load_cache, text_key  # noqa: E402

ROOT = Path(__file__).resolve().parent
SEED = 0
MAX_EPOCHS = 40
PATIENCE = 6          # epochs without a better dev F1 before stopping
DROPOUT = 0.2
BATCH_WORDS = 1500

Doc.set_extension("trf_feats", default=None, force=True)


@spacy.registry.architectures("moirail.CachedTrfFeatures.v1")
def cached_trf_features(width: int) -> Model:
    """Returns each doc's cached (n_tokens, width) transformer features."""
    def forward(model, docs, is_train):
        X = [model.ops.asarray2f(doc._.trf_feats) for doc in docs]
        return X, lambda dY: []
    return Model("cached_trf_features", forward, dims={"nO": width})


def ner_config(tok2vec: dict) -> dict:
    return {
        "model": {
            "@architectures": "spacy.TransitionBasedParser.v2",
            "state_type": "ner",
            "extra_state_tokens": False,
            "hidden_width": 128,
            "maxout_pieces": 2,
            "use_upper": True,
            "nO": None,
            "tok2vec": tok2vec,
        }
    }


CACHED_TOK2VEC = {"@architectures": "moirail.CachedTrfFeatures.v1", "width": 768}


def load_examples(nlp, path: Path, cache: dict):
    examples = []
    for gold in DocBin().from_disk(path).get_docs(nlp.vocab):
        doc = nlp.make_doc(gold.text)
        doc._.trf_feats = cache[text_key(gold.text)]
        examples.append(Example(doc, gold))
    return examples


def fresh_copy(eg: Example) -> Doc:
    """An unannotated copy of an example's text, with its features attached."""
    doc = eg.predicted.copy()
    doc.ents = []
    doc._.trf_feats = eg.predicted._.trf_feats
    return doc


def evaluate(nlp, examples) -> dict:
    ner = nlp.get_pipe("ner")
    scored = [Example(ner(fresh_copy(eg)), eg.reference) for eg in examples]
    s = nlp.get_pipe("ner").score(scored)
    return {"f": s["ents_f"], "p": s["ents_p"], "r": s["ents_r"], "per_type": s["ents_per_type"]}


def train(split: str):
    fix_random_seed(SEED)
    cache = load_cache()
    nlp = spacy.blank("en")
    nlp.add_pipe("ner", config=ner_config(CACHED_TOK2VEC))
    train_ex = load_examples(nlp, ROOT / "data" / split / "train.spacy", cache)
    dev_ex = load_examples(nlp, ROOT / "data" / split / "dev.spacy", cache)
    optimizer = nlp.initialize(lambda: train_ex)

    rng = random.Random(SEED)
    best, best_bytes, history, stale = -1.0, None, [], 0
    for epoch in range(1, MAX_EPOCHS + 1):
        t0 = time.time()
        rng.shuffle(train_ex)
        losses = {}
        for batch in minibatch_by_words(train_ex, size=BATCH_WORDS):
            nlp.update(batch, drop=DROPOUT, sgd=optimizer, losses=losses)
        with nlp.use_params(optimizer.averages):
            dev = evaluate(nlp, dev_ex)
            improved = dev["f"] > best
            if improved:
                best, best_bytes, stale = dev["f"], nlp.get_pipe("ner").to_bytes(), 0
        if not improved:
            stale += 1
        history.append({"epoch": epoch, "loss": round(losses["ner"], 1), "dev_f": dev["f"],
                        "dev_p": dev["p"], "dev_r": dev["r"], "seconds": round(time.time() - t0, 1)})
        print(f"{split} epoch {epoch:2d}  loss {losses['ner']:8.1f}  dev P {dev['p']:.3f} "
              f"R {dev['r']:.3f} F {dev['f']:.3f}{'  *' if improved else ''}", flush=True)
        if stale >= PATIENCE:
            break

    ner = nlp.get_pipe("ner")
    ner.from_bytes(best_bytes)
    out = ROOT / "models" / split
    out.mkdir(parents=True, exist_ok=True)
    ner.to_disk(out / "ner")
    final_dev = evaluate(nlp, dev_ex)
    (out / "training.json").write_text(json.dumps(
        {"split": split, "best_dev": final_dev, "epochs": history, "seed": SEED,
         "config": {"hidden_width": 128, "dropout": DROPOUT, "batch_words": BATCH_WORDS,
                    "patience": PATIENCE}}, indent=2, default=float), encoding="utf-8")
    print(f"{split}: best dev F {final_dev['f']:.3f} -> {out / 'ner'}")


if __name__ == "__main__":
    for name in sys.argv[1:] or ["all"]:
        train(name)
