from django.test import SimpleTestCase

from wagtail_localize.outdated import (
    OUTDATED_KIND_FORMATTING,
    OUTDATED_KIND_TEXT,
    SPACING,
    Donor,
    classify_change,
    comparable,
    normalise_spacing,
    pair_changes,
    remap_links,
    source_diff,
)
from wagtail_localize.outdated import plan_carry_over as plan_carries
from wagtail_localize.restructured import (
    Carry,
    Orphan,
    Part,
    Untranslated,
    earlier_translations,
)


THRESHOLD = 0.5
CROSS_BLOCK_THRESHOLD = 0.8


def plan_carry_over(**kwargs):
    """The carries as (recipient_key, donor_key, kind): every test here takes whole donors."""
    return [
        (carry.recipient_key, carry.parts[0].donor_key, carry.kind)
        for carry in plan_carries(**kwargs)
    ]


class TestNormaliseSpacing(SimpleTestCase):
    def test_decomposed_and_precomposed_letters_are_equal(self):
        decomposed = "Jede v Pra" + "c" + chr(0x30C) + "e"  # c + combining caron
        precomposed = "Jede v Pra" + chr(0x10D) + "e"
        self.assertEqual(normalise_spacing(decomposed), normalise_spacing(precomposed))

    def test_soft_hyphen_and_zero_width_characters_are_invisible(self):
        # soft hyphen, zero width space, non-joiner, joiner, word joiner, BOM
        for code_point in (0xAD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF):
            with self.subTest(code_point=hex(code_point)):
                self.assertEqual(
                    normalise_spacing("Jede v Pra" + chr(code_point) + "ze"),
                    normalise_spacing("Jede v Praze"),
                )


def classify(new_data, old_data, threshold):
    return classify_change(comparable(new_data), comparable(old_data), threshold)


class TestClassifyChange(SimpleTestCase):
    def test_no_break_space_swap_is_spacing(self):
        self.assertEqual(classify("Jede v  Praze", "Jede v Praze", THRESHOLD), SPACING)

    def test_added_inline_tag_is_formatting(self):
        self.assertEqual(
            classify("Jede <b>do</b> Prahy", "Jede do Prahy", THRESHOLD),
            OUTDATED_KIND_FORMATTING,
        )

    def test_line_break_separates_words(self):
        self.assertEqual(
            classify("Jede<br/>do Prahy", "Jede do Prahy", THRESHOLD),
            OUTDATED_KIND_FORMATTING,
        )

    def test_added_link_is_formatting(self):
        self.assertEqual(
            classify('Jede do <a id="a1">Prahy</a>', "Jede do Prahy", THRESHOLD),
            OUTDATED_KIND_FORMATTING,
        )

    def test_one_word_changed_in_a_long_sentence_is_text(self):
        old = "Dnes jedeme spolu na dlouhy vylet do hor kolem Prahy"
        new = "Dnes jedeme spolu na kratky vylet do hor kolem Prahy"
        self.assertEqual(classify(new, old, THRESHOLD), OUTDATED_KIND_TEXT)

    def test_unrelated_sentence_is_not_a_change(self):
        self.assertIsNone(
            classify(
                "Hrajeme zitra v poledne na novem hristi",
                "Dnes jedeme spolu na dlouhy vylet do hor kolem Prahy",
                THRESHOLD,
            )
        )


PARAGRAPH_A_OLD = "Prvni odstavec popisuje dnesni vylet do hor kolem Prahy"
PARAGRAPH_A_NEW = "Prvni odstavec popisuje zitrejsi vylet do hor kolem Prahy"
PARAGRAPH_B_OLD = "Druhy odstavec vypraveni o stare hospode na navsi vesnice"
PARAGRAPH_B_NEW = "Druhy odstavec vypraveni o nove hospode na navsi vesnice"


class TestPairChanges(SimpleTestCase):
    def test_each_new_string_is_paired_with_its_own_orphan(self):
        # Orphans listed in the opposite order of the new strings.
        pairs = pair_changes(
            new_strings=[("new-a", PARAGRAPH_A_NEW), ("new-b", PARAGRAPH_B_NEW)],
            orphans=[("old-b", PARAGRAPH_B_OLD), ("old-a", PARAGRAPH_A_OLD)],
            threshold=THRESHOLD,
        )

        self.assertEqual(
            sorted(pairs),
            [
                ("new-a", "old-a", OUTDATED_KIND_TEXT),
                ("new-b", "old-b", OUTDATED_KIND_TEXT),
            ],
        )

    def test_an_orphan_is_used_once(self):
        pairs = pair_changes(
            new_strings=[("new-1", PARAGRAPH_A_NEW), ("new-2", PARAGRAPH_A_NEW + " ")],
            orphans=[("old-a", PARAGRAPH_A_OLD)],
            threshold=THRESHOLD,
        )

        self.assertEqual(len(pairs), 1)

    def test_equally_similar_orphans_prefer_the_one_listed_first(self):
        # Orphans are listed most recently updated first.
        pairs = pair_changes(
            new_strings=[("new-a", PARAGRAPH_A_NEW)],
            orphans=[("recent", PARAGRAPH_A_OLD), ("stale", PARAGRAPH_A_OLD)],
            threshold=THRESHOLD,
        )

        self.assertEqual(pairs, [("new-a", "recent", OUTDATED_KIND_TEXT)])

    def test_unrelated_new_string_stays_unpaired(self):
        pairs = pair_changes(
            new_strings=[("new-a", PARAGRAPH_A_NEW), ("fresh", "Uplne novy text")],
            orphans=[("old-a", PARAGRAPH_A_OLD)],
            threshold=THRESHOLD,
        )

        self.assertEqual(pairs, [("new-a", "old-a", OUTDATED_KIND_TEXT)])

    def test_closer_match_wins_over_a_looser_one(self):
        pairs = pair_changes(
            new_strings=[("new-a", PARAGRAPH_A_NEW)],
            orphans=[
                ("loose", "Prvni odstavec popisuje neco docela jineho u Prahy"),
                ("close", PARAGRAPH_A_OLD),
            ],
            threshold=THRESHOLD,
        )

        self.assertEqual(pairs, [("new-a", "close", OUTDATED_KIND_TEXT)])

    def test_spacing_pair_is_preferred_over_formatting_pair(self):
        pairs = pair_changes(
            new_strings=[("new", "Jede v\u00a0Praze")],
            orphans=[("bold", "Jede <b>v</b> Praze"), ("plain", "Jede v Praze")],
            threshold=THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "plain", SPACING)])


def recipient(key, context_key, context_path, data):
    return (key, context_key, context_path, data)


def donor(
    key,
    context_key,
    context_path,
    data,
    *,
    orphan=False,
    removed_now=False,
    outdated=False,
    original=False,
    updated_at=0,
    translation=None,
):
    return (
        key,
        context_key,
        context_path,
        data,
        orphan,
        removed_now,
        outdated,
        original,
        updated_at,
        translation,
    )


class TestPlanCarryOver(SimpleTestCase):
    def test_moved_paragraph_takes_the_translation_from_its_old_block(self):
        pairs = plan_carry_over(
            recipients=[recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            donors=[
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                )
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "old", SPACING)])

    def test_tag_only_difference_is_a_formatting_match(self):
        pairs = plan_carry_over(
            recipients=[
                recipient("new", "ctx-a", "stream.a", "Jede v Praze <b>na vylet</b>")
            ],
            donors=[
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                )
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_FORMATTING)])

    def test_exact_match_beats_a_formatting_match_listed_before_it(self):
        pairs = plan_carry_over(
            recipients=[recipient("new", "ctx-a", "stream.a", "Jede v Praze na vylet")],
            donors=[
                donor(
                    "bold",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze <b>na vylet</b>",
                    orphan=True,
                ),
                donor(
                    "plain",
                    "ctx-b",
                    "stream.b",
                    "Jede v Praze na vylet",
                    orphan=True,
                ),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "plain", SPACING)])

    def test_reworded_sentence_in_the_same_block_is_a_fuzzy_match(self):
        pairs = plan_carry_over(
            recipients=[
                recipient("new", "ctx-a", "stream.a", "Jede v Praze na dlouhy vylet")
            ],
            donors=[
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                )
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_TEXT)])

    def test_exact_twin_elsewhere_takes_the_orphan_away_from_a_fuzzy_match(self):
        pairs = plan_carry_over(
            recipients=[
                recipient(
                    "reworded", "ctx-a", "stream.a", "Jede v Praze na dlouhy vylet"
                ),
                recipient("moved", "ctx-b", "stream.b", "Jede v Praze na vylet"),
            ],
            donors=[
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                )
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("moved", "old", SPACING)])

    def test_one_exact_donor_serves_every_recipient_with_its_text(self):
        pairs = plan_carry_over(
            recipients=[
                recipient("copy-1", "ctx-b", "stream.b", "Jede v Praze na vylet"),
                recipient("copy-2", "ctx-c", "stream.c", "Jede v Praze na vylet"),
                recipient("copy-3", "ctx-d", "stream.d", "Jede v Praze na vylet"),
            ],
            donors=[
                donor(
                    "source",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                )
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(
            pairs,
            [
                ("copy-1", "source", SPACING),
                ("copy-2", "source", SPACING),
                ("copy-3", "source", SPACING),
            ],
        )

    def test_a_donor_that_is_not_outdated_beats_an_outdated_one(self):
        pairs = plan_carry_over(
            recipients=[recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            donors=[
                donor(
                    "outdated",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    outdated=True,
                ),
                donor("current", "ctx-a", "stream.a", "Jede v Praze na vylet"),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "current", SPACING)])

    def test_a_donor_removed_by_this_edit_beats_a_live_one(self):
        pairs = plan_carry_over(
            recipients=[recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            donors=[
                donor("live", "ctx-a", "stream.a", "Jede v Praze na vylet"),
                donor(
                    "removed",
                    "ctx-c",
                    "stream.c",
                    "Jede v Praze na vylet",
                    orphan=True,
                    removed_now=True,
                ),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "removed", SPACING)])

    def test_a_live_donor_beats_an_older_orphan(self):
        pairs = plan_carry_over(
            recipients=[recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            donors=[
                donor(
                    "older",
                    "ctx-c",
                    "stream.c",
                    "Jede v Praze na vylet",
                    orphan=True,
                    updated_at=9,
                ),
                donor(
                    "live", "ctx-a", "stream.a", "Jede v Praze na vylet", updated_at=1
                ),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "live", SPACING)])

    def test_a_donor_sharing_a_longer_block_path_beats_one_sharing_less(self):
        pairs = plan_carry_over(
            recipients=[
                recipient(
                    "new", "ctx-b", "stream.column.paragraph", "Jede v Praze na vylet"
                )
            ],
            donors=[
                donor(
                    "elsewhere",
                    "ctx-a",
                    "stream.other",
                    "Jede v Praze na vylet",
                    orphan=True,
                ),
                donor(
                    "same-column",
                    "ctx-c",
                    "stream.column.heading",
                    "Jede v Praze na vylet",
                    orphan=True,
                ),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "same-column", SPACING)])

    def test_a_newer_donor_beats_an_older_one_of_the_same_kind(self):
        pairs = plan_carry_over(
            recipients=[recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            donors=[
                donor(
                    "older",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                    updated_at=1,
                ),
                donor(
                    "newer",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                    updated_at=2,
                ),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "newer", SPACING)])

    def test_a_live_donor_is_never_used_for_a_fuzzy_match(self):
        pairs = plan_carry_over(
            recipients=[
                recipient("new", "ctx-a", "stream.a", "Jede v Praze na dlouhy vylet")
            ],
            donors=[
                donor("live", "ctx-a", "stream.a", "Jede v Praze na vylet"),
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [])

    def test_spacing_only_twin_in_another_block_is_a_spacing_match(self):
        pairs = plan_carry_over(
            recipients=[
                recipient("new", "ctx-b", "stream.b", "Jede v  Praze na vylet")
            ],
            donors=[
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                )
            ],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("new", "old", SPACING)])

    def test_duplicated_block_copies_the_translation_of_its_live_original(self):
        pairs = plan_carry_over(
            recipients=[
                recipient("copy", "ctx-b", "stream.b", "Jede v Praze na vylet")
            ],
            donors=[donor("original", "ctx-a", "stream.a", "Jede v Praze na vylet")],
            threshold=THRESHOLD,
            kept=[],
            previous=[],
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

        self.assertEqual(pairs, [("copy", "original", SPACING)])


HREF_A = {"href": "https://example.com/a"}
HREF_B = {"href": "https://example.com/b"}


# Long enough that neither the minimum length nor one changed word is near a limit
MOVED_OLD = (
    "Prvni odstavec popisuje dnesni vylet do hor kolem Prahy a pripomina vsem hracum, "
    "aby si s sebou vzali teple obleceni, svacinu, piti a dobrou naladu na celou cestu"
)
MOVED_NEW = MOVED_OLD.replace("dnesni", "zitrejsi")
# Shares about two thirds of the words: an edit within a block, not a move
HALF_REWRITTEN = MOVED_OLD.replace(
    "teple obleceni, svacinu, piti a dobrou naladu na celou cestu",
    "karty, bloky, tuzky, zetony i penize, protoze vecer hrajeme turnaj",
)


class TestPlanCarryOverOfMovedAndEditedText(SimpleTestCase):
    def plan(self, recipients, donors, kept=(), previous=None, threshold=THRESHOLD):
        return plan_carry_over(
            recipients=recipients,
            donors=donors,
            kept=list(kept),
            previous=self.before_sync(donors) if previous is None else previous,
            threshold=threshold,
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

    def before_sync(self, donors):
        """The strings behind the donors that were in the source until this sync."""
        return [
            (row.context_key, row.data)
            for row in (Donor(*donor) for donor in donors)
            if row.removed_now or not row.is_orphan
        ]

    def new(self, key, block, data):
        return recipient(key, f"ctx-{block}", f"stream.{block}", data)

    def removed(self, key, block, data):
        return donor(
            key,
            f"ctx-{block}",
            f"stream.{block}",
            data,
            orphan=True,
            removed_now=True,
        )

    def test_moved_and_reworded_paragraph_is_a_text_match(self):
        pairs = self.plan(
            [self.new("new", "b", MOVED_NEW)], [self.removed("old", "a", MOVED_OLD)]
        )

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_TEXT)])

    def test_moving_needs_more_shared_words_than_an_edit_in_place(self):
        new = [self.new("new", "b", HALF_REWRITTEN)]

        self.assertEqual(self.plan(new, [self.removed("old", "a", MOVED_OLD)]), [])
        self.assertEqual(
            self.plan(new, [self.removed("old", "b", MOVED_OLD)]),
            [("new", "old", OUTDATED_KIND_TEXT)],
        )

    def test_a_short_string_on_either_side_is_not_matched_by_similarity(self):
        def plan_with_no_bar(new_data, old_data):
            return plan_carry_over(
                recipients=[self.new("new", "b", new_data)],
                donors=[self.removed("old", "a", old_data)],
                kept=[],
                previous=[],
                threshold=0,
                cross_block_threshold=0,
            )

        self.assertEqual(plan_with_no_bar("Karta hrace", MOVED_OLD), [])
        self.assertEqual(plan_with_no_bar(MOVED_NEW, "Karta hrace"), [])
        self.assertEqual(len(plan_with_no_bar(MOVED_NEW, MOVED_OLD)), 1)

    def test_edited_duplicate_of_a_live_paragraph_stays_unmatched(self):
        pairs = self.plan(
            [self.new("new", "b", MOVED_NEW)],
            [donor("live", "ctx-a", "stream.a", MOVED_OLD)],
            kept=[("ctx-a", MOVED_OLD)],
        )

        self.assertEqual(pairs, [])

    def test_edited_duplicate_stays_unmatched_when_another_copy_is_removed(self):
        pairs = self.plan(
            [self.new("new", "b", MOVED_NEW)],
            [
                donor("live", "ctx-a", "stream.a", MOVED_OLD),
                self.removed("other-copy", "c", MOVED_OLD),
            ],
            kept=[("ctx-a", MOVED_OLD)],
        )

        self.assertEqual(pairs, [])

    def test_edited_duplicate_stays_unmatched_when_the_original_is_reverted(self):
        pairs = self.plan(
            [self.new("new", "b", MOVED_NEW)],
            [
                donor("reverted-to", "ctx-a", "stream.a", HALF_REWRITTEN),
                self.removed("reverted-from", "a", MOVED_OLD),
            ],
            kept=[("ctx-a", HALF_REWRITTEN)],
            previous=[("ctx-a", MOVED_OLD)],
        )

        self.assertEqual(pairs, [])

    def test_untranslated_duplicate_gets_nothing_when_the_original_is_deleted(self):
        original = self.removed("original", "a", MOVED_OLD)
        duplicate = [("ctx-b", MOVED_NEW)]

        for change, block, data in (
            ("untouched", "b", MOVED_NEW),
            ("edited", "b", MOVED_NEW + " zpatky"),
            ("moved", "c", MOVED_NEW),
        ):
            with self.subTest(duplicate=change):
                pairs = self.plan(
                    [self.new("duplicate", block, data)],
                    [original],
                    previous=[("ctx-a", MOVED_OLD), *duplicate],
                )
                self.assertEqual(pairs, [])

    def test_edited_duplicate_stays_unmatched_when_two_copies_are_removed(self):
        pairs = self.plan(
            [
                self.new("moved", "c", MOVED_OLD),
                self.new("new", "b", MOVED_NEW),
            ],
            [
                self.removed("copy-1", "a", MOVED_OLD),
                self.removed("copy-2", "d", MOVED_OLD),
            ],
        )

        self.assertEqual([pair[0] for pair in pairs], ["moved"])

    def test_edited_duplicate_stays_unmatched_when_the_revert_adds_formatting(self):
        pairs = self.plan(
            [
                self.new("reverted", "a", f"<b>{MOVED_OLD}</b>"),
                self.new("new", "b", MOVED_NEW + " zpatky"),
            ],
            [
                donor("first", "ctx-a", "stream.a", MOVED_OLD, orphan=True),
                self.removed("reverted-from", "a", MOVED_NEW),
            ],
        )

        self.assertEqual(pairs, [("reverted", "first", OUTDATED_KIND_FORMATTING)])

    def test_unrelated_kept_text_does_not_stop_a_move(self):
        pairs = self.plan(
            [self.new("new", "b", MOVED_NEW)],
            [self.removed("old", "a", MOVED_OLD)],
            kept=[("ctx-a", "Druhy odstavec vypravi o stare hospode na navsi")],
        )

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_TEXT)])

    def test_orphan_of_an_earlier_sync_stays_unmatched(self):
        pairs = self.plan(
            [self.new("new", "b", MOVED_NEW)],
            [donor("old", "ctx-a", "stream.a", MOVED_OLD, orphan=True)],
        )

        self.assertEqual(pairs, [])

    def test_one_removed_paragraph_serves_one_new_paragraph(self):
        pairs = self.plan(
            [
                self.new("looser", "c", MOVED_NEW + " zpatky"),
                self.new("closer", "b", MOVED_NEW),
            ],
            [self.removed("old", "a", MOVED_OLD)],
        )

        self.assertEqual(pairs, [("closer", "old", OUTDATED_KIND_TEXT)])

    def test_edit_rejected_inside_its_block_is_not_accepted_as_a_move(self):
        pairs = self.plan(
            [self.new("new", "a", MOVED_NEW)],
            [self.removed("old", "a", MOVED_OLD)],
            threshold=1.0,
        )

        self.assertEqual(pairs, [])

    def test_edited_duplicate_stays_unmatched_when_the_edit_in_place_is_rejected(self):
        pairs = self.plan(
            [
                self.new("in-place", "a", MOVED_NEW),
                self.new("duplicate", "b", MOVED_NEW + " zpatky"),
            ],
            [self.removed("old", "a", MOVED_OLD)],
            threshold=1.0,
        )

        self.assertEqual(pairs, [])

    def test_edit_in_place_takes_the_orphan_before_a_closer_text_elsewhere(self):
        pairs = self.plan(
            [
                self.new("elsewhere", "b", MOVED_NEW),
                self.new("in-place", "a", HALF_REWRITTEN),
            ],
            [self.removed("old", "a", MOVED_OLD)],
        )

        self.assertEqual(pairs, [("in-place", "old", OUTDATED_KIND_TEXT)])


class TestKeptOriginalDonors(SimpleTestCase):
    """
    A string kept in the source language is a donor only for the exact tiers: its
    translation is the source text, so a reworded sentence has nothing to reuse.
    """

    def plan(self, recipients, donors, previous=()):
        return plan_carry_over(
            recipients=recipients,
            donors=donors,
            kept=[],
            previous=list(previous),
            threshold=THRESHOLD,
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

    def test_kept_original_serves_a_spacing_change(self):
        pairs = self.plan(
            [recipient("new", "ctx-a", "stream.a", "Jede v\u00a0Praze na vylet")],
            [
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                    removed_now=True,
                    original=True,
                )
            ],
        )

        self.assertEqual(pairs, [("new", "old", SPACING)])

    def test_kept_original_serves_a_formatting_change(self):
        pairs = self.plan(
            [recipient("new", "ctx-a", "stream.a", "Jede v Praze <b>na vylet</b>")],
            [
                donor(
                    "old",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                    removed_now=True,
                    original=True,
                )
            ],
        )

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_FORMATTING)])

    def test_kept_original_does_not_serve_a_reworded_sentence_in_its_block(self):
        donors = [
            donor(
                "old",
                "ctx-a",
                "stream.a",
                "Jede v Praze na vylet",
                orphan=True,
                original=True,
            )
        ]
        pairs = self.plan(
            [recipient("new", "ctx-a", "stream.a", "Jede v Praze na vylety")],
            donors,
        )

        self.assertEqual(pairs, [])

        # The same donor as a real translation does serve the reworded sentence
        donors[0] = donor(
            "old", "ctx-a", "stream.a", "Jede v Praze na vylet", orphan=True
        )
        pairs = self.plan(
            [recipient("new", "ctx-a", "stream.a", "Jede v Praze na vylety")],
            donors,
        )

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_TEXT)])

    def test_kept_original_does_not_serve_moved_and_reworded_text(self):
        donors = [
            donor(
                "old",
                "ctx-a",
                "stream.a",
                MOVED_OLD,
                orphan=True,
                removed_now=True,
                original=True,
            )
        ]
        pairs = self.plan([recipient("new", "ctx-b", "stream.b", MOVED_NEW)], donors)

        self.assertEqual(pairs, [])

        donors[0] = donor(
            "old", "ctx-a", "stream.a", MOVED_OLD, orphan=True, removed_now=True
        )
        pairs = self.plan([recipient("new", "ctx-b", "stream.b", MOVED_NEW)], donors)

        self.assertEqual(pairs, [("new", "old", OUTDATED_KIND_TEXT)])

    def test_real_translation_is_preferred_to_a_kept_original_of_the_same_text(self):
        pairs = self.plan(
            [recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            [
                donor(
                    "kept",
                    "ctx-c",
                    "stream.c",
                    "Jede v Praze na vylet",
                    orphan=True,
                    removed_now=True,
                    original=True,
                    updated_at=2,
                ),
                donor(
                    "real",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                    updated_at=1,
                ),
            ],
        )

        self.assertEqual(pairs, [("new", "real", SPACING)])

    def test_kept_original_outranks_an_outdated_translation_of_the_same_text(self):
        pairs = self.plan(
            [recipient("new", "ctx-b", "stream.b", "Jede v Praze na vylet")],
            [
                donor(
                    "outdated",
                    "ctx-a",
                    "stream.a",
                    "Jede v Praze na vylet",
                    orphan=True,
                    outdated=True,
                    updated_at=2,
                ),
                donor(
                    "kept",
                    "ctx-c",
                    "stream.c",
                    "Jede v Praze na vylet",
                    orphan=True,
                    removed_now=True,
                    original=True,
                    updated_at=1,
                ),
            ],
        )

        self.assertEqual(pairs, [("new", "kept", SPACING)])


class TestKeptOriginalAfterUndo(SimpleTestCase):
    """
    A kept original marks only text that is new to the recipient's block. Undoing the
    mark deletes its row, so the next sync must not bring it back.
    """

    def plan(self, recipients, donors, previous=()):
        return plan_carry_over(
            recipients=recipients,
            donors=donors,
            kept=[],
            previous=list(previous),
            threshold=THRESHOLD,
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

    def test_live_twin_in_another_block_does_not_mark_an_undone_string_again(self):
        text = "Jede v Praze na vylet"
        pairs = self.plan(
            [recipient("new", "ctx-a", "stream.a", text)],
            [donor("twin", "ctx-b", "stream.b", text, original=True)],
            previous=[("ctx-a", text)],
        )

        self.assertEqual(pairs, [])

    def test_newly_duplicated_block_gets_the_mark(self):
        text = "Jede v Praze na vylet"
        pairs = self.plan(
            [recipient("new", "ctx-c", "stream.c", text)],
            [donor("twin", "ctx-a", "stream.a", text, original=True)],
            previous=[("ctx-a", text)],
        )

        self.assertEqual(pairs, [("new", "twin", SPACING)])

    def test_reworded_kept_string_waits_over_an_older_translation_of_its_block(self):
        # Both donors match equally well; the kept one is the newer, so it is listed
        # first and takes the recipient, which then waits for a translator
        pairs = self.plan(
            [recipient("new", "ctx-a", "stream.a", "Klub Brno")],
            [
                donor(
                    "praha",
                    "ctx-a",
                    "stream.a",
                    "Klub Praha",
                    orphan=True,
                    updated_at=1,
                ),
                donor(
                    "brno",
                    "ctx-a",
                    "stream.a",
                    "Bar Brno",
                    orphan=True,
                    removed_now=True,
                    original=True,
                    updated_at=2,
                ),
            ],
            previous=[("ctx-a", "Bar Brno"), ("ctx-a", "Klub Praha")],
        )

        self.assertEqual(pairs, [])

    def test_reworded_kept_string_waits_although_its_text_was_copied_elsewhere(self):
        pairs = self.plan(
            [
                recipient("copy", "ctx-b", "stream.b", MOVED_OLD),
                recipient("reworded", "ctx-a", "stream.a", MOVED_NEW),
            ],
            [
                donor(
                    "older",
                    "ctx-a",
                    "stream.a",
                    HALF_REWRITTEN,
                    orphan=True,
                ),
                donor(
                    "kept",
                    "ctx-a",
                    "stream.a",
                    MOVED_OLD,
                    orphan=True,
                    removed_now=True,
                    original=True,
                ),
            ],
            previous=[("ctx-a", MOVED_OLD)],
        )

        self.assertEqual(pairs, [("copy", "kept", SPACING)])


class TestRemapLinks(SimpleTestCase):
    def test_survivor_keeps_its_own_target_when_an_earlier_link_is_removed(self):
        remapped = remap_links(
            translation='<a id="a1">First</a> and <a id="a2">Second</a>',
            old_source='<a id="a1">Prvni</a> a <a id="a2">Druhy</a>',
            new_source='Prvni a <a id="a1">Druhy</a>',
            old_attrs={"a1": HREF_A, "a2": HREF_B},
            new_attrs={"a1": HREF_B},
        )

        self.assertEqual(remapped, 'First and <a id="a1">Second</a>')

    def test_survivor_follows_its_target_when_an_earlier_link_is_added(self):
        remapped = remap_links(
            translation='Go to <a id="a1">Prague</a>',
            old_source='Jede do <a id="a1">Prahy</a>',
            new_source='<a id="a1">Dnes</a> jede do <a id="a2">Prahy</a>',
            old_attrs={"a1": HREF_B},
            new_attrs={"a1": HREF_A, "a2": HREF_B},
        )

        self.assertEqual(remapped, 'Go to <a id="a2">Prague</a>')

    def test_links_sharing_a_target_are_matched_in_order_once_each(self):
        remapped = remap_links(
            translation='<a id="a1">One</a> <a id="a2">Two</a>',
            old_source='<a id="a1">Jedna</a> <a id="a2">Dva</a>',
            new_source='<a id="a1">Jedna</a> <a id="a2">Dva</a>',
            old_attrs={"a1": HREF_A, "a2": HREF_A},
            new_attrs={"a1": HREF_A, "a2": HREF_A},
        )

        self.assertEqual(remapped, '<a id="a1">One</a> <a id="a2">Two</a>')

    def test_unchanged_links_leave_the_markup_verbatim(self):
        data = 'Go<br/>to <a id="a1">Prague</a>'
        self.assertEqual(
            remap_links(
                translation=data,
                old_source='Jede do <a id="a1">Prahy</a>',
                new_source='Jede do <a id="a1">Prahy</a> dnes',
                old_attrs={"a1": HREF_A},
                new_attrs={"a1": HREF_A},
            ),
            data,
        )

    def test_unknown_old_attrs_keep_links_when_ids_and_count_are_identical(self):
        data = '<a id="a1">One</a> <a id="a2">Two</a>'
        self.assertEqual(
            remap_links(
                translation=data,
                old_source='<a id="a1">Jedna</a> <a id="a2">Dva</a>',
                new_source='<a id="a1">Jedna</a> a <a id="a2">Dva</a>',
                old_attrs=None,
                new_attrs={"a1": HREF_A, "a2": HREF_B},
            ),
            data,
        )

    def test_unknown_old_attrs_unwrap_every_link_when_the_link_count_differs(self):
        self.assertEqual(
            remap_links(
                translation='<a id="a1">One</a> <a id="a2">Two</a>',
                old_source='<a id="a1">Jedna</a> <a id="a2">Dva</a>',
                new_source='Jedna <a id="a1">Dva</a>',
                old_attrs=None,
                new_attrs={"a1": HREF_B},
            ),
            "One Two",
        )

    def test_unknown_old_attrs_unwrap_every_link_when_two_links_swap(self):
        self.assertEqual(
            remap_links(
                translation='<a id="a1">One</a> or <a id="a2">Two</a>',
                old_source='<a id="a1">Jedna</a> nebo <a id="a2">Dva</a>',
                new_source='<a id="a1">Dva</a> nebo <a id="a2">Jedna</a>',
                old_attrs=None,
                new_attrs={"a1": HREF_B, "a2": HREF_A},
            ),
            "One or Two",
        )

    def test_a_link_whose_target_is_gone_is_unwrapped_keeping_its_text(self):
        self.assertEqual(
            remap_links(
                translation='Go to <a id="a1">Prague</a> now',
                old_source='Jede do <a id="a1">Prahy</a>',
                new_source="Jede do Prahy",
                old_attrs={"a1": HREF_A},
                new_attrs={},
            ),
            "Go to Prague now",
        )


class TestSourceDiff(SimpleTestCase):
    def test_identical_strings_are_one_same_piece(self):
        self.assertEqual(
            source_diff("Ahoj světe", "Ahoj světe"), [["same", "Ahoj světe"]]
        )

    def test_added_tag_is_one_added_piece(self):
        self.assertEqual(
            source_diff("Ahoj světe", "Ahoj <b>světe</b>"),
            [["same", "Ahoj "], ["added", "<b>"], ["same", "světe"], ["added", "</b>"]],
        )

    def test_link_tag_with_attributes_is_one_token(self):
        pieces = source_diff("Viz odkaz", 'Viz <a id="a1">odkaz</a>')
        self.assertIn(["added", '<a id="a1">'], pieces)
        self.assertIn(["added", "</a>"], pieces)

    def test_removed_words_are_listed_before_added_ones(self):
        self.assertEqual(
            source_diff("Je to dobré", "Je to skvělé"),
            [["same", "Je to "], ["removed", "dobré"], ["added", "skvělé"]],
        )

    def test_removed_only(self):
        self.assertEqual(
            source_diff("Ahoj světe dnes", "Ahoj světe"),
            [["same", "Ahoj světe"], ["removed", " dnes"]],
        )

    def test_whitespace_change_is_a_replaced_token(self):
        self.assertEqual(
            source_diff("v Praze", "v\xa0Praze"),
            [["same", "v"], ["removed", " "], ["added", "\xa0"], ["same", "Praze"]],
        )

    def test_same_and_added_pieces_rebuild_the_new_string(self):
        old = "Jedna <b>dvě</b> tři čtyři"
        new = "Jedna dvě <i>pět</i> čtyři"
        pieces = source_diff(old, new)
        self.assertEqual(
            "".join(text for kind, text in pieces if kind != "removed"), new
        )
        self.assertEqual("".join(text for kind, text in pieces if kind != "added"), old)

    def test_adjacent_pieces_of_one_kind_are_merged(self):
        pieces = source_diff("A", "A b c d")
        self.assertEqual(pieces, [["same", "A"], ["added", " b c d"]])

    def test_empty_strings(self):
        self.assertEqual(source_diff("", ""), [])
        self.assertEqual(source_diff("", "Nové"), [["added", "Nové"]])


class CarryTestCase(SimpleTestCase):
    """Helpers for planner tests that build whole donors and recipients by block."""

    def plan(self, recipients, donors, previous=None):
        return plan_carries(
            recipients=recipients,
            donors=donors,
            kept=[],
            previous=self.before_sync(donors) if previous is None else previous,
            threshold=THRESHOLD,
            cross_block_threshold=CROSS_BLOCK_THRESHOLD,
        )

    def before_sync(self, donors):
        return [(row[1], row[3]) for row in donors]

    def new(self, key, block, data):
        return recipient(key, f"ctx-{block}", f"stream.{block}", data)

    def removed(self, key, block, data, translation=None, original=False):
        return donor(
            key,
            f"ctx-{block}",
            f"stream.{block}",
            data,
            orphan=True,
            removed_now=True,
            original=original,
            translation=translation,
        )

    def assertNoMerge(self, carries):
        self.assertFalse([carry for carry in carries if len(carry.parts) > 1])


class TestExactMerge(CarryTestCase):
    """
    Two paragraphs that were joined into one keep both translations, joined, as a
    formatting change: only the paragraph break moved.
    """

    def test_two_paragraphs_joined_into_one_keep_both_translations(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze. Na vylet jdeme pesky.")],
            [
                self.removed(
                    "one", "a", "Jede v Praze.", translation="Goes to Prague."
                ),
                self.removed(
                    "two", "a", "Na vylet jdeme pesky.", translation="We walk on it."
                ),
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "joined",
                    (
                        Part("one", "Jede v Praze.", "Goes to Prague."),
                        Part("two", "Na vylet jdeme pesky.", "We walk on it."),
                    ),
                    OUTDATED_KIND_FORMATTING,
                )
            ],
        )

    def test_three_paragraphs_joined_into_one_keep_all_three_translations(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze. Na vylet. Zpet pozdeji.")],
            [
                self.removed("one", "a", "Jede v Praze.", translation="T1"),
                self.removed("two", "a", "Na vylet.", translation="T2"),
                self.removed("three", "a", "Zpet pozdeji.", translation="T3"),
            ],
        )

        self.assertEqual(
            [part.translation for part in carries[0].parts], ["T1", "T2", "T3"]
        )
        self.assertEqual(len(carries), 1)

    def test_parts_follow_the_reading_order_of_the_new_text(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze. Na vylet.")],
            [
                self.removed("second", "a", "Na vylet.", translation="T2"),
                self.removed("first", "a", "Jede v Praze.", translation="T1"),
            ],
        )

        self.assertEqual(
            [part.donor_key for part in carries[0].parts], ["first", "second"]
        )

    def test_paragraphs_from_two_blocks_merge_into_one_in_a_third(self):
        carries = self.plan(
            [self.new("joined", "c", "Jede v Praze. Na vylet.")],
            [
                self.removed("one", "a", "Jede v Praze.", translation="T1"),
                self.removed("two", "b", "Na vylet.", translation="T2"),
            ],
        )

        self.assertEqual([part.donor_key for part in carries[0].parts], ["one", "two"])

    def test_donor_that_is_a_prefix_of_another_donor_is_backtracked(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze na vylet. Zitra jdeme.")],
            [
                self.removed("short", "a", "Jede v Praze", translation="T1"),
                self.removed("long", "a", "Jede v Praze na vylet.", translation="T2"),
                self.removed("rest", "a", "Zitra jdeme.", translation="T3"),
            ],
        )

        self.assertEqual(
            [part.donor_key for part in carries[0].parts], ["long", "rest"]
        )

    def test_merge_is_refused_with_an_outdated_donor(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze. Na vylet.")],
            [
                self.removed("one", "a", "Jede v Praze.", translation="T1"),
                donor(
                    "two",
                    "ctx-a",
                    "stream.a",
                    "Na vylet.",
                    orphan=True,
                    removed_now=True,
                    outdated=True,
                    translation="T2",
                ),
            ],
        )

        self.assertNoMerge(carries)

    def test_merge_is_refused_with_an_older_orphan(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze. Na vylet.")],
            [
                self.removed("one", "a", "Jede v Praze.", translation="T1"),
                donor(
                    "two",
                    "ctx-a",
                    "stream.a",
                    "Na vylet.",
                    orphan=True,
                    translation="T2",
                ),
            ],
        )

        self.assertNoMerge(carries)

    def test_merge_is_refused_with_a_live_string(self):
        carries = self.plan(
            [self.new("joined", "a", "Jede v Praze. Na vylet.")],
            [
                self.removed("one", "a", "Jede v Praze.", translation="T1"),
                donor("two", "ctx-a", "stream.a", "Na vylet.", translation="T2"),
            ],
        )

        self.assertNoMerge(carries)

    def test_kept_original_is_no_part_of_a_merge(self):
        carries = self.plan(
            [self.new("joined", "a", "Petr Novak. Na vylet jdeme.")],
            [
                self.removed(
                    "name", "a", "Petr Novak.", translation="Petr Novak.", original=True
                ),
                self.removed(
                    "trip", "a", "Na vylet jdeme.", translation="We go on trip."
                ),
            ],
        )

        self.assertNoMerge(carries)


class TestJoinedAndReworded(CarryTestCase):
    """
    Paragraphs joined and reworded in one edit are no merge: they take the translation of
    their most similar paragraph, as a text change.
    """

    def test_reworded_join_takes_the_translation_of_its_most_similar_paragraph(self):
        carries = self.plan(
            [
                self.new(
                    "joined",
                    "a",
                    "Jede v Praze na dlouhy vylet. Zitra pujdeme do kina.",
                )
            ],
            [
                self.removed("one", "a", "Jede v Praze na vylet.", translation="T1"),
                self.removed("two", "a", "Zitra pujdeme do kina.", translation="T2"),
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "joined",
                    (Part("one", "Jede v Praze na vylet.", "T1"),),
                    OUTDATED_KIND_TEXT,
                )
            ],
        )

    def test_an_edit_of_one_paragraph_still_takes_its_single_match(self):
        carries = self.plan(
            [self.new("new", "a", "Jede v Praze na dlouhy vylet.")],
            [
                self.removed("one", "a", "Jede v Praze na vylet.", translation="T1"),
                self.removed("two", "a", "Zitra pujdeme do kina.", translation="T2"),
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "new",
                    (Part("one", "Jede v Praze na vylet.", "T1"),),
                    OUTDATED_KIND_TEXT,
                )
            ],
        )


class TestSplit(CarryTestCase):
    """
    One paragraph that became two: each new paragraph takes the part of the translation
    that matches its part of the source, cut at a sentence boundary.
    """

    def test_paragraph_split_in_two_takes_the_matching_translation_sentences(self):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "first",
                    (
                        Part(
                            "old",
                            "Jede v Praze na vylet.",
                            "Goes to Prague on the trip.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
                Carry(
                    "second",
                    (
                        Part(
                            "old",
                            "Zitra pujdeme do kina.",
                            "Tomorrow we go to the cinema.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
            ],
        )

    def test_split_in_three_takes_three_translation_parts(self):
        carries = self.plan(
            [
                self.new("a", "a", "Jede v Praze na vylet."),
                self.new("b", "a", "Zitra pujdeme do kina."),
                self.new("c", "a", "Pak pujdeme domu."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina. Pak pujdeme domu.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema. Then we walk home.",
                )
            ],
        )

        self.assertEqual(
            [carry.parts[0].translation for carry in carries],
            [
                "Goes to Prague on the trip.",
                "Tomorrow we go to the cinema.",
                "Then we walk home.",
            ],
        )

    def test_parts_in_other_blocks_take_their_translation_parts(self):
        carries = self.plan(
            [
                self.new("a", "b", "Jede v Praze na vylet."),
                self.new("b", "c", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            [(carry.recipient_key, carry.parts[0].translation) for carry in carries],
            [
                ("a", "Goes to Prague on the trip."),
                ("b", "Tomorrow we go to the cinema."),
            ],
        )

    def test_one_part_only_carries_its_translation_sentences(self):
        carries = self.plan(
            [self.new("first", "a", "Jede v Praze na vylet.")],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "first",
                    (
                        Part(
                            "old",
                            "Jede v Praze na vylet.",
                            "Goes to Prague on the trip.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                )
            ],
        )

    def test_one_cut_out_leaves_the_donor_for_its_reworded_remainder(self):
        source = "Jede v Praze na vylet. Zitra pujdeme do kina. Pak pujdeme domu pesky. Vecer si dame veceri."
        translation = (
            "Goes to Prague on the trip. Tomorrow we go to the cinema. "
            "Then we walk home. In the evening we have dinner."
        )
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet."),
                self.new(
                    "second",
                    "a",
                    "Zitra pujdeme do kina. Pak pujdeme domu pesky dlouhou cestou. Vecer si dame veceri.",
                ),
            ],
            [self.removed("old", "a", source, translation=translation)],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "first",
                    (
                        Part(
                            "old",
                            "Jede v Praze na vylet.",
                            "Goes to Prague on the trip.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
                Carry(
                    "second",
                    (Part("old", source, translation),),
                    OUTDATED_KIND_TEXT,
                ),
            ],
        )

    def test_cut_refused_when_the_translation_moves_a_sentence_across_it(self):
        # The translator joined the first two sentences and split the seventh in two, so
        # the cut after the fourth sentence lands a whole sentence further on in the translation
        carries = self.plan(
            [
                self.new(
                    "first",
                    "a",
                    "We leave the house early. The train is always late. Our guide walks ahead. The river runs quite fast.",
                ),
                self.new(
                    "second",
                    "a",
                    "Lunch is in the square. The castle opens at ten. The tower has many stairs. We come home after dark.",
                ),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "We leave the house early. The train is always late. Our guide walks ahead. The river runs quite fast. "
                    "Lunch is in the square. The castle opens at ten. The tower has many stairs. We come home after dark.",
                    translation=(
                        "We leave the house early and the train is always late, so we run. "
                        "Our guide walks ahead. The river runs quite fast. Lunch is in the square. "
                        "The castle opens at ten. The tower is tall. It has many stairs. "
                        "We come home after dark."
                    ),
                )
            ],
        )

        self.assertEqual(carries, [])

    def test_cut_allowed_when_the_translation_keeps_the_sentences_one_to_one(self):
        carries = self.plan(
            [
                self.new(
                    "first",
                    "a",
                    "We leave the house early. The train is always late. Our guide walks ahead. The river runs quite fast.",
                ),
                self.new(
                    "second",
                    "a",
                    "Lunch is in the square. The castle opens at ten. The tower has many stairs. We come home after dark.",
                ),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "We leave the house early. The train is always late. Our guide walks ahead. The river runs quite fast. "
                    "Lunch is in the square. The castle opens at ten. The tower has many stairs. We come home after dark.",
                    translation=(
                        "We go out early today. Our train is always late. The guide walks ahead of us. "
                        "The river runs fast. Lunch is in the square. The castle opens at ten. "
                        "The tower has many stairs. We come home late."
                    ),
                )
            ],
        )

        self.assertEqual(
            [(carry.recipient_key, carry.parts[0].translation) for carry in carries],
            [
                (
                    "first",
                    "We go out early today. Our train is always late. The guide walks ahead of us. The river runs fast.",
                ),
                (
                    "second",
                    "Lunch is in the square. The castle opens at ten. The tower has many stairs. We come home late.",
                ),
            ],
        )

    def test_two_parts_are_not_carried_when_the_translation_has_other_sentence_counts(
        self,
    ):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema. Bye.",
                )
            ],
        )

        self.assertEqual(carries, [])

    def test_two_parts_are_not_carried_when_a_cut_falls_at_disproportionate_lengths(
        self,
    ):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation=(
                        "Goes to Prague on a very long trip full of many words and "
                        "many more words in it. Tomorrow we go."
                    ),
                )
            ],
        )

        self.assertEqual(carries, [])

    def test_a_date_is_not_a_sentence_end(self):
        carries = self.plan(
            [
                self.new("first", "a", "Odjezd je 6. 10. 2026 rano."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Odjezd je 6. 10. 2026 rano. Zitra pujdeme do kina.",
                    translation="We leave on 6 Oct 2026 in the morning. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            [carry.parts[0].translation for carry in carries],
            ["We leave on 6 Oct 2026 in the morning.", "Tomorrow we go to the cinema."],
        )

    def test_a_lowercase_word_after_a_period_is_not_a_sentence_end(self):
        carries = self.plan(
            [
                self.new("first", "a", "Jdeme na vylet tj. pesky do hor."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jdeme na vylet tj. pesky do hor. Zitra pujdeme do kina.",
                    translation="We walk, i.e. on foot to the hills. Tomorrow we go.",
                )
            ],
        )

        self.assertEqual(
            [carry.parts[0].translation for carry in carries],
            ["We walk, i.e. on foot to the hills.", "Tomorrow we go."],
        )

    def test_a_cut_inside_a_bold_tag_is_not_allowed(self):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze <b>na vylet. Zitra</b> pujdeme do kina.",
                    translation="Goes to Prague <b>on the trip. Tomorrow</b> we go.",
                )
            ],
        )

        self.assertEqual(carries, [])

    def test_a_line_break_is_a_sentence_end(self):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet"),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet<br>Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip<br>Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            [(carry.parts[0].source, carry.parts[0].translation) for carry in carries],
            [
                ("Jede v Praze na vylet", "Goes to Prague on the trip"),
                ("Zitra pujdeme do kina.", "Tomorrow we go to the cinema."),
            ],
        )

    def test_a_closing_quote_after_the_period_ends_the_sentence(self):
        carries = self.plan(
            [
                self.new("first", "a", "Rekl: \u201eJedeme do Prahy.\u201c"),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Rekl: \u201eJedeme do Prahy.\u201c Zitra pujdeme do kina.",
                    translation="He said: \u201eWe go to Prague.\u201c Tomorrow we go.",
                )
            ],
        )

        self.assertEqual(
            [carry.parts[0].translation for carry in carries],
            ["He said: \u201eWe go to Prague.\u201c", "Tomorrow we go."],
        )

    def test_a_closing_quote_set_apart_by_a_space_stays_with_its_sentence(self):
        carries = self.plan(
            [
                self.new("first", "a", "Rekl: \u201eJedeme do Prahy.\u201c"),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Rekl: \u201eJedeme do Prahy.\u201c Zitra pujdeme do kina.",
                    translation=(
                        "Il a dit : \u00ab Nous allons a Prague.\u00a0\u00bb "
                        "Demain nous irons au cinema."
                    ),
                )
            ],
        )

        self.assertEqual(
            [carry.parts[0].translation for carry in carries],
            [
                "Il a dit : \u00ab Nous allons a Prague.\u00a0\u00bb",
                "Demain nous irons au cinema.",
            ],
        )

    def test_a_quote_opening_the_next_sentence_goes_with_it(self):
        old = "Jedeme spolu do Prahy. \u201cZitra pujdeme do kina,\u201d rekl Petr."
        first, second = old.split(". ", 1)
        carries = self.plan(
            [self.new("first", "a", first + "."), self.new("second", "a", second)],
            [self.removed("old", "a", old, translation=old.upper())],
        )

        self.assertEqual(
            [carry.parts[0].translation for carry in carries],
            [first.upper() + ".", second.upper()],
        )

    def test_a_name_inside_an_unrelated_sentence_is_no_part(self):
        carries = self.plan(
            [self.new("name", "a", "Jan Novak Petr")],
            [
                self.removed(
                    "old",
                    "a",
                    "Vcera jsme dlouho mluvili o planech a potkali Jan Novak Petr dnes rano. Zitra pujdeme.",
                    translation=(
                        "We talked about plans and met Jan Novak Petr this morning. "
                        "Tomorrow we go."
                    ),
                )
            ],
        )

        self.assertEqual(carries, [])

    def test_kept_original_split_is_carried_as_original_text_without_cut_checks(self):
        carries = self.plan(
            [
                self.new("first", "a", "Petr Novak prijde."),
                self.new("second", "a", "Zitra pujdeme do kina."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Petr Novak prijde. Zitra pujdeme do kina.",
                    translation="Petr Novak prijde. Zitra pujdeme do kina.",
                    original=True,
                )
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "first",
                    (Part("old", "Petr Novak prijde.", "Petr Novak prijde."),),
                    OUTDATED_KIND_FORMATTING,
                ),
                Carry(
                    "second",
                    (Part("old", "Zitra pujdeme do kina.", "Zitra pujdeme do kina."),),
                    OUTDATED_KIND_FORMATTING,
                ),
            ],
        )

    def test_one_part_that_cannot_be_cut_is_left_to_the_later_tiers(self):
        carries = self.plan(
            [self.new("first", "a", "Jede v Praze na vylet.")],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague. On the trip. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "first",
                    (
                        Part(
                            "old",
                            "Jede v Praze na vylet. Zitra pujdeme do kina.",
                            "Goes to Prague. On the trip. Tomorrow we go to the cinema.",
                        ),
                    ),
                    OUTDATED_KIND_TEXT,
                )
            ],
        )

    def test_overlapping_sentence_runs_are_not_both_parts(self):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet. Zitra pujdeme do kina."),
                self.new("second", "a", "Zitra pujdeme do kina. Pak pujdeme domu."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina. Pak pujdeme domu.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema. Then we walk home.",
                )
            ],
        )

        source = "Jede v Praze na vylet. Zitra pujdeme do kina. Pak pujdeme domu."
        translation = "Goes to Prague on the trip. Tomorrow we go to the cinema. Then we walk home."
        self.assertEqual(
            carries,
            [
                Carry(
                    "first",
                    (
                        Part(
                            "old",
                            "Jede v Praze na vylet. Zitra pujdeme do kina.",
                            "Goes to Prague on the trip. Tomorrow we go to the cinema.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
                Carry(
                    "second", (Part("old", source, translation),), OUTDATED_KIND_TEXT
                ),
            ],
        )

    def test_an_uncuttable_split_keeps_its_donor_out_of_the_later_tiers(self):
        carries = self.plan(
            [
                self.new("first", "a", "Jede v Praze na vylet."),
                self.new("second", "a", "Zitra pujdeme do kina."),
                self.new("similar", "a", "Jede v Praze na vylet a zpet."),
            ],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague. On the trip. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(carries, [])

    def test_the_whole_paragraph_is_no_part_of_itself(self):
        carries = self.plan(
            [self.new("whole", "a", "Jede v Praze na vylet. Zitra pujdeme do kina!")],
            [
                self.removed(
                    "old",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema.",
                )
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "whole",
                    (
                        Part(
                            "old",
                            "Jede v Praze na vylet. Zitra pujdeme do kina.",
                            "Goes to Prague on the trip. Tomorrow we go to the cinema.",
                        ),
                    ),
                    OUTDATED_KIND_TEXT,
                )
            ],
        )


class TestRepeatedParagraphs(CarryTestCase):
    """
    Two blocks holding the same paragraphs, each with its own translation, changed in one
    sync: each block's new paragraph takes its own block's translation.
    """

    def test_merges_of_repeated_paragraphs_take_their_own_blocks_translations(self):
        carries = self.plan(
            [
                self.new("joined-a", "a", "Jede v Praze. Na vylet jdeme."),
                self.new("joined-b", "b", "Jede v Praze. Na vylet jdeme."),
            ],
            [
                self.removed("b1", "b", "Jede v Praze.", translation="B1"),
                self.removed("b2", "b", "Na vylet jdeme.", translation="B2"),
                self.removed("a1", "a", "Jede v Praze.", translation="A1"),
                self.removed("a2", "a", "Na vylet jdeme.", translation="A2"),
            ],
        )

        self.assertEqual(
            carries,
            [
                Carry(
                    "joined-a",
                    (
                        Part("a1", "Jede v Praze.", "A1"),
                        Part("a2", "Na vylet jdeme.", "A2"),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
                Carry(
                    "joined-b",
                    (
                        Part("b1", "Jede v Praze.", "B1"),
                        Part("b2", "Na vylet jdeme.", "B2"),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
            ],
        )

    def test_splits_of_repeated_paragraphs_take_their_own_blocks_translations(self):
        carries = self.plan(
            [
                self.new("part-a", "a", "Jede v Praze na vylet."),
                self.new("part-b", "b", "Jede v Praze na vylet."),
            ],
            [
                self.removed(
                    "old-b",
                    "b",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Off to Prague for the trip. Tomorrow we go to the cinema.",
                ),
                self.removed(
                    "old-a",
                    "a",
                    "Jede v Praze na vylet. Zitra pujdeme do kina.",
                    translation="Goes to Prague on the trip. Tomorrow we go to the cinema.",
                ),
            ],
        )

        self.assertEqual(
            {carry.recipient_key: carry for carry in carries},
            {
                "part-a": Carry(
                    "part-a",
                    (
                        Part(
                            "old-a",
                            "Jede v Praze na vylet.",
                            "Goes to Prague on the trip.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
                "part-b": Carry(
                    "part-b",
                    (
                        Part(
                            "old-b",
                            "Jede v Praze na vylet.",
                            "Off to Prague for the trip.",
                        ),
                    ),
                    OUTDATED_KIND_FORMATTING,
                ),
            },
        )

    def test_repeated_paragraphs_in_many_blocks_do_not_multiply_the_search(self):
        paragraphs = [
            "Jede v Praze.",
            "Na vylet jdeme.",
            "Zitra pujdeme do kina.",
            "Pak pujdeme domu.",
        ]
        blocks = [f"b{number}" for number in range(30)]
        carries = self.plan(
            [
                self.new(f"joined-{block}", block, " ".join(paragraphs) + " Hned.")
                for block in blocks
            ],
            [
                self.removed(f"{block}-{number}", block, text, translation=f"T{number}")
                for block in blocks
                for number, text in enumerate(paragraphs)
            ],
        )

        self.assertEqual(carries, [])


class TestEarlierTranslations(SimpleTestCase):
    PARAGRAPH = "The first sentence is here. The second sentence is here."
    SECOND = "The second sentence is here."

    def donor(self, key, data, context_key=1, updated_at=1):
        return Orphan(key, context_key, data, f"Translation of {key}.", updated_at)

    def hints(self, strings, donors):
        return {
            key: donor.key
            for key, donor in earlier_translations(strings, donors).items()
        }

    def test_part_of_a_split_paragraph_gets_the_paragraph_translation(self):
        donor = self.donor("old", self.PARAGRAPH)

        hints = self.hints([Untranslated("new", 1, self.SECOND)], [donor])

        self.assertEqual(hints, {"new": "old"})

    def test_donor_of_the_same_block_is_preferred(self):
        other = self.donor("other", self.PARAGRAPH, context_key=2, updated_at=9)
        own = self.donor("own", self.PARAGRAPH, context_key=1, updated_at=1)

        hints = self.hints([Untranslated("new", 1, self.SECOND)], [other, own])

        self.assertEqual(hints, {"new": "own"})

    def test_most_recently_updated_donor_is_preferred(self):
        older = self.donor("older", self.PARAGRAPH, context_key=2, updated_at=1)
        newer = self.donor("newer", self.PARAGRAPH, context_key=2, updated_at=9)

        hints = self.hints([Untranslated("new", 1, self.SECOND)], [older, newer])

        self.assertEqual(hints, {"new": "newer"})

    def test_whole_paragraph_gets_no_hint(self):
        donor = self.donor("old", self.PARAGRAPH)

        hints = self.hints([Untranslated("new", 1, self.PARAGRAPH)], [donor])

        self.assertEqual(hints, {})

    def test_unrelated_text_gets_no_hint(self):
        donor = self.donor("old", self.PARAGRAPH)

        hints = self.hints(
            [Untranslated("new", 1, "Something else entirely is said here.")],
            [donor],
        )

        self.assertEqual(hints, {})

    def test_short_string_gets_no_hint(self):
        donor = self.donor("old", "Yes. The second sentence is here.")

        hints = self.hints([Untranslated("new", 1, "Yes.")], [donor])

        self.assertEqual(hints, {})
