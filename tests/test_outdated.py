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
    plan_carry_over,
    remap_links,
    source_diff,
)


THRESHOLD = 0.5
CROSS_BLOCK_THRESHOLD = 0.8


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
