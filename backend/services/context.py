"""Story text around a sentence, so suggestions can fit what comes before and after."""


def surrounding_text(chapter_text: str, sentence: str, chars: int = 300) -> str:
    """
    The sentence plus about `chars` characters on each side, cut at word
    boundaries, with "…" where text was trimmed. Falls back to the sentence
    alone if it can't be found (e.g. the chapter was edited).
    """
    idx = chapter_text.find(sentence)
    if idx == -1:
        return sentence

    start = max(0, idx - chars)
    end = min(len(chapter_text), idx + len(sentence) + chars)
    if start > 0:
        cut = chapter_text.find(" ", start, idx)
        start = cut + 1 if cut != -1 else idx
    if end < len(chapter_text):
        cut = chapter_text.rfind(" ", idx + len(sentence), end)
        end = cut if cut != -1 else idx + len(sentence)

    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(chapter_text) else ""
    return prefix + chapter_text[start:end].strip() + suffix
