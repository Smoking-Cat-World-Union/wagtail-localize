"""
Text comparisons shared by the carry-over planners: what a reader sees of a source string,
and how much two such strings share. Pure functions, no database.
"""

import re
import unicodedata

from collections import namedtuple
from difflib import SequenceMatcher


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


def shares_enough_words(words_a, words_b, threshold):
    matcher = SequenceMatcher(None, words_a, words_b)
    # The quick ratios are cheap upper bounds, so most unrelated pairs stop there.
    return (
        matcher.real_quick_ratio() >= threshold
        and matcher.quick_ratio() >= threshold
        and matcher.ratio() >= threshold
    )
