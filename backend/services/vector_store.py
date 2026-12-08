import os
from typing import Any, Dict, List, Optional

import chromadb
from sentence_transformers import SentenceTransformer

# Load embedding model once at startup
# all-MiniLM-L6-v2 is fast, small, and good enough for semantic search
embedder = SentenceTransformer("all-MiniLM-L6-v2")

# ChromaDB client — persists to disk so embeddings survive restarts.
# CHROMA_PATH lets tests point at a throwaway directory.
chroma_client = chromadb.PersistentClient(
    path=os.getenv("CHROMA_PATH", "./chroma_db"),  # default: backend/chroma_db/
)

# Metadata values must be scalars in ChromaDB, so entity lists are joined.
ENTITY_SEP = "|"


def get_or_create_collection(story_id: int):
    """
    Each story gets its own ChromaDB collection, so searches never mix
    stories. Facts carry chapter_id / chapter_number metadata.
    """
    return chroma_client.get_or_create_collection(
        name=f"story_{story_id}",
        metadata={"hnsw:space": "cosine"}  # cosine similarity for text
    )


def build_fact_text(entity: str, relation: str, target: str, sentence: str) -> str:
    """
    Convert a relationship triple into a natural language fact string.
    This is what gets embedded — not raw JSON.

    Example:
    entity="Jon Snow", relation="LEADS", target="the Night's Watch"
    sentence="Jon Snow is the Lord Commander of the Night's Watch."
    →  "Jon Snow LEADS the Night's Watch. Context: Jon Snow is the Lord Commander..."
    """
    return f"{entity} {relation} {target}. Context: {sentence}"


def embed_chapter_facts(
    story_id: int,
    chapter_id: int,
    chapter_number: int,
    relationships: List[Dict],
    statements: Optional[List[Dict]] = None
) -> int:
    """
    Embed one chapter's facts into the story's collection. Two kinds:
    - relationship facts: an entity pair from one sentence ("X REL Y. Context: ...")
    - statement facts: a sentence about one entity that gave no pair
      (graph_builder.extract_statements); the fact text is the sentence itself
    Returns the number of facts embedded.
    """
    collection = get_or_create_collection(story_id)
    statements = statements or []
    chapter_meta = {"story_id": str(story_id), "chapter_id": chapter_id, "chapter_number": chapter_number}

    fact_texts, fact_ids, metadatas = [], [], []

    for i, rel in enumerate(relationships):
        fact_texts.append(build_fact_text(
            rel["source_entity"], rel["relation_type"], rel["target_entity"], rel["sentence"]
        ))
        fact_ids.append(f"ch{chapter_id}_fact_{i}")
        metadatas.append({
            **chapter_meta,
            "kind":          "relationship",
            "source_entity": rel["source_entity"],
            "source_label":  rel["source_label"],
            "target_entity": rel["target_entity"],
            "target_label":  rel["target_label"],
            "relation_type": rel["relation_type"],
            "entities":      ENTITY_SEP.join([rel["source_entity"], rel["target_entity"]]),
            "sentence":      rel["sentence"],
            "weight":        str(rel.get("weight", 1.0))
        })

    for i, st in enumerate(statements):
        fact_texts.append(st["sentence"])
        fact_ids.append(f"ch{chapter_id}_stmt_{i}")
        metadatas.append({
            **chapter_meta,
            "kind":          "statement",
            "source_entity": st["entities"][0],
            "source_label":  st["labels"][0],
            "target_entity": "",
            "target_label":  "",
            "relation_type": "STATEMENT",
            "entities":      ENTITY_SEP.join(st["entities"]),
            "sentence":      st["sentence"],
            "weight":        "1.0"
        })

    if not fact_texts:
        return 0

    # embed all facts in one batch — much faster than one by one
    embeddings = embedder.encode(fact_texts).tolist()
    collection.upsert(ids=fact_ids, documents=fact_texts, embeddings=embeddings, metadatas=metadatas)
    return len(fact_texts)


def _to_fact(doc: str, meta: Dict, similarity: Optional[float] = None) -> Dict[str, Any]:
    entities = meta.get("entities") or ENTITY_SEP.join(
        e for e in (meta["source_entity"], meta["target_entity"]) if e
    )
    fact = {
        "fact":           doc,
        "source_entity":  meta["source_entity"],
        "relation_type":  meta["relation_type"],
        "target_entity":  meta["target_entity"],
        "entities":       [e for e in entities.split(ENTITY_SEP) if e],
        "sentence":       meta["sentence"],
        "chapter_id":     meta.get("chapter_id"),
        "chapter_number": meta.get("chapter_number"),
    }
    if similarity is not None:
        fact["similarity"] = similarity
    return fact


def get_all_facts(story_id: int, with_embeddings: bool = False) -> List[Dict[str, Any]]:
    """
    Every fact stored for a story. Replaces the old "broad query, top 50"
    approach, which silently left most of a long story unchecked.
    """
    collection = get_or_create_collection(story_id)
    include = ["documents", "metadatas"] + (["embeddings"] if with_embeddings else [])
    result = collection.get(include=include)
    facts = []
    for i in range(len(result["ids"])):
        fact = _to_fact(result["documents"][i], result["metadatas"][i])
        fact["id"] = result["ids"][i]
        if with_embeddings:
            fact["embedding"] = list(result["embeddings"][i])
        facts.append(fact)
    return facts


def nearest_facts(
    story_id: int,
    embeddings: List[List[float]],
    n_results: int,
    max_chapter_number: Optional[int] = None
) -> List[List[Dict[str, Any]]]:
    """
    For each embedding, its n nearest facts in the story: one batched query,
    using stored embeddings instead of re-encoding text. Optionally limited
    to chapters numbered <= max_chapter_number.
    """
    if not embeddings:
        return []
    collection = get_or_create_collection(story_id)
    where = {"chapter_number": {"$lte": max_chapter_number}} if max_chapter_number is not None else None
    count = collection.count()
    if count == 0:
        return [[] for _ in embeddings]
    result = collection.query(
        query_embeddings=embeddings,
        n_results=min(n_results, count),
        where=where,
        include=["documents", "metadatas", "distances"]
    )
    return [
        [
            # distance is cosine distance, similarity = 1 - distance
            {**_to_fact(doc, meta, round(1 - dist, 3)), "id": fid}
            for fid, doc, meta, dist in zip(ids, docs, metas, dists)
        ]
        for ids, docs, metas, dists in zip(
            result["ids"], result["documents"], result["metadatas"], result["distances"]
        )
    ]


def search_story_facts(story_id: int, query: str, n_results: int = 5) -> List[Dict[str, Any]]:
    """Semantic search: the n facts most similar to a natural-language query."""
    if get_or_create_collection(story_id).count() == 0:
        return []
    embedding = embedder.encode([query]).tolist()
    return nearest_facts(story_id, embedding, n_results)[0]


def delete_chapter_facts(story_id: int, chapter_id: int):
    """Removes one chapter's facts (chapter deleted or replaced)."""
    get_or_create_collection(story_id).delete(where={"chapter_id": chapter_id})


def delete_story_facts(story_id: int):
    """Deletes a story's whole collection. Called when the story is deleted."""
    try:
        chroma_client.delete_collection(f"story_{story_id}")
    except Exception:
        pass  # collection didn't exist, that's fine
