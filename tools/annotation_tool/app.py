"""
Human-in-the-loop NER annotation tool.

Run with: streamlit run app.py

Flow: pick a book -> app shows one snippet at a time -> LLM suggests
entities -> you accept/reject/edit each one, or add ones the LLM missed ->
save & move to next snippet -> export the verified dataset when done.
"""
import streamlit as st
import html as html_lib

from config import LABELS
import snippet_loader
import llm_suggestor
import storage

st.set_page_config(page_title="Moirail NER Annotator", layout="wide")
st.title("Moirail — NER Annotation Tool")
st.caption("LLM suggests. You decide. Nothing is auto-accepted.")

# ── Book selection ──────────────────────────────────────────────────────
books = snippet_loader.list_books()
if not books:
    st.error(f"No .txt files found in `tools/annotation_tool/books/`. Drop your source books there first.")
    st.stop()

progress = storage.load_progress()
default_book = progress.get("book_filename") or books[0]
default_book_idx = books.index(default_book) if default_book in books else 0

selected_book = st.sidebar.selectbox("Book", books, index=default_book_idx)

if "book_filename" not in st.session_state or st.session_state.book_filename != selected_book:
    st.session_state.book_filename = selected_book
    st.session_state.snippets = snippet_loader.load_snippets_for_book(selected_book)
    st.session_state.snippet_index = (
        progress["snippet_index"] if progress.get("book_filename") == selected_book else 0
    )
    st.session_state.suggestions = None  # force fresh suggestion fetch

snippets = st.session_state.snippets
total = len(snippets)

st.sidebar.metric("Snippets in this book", total)
st.sidebar.metric("Current position", f"{st.session_state.snippet_index + 1} / {total}")

# label balance tracker (ties back to the "don't let WORLD_RULE lag" concern)
st.sidebar.subheader("Label counts so far (all books)")
counts = storage.label_counts()
for lab in LABELS:
    st.sidebar.text(f"{lab}: {counts.get(lab, 0)}")

if st.sidebar.button("Export full dataset"):
    n, path = storage.export_full_dataset()
    st.sidebar.success(f"Exported {n} snippets to {path}")

# jump/navigation
nav_col1, nav_col2 = st.sidebar.columns(2)
if nav_col1.button("<< Prev") and st.session_state.snippet_index > 0:
    st.session_state.snippet_index -= 1
    st.session_state.suggestions = None
    st.rerun()
if nav_col2.button("Next >>") and st.session_state.snippet_index < total - 1:
    st.session_state.snippet_index += 1
    st.session_state.suggestions = None
    st.rerun()

if st.session_state.snippet_index >= total:
    st.success("You've reached the end of this book's snippets.")
    st.stop()

current_snippet = snippets[st.session_state.snippet_index]

# ── Fetch suggestions (only once per snippet, cached in session state) ──
if st.session_state.get("suggestions") is None:
    with st.spinner("Asking the LLM for suggestions..."):
        st.session_state.suggestions = llm_suggestor.suggest_entities(current_snippet)
    # decisions[i] = {"accept": bool, "label": str, "chosen_occurrences": [(start,end), ...]}
    # Defaults to ALL occurrences: an unlabelled repeat mention becomes a
    # training example saying "this is not an entity".
    st.session_state.decisions = []
    for s in st.session_state.suggestions:
        st.session_state.decisions.append({
            "accept": bool(s["occurrences"]),  # default-check only if it actually exists in text
            "label": s["label"],
            "chosen_occurrences": list(s["occurrences"])
        })
    st.session_state.manual_additions = []  # user-added entities not suggested by LLM

suggestions = st.session_state.suggestions
decisions = st.session_state.decisions

# ── Build current accepted spans for highlighting preview ──────────────
def build_preview_html(text, spans_labels):
    # spans_labels: list of (start, end, label), non-overlapping assumed
    spans_labels = sorted(spans_labels, key=lambda x: x[0])
    out = []
    cursor = 0
    colors = {
        "PERSON": "#cce5ff", "GPE": "#d4f7d4", "CREATURE": "#ffe0cc",
        "FACTION": "#e6ccff", "TITLE": "#fff3cc", "ARTIFACT": "#ffd6e0",
        "WORLD_RULE": "#d6f5f5"
    }
    for start, end, label in spans_labels:
        if start < cursor:
            continue  # skip overlaps defensively
        out.append(html_lib.escape(text[cursor:start]))
        color = colors.get(label, "#eeeeee")
        out.append(
            f'<span style="background-color:{color}; padding:1px 3px; border-radius:3px;">'
            f'{html_lib.escape(text[start:end])}<sub>[{label}]</sub></span>'
        )
        cursor = end
    out.append(html_lib.escape(text[cursor:]))
    return "".join(out)

accepted_spans = []
for d in decisions:
    if d["accept"]:
        for occ in d["chosen_occurrences"]:
            accepted_spans.append((occ[0], occ[1], d["label"]))
for m in st.session_state.manual_additions:
    accepted_spans.append((m["start"], m["end"], m["label"]))

st.markdown("### Snippet preview")
st.markdown(
    f'<div style="line-height:1.8; padding:12px; border:1px solid #ddd; border-radius:6px;">'
    f'{build_preview_html(current_snippet, accepted_spans)}</div>',
    unsafe_allow_html=True
)

st.markdown("### Suggested entities")

if not suggestions:
    st.info("LLM suggested no entities for this snippet.")

for i, s in enumerate(suggestions):
    with st.container(border=True):
        if s.get("is_error"):
            st.error(f"LLM call failed: {s.get('error', 'unknown error')}")
            with st.expander("Raw model output (for debugging)"):
                st.code(s.get("raw_preview", ""))
            st.caption("This snippet has no usable suggestions. Fix the issue above, then use "
                       "the sidebar Prev/Next to reload, or add entities manually below.")
            continue

        cols = st.columns([3, 2, 2, 2])
        cols[0].write(f"**\"{s['text']}\"**")

        if not s["occurrences"]:
            cols[1].error("Not found verbatim in text — hallucinated, cannot accept")
            decisions[i]["accept"] = False
            continue

        new_label = cols[1].selectbox(
            "Label", LABELS, index=LABELS.index(decisions[i]["label"]),
            key=f"label_select_{st.session_state.snippet_index}_{i}"
        )
        decisions[i]["label"] = new_label

        if len(s["occurrences"]) > 1:
            occ_options = [f"All {len(s['occurrences'])} occurrences"] +                           [f"only pos {o[0]}-{o[1]}" for o in s["occurrences"]]
            chosen_idx = cols[2].selectbox(
                "Which occurrence?", range(len(occ_options)),
                format_func=lambda x, opts=occ_options: opts[x],
                key=f"occ_select_{st.session_state.snippet_index}_{i}"
            )
            decisions[i]["chosen_occurrences"] = (
                list(s["occurrences"]) if chosen_idx == 0 else [s["occurrences"][chosen_idx - 1]]
            )
        else:
            cols[2].caption(f"pos {s['occurrences'][0][0]}-{s['occurrences'][0][1]}")

        decisions[i]["accept"] = cols[3].checkbox(
            "Accept", value=decisions[i]["accept"],
            key=f"accept_check_{st.session_state.snippet_index}_{i}"
        )

# ── Manual addition (things the LLM missed) ─────────────────────────────
st.markdown("### Add a missed entity")
with st.form(key=f"manual_add_{st.session_state.snippet_index}"):
    mcol1, mcol2, mcol3 = st.columns([3, 2, 1])
    manual_text = mcol1.text_input("Exact text (must match snippet verbatim)")
    manual_label = mcol2.selectbox("Label", LABELS, key="manual_label_select")
    submitted = mcol3.form_submit_button("Add")

    if submitted and manual_text:
        occs = llm_suggestor.find_all_occurrences(current_snippet, manual_text)
        if not occs:
            st.error("That exact text wasn't found in the snippet — check spelling/case.")
        else:
            # every occurrence, same reasoning as for suggestions
            st.session_state.manual_additions.extend(
                {"start": a, "end": b, "label": manual_label} for a, b in occs
            )
            st.rerun()

if st.session_state.manual_additions:
    st.write("Manually added:")
    for m in st.session_state.manual_additions:
        st.text(f"  {current_snippet[m['start']:m['end']]!r} -> {m['label']}")

# ── Save and advance ─────────────────────────────────────────────────────
st.divider()
if st.button("Save annotations & go to next snippet", type="primary"):
    final_labels = [
        {"start": occ[0], "end": occ[1], "label": d["label"]}
        for d in decisions if d["accept"]
        for occ in d["chosen_occurrences"]
    ]
    final_labels.extend([
        {"start": m["start"], "end": m["end"], "label": m["label"]}
        for m in st.session_state.manual_additions
    ])
    final_labels = llm_suggestor.drop_overlapping(final_labels)

    storage.save_snippet_annotation(selected_book, current_snippet, final_labels)

    next_index = min(st.session_state.snippet_index + 1, total - 1)
    storage.save_progress(selected_book, next_index)
    st.session_state.snippet_index = next_index
    st.session_state.suggestions = None
    st.rerun()