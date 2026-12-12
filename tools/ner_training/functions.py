"""Registered callbacks for config.cfg (passed to spaCy with --code)."""
import inspect
import textwrap

import spacy
from spacy_curated_transformers.pipeline import transformer as _trf


def _patch_numpy_24_loss():
    """
    spacy-curated-transformers 0.3.1 does `float(cum_loss)` on a length-1
    array during update(). NumPy 2.4 no longer converts 1-d arrays to
    scalars, so training crashes. Recompile the method that does it with
    `.sum()` added.
    Training only: inference never calls update().
    """
    cls = _trf.CuratedTransformer
    if getattr(cls, "_moirail_patched", False):
        return
    for name, fn in list(vars(cls).items()):
        if not inspect.isfunction(fn):
            continue
        src = textwrap.dedent(inspect.getsource(fn))
        if "float(cum_loss)" not in src:
            continue
        src = src.replace("float(cum_loss)", "float(cum_loss.sum())")
        namespace = {}
        exec(compile(src, inspect.getsourcefile(cls), "exec"), vars(_trf), namespace)
        setattr(cls, name, namespace[name])
    cls._moirail_patched = True


_patch_numpy_24_loss()


@spacy.registry.callbacks("moirail.freeze_transformer.v1")
def freeze_transformer():
    """
    Freezes the sourced transformer. A frozen curated transformer still runs
    during training and feeds the NER listener, but its weights never change,
    so it stays identical to the transformer in en_core_web_trf.
    """
    def callback(nlp):
        nlp.get_pipe("transformer").frozen = True
        return nlp
    return callback
