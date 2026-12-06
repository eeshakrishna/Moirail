import networkx as nx
from typing import List, Dict, Optional
from models.schemas import Entity
from services.nlp import Sentence, split_sentences

# Entity pairs worth connecting — skip noise like DATE + CARDINAL
MEANINGFUL_PAIRS = {
    ("PERSON", "GPE"),
    ("PERSON", "LOC"),
    ("PERSON", "ORG"),
    ("PERSON", "PERSON"),
    ("PERSON", "FAC"),
    ("ORG", "GPE"),
    ("ORG", "LOC"),
    ("GPE", "LOC"),
}

def get_relation_type(label1: str, label2: str, sentence: str) -> str:
    """
    Simple rule-based relation typing.
    Phase 2 will replace this with a trained relation extractor.
    """
    sentence_lower = sentence.lower()

    if label1 == "PERSON" and label2 in ("GPE", "LOC", "FAC"):
        if any(w in sentence_lower for w in ["born in", "from", "lives in", "resided"]):
            return "BORN_IN"
        if any(w in sentence_lower for w in ["traveled", "went to", "arrived", "fled"]):
            return "TRAVELED_TO"
        if any(w in sentence_lower for w in ["rules", "commands", "leads", "governs"]):
            return "RULES"
        return "ASSOCIATED_WITH"

    if label1 == "PERSON" and label2 == "ORG":
        if any(w in sentence_lower for w in ["member", "joined", "belongs"]):
            return "MEMBER_OF"
        if any(w in sentence_lower for w in ["leads", "commands", "lord"]):
            return "LEADS"
        return "ASSOCIATED_WITH"

    if label1 == "PERSON" and label2 == "PERSON":
        if any(w in sentence_lower for w in ["trained", "taught", "mentor"]):
            return "TRAINED_BY"
        if any(w in sentence_lower for w in ["brother", "sister", "father", "mother", "son", "daughter"]):
            return "FAMILY"
        return "CO_OCCURS"

    return "CO_OCCURS"

# Entity types a sentence can be "about". A sentence mentioning one of these
# but producing no relationship pair still says something checkable
# ("Arya Stark is terrified of water"), so it becomes a statement fact.
# Includes the custom labels planned for the fine-tuned model (Session 8).
SUBJECT_LABELS = {
    "PERSON", "GPE", "LOC", "ORG", "FAC", "NORP",
    "CREATURE", "FACTION", "ARTIFACT",
}


def _entities_in(sentence: Sentence, entities: List[Entity]) -> List[Entity]:
    start, end, _ = sentence
    return [e for e in entities if e.start >= start and e.end <= end]


def extract_relationships(
    text: str,
    entities: List[Entity],
    sentences: Optional[List[Sentence]] = None
) -> List[Dict]:
    """
    Split text into sentences, find entity pairs per sentence,
    infer relationship type, return list of relationship dicts.
    Pass sentences from nlp.analyze() to avoid parsing the text again.
    """
    if sentences is None:
        sentences = split_sentences(text)

    seen_pairs = {}  # track weight (frequency) of each pair

    for sentence in sentences:
        sent_text = sentence[2]
        sent_entities = _entities_in(sentence, entities)

        # build pairs from entities in same sentence
        for i in range(len(sent_entities)):
            for j in range(i + 1, len(sent_entities)):
                e1 = sent_entities[i]
                e2 = sent_entities[j]

                # normalise pair order so (A,B) and (B,A) are the same
                pair_labels = tuple(sorted([e1.label, e2.label]))

                # skip low-signal pairs
                if pair_labels not in MEANINGFUL_PAIRS and                    (e1.label, e2.label) not in MEANINGFUL_PAIRS and                    (e2.label, e1.label) not in MEANINGFUL_PAIRS:
                    continue

                relation = get_relation_type(e1.label, e2.label, sent_text)
                pair_key = (e1.text.lower(), e2.text.lower(), relation)

                if pair_key in seen_pairs:
                    seen_pairs[pair_key]["weight"] += 1.0
                else:
                    seen_pairs[pair_key] = {
                        "source_entity": e1.text,
                        "source_label": e1.label,
                        "target_entity": e2.text,
                        "target_label": e2.label,
                        "relation_type": relation,
                        "sentence": sent_text.strip(),
                        "weight": 1.0
                    }

    return list(seen_pairs.values())


def extract_statements(
    entities: List[Entity],
    sentences: List[Sentence],
    relationships: List[Dict]
) -> List[Dict]:
    """
    Facts for sentences that mention a subject entity but produced no
    relationship pair. Without these, a sentence with a single entity, like
    "Arya Stark is terrified of water and cannot swim", never becomes a
    fact, so it can't be searched or checked for contradictions.
    """
    covered = {r["sentence"] for r in relationships}
    statements = []
    for sentence in sentences:
        sent_text = sentence[2].strip()
        if not sent_text or sent_text in covered:
            continue
        subjects = []
        for e in _entities_in(sentence, entities):
            if e.label in SUBJECT_LABELS and e.text not in [s.text for s in subjects]:
                subjects.append(e)
        if subjects:
            statements.append({
                "entities": [e.text for e in subjects],
                "labels": [e.label for e in subjects],
                "sentence": sent_text
            })
    return statements


def build_networkx_graph(entities: List[Entity], relationships: List[Dict]) -> Dict:
    """
    Build a NetworkX graph and return it as a
    node/edge dict ready for the frontend or Neo4j.
    """
    G = nx.Graph()

    # add entity nodes
    for entity in entities:
        G.add_node(
            entity.text,
            label=entity.label,
            id=entity.text  # use text as ID for now
        )

    # add relationship edges
    for rel in relationships:
        G.add_edge(
            rel["source_entity"],
            rel["target_entity"],
            relation=rel["relation_type"],
            weight=rel["weight"],
            sentence=rel["sentence"]
        )

    # serialise for API response
    nodes = [
        {
            "id": node,
            "label": data.get("label", "UNKNOWN"),
            "connections": G.degree(node)
        }
        for node, data in G.nodes(data=True)
    ]

    edges = [
        {
            "source": u,
            "target": v,
            "relation": data.get("relation", "CO_OCCURS"),
            "weight": data.get("weight", 1.0),
            "sentence": data.get("sentence", "")
        }
        for u, v, data in G.edges(data=True)
    ]

    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges
    }