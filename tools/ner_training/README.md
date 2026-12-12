# Fantasy NER (Session 8)

`en_core_web_trf`'s own entity recognizer, **fine-tuned** on the cleaned
annotations from `tools/annotation_tool` (576 snippets from 3 public-domain
books, 5,807 entities). Moirail loads it from `backend/ner/ner_finetuned/`.

## How it's built

Training starts from the stock model's trained NER layer, not from random
weights: the same architecture (`TransitionBasedParser`, hidden width 64), the
same weights and its 18 labels. Four labels it lacks are added (FACTION,
TITLE, CREATURE, ARTIFACT) and training continues on the fantasy data.

The RoBERTa transformer underneath stays **frozen**:

- a CPU can't fine-tune a 125M-parameter transformer in reasonable time;
- a frozen transformer is identical to the one already in Moirail's pipeline,
  so the fine-tuned layer drops into place and inference costs nothing extra.

Because the transformer never changes, its output is computed once and cached
(`features.py`), and the NER layer trains on the cache: about 20 s per epoch
instead of hours. Two checks guard the shortcut:

- before training, the copied stock weights must reproduce the stock model's
  entities on the cached features (186/187 documents identical; the one
  difference is a near-tie that flips with batch padding);
- `export.py` moves the fine-tuned weights back onto the live pipeline and
  refuses to export unless it predicts the same entities as the trained model
  (87/87 dev documents identical).

**Rehearsal.** The annotations cover six labels and have gaps. Trained on them
alone, the model learns that whatever they leave out is not an entity, and it
forgets what it knew. So every training snippet also carries the stock model's
own predictions wherever they overlap no annotation: dates, numbers and the
like as they are, places and organisations mapped onto our labels (LOC/FAC as
GPE, ORG/NORP as FACTION). Where the annotations say something they win; where
they're silent the stock model's answer stands. Agreement with the stock model
on the labels we don't annotate stays at about 0.92 through training.

```bash
python tools/ner_training/prepare.py     # per-book splits -> data/
python tools/ner_training/features.py    # cache transformer output (~4 min)
python -u tools/ner_training/finetune.py heldout_beowulf_gummere heldout_king_of_elflands_daughter heldout_le_morte_darthur_vol1 all
python tools/ner_training/evaluate.py    # -> results.json
python tools/ner_training/export.py      # -> backend/ner/ner_finetuned
```

`train.py` is the earlier approach, a new NER head trained from random weights
on the same features. It is kept for comparison (the "custom head" column).
`functions.py` and `config.cfg` are for the `spacy train` route, which needs a
patch for a NumPy 2.4 incompatibility in `spacy-curated-transformers`; the
scripts above don't use them.

## How it's evaluated

Moirail reads novels it has never seen, full of invented names. An ordinary
80/20 split puts every book in both train and dev, so dev scores mostly
measure how well the model remembers names. Instead, each of three folds
**holds one whole book out**, fine-tunes on the other two, and tests on the
held-out book. Scores are exact span-and-label matches, pooled over the three
held-out books (5,807 entities). Stock labels are mapped onto ours.

| Label | Stock `en_core_web_trf` | Fine-tuned (shipped) | Custom head alone | Stock + head's new labels |
|---|---|---|---|---|
| PERSON (3,305) | 0.88 | 0.88 | 0.79 | 0.88 |
| GPE / places (884) | 0.72 | **0.74** | 0.69 | 0.72 |
| FACTION (194) | 0.22 | 0.20 | 0.06 | 0.22 |
| CREATURE (272) | 0.00 | 0.01 | 0.01 | 0.01 |
| TITLE (1,101) | 0.00 | 0.57 | 0.78 | 0.78 |
| ARTIFACT (51) | 0.00 | 0.03 | 0.00 | 0.00 |
| **All (F1)** | 0.70 | **0.76** | 0.73 | 0.79 |

Dev scores on unseen snippets of books the model *was* trained on were
0.80–0.92. The gap to the held-out scores is how much of that was remembered
names.

## What this means

- **The fine-tune beats the stock model overall (0.76 vs 0.70) without losing
  anything it was good at.** PERSON holds at 0.88 and places improve.
- **TITLE is the main gain** ("King", "Sir", "Captain" split from the name).
  The head-on-top combination scores higher on TITLE (0.78 vs 0.57). The
  fine-tune is more conservative there because the stock model's prior that
  "King Arthur" is one PERSON pulls against the annotations.
- **Rehearsal matters.** A first fine-tune that only rehearsed the
  non-annotated labels learned to skip unannotated places and organisations:
  FACTION fell to 0.05, and the contradiction eval missed "never left the
  Wall" because "the Wall" was no longer an entity. Rehearsing the stock
  model's places and organisations too fixed both (results of that first run:
  `results_finetune_v1.json`).
- **CREATURE and ARTIFACT don't generalise.** Each book has its own creatures
  and objects, and three books can't teach the pattern. More books, and more
  varied ones, are the fix.
- The annotations were made with an LLM and cleaned automatically, not checked
  by hand, so these scores measure agreement with those labels.
