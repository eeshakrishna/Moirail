"""
Caches en_core_web_trf's transformer output for every training document.

The NER head is trained on top of a frozen transformer, so the transformer's
output for a document never changes. Computing it once (instead of on every
training step) makes training many times faster on CPU.

Each token's feature is what spaCy's LastTransformerLayerListener with
reduce_mean pooling produces at prediction time: the mean of the last hidden
layer over the token's word pieces. export.py checks this equivalence: the
exported, listener-based component must predict exactly what the
cached-feature model predicts.

Features are keyed by a hash of the document text, so documents shared by
several splits are computed once.  Writes data/features.npz.

Run from the repo root:  python tools/ner_training/features.py
"""
import hashlib
from pathlib import Path

import numpy
import spacy
from spacy.tokens import DocBin
from thinc.api import reduce_mean

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "features.npz"


def text_key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def load_cache() -> dict:
    with numpy.load(CACHE) as z:
        return {k: z[k] for k in z.files}


def compute(nlp, texts):
    """Yields (n_tokens, 768) float32 arrays for the given texts, in order."""
    trf = nlp.get_pipe("transformer")
    pool = reduce_mean()
    for doc in trf.pipe((nlp.make_doc(t) for t in texts), batch_size=8):
        pooled = pool.predict(doc._.trf_data.last_hidden_layer_state)
        yield numpy.asarray(pooled, dtype="float32")


def main():
    nlp = spacy.load("en_core_web_trf")
    texts = {}
    for path in sorted(DATA.glob("*/*.spacy")):
        for doc in DocBin().from_disk(path).get_docs(nlp.vocab):
            texts[text_key(doc.text)] = (doc.text, len(doc))
    keys = sorted(texts)
    print(f"{len(keys)} unique documents")
    feats = {}
    for i, (key, arr) in enumerate(zip(keys, compute(nlp, [texts[k][0] for k in keys]))):
        assert arr.shape[0] == texts[key][1], "tokenization differs from the training data"
        feats[key] = arr
        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{len(keys)}")
    numpy.savez(CACHE, **feats)
    print(f"wrote {CACHE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
