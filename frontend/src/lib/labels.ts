// Entity labels from spaCy plus Moirail's custom fantasy labels.
// Colours stay inside the palette; similar kinds share a hue.

export const LABEL_INFO: Record<string, { name: string; color: string }> = {
  PERSON: { name: "Person", color: "#a78bfa" },
  CREATURE: { name: "Creature", color: "#f0abfc" },
  GPE: { name: "Realm", color: "#67e8f9" },
  LOC: { name: "Place", color: "#67e8f9" },
  FAC: { name: "Building", color: "#5eead4" },
  ORG: { name: "Organisation", color: "#f5c96a" },
  FACTION: { name: "Faction", color: "#f5c96a" },
  NORP: { name: "People", color: "#fdba74" },
  ARTIFACT: { name: "Artifact", color: "#86efac" },
  TITLE: { name: "Title", color: "#fda4af" },
};

export const labelInfo = (label: string) =>
  LABEL_INFO[label] ?? { name: label.charAt(0) + label.slice(1).toLowerCase(), color: "#b9b0d4" };

/** Labels worth showing as "who and where" (dates and numbers are noise there). */
export const STORY_LABELS = new Set(Object.keys(LABEL_INFO));
