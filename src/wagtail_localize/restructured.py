"""
Carrying a translation over when paragraphs were merged or split.

A `String` is one paragraph. When an edit joins two paragraphs into one, or splits one
into two, the translation of the old paragraphs is reused for the new ones. The planner
(`outdated.plan_carry_over`) describes each reuse as a `Carry`: the new string, and the
old paragraphs (`Part`s) it takes text from, in reading order.

Everything in this module is pure: it works on plain strings, with no database.
"""

import re

from collections import namedtuple

from .outdated_text import (
    INVISIBLE_RE,
    OUTDATED_KIND_FORMATTING,
    comparable_text,
)


# A donor's source text and translation, or a piece of both
Part = namedtuple("Part", "donor_key source translation")

# The new string `recipient_key` takes its translation from `parts`, in reading order
Carry = namedtuple("Carry", "recipient_key parts kind")


def whole_donor(donor):
    return Part(donor.key, donor.data, donor.translation)


def merge_carries(recipients, donors, previous, served, used):
    """
    Merges of paragraphs that were joined into one, from the donors not yet `used`.

    A recipient is merged from the donors whose visible texts, joined with one space, make
    up its visible text; where several donors could serve a part, the one `donor_preference`
    ranks first for this recipient does. `served` and `used` are the recipient keys and donor
    keys of the earlier tiers; `previous` is what the object held before the sync.

    Kept originals take no part: a merge would hide in a translation that a piece of it was
    kept on purpose, and the mark would be lost when the paragraphs are parted again.
    """
    index = words_index(
        [donor for donor in unused_removed(donors, used) if not donor.is_original]
    )
    carries = []
    taken = set()
    for recipient in added_recipients(recipients, previous, served):
        words = tuple(comparable_text(recipient.data).split())
        # Only the donors that can start a part of this recipient, in the order it takes them
        starting = {
            donor.key: donor
            for word in set(words)
            for donor, _words in index.get(word, ())
        }
        ranked = donor_preference(recipient, list(starting.values()))
        chain = cover(words, 0, words_index(ranked), frozenset(taken), ())
        if chain is None:
            continue
        taken.update(donor.key for donor in chain)
        carries.append(
            Carry(
                recipient.key,
                tuple(whole_donor(donor) for donor in chain),
                OUTDATED_KIND_FORMATTING,
            )
        )
    return carries


def unused_removed(donors, used):
    """The donors this sync removed, not outdated and not yet used by an earlier tier."""
    return [
        donor
        for donor in donors
        if donor.removed_now and not donor.is_outdated and donor.key not in used
    ]


def added_recipients(recipients, previous, served):
    """The recipients this sync added: not served yet, and not in `previous`."""
    previous_strings = set(previous)
    return [
        recipient
        for recipient in recipients
        if recipient.key not in served
        and (recipient.context_key, recipient.data) not in previous_strings
    ]


def words_index(donors):
    """First visible word -> the (donor, its visible words) pairs starting with it."""
    index = {}
    for donor in donors:
        words = tuple(comparable_text(donor.data).split())
        if words:
            index.setdefault(words[0], []).append((donor, words))
    return index


def cover(words, start, index, taken, chain):
    """
    The donors, in reading order, whose visible words cover `words` from `start` on.

    A chain of at least two donors; `taken` are the donor keys that may not be used.
    Backtracks, so a donor that is a prefix of another one still gets its turn.

    At each position only the first unused donor of each text is tried: donors with the same
    text are interchangeable, so the others would fail the same way, and repeated paragraphs
    in many blocks do not multiply the search.
    """
    if start == len(words):
        return chain if len(chain) >= 2 else None
    tried = set()
    for donor, donor_words in index.get(words[start], ()):
        end = start + len(donor_words)
        if (
            donor.key in taken
            or donor_words in tried
            or words[start:end] != donor_words
        ):
            continue
        tried.add(donor_words)
        found = cover(words, end, index, taken | {donor.key}, (*chain, donor))
        if found is not None:
            return found
    return None


# A recipient is a part of a split only with at least this many words: shorter pieces
# match too many paragraphs by chance to be told apart from a sentence that was reworded.
SPLIT_MIN_WORDS = 3

# How much the share of visible text before a cut may differ between source and translation:
# the two texts may be longer or shorter in different places, but not much.
SPLIT_SHARE_TOLERANCE = 0.15

SENTENCE_END_CHARS = ".!?\u2026"
# Closing quotes and brackets that may stand between a sentence end and the space after it
SENTENCE_CLOSER_CHARS = "\"'\u201c\u201d\u2019\u00bb)]"

LINE_BREAK_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
TAG_NAME_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z][\w-]*)")
# One unit of a string: a tag, a run of whitespace (no-break spaces included), an invisible
# character, or one other character
UNIT_RE = re.compile(
    rf"(?P<tag><[^>]*>)|(?P<space>(?:\s|&nbsp;)+)|(?P<skip>{INVISIBLE_RE.pattern})|(?P<char>.)",
    re.DOTALL,
)
EDGE_BREAKS_RE = re.compile(
    r"^(?:\s|&nbsp;|<br\s*/?>)+|(?:\s|&nbsp;|<br\s*/?>)+$", re.IGNORECASE
)

CHAR = "char"
SPACE = "space"
BREAK = "break"

# A visible character, a whitespace run or a line break, with the raw offsets it spans and
# how many inline tags are open after it
Item = namedtuple("Item", "kind char start end depth")

# A sentence of a string: raw offsets, its visible text, and whether no inline tag is open
# where it starts (the cut before it is clean)
Sentence = namedtuple("Sentence", "start end text clean_start")


def sentences_of(raw):
    """
    Splits a string into sentences at the sentence boundaries of its visible text.

    A boundary is a sentence terminator, closing quotes and brackets (set apart by a space
    or not), then whitespace, when the next visible character is neither a lowercase letter
    nor a digit; or a <br>. Cuts fall after the whitespace, so the closing tags before it
    stay with their sentence.
    """
    cuts = sentence_cuts(raw)
    starts = [0] + [offset for offset, _clean in cuts]
    ends = starts[1:] + [len(raw)]
    clean = [True] + [clean for _offset, clean in cuts]
    return [
        Sentence(start, end, comparable_text(raw[start:end]), ok)
        for start, end, ok in zip(starts, ends, clean, strict=True)
    ]


def sentence_cuts(raw):
    """(raw offset, whether no inline tag is open there) for each sentence boundary."""
    items = visible_items(raw)
    cuts = []
    for index, item in enumerate(items):
        if index == 0 or item.kind == CHAR:
            continue
        following = next_visible(items, index)
        if following is None or following.kind != CHAR:
            continue
        if item.kind == BREAK or is_sentence_end(items, index, following.char):
            cuts.append((item.end, item.depth == 0))
    return cuts


def next_visible(items, index):
    """The first item after `index` that is not whitespace, or None."""
    for item in items[index + 1 :]:
        if item.kind != SPACE:
            return item
    return None


def is_sentence_end(items, index, following_char):
    """Whether the whitespace at `index` ends a sentence that was followed by `following_char`."""
    if following_char.islower() or following_char.isdigit():
        return False
    if is_spaced_closer(items, index + 1):
        return False
    before = index - 1
    while before >= 0 and is_closer(items[before]):
        # French sets a space inside its quotes: "Prague. \u00bb"
        before -= 2 if is_spaced_closer(items, before) else 1
    return (
        before >= 0
        and items[before].kind == CHAR
        and items[before].char in SENTENCE_END_CHARS
    )


def is_closer(item):
    return item.kind == CHAR and item.char in SENTENCE_CLOSER_CHARS


def is_spaced_closer(items, index):
    """Whether a closing quote or bracket stands at `index` with whitespace on both sides."""
    return (
        is_closer(items[index])
        and items[index - 1].kind == SPACE
        and (index + 1 == len(items) or items[index + 1].kind != CHAR)
    )


def visible_items(raw):
    """The visible items of `raw`, tags kept apart, whitespace runs merged."""
    items = []
    stack = ()
    for unit in UNIT_RE.finditer(raw):
        kind = unit.lastgroup
        if kind == "tag":
            if LINE_BREAK_TAG_RE.fullmatch(unit.group()):
                items.append(Item(BREAK, " ", unit.start(), unit.end(), len(stack)))
            else:
                stack = updated_stack(stack, unit.group())
        elif kind == "space":
            if items and items[-1].kind == SPACE:
                items[-1] = items[-1]._replace(end=unit.end(), depth=len(stack))
            else:
                items.append(Item(SPACE, " ", unit.start(), unit.end(), len(stack)))
        elif kind == "char":
            items.append(Item(CHAR, unit.group(), unit.start(), unit.end(), len(stack)))
    return items


def updated_stack(stack, tag):
    """The names of the inline tags open after `tag`; void and self-closing tags open none."""
    name = TAG_NAME_RE.match(tag)
    if name is None or tag.endswith("/>"):
        return stack
    tag_name = name.group(2).lower()
    if not name.group(1):
        return (*stack, tag_name)
    if tag_name not in stack:
        return stack
    last = len(stack) - 1 - stack[::-1].index(tag_name)
    return stack[:last] + stack[last + 1 :]


def trim_edges(raw):
    """A piece of a string without the whitespace and line breaks at its edges."""
    return EDGE_BREAKS_RE.sub("", raw)


def split_carries(recipients, donors, previous, served, used):
    """
    Splits of one paragraph into the paragraphs that replaced it, from the donors not `used`.

    Returns `(carries, used_donor_keys)`. A recipient is a part of a donor when its
    visible text is a run of whole sentences of the donor (see `sentences_of`), and it has
    at least `SPLIT_MIN_WORDS` words. Each recipient is a part of one donor only: the donor
    of its own block when that holds it, see `owners_of`. Parts do not overlap, and the whole
    paragraph is not a part. A split of a translated donor is carried only when the cuts it
    needs are safe (see `cuts_allowed`). Two or more parts that cannot be cut block the donor
    and its recipients: they are served, with no carry, and stay out of the later tiers.

    A donor cut into a single part is not used up: its remaining text may still match it by
    similarity, so only the donors returned as used are kept out of the later tiers.
    """
    candidates = unused_removed(donors, used)
    free = added_recipients(recipients, previous, served)
    targets = {recipient.key: comparable_text(recipient.data) for recipient in free}
    visible = {donor.key: comparable_text(donor.data) for donor in candidates}
    sentences = {}  # donor key -> its sentences, made when a recipient is a part of it
    owners = owners_of(free, candidates, targets, visible, sentences)
    carries = []
    used_donors = set()
    for donor in candidates:
        assigned = [
            recipient for recipient in free if owners.get(recipient.key) == donor.key
        ]
        if not assigned:
            continue
        donor_sentences = sentences[donor.key]
        spans = parts_of(donor_sentences, assigned, targets)
        if not spans:
            continue
        if donor.is_original:
            carries += [
                split_carry(recipient, donor, donor_sentences, first, last, None)
                for recipient, first, last in spans
            ]
        else:
            translated = sentences_of(donor.translation)
            cuts = cuts_needed(spans, len(donor_sentences))
            if cuts_allowed(donor_sentences, translated, cuts):
                carries += [
                    split_carry(
                        recipient, donor, donor_sentences, first, last, translated
                    )
                    for recipient, first, last in spans
                ]
            elif len(spans) >= 2:
                carries += [
                    Carry(recipient.key, (), None) for recipient, _f, _l in spans
                ]
            else:
                continue
        if len(spans) >= 2:
            used_donors.add(donor.key)
    return carries, used_donors


def owners_of(recipients, donors, targets, visible, sentences):
    """
    The donor each recipient is a part of, by recipient key: the first donor of its own
    block holding the recipient's text as a run of sentences, else the first donor that
    does. Repeated text in several blocks is thus split from each block's own donor.

    `sentences` is filled with the sentences of each donor that holds some recipient's text.
    """
    owners = {}
    for recipient in recipients:
        target = targets[recipient.key]
        if not enough_words(target):
            continue
        holders = run_holders(donors, target, visible, sentences)
        holders.sort(key=lambda donor: donor.context_key != recipient.context_key)
        if holders:
            owners[recipient.key] = holders[0].key
    return owners


def enough_words(target):
    """Whether a visible text is long enough to be a part of a split, see `SPLIT_MIN_WORDS`."""
    return len(target.split()) >= SPLIT_MIN_WORDS


def run_holders(donors, target, visible, sentences):
    """
    The donors, in the order given, that hold `target` as a run of whole sentences (see
    `holds_run`). `visible` is the visible text of each donor by key: the plain `in` test
    on it comes first, so donors without the text are never split into sentences.
    """
    return [
        donor
        for donor in donors
        if target in visible[donor.key] and holds_run(donor, target, sentences)
    ]


def holds_run(donor, target, sentences):
    """Whether the donor's sentences have `target` as a run, not as all of its text."""
    if donor.key not in sentences:
        sentences[donor.key] = sentences_of(donor.data)
    return first_free_run(sentences[donor.key], target, []) is not None


# A string with no translation yet, keyed by whatever the caller uses to place it
Untranslated = namedtuple("Untranslated", "key context_key data")

# An orphaned translation: its source text, its translation, and when it was last updated
Orphan = namedtuple("Orphan", "key context_key data translation updated_at")


def earlier_translations(strings, donors):
    """
    The orphaned translation to start from for each untranslated string, as `{key: donor}`.

    A string takes the donor whose sentences hold its visible text as a run of whole
    sentences, but not as all of the donor's text: the translation of a paragraph that was
    split into the strings. Nothing is cut, so the donor's translation is the hint whole.
    The donors of the string's own block come first, then the most recently updated.
    """
    visible = {donor.key: comparable_text(donor.data) for donor in donors}
    sentences = {}  # donor key -> its sentences, made when it holds some string's text
    ordered = sorted(donors, key=lambda donor: donor.updated_at, reverse=True)
    hints = {}
    for string in strings:
        target = comparable_text(string.data)
        if not enough_words(target):
            continue
        holders = run_holders(ordered, target, visible, sentences)
        holders.sort(key=lambda donor: donor.context_key != string.context_key)
        if holders:
            hints[string.key] = holders[0]
    return hints


def parts_of(sentences, recipients, targets):
    """
    The `recipients` that are a run of whole sentences of the donor, as
    (recipient, first sentence, last sentence) in reading order, without overlaps.
    `targets` is the visible text of each recipient.
    """
    spans = []
    for recipient in recipients:
        target = targets[recipient.key]
        run = first_free_run(sentences, target, spans)
        if run is not None:
            spans.append((recipient, *run))
    return sorted(spans, key=lambda span: span[1])


def first_free_run(sentences, target, spans):
    """The first (first, last) sentence run whose visible text is `target` and no span holds."""
    count = len(sentences)
    for first in range(count):
        for last in range(first, count):
            if (first, last) == (0, count - 1):
                continue
            text = " ".join(sentence.text for sentence in sentences[first : last + 1])
            if len(text) > len(target):
                break
            if text == target and not overlaps(first, last, spans):
                return first, last
    return None


def overlaps(first, last, spans):
    return any(
        first <= other_last and other_first <= last
        for _r, other_first, other_last in spans
    )


def cuts_needed(spans, count):
    """The sentence indexes where a cut is made: before and after each part, not at the edges."""
    cuts = set()
    for _recipient, first, last in spans:
        if first > 0:
            cuts.add(first)
        if last < count - 1:
            cuts.add(last + 1)
    return cuts


def cuts_allowed(source, translation, cuts):
    """
    Whether the translation can be cut where the source is: both have the same number of
    sentences, every cut is outside an inline tag in both, and the visible text before each
    cut is about as long a share of the whole in both. The two shares must also differ by
    less than half the share of the shortest sentence next to the cut, in either text: a
    sentence moved across the cut is as big a shift as the sentence itself.
    """
    if len(source) != len(translation):
        return False
    for cut in sorted(cuts):
        if not (source[cut].clean_start and translation[cut].clean_start):
            return False
        share = share_before(source, cut) - share_before(translation, cut)
        if abs(share) > SPLIT_SHARE_TOLERANCE:
            return False
        if abs(share) >= shortest_neighbour_share(source, translation, cut) / 2:
            return False
    return True


def shortest_neighbour_share(source, translation, cut):
    """The smallest share of the whole text among the sentences on either side of a cut."""
    return min(
        share_of(sentences, index)
        for sentences in (source, translation)
        for index in (cut - 1, cut)
    )


def share_of(sentences, index):
    total = sum(len(sentence.text) for sentence in sentences)
    return len(sentences[index].text) / total if total else 0


def share_before(sentences, cut):
    total = sum(len(sentence.text) for sentence in sentences)
    if not total:
        return 0
    return sum(len(sentence.text) for sentence in sentences[:cut]) / total


def split_carry(recipient, donor, sentences, first, last, translated):
    """
    The carry of one part: the sentences `first` to `last` of the donor's source, and of its
    translation. A kept original (`translated` None) is carried as its own source text.
    """
    source = trim_edges(donor.data[sentences[first].start : sentences[last].end])
    if translated is None:
        translation = source
    else:
        translation = trim_edges(
            donor.translation[translated[first].start : translated[last].end]
        )
    return Carry(
        recipient.key,
        (Part(donor.key, source, translation),),
        OUTDATED_KIND_FORMATTING,
    )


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
