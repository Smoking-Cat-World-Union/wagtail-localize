"""
Carrying translations over when a source string changes.

A `StringTranslation` is keyed on the exact source `String`, so any edit to a
sentence (a reworded word, an added <b>, a space swapped for a no-break space)
produces a new `String` with no translation, and the target page falls back to
the untranslated source text. The functions here decide which new strings are
the edited version of which older ones, so that the existing translation can
be reused and flagged as outdated.

Everything in this module is pure: it works on plain strings, with no database.
"""

import re

from difflib import SequenceMatcher

from bs4 import BeautifulSoup


# Minimum share of words two source strings must have in common for the newer one to be
# treated as an edit of the older one (`WAGTAILLOCALIZE_OUTDATED_SIMILARITY_THRESHOLD`).
DEFAULT_OUTDATED_SIMILARITY_THRESHOLD = 0.5

OUTDATED_KIND_FORMATTING = "formatting"
OUTDATED_KIND_TEXT = "text"

# Result of `classify_change` for a change that does not alter what the reader sees
# or what the translator needs to redo, so the translation is reused unmarked.
SPACING = "spacing"


def normalise_spacing(text):
    """Turns every run of whitespace, no-break spaces included, into one space."""
    # str.split() with no argument already splits on U+00A0; only the entity needs help.
    return " ".join(text.replace("&nbsp;", " ").split())


LINE_BREAK_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
INLINE_TAG_RE = re.compile(r"<[^>]*>")


def strip_inline_tags(text):
    """Removes inline HTML tags (<b>, <a id="a1">, <br/> ...), keeping their text."""
    return INLINE_TAG_RE.sub("", LINE_BREAK_RE.sub(" ", text))


def comparable_text(data):
    """The text a reader sees: no tags, one kind of whitespace."""
    return normalise_spacing(strip_inline_tags(data))


def similarity(new_data, old_data):
    """
    How much of the reader-visible text two source strings share, from 0 to 1.

    Compares word sequences with difflib's SequenceMatcher: it is stdlib, honours
    word order (a reordered sentence is a different sentence) and, unlike a bag of
    words, ignores nothing that repeats.
    """
    return word_ratio(comparable_text(new_data), comparable_text(old_data))


def word_ratio(text_a, text_b):
    return SequenceMatcher(None, text_a.split(), text_b.split()).ratio()


def classify_change(new_data, old_data, threshold):
    """
    Says how the source string `old_data` changed into `new_data`.

    Returns `SPACING`, `OUTDATED_KIND_FORMATTING`, `OUTDATED_KIND_TEXT`, or None when
    the strings are too different to be considered the same sentence.
    """
    if normalise_spacing(new_data) == normalise_spacing(old_data):
        return SPACING
    if comparable_text(new_data) == comparable_text(old_data):
        return OUTDATED_KIND_FORMATTING
    if similarity(new_data, old_data) >= threshold:
        return OUTDATED_KIND_TEXT
    return None


def pair_changes(new_strings, orphans, threshold):
    """
    Matches new source strings with the older strings they were edited from.

    A context (block path) can hold several strings, e.g. the paragraphs of one rich
    text field, so which old sentence became which new one is decided by similarity.

    Args:
        new_strings: list of (key, data) for strings that have no translation yet.
        orphans: list of (key, data) for strings that have a translation but are no
            longer part of the source, most recently updated first.
        threshold: the minimum `similarity` for a change to count as an edit.

    Returns:
        list of (new_key, orphan_key, kind), `kind` as in `classify_change`. Best
        matches are taken first and every orphan is used at most once. Between
        equally good orphans, the one listed first wins.
    """
    candidates = []
    for new_index, (new_key, new_data) in enumerate(new_strings):
        for orphan_index, (orphan_key, orphan_data) in enumerate(orphans):
            kind = classify_change(new_data, orphan_data, threshold)
            if kind is None:
                continue
            # Compare the visible text first; the markup-aware score only separates
            # a pure spacing change from a formatting one with the same text.
            score = (
                similarity(new_data, orphan_data),
                word_ratio(normalise_spacing(new_data), normalise_spacing(orphan_data)),
            )
            candidates.append(
                (score, new_index, orphan_index, new_key, orphan_key, kind)
            )

    # Highest score first; ties go to the orphan listed first, then the earlier new string.
    candidates.sort(key=lambda c: (-c[0][0], -c[0][1], c[2], c[1]))

    pairs = []
    used_new = set()
    used_orphans = set()
    for _score, new_index, orphan_index, new_key, orphan_key, kind in candidates:
        if new_index in used_new or orphan_index in used_orphans:
            continue
        used_new.add(new_index)
        used_orphans.add(orphan_index)
        pairs.append((new_key, orphan_key, kind))
    return pairs


def remap_links(translation, old_source, new_source, old_attrs, new_attrs):
    """
    Makes the <a> ids of a carried-over translation point at the right links.

    Link ids are numbered by position within a string (a1, a2 ...), and the real
    attributes (href) live beside the segment. When an edit removes or adds a link
    before another one, the surviving link gets a different id, so keeping the
    translation's ids would send its link text to the wrong target. Also, a
    translation may only use ids its source has (`validate_translation_links`),
    otherwise it is flagged as an error and not used.

    Args:
        translation: the translated string to carry over.
        old_source, new_source: the source strings it was written for / is carried to.
        old_attrs, new_attrs: id -> HTML attributes of each source string, or None for
            the old one when its segment is gone and the attributes are unknown.

    Each link is matched by its attributes to a link of the new string, in order,
    every new link used once, and gets its id. A link with no match is unwrapped (its
    text stays). With unknown old attributes nothing can be matched, so links are kept
    only when old and new strings hold the same link texts under the same ids, and
    are all unwrapped otherwise: a missing link beats one to the wrong target.
    Markup is returned untouched when no link needs to change.
    """
    soup = BeautifulSoup(translation, "html.parser")
    links = [link for link in soup.find_all("a") if link.get("id")]
    if not links:
        return translation

    if old_attrs is None:
        if same_link_layout(old_source, new_source):
            return translation
        new_ids = {}
    else:
        new_ids = match_links(links, old_attrs, new_attrs)

    changed = False
    for link in links:
        new_id = new_ids.get(link["id"])
        if new_id is None:
            link.unwrap()
            changed = True
        elif new_id != link["id"]:
            link["id"] = new_id
            changed = True
    return str(soup) if changed else translation


def same_link_layout(old_source, new_source):
    """
    True when both strings hold the same links, each with the same text under the
    same id. Without the attributes this is the only sign that an id still means
    the same link: a swap of two links keeps the ids but not the texts under them.
    """
    return link_texts(old_source) == link_texts(new_source)


def link_texts(source):
    links = BeautifulSoup(source, "html.parser").find_all("a")
    return [(link.get("id"), normalise_spacing(link.get_text())) for link in links]


def match_links(links, old_attrs, new_attrs):
    """Maps each link's old id to the id of the unused new link with equal attributes."""
    unused_ids = [link_id for link_id in new_attrs if link_id.startswith("a")]
    new_ids = {}
    for link in links:
        wanted = old_attrs.get(link["id"])
        if wanted is None:
            continue
        for candidate in unused_ids:
            if new_attrs[candidate] == wanted:
                new_ids[link["id"]] = candidate
                unused_ids.remove(candidate)
                break
    return new_ids


DIFF_SAME = "same"
DIFF_ADDED = "added"
DIFF_REMOVED = "removed"

# A token is an HTML tag, a run of whitespace (no-break spaces included) or a word.
# Tags are kept whole so that an added <b> is one highlighted piece, not three.
DIFF_TOKEN_RE = re.compile(r"<[^>]*>|\s+|[^\s<]+|<")


def source_diff(old, new):
    """
    Word-level diff of an older source string against its current version.

    Args:
        old, new: source strings as stored in `String.data`, inline tags included.

    Returns:
        list of [kind, text] pieces, `kind` being "same", "added" (only in `new`) or
        "removed" (only in `old`). Joining the "same" and "added" texts gives `new`;
        a replaced run lists its "removed" piece before its "added" one. Adjacent
        pieces of one kind are merged. The text is raw: tags stay tags-as-text.
    """
    old_tokens = DIFF_TOKEN_RE.findall(old)
    new_tokens = DIFF_TOKEN_RE.findall(new)
    matcher = SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)

    pieces = []

    def add(kind, tokens):
        text = "".join(tokens)
        if not text:
            return
        if pieces and pieces[-1][0] == kind:
            pieces[-1][1] += text
        else:
            pieces.append([kind, text])

    for opcode, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if opcode == "equal":
            add(DIFF_SAME, new_tokens[new_start:new_end])
            continue
        add(DIFF_REMOVED, old_tokens[old_start:old_end])
        add(DIFF_ADDED, new_tokens[new_start:new_end])
    return pieces
