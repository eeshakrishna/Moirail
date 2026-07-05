import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from typing import List, Dict, Any
import os

# Load embedding model once at startup
# all-MiniLM-L6-v2 is fast, small, and good enough for semantic search
# In Phase 2 you can swap to a code-aware or domain-specific model
embedder = SentenceTransformer("all-MiniLM-L6-v2")

# ChromaDB client — persists to disk so embeddings survive restarts
chroma_client = chromadb.PersistentClient(
    path="./chroma_db",  # stored in backend/chroma_db/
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

def embed_story_facts(
    story_id: int,
    relationships: List[Dict]
) -> int:
    """
    Embed all relationship facts for a story into ChromaDB.
    Called after graph construction in the upload pipeline.
    Returns the number of facts embedded.
    """
    collection = get_or_create_collection(story_id)

    if not relationships:
        return 0

    # build fact strings
    fact_texts = []
    fact_ids   = []
    metadatas  = []

    for i, rel in enumerate(relationships):
        fact_text = build_fact_text(
            rel["source_entity"],
            rel["relation_type"],
            rel["target_entity"],
            rel["sentence"]
        )
        fact_texts.append(fact_text)
        fact_ids.append(f"story_{story_id}_fact_{i}")
        metadatas.append({
            "story_id":      str(story_id),
            "source_entity": rel["source_entity"],
            "source_label":  rel["source_label"],
            "target_entity": rel["target_entity"],
            "target_label":  rel["target_label"],
            "relation_type": rel["relation_type"],
            "sentence":      rel["sentence"],
            "weight":        str(rel.get("weight", 1.0))
        })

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

    # check collection isn't empty
    if collection.count() == 0:
        return []

    # embed the query using the same model
    query_embedding = embedder.encode([query]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=min(n_results, collection.count()),
        include=["documents", "metadatas", "distances"]
    )

    # format results
    facts = []
    for i in range(len(results["ids"][0])):
        facts.append({
            "fact":          results["documents"][0][i],
            "source_entity": results["metadatas"][0][i]["source_entity"],
            "relation_type": results["metadatas"][0][i]["relation_type"],
            "target_entity": results["metadatas"][0][i]["target_entity"],
            "sentence":      results["metadatas"][0][i]["sentence"],
            "similarity":    round(1 - results["distances"][0][i], 3)
            # distance is cosine distance, similarity = 1 - distance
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