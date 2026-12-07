import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from typing import List, Dict, Any, Optional
import os

# Load embedding model once at startup
# all-MiniLM-L6-v2 is fast, small, and good enough for semantic search
# In Phase 2 you can swap to a code-aware or domain-specific model
embedder = SentenceTransformer("all-MiniLM-L6-v2")

# ChromaDB client — persists to disk so embeddings survive restarts
# CHROMA_PATH lets tests point at a throwaway directory.
chroma_client = chromadb.PersistentClient(
    path=os.getenv("CHROMA_PATH", "./chroma_db"),  # default: backend/chroma_db/
)

def get_or_create_collection(story_id: int):
    """
    Each story gets its own ChromaDB collection.
    This means searches are scoped per story — no cross-story contamination.
    Collection names must be strings.
    """
    collection_name = f"story_{story_id}"
    return chroma_client.get_or_create_collection(
        name=collection_name,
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

# Metadata values must be scalars in ChromaDB, so entity lists are joined.
ENTITY_SEP = "|"


def embed_story_facts(
    story_id: int,
    relationships: List[Dict],
    statements: Optional[List[Dict]] = None
) -> int:
    """
    Embed all facts for a story into ChromaDB. Facts come in two kinds:
    - relationship facts: an entity pair from one sentence ("X REL Y. Context: ...")
    - statement facts: a sentence about one entity that gave no pair
      (graph_builder.extract_statements); the fact text is the sentence itself
    Called after graph construction in the upload pipeline.
    Returns the number of facts embedded.
    """
    collection = get_or_create_collection(story_id)
    statements = statements or []

    fact_texts = []
    fact_ids   = []
    metadatas  = []

    for i, rel in enumerate(relationships):
        fact_texts.append(build_fact_text(
            rel["source_entity"],
            rel["relation_type"],
            rel["target_entity"],
            rel["sentence"]
        ))
        fact_ids.append(f"story_{story_id}_fact_{i}")
        metadatas.append({
            "story_id":      str(story_id),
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
        fact_ids.append(f"story_{story_id}_stmt_{i}")
        metadatas.append({
            "story_id":      str(story_id),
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

    # upsert — safe to call multiple times, won't duplicate
    collection.upsert(
        ids=fact_ids,
        documents=fact_texts,
        embeddings=embeddings,
        metadatas=metadatas
    )

    return len(fact_texts)


def search_story_facts(
    story_id: int,
    query: str,
    n_results: int = 5
) -> List[Dict[str, Any]]:
    """
    Search story facts by semantic similarity.
    Returns the n most similar facts to the query.
    """
    collection = get_or_create_collection(story_id)

    if collection.count() == 0:
        return []

    query_embedding = embedder.encode([query]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=min(n_results, collection.count()),
        include=["documents", "metadatas", "distances"]
    )

    facts = []
    for i in range(len(results["ids"][0])):
        meta = results["metadatas"][0][i]
        entities = meta.get("entities") or ENTITY_SEP.join(
            e for e in (meta["source_entity"], meta["target_entity"]) if e
        )
        facts.append({
            "fact":          results["documents"][0][i],
            "source_entity": meta["source_entity"],
            "relation_type": meta["relation_type"],
            "target_entity": meta["target_entity"],
            "entities":      [e for e in entities.split(ENTITY_SEP) if e],
            "sentence":      meta["sentence"],
            # distance is cosine distance, similarity = 1 - distance
            "similarity":    round(1 - results["distances"][0][i], 3)
        })

    return facts


def delete_story_facts(story_id: int):
    """
    Delete all embeddings for a story.
    Called if a story is deleted from the DB.
    """
    collection_name = f"story_{story_id}"
    try:
        chroma_client.delete_collection(collection_name)
    except Exception:
        pass  # collection didn't exist, that's fine