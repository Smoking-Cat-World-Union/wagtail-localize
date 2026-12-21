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
import unicodedata

from collections import Counter, namedtuple
from difflib import SequenceMatcher

from bs4 import BeautifulSoup


# Minimum share of words two source strings must have in common for the newer one to be
# treated as an edit of the older one (`WAGTAILLOCALIZE_OUTDATED_SIMILARITY_THRESHOLD`).
DEFAULT_OUTDATED_SIMILARITY_THRESHOLD = 0.5

# The same share for text that was moved to another block and edited at once
# (`WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD`). Higher, because nothing
# but the words themselves says that the two strings belong together.
DEFAULT_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD = 0.8

# Shorter strings are never matched by similarity across blocks: two photo captions that
# differ only in the name share as many of their words as a real edit does.
CROSS_BLOCK_MIN_WORDS = 8

OUTDATED_KIND_FORMATTING = "formatting"
OUTDATED_KIND_TEXT = "text"

# Result of `classify_change` for a change that does not alter what the reader sees
# or what the translator needs to redo, so the translation is reused unmarked.
SPACING = "spacing"


# Soft hyphen, zero width space, zero width non-joiner and joiner, word joiner, BOM.
# Invisible to the reader, so an edit that only adds or removes one is no edit at all.
INVISIBLE_RE = re.compile(
    "[" + "".join(map(chr, (0xAD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF))) + "]"
)


def normalise_spacing(text):
    """
    Turns every run of whitespace, no-break spaces included, into one space.

    Letters are composed (NFC) and invisible characters dropped first, so two strings
    that read the same compare equal.
    """
    composed = INVISIBLE_RE.sub("", unicodedata.normalize("NFC", text))
    # str.split() with no argument already splits on U+00A0; only the entity needs help.
    return " ".join(composed.replace("&nbsp;", " ").split())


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


# A source string in the forms the comparisons need, so that a string compared with many
# others is not normalised again for each of them.
Comparable = namedtuple("Comparable", "spacing text words")


def comparable(data):
    text = comparable_text(data)
    return Comparable(normalise_spacing(data), text, text.split())


def classify_change(new, old, threshold):
    """
    Says how the source string `old` changed into `new`, both given as `Comparable`.

    Returns `SPACING`, `OUTDATED_KIND_FORMATTING`, `OUTDATED_KIND_TEXT`, or None when
    the strings are too different to be considered the same sentence.
    """
    if new.spacing == old.spacing:
        return SPACING
    if new.text == old.text:
        return OUTDATED_KIND_FORMATTING
    if shares_enough_words(new.words, old.words, threshold):
        return OUTDATED_KIND_TEXT
    return None


def shares_enough_words(words_a, words_b, threshold):
    matcher = SequenceMatcher(None, words_a, words_b)
    # The quick ratios are cheap upper bounds, so most unrelated pairs stop there.
    return (
        matcher.real_quick_ratio() >= threshold
        and matcher.quick_ratio() >= threshold
        and matcher.ratio() >= threshold
    )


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
    comparable_orphans = [comparable(orphan_data) for _key, orphan_data in orphans]
    for new_index, (new_key, new_data) in enumerate(new_strings):
        comparable_new = comparable(new_data)
        for orphan_index, (orphan_key, orphan_data) in enumerate(orphans):
            kind = classify_change(
                comparable_new, comparable_orphans[orphan_index], threshold
            )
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


Recipient = namedtuple("Recipient", "key context_key context_path data")
Donor = namedtuple(
    "Donor",
    "key context_key context_path data is_orphan removed_now is_outdated is_original updated_at",
)

# The strings held before a sync: a set of (context key, data), and how many of them
# each (context key, visible text) has
Previous = namedtuple("Previous", "strings texts")

# Tiers 1 and 2 of `plan_carry_over`: exact matches by text, strongest first.
EXACT_TIERS = (
    (SPACING, normalise_spacing),
    (OUTDATED_KIND_FORMATTING, comparable_text),
)


def plan_carry_over(
    recipients, donors, kept, previous, threshold, cross_block_threshold
):
    """
    Decides which translation each untranslated string of an object is carried from.

    The whole object is matched at once, strongest tier first, so a block's exact twin
    elsewhere in the object always beats a fuzzy match inside the block. Otherwise a
    block that lost its sentence to an edit could spend an orphan on a weak fuzzy match
    while the exact twin of that sentence, in another block, stays untranslated. For the
    same reason an orphan used by an exact match is not also offered to a fuzzy one,
    unless it is a kept original.
    Text that was moved and reworded in one edit comes last, under its own threshold.

    Among equally strong exact donors the first wins (see `donor_preference`). A kept
    original (`is_original`) is an exact donor only for a string this sync added (see
    `may_serve_exact`). In the similarity tiers it competes like any donor, but the pairs
    it takes are dropped (see `drop_kept_original_similarity_pairs`).

    Args:
        recipients: list of (key, context_key, context_path, data) for the current
            strings that have no translation in the locale.
        donors: list of (key, context_key, context_path, data, is_orphan, removed_now,
            is_outdated, is_original, updated_at) for every translation of the object in
            the locale. An orphan's (context, string) is no longer current. An original is
            a kept source text: its translation is the source text itself.
        kept: list of (context_key, data) for the current strings that are not
            recipients, because they already have a row in the locale.
        previous: list of (context_key, data) for every string the object held before
            this sync, translated or not.
        threshold: the minimum `similarity` for an edit within one block.
        cross_block_threshold: the minimum `similarity` for an edit of moved text.

    Returns:
        list of (recipient_key, donor_key, kind), `kind` as in `classify_change`.
    """
    recipients = [Recipient(*row) for row in recipients]
    donors = [Donor(*row) for row in donors]

    exact = exact_pairs(recipients, donors, previous)
    originals = {donor.key for donor in donors if donor.is_original}
    # A kept original that was only copied to other blocks stays in the running, unlike a
    # translation: its own string may have been reworded in place in the same edit
    blocks = {row.key: row.context_key for row in [*recipients, *donors]}
    not_followed = originals - {
        donor_key
        for recipient_key, donor_key, _kind in exact
        if blocks[recipient_key] == blocks[donor_key]
    }
    similar = same_block_fuzzy_pairs(
        recipients, donors, served_by(exact), used_by(exact) - not_followed, threshold
    )
    # Pairs dropped at the end still count as served and used up to here
    matched = exact + similar
    similar += cross_block_fuzzy_pairs(
        recipients,
        donors,
        kept,
        previous,
        served_by(matched),
        used_by(matched),
        threshold,
        cross_block_threshold,
    )
    return exact + drop_kept_original_similarity_pairs(similar, originals)


def served_by(pairs):
    return {recipient_key for recipient_key, _donor_key, _kind in pairs}


def used_by(pairs):
    return {donor_key for _recipient_key, donor_key, _kind in pairs}


def exact_pairs(recipients, donors, previous):
    """
    Exact matches by text, strongest tier first; `previous` as in `plan_carry_over`.
    """
    previous = Previous(
        strings=set(previous),
        texts=Counter((key, comparable_text(data)) for key, data in set(previous)),
    )
    # Grouped by the loosest tier's text, so each recipient is a lookup
    donors_by_text = group_by_text(donors, comparable_text)
    pairs = []
    for recipient in recipients:
        candidates = [
            donor
            for donor in donors_by_text.get(comparable_text(recipient.data), [])
            if may_serve_exact(recipient, donor, previous)
        ]
        # A string's own mark follows it before a translation from elsewhere is tried
        own_marks = [
            donor for donor in candidates if is_own_mark(recipient, donor, previous)
        ]
        for kind, text_of in EXACT_TIERS:
            matches = [
                donor
                for donor in own_marks or candidates
                if text_of(donor.data) == text_of(recipient.data)
            ]
            if matches:
                best = donor_preference(recipient, matches)[0]
                pairs.append((recipient.key, best.key, kind))
                break
    return pairs


def is_own_mark(recipient, donor, previous):
    """
    Whether `donor` is the mark of the string that this sync edited into `recipient`.

    Two strings of a block can differ in formatting only. Then just the same formatting
    tells which of them was edited; after a formatting change neither mark is anyone's
    own, as a string left waiting beats one wrongly marked as done.
    """
    if not (
        donor.is_original
        and donor.removed_now
        and donor.context_key == recipient.context_key
    ):
        return False
    text = comparable_text(recipient.data)
    return (
        normalise_spacing(donor.data) == normalise_spacing(recipient.data)
        or previous.texts[(recipient.context_key, text)] == 1
    )


def may_serve_exact(recipient, donor, previous):
    """
    Whether `donor` may give its translation to `recipient` as an exact match.

    A real translation always may. A kept original may follow its own string through an
    edit, or serve text that is new to the recipient's block. Text the block already held
    without a mark had it undone, or never got one, so no other string that still keeps
    the same text may mark it.
    """
    if not donor.is_original:
        return True
    if is_own_mark(recipient, donor, previous):
        return (recipient.context_key, recipient.data) not in previous.strings
    text = comparable_text(recipient.data)
    return (recipient.context_key, text) not in previous.texts


def drop_kept_original_similarity_pairs(pairs, originals):
    """
    Removes the similarity pairs whose donor is one of the kept `originals` (keys).

    Originals compete in the similarity tiers like any donor, so a reworded sentence that
    was kept waits for a translator instead of taking a less similar older translation.
    A translation written for a closer text still wins. The recipient stays served while
    planning, so no later tier takes it either. Every kind is dropped, not only text: a
    spacing or formatting match of a kept original here is one the exact tiers refused.
    """
    return [
        (recipient_key, donor_key, kind)
        for recipient_key, donor_key, kind in pairs
        if donor_key not in originals
    ]


def group_by_text(donors, text_of):
    """text -> the donors with that text, in input order."""
    groups = {}
    for donor in donors:
        groups.setdefault(text_of(donor.data), []).append(donor)
    return groups


def donor_preference(recipient, donors):
    """
    The donors in the order `recipient` should take them, first one wins.

    Ranked by, most important first: not outdated; a real translation over a kept
    original; an orphan removed by this very edit, then live strings, then older orphans;
    the longest block path shared with the recipient; the most recently updated. Each
    rule is a stable sort, applied least important first, so the last pass decides.
    """
    ordered = sorted(donors, key=lambda donor: donor.updated_at, reverse=True)
    ordered.sort(
        key=lambda donor: -shared_path_depth(recipient.context_path, donor.context_path)
    )
    ordered.sort(key=removal_rank)
    ordered.sort(key=lambda donor: donor.is_original)
    ordered.sort(key=lambda donor: donor.is_outdated)
    return ordered


def removal_rank(donor):
    if donor.removed_now:
        return 0
    if not donor.is_orphan:
        return 1
    return 2


def shared_path_depth(path_a, path_b):
    """How many leading dot-separated components two context paths have in common."""
    depth = 0
    for part_a, part_b in zip(path_a.split("."), path_b.split("."), strict=False):
        if part_a != part_b:
            break
        depth += 1
    return depth


def same_block_fuzzy_pairs(recipients, donors, served, used_donors, threshold):
    """
    Fuzzy matches inside each block, from the orphans that are not in `used_donors`.

    Live strings never take part: a live string is still in the source, so it is
    another sentence, not an older version of this one. A kept original does take part,
    and its pair is dropped at the end of `plan_carry_over`.
    """
    pairs = []
    for context_key in dict.fromkeys(recipient.context_key for recipient in recipients):
        new_strings = [
            (recipient.key, recipient.data)
            for recipient in recipients
            if recipient.context_key == context_key and recipient.key not in served
        ]
        orphans = sorted(
            (
                donor
                for donor in donors
                if donor.is_orphan
                and donor.context_key == context_key
                and donor.key not in used_donors
            ),
            key=lambda donor: donor.updated_at,
            reverse=True,
        )
        pairs += pair_changes(
            new_strings=new_strings,
            orphans=[(donor.key, donor.data) for donor in orphans],
            threshold=threshold,
        )
    return pairs


def cross_block_fuzzy_pairs(
    recipients,
    donors,
    kept,
    previous,
    served,
    used_donors,
    threshold,
    cross_block_threshold,
):
    """
    Fuzzy matches for text moved to another block and reworded before the next sync.

    Only strings this very sync removed take part, and only when no other version of
    them was in the object before the sync, is settled in it now, or is in their own
    block. Next to a second version, a similar new string is as likely a duplicate that
    differs on purpose (another date or name) as the moved text. Settled strings are the
    `kept` ones and the recipients an earlier tier has served.

    What counts as another version follows the two thresholds: the cross-block one
    elsewhere, the lower of both in the string's own block. Several new versions in other
    blocks are not told apart: the closest one takes the translation. A kept original
    does take part, and its pair is dropped at the end of `plan_carry_over`.
    """
    unserved = [recipient for recipient in recipients if recipient.key not in served]
    new_strings = [
        (recipient.key, recipient.data)
        for recipient in unserved
        if is_long_enough_to_move(recipient.data)
    ]
    if not new_strings:
        return []

    settled = kept + [
        (recipient.context_key, recipient.data)
        for recipient in recipients
        if recipient.key in served
    ]
    # A set, as a string that did not change is in both lists
    others = [
        (context_key, data, comparable(data).words)
        for context_key, data in {*settled, *previous}
    ]
    unserved_words = {}  # context key -> words of each unserved string of the block
    for recipient in unserved:
        unserved_words.setdefault(recipient.context_key, []).append(
            comparable(recipient.data).words
        )
    own_block_threshold = min(threshold, cross_block_threshold)

    def has_other_version(donor):
        words = comparable(donor.data).words
        own_block = [
            other_words
            for context_key, data, other_words in others
            if context_key == donor.context_key and data != donor.data
        ] + unserved_words.get(donor.context_key, [])
        elsewhere = [
            other_words
            for context_key, _data, other_words in others
            if context_key != donor.context_key
        ]
        return any(
            shares_enough_words(other_words, words, own_block_threshold)
            for other_words in own_block
        ) or any(
            shares_enough_words(other_words, words, cross_block_threshold)
            for other_words in elsewhere
        )

    removed = sorted(
        (
            donor
            for donor in donors
            if donor.removed_now
            and donor.key not in used_donors
            and is_long_enough_to_move(donor.data)
            and not has_other_version(donor)
        ),
        key=lambda donor: donor.updated_at,
        reverse=True,
    )
    return pair_changes(
        new_strings=new_strings,
        orphans=[(donor.key, donor.data) for donor in removed],
        threshold=cross_block_threshold,
    )


def is_long_enough_to_move(data):
    return len(comparable_text(data).split()) >= CROSS_BLOCK_MIN_WORDS
