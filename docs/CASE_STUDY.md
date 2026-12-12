# Case study: catching contradictions in fiction

Moirail reads a story chapter by chapter and flags the places where it
contradicts itself: a character who "never left the Wall" turns up in King's
Landing, someone "terrified of water" swims across a bay, a man who "died in
the winter siege" greets new recruits three chapters later. For each one it
suggests a fix in the author's own voice.

This page explains how it works, what was measured, and what went wrong on
the way.

## The problem

Long fiction is written over months. Writers keep "series bibles" by hand
because nothing checks consistency for them: spellcheckers work on words,
grammar checkers on sentences, and a contradiction can sit 80,000 words
apart. Sending a whole manuscript to an LLM doesn't solve it either. It's
expensive, it has to be redone on every edit, and long-context models are
unreliable at spotting a clash between two sentences far apart.

Moirail treats it as a retrieval problem: find the few sentence pairs that
*could* contradict each other, and only ask an LLM about those.

## How it works

```
chapter text
  └─ spaCy en_core_web_trf (fine-tuned NER)   entities, sentences
       ├─ NetworkX knowledge graph            who is linked to whom
       └─ facts: one sentence per entity mention, embedded (sentence-transformers)
            └─ ChromaDB
                 Stage 1  nearest neighbours of every fact          (vector search)
                 Stage 2  keep pairs that share an entity           (rules)
                 Stage 3  "can both be true?"  gpt-oss-120b on Groq  (LLM judge)
                      └─ Postgres: every verdict stored, so no pair is judged twice
```

- **Incremental by design.** Uploading chapter 9 only creates pairs that
  involve chapter 9, checked against itself and earlier chapters. Every verdict
  is stored, so re-scanning costs nothing and results load without any LLM
  calls.
- **Background jobs with real stages.** An upload returns at once. The job
  then reports `entities → relationships → facts → contradictions` with real
  counts, and the UI shows those. It never shows a fake progress bar.
- **Fixes in the author's voice.** Story Coach builds a style profile from
  three short writing prompts and uses it, along with the text around both
  sentences, to suggest a fix and a plot direction.
- **Frontend:** Next.js, React Flow for the knowledge graph, and a pixel-art
  "wizard's archive" theme with an original wizard sprite.

## What was measured

### Contradiction detection

`backend/scripts/eval_contradictions.py` runs the real pipeline on stories
with planted contradictions, plus a control story with none. Every flagged
pair that isn't planted counts as a false positive.

| Classifier | Precision | Recall |
|---|---|---|
| gpt-oss-20b | 0.77 | 1.00 |
| gpt-oss-120b (shipped) | **1.00** | **1.00** |

The fixtures are small: 5 planted contradictions across 3 stories. They
catch regressions; they don't prove general accuracy. Several design
decisions came out of them:

- A keyword gate on candidate pairs ("never", "cannot", ...) missed real
  contradictions worded differently ("allergic to moonpetal" vs "wore a crown
  of fresh moonpetal"). Keywords now only decide the *order* pairs are checked
  in, never whether they're checked.
- spaCy sometimes merged two lines into one sentence, linking entities that
  had nothing to do with each other and producing false contradictions. A
  newline sentencizer runs before the parser to stop this.

### Fine-tuning the entity recognizer

The stock spaCy model knows people and places in news text. It has never
heard of a TITLE, CREATURE or ARTIFACT, and invented fantasy names trip it up.
So `en_core_web_trf`'s own NER layer was fine-tuned on 576 annotated snippets
from three public-domain books (5,807 entities), with four labels added. The
transformer underneath stays frozen. Its output is cached once, so training
takes about 20 seconds per pass on a laptop CPU.

**Evaluation that doesn't flatter.** A normal random split puts every book in
both train and test, and the model scores 0.80–0.92 mostly by remembering
character names. Moirail will only ever see books it wasn't trained on, so
each fold holds a whole book out and tests on it:

| F1 on a held-out book | Stock spaCy | Fine-tuned |
|---|---|---|
| PERSON | 0.88 | 0.88 |
| Places | 0.72 | 0.74 |
| TITLE | 0.00 | 0.57 |
| **All labels** | 0.70 | **0.76** |

The full table and method are in
[`tools/ner_training/README.md`](../tools/ner_training/README.md).

## What went wrong, and what it taught

- **The first model wasn't a fine-tune.** I first trained a new NER head from
  random weights on top of the frozen transformer. It learned TITLE well
  (0.78) but was *worse* than stock spaCy on people (0.79 vs 0.88). Three
  books can't replace the data the stock model was trained on. Fine-tuning
  the stock layer instead kept its knowledge.
- **Fine-tuning on incomplete labels teaches the model to forget.** The
  annotations miss some places and organisations, so the first fine-tune
  learned that anything unannotated is not an entity. FACTION F1 fell from
  0.22 to 0.05. The end-to-end eval caught it: "the Wall" stopped being an
  entity, so "never left the Wall" was no longer a fact and the contradiction
  disappeared. The fix was **rehearsal**: where the annotations are silent,
  the stock model's own prediction is kept as a training label.
- **Shortcuts need checks.** Training on cached features is only valid if the
  cache matches what the live pipeline computes. Two checks enforce this: the
  copied stock weights must reproduce stock spaCy's output, and the exported
  model must reproduce the trained one. The second check caught a real bug.
  spaCy masks labels added after training starts ("unseen classes"), and the
  exported model silently never predicted the new labels until that mask was
  carried over.

## Limitations

- **Candidate search is nearest-neighbour.** A contradiction is found only if
  the two sentences are among each other's closest matches. In a long story
  split across chapters, a pair like "died in the siege" / "greeted the
  recruits" can fall outside the top results and be missed.
- **CREATURE and ARTIFACT don't generalise.** Every book has its own creatures
  and objects, and three books can't teach the pattern ("Excalibur" still
  comes out as a person). More varied books are the fix.
- **The annotations were made by an LLM** and cleaned automatically, not
  checked by hand. NER scores measure agreement with those labels.
- **It's a local, single-user app.** There are no accounts and no hosting.

## Stack

Python 3.11, FastAPI, SQLAlchemy, Alembic, PostgreSQL, ChromaDB,
sentence-transformers, spaCy (`en_core_web_trf`, curated transformers),
NetworkX, Groq (gpt-oss-120b / 20b), pytest · Next.js, React 19, Tailwind 4,
React Flow, SWR, motion.
