import json

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from wagtail import VERSION as WAGTAIL_VERSION
from wagtail.blocks import StreamValue
from wagtail.models import Locale, PageLogEntry

from tests.testapp.models import (
    TestChildObject,
    TestNonParentalChildObject,
    TestRevisionsButNoDraftModel,
    TestSnippet,
    TestSynchronizedChildObject,
)
from wagtail_localize.models import (
    MissingRelatedObjectError,
    MissingTranslationError,
    SourceDeletedError,
    String,
    StringTranslation,
    Translation,
    TranslationContext,
    TranslationSource,
)
from wagtail_localize.outdated import source_diff
from wagtail_localize.segments import RelatedObjectSegmentValue
from wagtail_localize.strings import StringValue


if settings.USE_CUSTOM_PAGE_MODEL:
    from tests.testapp.testpages_custombasepage.models import (
        TestPage,
    )
else:
    from tests.testapp.testpages_default.models import (
        TestPage,
    )

if WAGTAIL_VERSION >= (8, 0):
    import swapper

    Page = swapper.load_model("wagtailcore", "Page")
else:
    from wagtail.models import Page


def create_test_page(**kwargs):
    parent = kwargs.pop("parent", None) or Page.objects.get(id=1)
    page = parent.add_child(instance=TestPage(**kwargs))
    page_revision = page.save_revision()
    page_revision.publish()
    page.refresh_from_db()

    source, created = TranslationSource.get_or_create_from_instance(page)

    prepare_source(source)

    return page


def prepare_source(source):
    # Recurse into any related objects
    for segment in source.relatedobjectsegment_set.all():
        if not isinstance(segment, RelatedObjectSegmentValue):
            continue

        related_source, created = TranslationSource.get_or_create_from_instance(
            segment.get_instance(source.locale)
        )
        prepare_source(related_source)


class TestGetOrCreateFromInstance(TestCase):
    def setUp(self):
        self.snippet = TestSnippet.objects.create(field="This is some test content")

    def test_create(self):
        source, created = TranslationSource.get_or_create_from_instance(self.snippet)

        self.assertTrue(created)
        self.assertEqual(source.object_id, self.snippet.translation_key)
        self.assertEqual(source.locale, self.snippet.locale)
        self.assertEqual(
            json.loads(source.content_json),
            {
                "pk": self.snippet.pk,
                "expire_at": None,
                "expired": False,
                "first_published_at": None,
                "go_live_at": None,
                "has_unpublished_changes": False,
                "last_published_at": None,
                "latest_revision": None,
                "live": True,
                "live_revision": None,
                "field": "This is some test content",
                "small_charfield": "",
                "test_snippet_orderable": [],
                "translation_key": str(self.snippet.translation_key),
                "locale": self.snippet.locale_id,
            },
        )
        self.assertTrue(source.created_at)

    def test_update(self):
        source = TranslationSource.objects.create(
            object_id=self.snippet.translation_key,
            specific_content_type=ContentType.objects.get_for_model(TestSnippet),
            locale=self.snippet.locale,
            content_json=json.dumps(
                {
                    "pk": self.snippet.pk,
                    "field": "Some different content",  # Changed
                    "small_charfield": "",
                    "translation_key": str(self.snippet.translation_key),
                    "locale": self.snippet.locale_id,
                }
            ),
            last_updated_at=timezone.now(),
        )

        new_source, created = TranslationSource.get_or_create_from_instance(
            self.snippet
        )

        self.assertEqual(source, new_source)
        self.assertEqual(
            json.loads(source.content_json)["field"], "Some different content"
        )
        self.assertEqual(
            json.loads(new_source.content_json)["field"], "Some different content"
        )


class TestUpdateOrCreateFromInstance(TestCase):
    def setUp(self):
        self.snippet = TestSnippet.objects.create(field="This is some test content")

    def test_create(self):
        source, created = TranslationSource.update_or_create_from_instance(self.snippet)

        self.assertTrue(created)
        self.assertEqual(source.object_id, self.snippet.translation_key)
        self.assertEqual(source.locale, self.snippet.locale)
        self.assertEqual(
            json.loads(source.content_json),
            {
                "pk": self.snippet.pk,
                "expire_at": None,
                "expired": False,
                "go_live_at": None,
                "has_unpublished_changes": False,
                "first_published_at": None,
                "last_published_at": None,
                "latest_revision": None,
                "live": True,
                "live_revision": None,
                "field": "This is some test content",
                "small_charfield": "",
                "test_snippet_orderable": [],
                "translation_key": str(self.snippet.translation_key),
                "locale": self.snippet.locale_id,
            },
        )
        self.assertTrue(source.created_at)

    def test_update(self):
        source = TranslationSource.objects.create(
            object_id=self.snippet.translation_key,
            specific_content_type=ContentType.objects.get_for_model(TestSnippet),
            locale=self.snippet.locale,
            content_json=json.dumps(
                {
                    "pk": self.snippet.pk,
                    "field": "Some different content",  # Changed
                    "small_charfield": "",
                    "translation_key": str(self.snippet.translation_key),
                    "locale": self.snippet.locale_id,
                }
            ),
            last_updated_at=timezone.now(),
        )

        new_source, created = TranslationSource.update_or_create_from_instance(
            self.snippet
        )

        self.assertFalse(created)

        self.assertEqual(source, new_source)
        self.assertEqual(
            json.loads(source.content_json)["field"], "Some different content"
        )
        self.assertEqual(
            json.loads(new_source.content_json)["field"], "This is some test content"
        )


class TestRevisionsButNoDraftModelGetOrCreateInstance(TestCase):
    def setUp(self):
        self.snippet = TestRevisionsButNoDraftModel.objects.create(
            field="This is some test content"
        )

    def test_create(self):
        source, created = TranslationSource.get_or_create_from_instance(self.snippet)

        self.assertTrue(created)
        self.assertEqual(source.object_id, self.snippet.translation_key)
        self.assertEqual(source.locale, self.snippet.locale)
        self.assertEqual(
            json.loads(source.content_json),
            {
                "pk": self.snippet.pk,
                "latest_revision": None,
                "field": "This is some test content",
                "translation_key": str(self.snippet.translation_key),
                "locale": self.snippet.locale_id,
            },
        )
        self.assertTrue(source.created_at)

    def test_update(self):
        source = TranslationSource.objects.create(
            object_id=self.snippet.translation_key,
            specific_content_type=ContentType.objects.get_for_model(
                TestRevisionsButNoDraftModel
            ),
            locale=self.snippet.locale,
            content_json=json.dumps(
                {
                    "pk": self.snippet.pk,
                    "field": "Some different content",  # Changed
                    "translation_key": str(self.snippet.translation_key),
                    "locale": self.snippet.locale_id,
                },
            ),
            last_updated_at=timezone.now(),
        )

        new_source, created = TranslationSource.get_or_create_from_instance(
            self.snippet
        )

        self.assertEqual(source, new_source)
        self.assertEqual(
            json.loads(source.content_json)["field"], "Some different content"
        )
        self.assertEqual(
            json.loads(new_source.content_json)["field"], "Some different content"
        )


class TestRevisionsButNoDraftModelUpdateOrCreateFromInstance(TestCase):
    def setUp(self):
        self.snippet = TestRevisionsButNoDraftModel.objects.create(
            field="This is some test content"
        )

    def test_create(self):
        source, created = TranslationSource.update_or_create_from_instance(self.snippet)

        self.assertTrue(created)
        self.assertEqual(source.object_id, self.snippet.translation_key)
        self.assertEqual(source.locale, self.snippet.locale)
        self.assertEqual(
            json.loads(source.content_json),
            {
                "pk": self.snippet.pk,
                "latest_revision": None,
                "field": "This is some test content",
                "translation_key": str(self.snippet.translation_key),
                "locale": self.snippet.locale_id,
            },
        )
        self.assertTrue(source.created_at)

    def test_update(self):
        source = TranslationSource.objects.create(
            object_id=self.snippet.translation_key,
            specific_content_type=ContentType.objects.get_for_model(
                TestRevisionsButNoDraftModel
            ),
            locale=self.snippet.locale,
            content_json=json.dumps(
                {
                    "pk": self.snippet.pk,
                    "field": "Some different content",  # Changed
                    "translation_key": str(self.snippet.translation_key),
                    "locale": self.snippet.locale_id,
                }
            ),
            last_updated_at=timezone.now(),
        )

        new_source, created = TranslationSource.update_or_create_from_instance(
            self.snippet
        )

        self.assertFalse(created)

        self.assertEqual(source, new_source)
        self.assertEqual(
            json.loads(source.content_json)["field"], "Some different content"
        )
        self.assertEqual(
            json.loads(new_source.content_json)["field"], "This is some test content"
        )


class TestAsInstanceForPage(TestCase):
    def setUp(self):
        self.page = create_test_page(title="Test page", slug="test-page")
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)

    def test(self):
        # To show it actually is using the translation source and not the live object,
        # mess with the JSON content manually
        content = json.loads(self.source.content_json)

        content["title"] = "Changed title"
        self.source.content_json = json.dumps(content)
        self.source.save(update_fields=["content_json"])

        new_instance = self.source.as_instance()

        self.assertIsInstance(new_instance, TestPage)
        self.assertEqual(new_instance.id, self.page.id)
        self.assertEqual(new_instance.title, "Changed title")

    def test_raises_error_if_source_deleted(self):
        self.page.delete()

        with self.assertRaises(SourceDeletedError):
            self.source.as_instance()


class TestAsInstanceForSnippet(TestCase):
    def setUp(self):
        self.snippet = TestSnippet.objects.create(field="This is some test content")
        self.source, created = TranslationSource.get_or_create_from_instance(
            self.snippet
        )

    def test(self):
        # To show it actually is using the translation source and not the live object,
        # mess with the JSON content manually
        content = json.loads(self.source.content_json)

        content["field"] = "Some changed content"
        self.source.content_json = json.dumps(content)
        self.source.save(update_fields=["content_json"])

        new_instance = self.source.as_instance()

        self.assertIsInstance(new_instance, TestSnippet)
        self.assertEqual(new_instance.id, self.snippet.id)
        self.assertEqual(new_instance.field, "Some changed content")


class TestExportPO(TestCase):
    def setUp(self):
        self.page = create_test_page(
            title="Test page",
            slug="test-page",
            test_charfield="This is some test content",
            test_textfield="This is some test content",
        )
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)

    def test_export_po(self):
        po = self.source.export_po()

        self.assertEqual(
            po.metadata.keys(), {"POT-Creation-Date", "MIME-Version", "Content-Type"}
        )
        self.assertEqual(po.metadata["MIME-Version"], "1.0")
        self.assertEqual(po.metadata["Content-Type"], "text/plain; charset=utf-8")

        self.assertEqual(len(po), 2)
        self.assertEqual(po[0].msgid, "This is some test content")
        self.assertEqual(po[0].msgctxt, "test_charfield")
        self.assertEqual(po[0].msgstr, "")
        self.assertFalse(po[0].obsolete)

        # Test with the exact same content twice
        # This checks for https://github.com/wagtail/wagtail-localize/issues/253
        self.assertEqual(po[1].msgid, "This is some test content")
        self.assertEqual(po[1].msgctxt, "test_textfield")
        self.assertEqual(po[1].msgstr, "")
        self.assertFalse(po[1].obsolete)


class TestCreateOrUpdateTranslationForPage(TestCase):
    def setUp(self):
        self.snippet = TestSnippet.objects.create(field="Test snippet content")
        self.page = create_test_page(
            title="Test page",
            slug="test-page",
            test_charfield="This is some test content",
            test_snippet=self.snippet,
        )
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)
        self.source_locale = Locale.objects.get(language_code="en")
        self.dest_locale = Locale.objects.create(language_code="fr")

        # Translate the snippet
        self.translated_snippet = self.snippet.copy_for_translation(self.dest_locale)
        self.translated_snippet.field = "Tester le contenu de l'extrait"
        self.translated_snippet.save()

        # Add translation for test_charfield
        self.string = String.from_value(
            self.source_locale, StringValue.from_plaintext("This is some test content")
        )
        self.translation = StringTranslation.objects.create(
            translation_of=self.string,
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_charfield"
            ),
            data="Ceci est du contenu de test",
        )

    def test_create(self):
        new_page, created = self.source.create_or_update_translation(self.dest_locale)

        self.assertTrue(created)
        self.assertEqual(new_page.title, "Test page")
        self.assertEqual(new_page.slug, "test-page-fr")
        self.assertEqual(new_page.test_charfield, "Ceci est du contenu de test")
        self.assertEqual(new_page.translation_key, self.page.translation_key)
        self.assertEqual(new_page.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

    def test_create_finds_available_slug(self):
        # Create a page with the `test-page-fr` slug already
        create_test_page(
            title="Test Page FR",
            slug="test-page-fr",
        )

        new_page, created = self.source.create_or_update_translation(self.dest_locale)

        self.assertTrue(created)
        self.assertEqual(new_page.slug, "test-page-fr-1")

    def test_create_child(self):
        child_page = create_test_page(
            title="Child page",
            slug="child-page",
            parent=self.page,
            test_charfield="This is some test content",
            test_snippet=self.snippet,
        )
        child_source, created = TranslationSource.get_or_create_from_instance(
            child_page
        )

        translated_parent = self.page.copy_for_translation(self.dest_locale)

        # Create a translation for the new context
        StringTranslation.objects.create(
            translation_of=self.string,
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=child_page.translation_key, path="test_charfield"
            ),
            data="Ceci est du contenu de test",
        )

        new_page, created = child_source.create_or_update_translation(self.dest_locale)

        self.assertTrue(created)
        self.assertEqual(new_page.get_parent(), translated_parent)
        self.assertEqual(new_page.title, "Child page")
        self.assertEqual(new_page.test_charfield, "Ceci est du contenu de test")
        self.assertEqual(new_page.test_snippet, self.translated_snippet)
        self.assertEqual(new_page.translation_key, child_page.translation_key)
        self.assertEqual(new_page.locale, self.dest_locale)
        self.assertTrue(
            child_source.translation_logs.filter(locale=self.dest_locale).exists()
        )

    def test_update(self):
        self.page.copy_for_translation(self.dest_locale)

        new_page, created = self.source.create_or_update_translation(self.dest_locale)

        self.assertFalse(created)
        self.assertEqual(new_page.title, "Test page")
        self.assertEqual(new_page.test_charfield, "Ceci est du contenu de test")
        self.assertEqual(new_page.test_snippet, self.translated_snippet)
        self.assertEqual(new_page.translation_key, self.page.translation_key)
        self.assertEqual(new_page.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

    def test_update_synchronised_fields(self):
        # Add a couple of initial child objects.
        # The first one will be deleted in the source page after initial translation. The sync should carry this deletion across.
        # The second won't be deleted so should remain in the translation
        self.page.test_synchronized_childobjects.add(
            TestSynchronizedChildObject(
                field="Test child object that existed before initial translation and was deleted"
            )
        )

        self.page.test_synchronized_childobjects.add(
            TestSynchronizedChildObject(
                field="Test child object that existed before initial translation and was not deleted"
            )
        )

        translated = self.page.copy_for_translation(self.dest_locale)

        self.page.test_synchronized_charfield = "Test synchronised content"
        self.page.test_synchronized_textfield = "Test synchronised content"
        self.page.test_synchronized_emailfield = "test@synchronised.content"
        self.page.test_synchronized_slugfield = "test-synchronised-content"
        self.page.test_synchronized_urlfield = "https://test.synchronised/content"
        self.page.test_synchronized_richtextfield = "<p>Test synchronised content</p>"
        # self.page.test_synchronized_streamfield = ""
        synchronized_snippet = TestSnippet.objects.create(field="Synchronised snippet")
        self.page.test_synchronized_snippet = synchronized_snippet
        self.page.test_synchronized_customfield = "Test synchronised content"

        # Add some child objects
        self.page.test_childobjects.add(TestChildObject(field="A test child object"))

        # Remove one of the child objects to test that deletions are syncrhonised
        self.page.test_synchronized_childobjects.remove(
            self.page.test_synchronized_childobjects.get(
                field="Test child object that existed before initial translation and was deleted"
            )
        )
        self.page.test_synchronized_childobjects.add(
            TestSynchronizedChildObject(field="A test synchronized object")
        )

        # Non-parental child objects are created differently because modelcluster doesn't help us
        TestNonParentalChildObject.objects.create(
            page=self.page, field="A non-parental child object"
        )

        # Save the page
        revision = self.page.save_revision()
        revision.publish()
        self.page.refresh_from_db()
        (
            source_with_changed_content,
            created,
        ) = TranslationSource.update_or_create_from_instance(self.page)

        # Check translation hasn't been updated yet
        translated.refresh_from_db()
        self.assertEqual(translated.test_synchronized_charfield, "")

        # Update the original page again. This will make sure it's taking the content from the translation source and not the live version
        self.page.test_synchronized_charfield = (
            "Test synchronised content updated again"
        )
        self.page.save_revision().publish()

        (
            new_page,
            created,
        ) = source_with_changed_content.create_or_update_translation(
            self.dest_locale,
            fallback=True,
        )

        self.assertFalse(created)
        self.assertEqual(new_page, translated)
        self.assertEqual(
            new_page.test_synchronized_charfield, "Test synchronised content"
        )
        self.assertEqual(
            new_page.test_synchronized_charfield, "Test synchronised content"
        )
        self.assertEqual(
            new_page.test_synchronized_textfield, "Test synchronised content"
        )
        self.assertEqual(
            new_page.test_synchronized_emailfield, "test@synchronised.content"
        )
        self.assertEqual(
            new_page.test_synchronized_slugfield, "test-synchronised-content"
        )
        self.assertEqual(
            new_page.test_synchronized_urlfield, "https://test.synchronised/content"
        )
        self.assertEqual(
            new_page.test_synchronized_richtextfield, "<p>Test synchronised content</p>"
        )
        self.assertEqual(new_page.test_synchronized_snippet, synchronized_snippet)
        self.assertEqual(
            new_page.test_synchronized_customfield, "Test synchronised content"
        )

        # Translatable child objects should always be synchronised
        # Locale should be updated but translation key should be the same
        translatable_child_object = new_page.test_childobjects.get()
        self.assertEqual(translatable_child_object.field, "A test child object")
        self.assertEqual(translatable_child_object.locale, self.dest_locale)
        self.assertTrue(translatable_child_object.has_translation(self.source_locale))

        # Test both the non deleted and new synchronised child objects remain
        self.assertEqual(
            set(
                new_page.test_synchronized_childobjects.values_list("field", flat=True)
            ),
            {
                "A test synchronized object",
                "Test child object that existed before initial translation and was not deleted",
            },
        )

        # Non parental child objects should be ignored
        self.assertFalse(new_page.test_nonparentalchildobjects.exists())

    def test_update_streamfields(self):
        # Streamfields are special in that they contain content that needs to be synchronised as well as
        # translatable content.

        # Copy page for translation, this will have a blank streamfield
        translated = self.page.copy_for_translation(self.dest_locale)

        # Set streamfield value on original
        self.page.test_streamfield = StreamValue(
            TestPage.test_streamfield.field.stream_block,
            [
                {
                    "id": "id",
                    "type": "test_charblock",
                    "value": "This is some test content",
                }
            ],
            is_lazy=True,
        )

        # Save the page
        revision = self.page.save_revision()
        revision.publish()
        self.page.refresh_from_db()
        (
            source_with_streamfield,
            created,
        ) = TranslationSource.update_or_create_from_instance(self.page)

        # Create a translation for the new context
        StringTranslation.objects.create(
            translation_of=self.string,
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_streamfield.id"
            ),
            data="Ceci est du contenu de test",
        )

        new_page, created = source_with_streamfield.create_or_update_translation(
            self.dest_locale
        )

        self.assertFalse(created)
        self.assertEqual(new_page, translated)

        # Check the block was copied into translation
        self.assertEqual(new_page.test_streamfield[0].id, "id")
        self.assertEqual(
            new_page.test_streamfield[0].value, "Ceci est du contenu de test"
        )

    def test_create_translations_not_ready(self):
        self.translation.delete()

        with self.assertRaises(MissingTranslationError) as e:
            self.source.create_or_update_translation(self.dest_locale)

        self.assertEqual(e.exception.segment.source, self.source)
        self.assertEqual(e.exception.segment.context.path, "test_charfield")
        self.assertEqual(e.exception.segment.string, self.string)
        self.assertEqual(e.exception.locale, self.dest_locale)

    @override_settings(WAGTAILLOCALIZE_DISABLE_ON_DELETE=True)
    def test_create_related_object_not_ready(self):
        self.translated_snippet.delete()

        with self.assertRaises(MissingRelatedObjectError) as e:
            self.source.create_or_update_translation(self.dest_locale)

        self.assertEqual(e.exception.segment.source, self.source)
        self.assertEqual(e.exception.segment.context.path, "test_snippet")
        self.assertEqual(e.exception.segment.object_id, self.snippet.translation_key)
        self.assertEqual(e.exception.locale, self.dest_locale)

    def test_create_not_ready_with_fallback_true(self):
        # Same as previous two tests, except we pass `fallback=True` this time
        # so it falls back to the source value instead of raising an exception.
        self.translation.delete()
        self.translated_snippet.delete()

        translated_page, created = self.source.create_or_update_translation(
            self.dest_locale, fallback=True
        )

        self.assertEqual(translated_page.test_snippet, self.snippet)
        self.assertEqual(translated_page.test_charfield, "This is some test content")

    def test_create_with_fallback_true(self):
        # Like the previous test, but this time we have valid data, so it shouldn't fallback
        translated_page, created = self.source.create_or_update_translation(
            self.dest_locale, fallback=True
        )

        self.assertEqual(translated_page.test_snippet, self.translated_snippet)
        self.assertEqual(translated_page.test_charfield, "Ceci est du contenu de test")

    def test_convert_alias(self):
        self.page.copy_for_translation(self.dest_locale, alias=True)

        new_page, created = self.source.create_or_update_translation(self.dest_locale)

        self.assertFalse(created)
        self.assertIsNone(new_page.alias_of)
        self.assertEqual(new_page.title, "Test page")
        self.assertEqual(new_page.slug, "test-page-fr")
        self.assertEqual(new_page.test_charfield, "Ceci est du contenu de test")
        self.assertEqual(new_page.translation_key, self.page.translation_key)
        self.assertEqual(new_page.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

        # Check a log was created for the alias conversion
        self.assertTrue(
            PageLogEntry.objects.filter(
                page=new_page, action="wagtail.convert_alias"
            ).exists()
        )


class TestCreateOrUpdateTranslationForSnippet(TestCase):
    def setUp(self):
        self.snippet = TestSnippet.objects.create(
            field="Test snippet content", small_charfield="Small text"
        )
        self.source, created = TranslationSource.get_or_create_from_instance(
            self.snippet
        )
        self.source_locale = Locale.objects.get(language_code="en")
        self.dest_locale = Locale.objects.create(language_code="fr")

        # Add translation for field
        self.string = String.from_value(
            self.source_locale, StringValue.from_plaintext("Test snippet content")
        )
        self.translation = StringTranslation.objects.create(
            translation_of=self.string,
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.snippet.translation_key, path="field"
            ),
            data="Tester le contenu de l'extrait",
        )

        # Add translation for small_charfield
        self.small_string = String.from_value(
            self.source_locale, StringValue.from_plaintext("Small text")
        )
        self.small_translation = StringTranslation.objects.create(
            translation_of=self.small_string,
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.snippet.translation_key, path="small_charfield"
            ),
            data="Petit text",  # Truncated to fit because the field is limited to 10 characters
        )

    def test_create(self):
        new_snippet, created = self.source.create_or_update_translation(
            self.dest_locale
        )

        self.assertTrue(created)
        self.assertEqual(new_snippet.field, "Tester le contenu de l'extrait")
        self.assertEqual(new_snippet.translation_key, self.snippet.translation_key)
        self.assertEqual(new_snippet.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

    def test_create_validates_fields(self):
        self.small_translation.data = "Petit texte"  # More than 10 characters
        self.small_translation.save()

        with self.assertRaises(ValidationError) as e:
            self.source.create_or_update_translation(self.dest_locale)

        self.assertEqual(
            e.exception.messages,
            ["Ensure this value has at most 10 characters (it has 11)."],
        )

    def test_update(self):
        self.snippet.copy_for_translation(self.dest_locale).save()

        new_snippet, created = self.source.create_or_update_translation(
            self.dest_locale
        )

        self.assertFalse(created)
        self.assertEqual(new_snippet.field, "Tester le contenu de l'extrait")
        self.assertEqual(new_snippet.translation_key, self.snippet.translation_key)
        self.assertEqual(new_snippet.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

    def test_update_validates_fields(self):
        self.snippet.copy_for_translation(self.dest_locale).save()

        self.small_translation.data = "Petit texte"  # More than 10 characters
        self.small_translation.save()

        with self.assertRaises(ValidationError) as e:
            self.source.create_or_update_translation(self.dest_locale)

        self.assertEqual(
            e.exception.messages,
            ["Ensure this value has at most 10 characters (it has 11)."],
        )


class TestCreateOrUpdateTranslationForRevisionsWithoutDraftsSnippet(
    TransactionTestCase
):
    def setUp(self):
        # The default locale created by Wagtail gets flushed when using TransactionTestCase
        # however this is necessary to check the behaviour of on_commit hook in
        # the update_or_create_translation method
        self.source_locale, _ = Locale.objects.get_or_create(language_code="en")
        self.dest_locale = Locale.objects.create(language_code="fr")

        self.snippet = TestRevisionsButNoDraftModel.objects.create(
            field="Test snippet content"
        )
        self.source, created = TranslationSource.get_or_create_from_instance(
            self.snippet
        )

        # Add translation for field
        self.string = String.from_value(
            self.source_locale, StringValue.from_plaintext("Test snippet content")
        )
        self.translation = StringTranslation.objects.create(
            translation_of=self.string,
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.snippet.translation_key, path="field"
            ),
            data="Tester le contenu",
        )

    def test_create(self):
        new_snippet, created = self.source.create_or_update_translation(
            self.dest_locale
        )

        self.assertTrue(created)
        self.assertEqual(new_snippet.field, "Tester le contenu")
        self.assertEqual(new_snippet.translation_key, self.snippet.translation_key)
        self.assertEqual(new_snippet.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

    def test_update(self):
        self.snippet.copy_for_translation(self.dest_locale).save()

        new_snippet, created = self.source.create_or_update_translation(
            self.dest_locale
        )

        self.assertFalse(created)
        self.assertEqual(new_snippet.field, "Tester le contenu")
        self.assertEqual(new_snippet.translation_key, self.snippet.translation_key)
        self.assertEqual(new_snippet.locale, self.dest_locale)
        self.assertTrue(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )


class TestGetEphemeralTranslatedInstance(TestCase):
    def setUp(self):
        self.page = create_test_page(
            title="Test page",
            slug="test-page",
            test_charfield="This is some test content",
            test_textfield="This is some more test content",
        )
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)
        self.source_locale = Locale.objects.get(language_code="en")
        self.dest_locale = Locale.objects.create(language_code="fr")

        # Translate the page
        self.translated_page = self.page.copy_for_translation(self.dest_locale)

        # Add a test child object and update the test_textfield. Then update the translation source
        self.page.test_childobjects.add(
            TestChildObject(field="This is a test child object")
        )
        self.page.test_textfield = "Updated textfield"
        self.page.save_revision().publish()
        self.source.update_from_db()

        # Add translation for test_charfield
        self.translation = StringTranslation.objects.create(
            translation_of=String.objects.get(data="This is some test content"),
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_charfield"
            ),
            data="Ceci est du contenu de test",
        )

        # Add translation for child object
        self.translation = StringTranslation.objects.create(
            translation_of=String.objects.get(data="This is a test child object"),
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key,
                path=f"test_childobjects.{self.page.test_childobjects.get().translation_key}.field",
            ),
            data="Ceci est un objet enfant de test",
        )

    def test_get_ephemeral_translated_instance(self):
        new_page = self.source.get_ephemeral_translated_instance(
            self.dest_locale, fallback=True
        )

        self.assertEqual(new_page.id, self.translated_page.id)
        self.assertEqual(new_page.test_charfield, "Ceci est du contenu de test")
        self.assertEqual(new_page.test_textfield, "Updated textfield")
        self.assertEqual(
            new_page.test_childobjects.get().field, "Ceci est un objet enfant de test"
        )
        self.assertFalse(
            self.source.translation_logs.filter(locale=self.dest_locale).exists()
        )

        # Check the saved page has not been changed
        self.translated_page.refresh_from_db()
        self.assertEqual(self.translated_page.title, "Test page")
        self.assertEqual(
            self.translated_page.test_charfield, "This is some test content"
        )
        self.assertEqual(
            self.translated_page.test_textfield, "This is some more test content"
        )
        self.assertFalse(self.translated_page.test_childobjects.exists())

    def test_without_fallback(self):
        # Should raise an error because we haven't translated test_textfield
        with self.assertRaises(MissingTranslationError):
            self.source.get_ephemeral_translated_instance(self.dest_locale)

        # Add a translation for test_textfield to make the error go away
        self.translation = StringTranslation.objects.create(
            translation_of=String.objects.get(data="Updated textfield"),
            locale=self.dest_locale,
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_textfield"
            ),
            data="Champ de texte mis à jour",
        )

        new_page = self.source.get_ephemeral_translated_instance(self.dest_locale)
        self.assertEqual(new_page.test_textfield, "Champ de texte mis à jour")


class TestSchemaOutOfDate(TestCase):
    def setUp(self):
        self.page = create_test_page(
            title="Test page",
            slug="test-page",
            test_charfield="This is some test content",
            test_textfield="This is some more test content",
        )
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)

    def test_schema_is_in_date_for_new_instance(self):
        self.assertTrue(self.source.schema_version)
        self.assertFalse(self.source.schema_out_of_date())

    def test_schema_is_in_date_if_source_schema_version_is_unknown(self):
        self.source.schema_version = ""
        self.source.save()
        self.assertFalse(self.source.schema_out_of_date())

    def test_schema_is_out_of_date_if_source_schema_version_is_old(self):
        # note: we reset test app migrations on a regular basis, so
        # this sets a stub initial schema version.
        self.source.schema_version = "0001_initial_stub"
        self.source.save()
        self.assertTrue(self.source.schema_out_of_date())


class TestCarryOverTranslationsOnRefresh(TestCase):
    """
    Editing a source sentence makes a new String that has no translation. The
    refresh carries the translation of the sentence it was edited from over.
    """

    def setUp(self):
        self.fr_locale = Locale.objects.create(language_code="fr")
        self.page = create_test_page(
            title="Test page",
            slug="test-page",
            test_richtextfield="<p>Jede v Praze na vylet</p>",
        )
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)
        self.translation = Translation.objects.create(
            source=self.source, target_locale=self.fr_locale
        )
        self.translate("Jede v Praze na vylet", "Goes to Prague on a trip")

    def translate(self, source_data, data, **kwargs):
        return StringTranslation.objects.create(
            translation_of=String.objects.get(data=source_data),
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_richtextfield"
            ),
            locale=self.fr_locale,
            data=data,
            translation_type=StringTranslation.TRANSLATION_TYPE_MANUAL,
            **kwargs,
        )

    def edit_source(self, richtext):
        self.page.test_richtextfield = richtext
        self.page.save_revision().publish()
        self.source.update_from_db()

    def carried_over(self, source_data):
        return StringTranslation.objects.get(
            translation_of__data=source_data, locale=self.fr_locale
        )

    def test_spacing_change_keeps_translation_without_mark(self):
        self.edit_source("<p>Jede v Praze na vylet</p>")

        carried = self.carried_over("Jede v Praze na vylet")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertEqual(carried.outdated_kind, "")
        self.assertIsNone(carried.outdated_from)
        self.assertEqual(
            carried.translation_type, StringTranslation.TRANSLATION_TYPE_MANUAL
        )

    def test_added_inline_tag_is_marked_formatting(self):
        self.edit_source("<p>Jede v Praze <b>na vylet</b></p>")

        carried = self.carried_over("Jede v Praze <b>na vylet</b>")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertEqual(carried.outdated_kind, "formatting")
        self.assertEqual(carried.outdated_from.data, "Jede v Praze na vylet")

    def test_reworded_sentence_is_marked_text(self):
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")

        carried = self.carried_over("Jede v Praze na dlouhy vylet")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertEqual(carried.outdated_kind, "text")
        self.assertEqual(carried.outdated_from.data, "Jede v Praze na vylet")

    def test_unrelated_new_sentence_gets_no_translation(self):
        self.edit_source("<p>Hrajeme zitra v poledne fotbal</p>")

        self.assertFalse(
            StringTranslation.objects.filter(
                translation_of__data="Hrajeme zitra v poledne fotbal"
            ).exists()
        )

    def test_old_translation_is_left_untouched(self):
        original = StringTranslation.objects.get()
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")

        original.refresh_from_db()
        self.assertEqual(original.translation_of.data, "Jede v Praze na vylet")
        self.assertEqual(original.outdated_kind, "")

    def test_reverting_the_source_finds_the_old_translation_again(self):
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")
        count = StringTranslation.objects.count()

        self.edit_source("<p>Jede v Praze na vylet</p>")

        self.assertEqual(StringTranslation.objects.count(), count)
        original = self.carried_over("Jede v Praze na vylet")
        self.assertEqual(original.outdated_kind, "")

    def test_two_changed_paragraphs_each_get_their_own_translation(self):
        self.edit_source(
            "<p>Prvni odstavec popisuje dnesni vylet do hor kolem Prahy</p>"
            "<p>Druhy odstavec vypraveni o stare hospode na navsi vesnice</p>"
        )
        self.translate(
            "Prvni odstavec popisuje dnesni vylet do hor kolem Prahy",
            "First paragraph",
        )
        self.translate(
            "Druhy odstavec vypraveni o stare hospode na navsi vesnice",
            "Second paragraph",
        )

        # Both reworded, and listed in the opposite order
        self.edit_source(
            "<p>Druhy odstavec vypraveni o nove hospode na navsi vesnice</p>"
            "<p>Prvni odstavec popisuje zitrejsi vylet do hor kolem Prahy</p>"
        )

        first = self.carried_over(
            "Prvni odstavec popisuje zitrejsi vylet do hor kolem Prahy"
        )
        second = self.carried_over(
            "Druhy odstavec vypraveni o nove hospode na navsi vesnice"
        )
        self.assertEqual(first.data, "First paragraph")
        self.assertEqual(second.data, "Second paragraph")
        self.assertEqual(first.outdated_kind, "text")
        self.assertEqual(second.outdated_kind, "text")

    def test_removed_link_is_unwrapped_so_the_translation_has_no_error(self):
        self.edit_source(
            '<p>Jede <a href="https://example.com">do Prahy</a> na vylet</p>'
        )
        StringTranslation.objects.filter(
            translation_of__data='Jede <a id="a1">do Prahy</a> na vylet'
        ).update(data='Goes <a id="a1">to Prague</a> on a trip')

        self.edit_source("<p>Jede do Prahy na vylet</p>")

        carried = self.carried_over("Jede do Prahy na vylet")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertFalse(carried.has_error)

    def test_no_carry_over_for_a_locale_without_a_translation(self):
        de_locale = Locale.objects.create(language_code="de")
        StringTranslation.objects.create(
            translation_of=String.objects.get(data="Jede v Praze na vylet"),
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_richtextfield"
            ),
            locale=de_locale,
            data="Fahrt nach Prag",
        )

        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")

        self.assertFalse(
            StringTranslation.objects.filter(
                translation_of__data="Jede v Praze na dlouhy vylet", locale=de_locale
            ).exists()
        )

    @override_settings(WAGTAILLOCALIZE_OUTDATED_SIMILARITY_THRESHOLD=1.0)
    def test_threshold_setting_decides_what_counts_as_an_edit(self):
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")

        self.assertFalse(
            StringTranslation.objects.filter(
                translation_of__data="Jede v Praze na dlouhy vylet"
            ).exists()
        )

    def test_a_second_edit_keeps_the_translation_marked(self):
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")

        carried = self.carried_over("Jede v Praze na dlouhy vylet")
        self.assertEqual(carried.outdated_kind, "text")
        self.assertEqual(carried.outdated_from.data, "Jede v Praze na vylet")

    def test_target_page_shows_the_kept_translation_not_the_source_text(self):
        self.translation.save_target(publish=True)
        self.edit_source("<p>Jede v Praze na dlouhy vylet</p>")

        self.translation.save_target(publish=True)

        translated_page = self.page.get_translation(self.fr_locale)
        self.assertIn("Goes to Prague on a trip", translated_page.test_richtextfield)
        self.assertNotIn("dlouhy", translated_page.test_richtextfield)

    def edit_source_with_translated_links(self, richtext):
        """Sets a two-link sentence (a to the first link, b to the second) translated."""
        self.edit_source(
            '<p>Prvni <a href="https://example.com/a">odkaz</a> a '
            '<a href="https://example.com/b">druhy</a> tady</p>'
        )
        self.translate(
            'Prvni <a id="a1">odkaz</a> a <a id="a2">druhy</a> tady',
            'First <a id="a1">link</a> and <a id="a2">second</a> here',
        )
        self.translation.save_target(publish=True)

        self.edit_source(richtext)
        self.translation.save_target(publish=True)

        return self.page.get_translation(self.fr_locale).test_richtextfield

    def test_target_page_link_survives_removal_of_an_earlier_link(self):
        rendered = self.edit_source_with_translated_links(
            '<p>Prvni odkaz a <a href="https://example.com/b">druhy</a> tady</p>'
        )

        self.assertIn('<a href="https://example.com/b">second</a>', rendered)
        self.assertNotIn("example.com/a", rendered)

    def test_target_page_link_survives_addition_of_an_earlier_link(self):
        rendered = self.edit_source_with_translated_links(
            '<p><a href="https://example.com/c">Nove</a> Prvni odkaz a '
            '<a href="https://example.com/b">druhy</a> tady</p>'
        )

        self.assertIn('<a href="https://example.com/b">second</a>', rendered)
        self.assertNotIn("example.com/a", rendered)
        self.assertNotIn("example.com/c", rendered)


class TestSyncWouldChange(TestCase):
    def setUp(self):
        self.page = create_test_page(
            title="Test page",
            slug="test-page",
            test_charfield="This is some test content",
            test_textfield="This is some more test content",
        )
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)

    def test_false_when_the_page_is_unchanged_since_the_last_sync(self):
        self.assertFalse(self.source.sync_would_change())

    def test_true_when_a_translatable_field_was_edited(self):
        self.page.test_charfield = "Edited content"
        self.page.save()

        self.assertTrue(self.source.sync_would_change())

    def test_false_when_only_the_schema_version_differs(self):
        self.source.schema_version = "0001_initial_stub"
        self.source.save()

        self.assertTrue(self.source.schema_out_of_date())
        self.assertFalse(self.source.sync_would_change())

    def test_ignores_unpublished_draft_edits(self):
        self.page.test_charfield = "Draft only"
        self.page.save_revision()

        self.assertFalse(self.source.sync_would_change())

    def test_false_when_the_source_object_was_deleted(self):
        self.page.delete()

        self.assertFalse(self.source.sync_would_change())

    def test_rich_text_with_repeated_paths(self):
        self.page.test_richtextfield = "<p>First</p><p>Second</p><p>Second</p>"
        self.page.save()
        self.source.update_from_db()
        self.assertFalse(self.source.sync_would_change())

        self.page.test_richtextfield = "<p>First</p><p>Second</p><p>Third</p>"
        self.page.save()
        self.assertTrue(self.source.sync_would_change())

    def test_a_repeated_paragraph_removed_is_a_change(self):
        self.page.test_richtextfield = "<p>Same</p><p>Same</p>"
        self.page.save()
        self.source.update_from_db()

        self.page.test_richtextfield = "<p>Same</p>"
        self.page.save()

        self.assertTrue(self.source.sync_would_change())

    def test_changed_link_target_in_rich_text(self):
        self.page.test_richtextfield = '<p><a href="https://a.example">Link</a></p>'
        self.page.save()
        self.source.update_from_db()
        self.assertFalse(self.source.sync_would_change())

        self.page.test_richtextfield = '<p><a href="https://b.example">Link</a></p>'
        self.page.save()
        self.assertTrue(self.source.sync_would_change())

    def test_changed_overridable_field(self):
        self.page.test_synchronized_emailfield = "other@example.com"
        self.page.save()

        self.assertTrue(self.source.sync_would_change())

    def test_changed_related_object(self):
        first = TestSnippet.objects.create(field="First")
        second = TestSnippet.objects.create(field="Second")
        self.page.test_snippet = first
        self.page.save()
        self.source.update_from_db()
        self.assertFalse(self.source.sync_would_change())

        self.page.test_snippet = second
        self.page.save()
        self.assertTrue(self.source.sync_would_change())


class StreamBlocksTestCase(TestCase):
    """
    A page whose StreamField holds rich text blocks, translated into French, with helpers to
    replace the blocks and to translate or find a block's string.
    """

    def setUp(self):
        self.fr_locale = Locale.objects.create(language_code="fr")
        self.page = create_test_page(title="Test page", slug="test-page")
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)
        Translation.objects.create(source=self.source, target_locale=self.fr_locale)

    def set_blocks(self, blocks):
        """Replaces the StreamField with rich text blocks given as (block id, html)."""
        self.page.test_streamfield = StreamValue(
            TestPage.test_streamfield.field.stream_block,
            [
                {"id": block_id, "type": "test_richtextblock", "value": html}
                for block_id, html in blocks
            ],
            is_lazy=True,
        )
        self.page.save_revision().publish()
        self.source.update_from_db()

    def translate(self, block_id, source_data, data):
        return StringTranslation.objects.create(
            translation_of=String.objects.get(data=source_data),
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key,
                path=f"test_streamfield.{block_id}",
            ),
            locale=self.fr_locale,
            data=data,
            translation_type=StringTranslation.TRANSLATION_TYPE_MANUAL,
        )

    def in_block(self, block_id):
        return StringTranslation.objects.get(
            context__path=f"test_streamfield.{block_id}", locale=self.fr_locale
        )

    def keep_original(self, block_id, source_data):
        return StringTranslation.objects.create(
            translation_of=String.objects.get(data=source_data),
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key,
                path=f"test_streamfield.{block_id}",
            ),
            locale=self.fr_locale,
            data=source_data,
            translation_type=StringTranslation.TRANSLATION_TYPE_ORIGINAL,
        )


class TestCarryOverAcrossBlocks(StreamBlocksTestCase):
    """
    Text that moves, duplicates or changes between the blocks of one StreamField keeps
    its translation: the refresh matches the whole object, not one block at a time.
    """

    def setUp(self):
        super().setUp()
        self.set_blocks([("a", "<p>Jede v Praze na vylet</p>")])
        self.translate("a", "Jede v Praze na vylet", "Goes to Prague on a trip")

    def test_text_moved_to_another_block_keeps_its_translation_unmarked(self):
        self.set_blocks([("b", "<p>Jede v Praze na vylet</p>")])

        carried = self.in_block("b")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertEqual(carried.outdated_kind, "")

    def test_tag_only_difference_across_blocks_is_marked_formatting(self):
        self.set_blocks([("b", "<p>Jede v Praze <b>na vylet</b></p>")])

        carried = self.in_block("b")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertEqual(carried.outdated_kind, "formatting")
        self.assertEqual(carried.outdated_from.data, "Jede v Praze na vylet")

    LONG_OLD = (
        "Prvni odstavec popisuje dnesni vylet do hor kolem Prahy a pripomina vsem "
        "hracum, aby si s sebou vzali svacinu a dobrou naladu na celou cestu"
    )
    LONG_NEW = LONG_OLD.replace("dnesni", "zitrejsi")
    LONG_TRANSLATION = "The first paragraph describes a trip"

    def move_and_edit_long_paragraph(self):
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])
        self.translate("a", self.LONG_OLD, self.LONG_TRANSLATION)
        self.set_blocks([("b", f"<p>{self.LONG_NEW}</p>")])

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=0.8)
    def test_text_moved_and_reworded_before_a_sync_is_marked_text(self):
        self.move_and_edit_long_paragraph()

        carried = self.in_block("b")
        self.assertEqual(carried.data, self.LONG_TRANSLATION)
        self.assertEqual(carried.outdated_kind, "text")
        self.assertEqual(carried.outdated_from.data, self.LONG_OLD)

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=1.0)
    def test_cross_block_threshold_setting_decides_what_counts_as_moved(self):
        self.move_and_edit_long_paragraph()

        self.assertFalse(
            StringTranslation.objects.filter(
                context__path="test_streamfield.b", locale=self.fr_locale
            ).exists()
        )

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=0.8)
    def test_reverting_a_move_finds_the_original_translation_unmarked(self):
        self.move_and_edit_long_paragraph()
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])

        original = StringTranslation.objects.get(
            translation_of__data=self.LONG_OLD, locale=self.fr_locale
        )
        self.assertEqual(original.context.path, "test_streamfield.a")
        self.assertEqual(original.data, self.LONG_TRANSLATION)
        self.assertEqual(original.outdated_kind, "")

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=0.8)
    def test_edited_duplicate_gets_nothing_even_when_the_original_is_reverted(self):
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])
        self.translate("a", self.LONG_OLD, self.LONG_TRANSLATION)
        self.set_blocks([("a", f"<p>{self.LONG_NEW}</p>")])
        self.set_blocks(
            [
                ("a", f"<p>{self.LONG_OLD}</p>"),
                ("b", f"<p>{self.LONG_NEW} zpatky</p>"),
            ]
        )

        self.assertFalse(
            StringTranslation.objects.filter(
                context__path="test_streamfield.b", locale=self.fr_locale
            ).exists()
        )

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=0.8)
    def test_untranslated_duplicate_gets_nothing_once_the_original_is_deleted(self):
        original = ("a", f"<p>{self.LONG_OLD}</p>")
        self.set_blocks([original])
        self.translate("a", self.LONG_OLD, self.LONG_TRANSLATION)
        self.set_blocks([original, ("b", f"<p>{self.LONG_NEW}</p>")])
        self.set_blocks([("b", f"<p>{self.LONG_NEW} zpatky</p>")])

        self.assertFalse(
            StringTranslation.objects.filter(
                context__path="test_streamfield.b", locale=self.fr_locale
            ).exists()
        )

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=0.8)
    def test_link_in_moved_and_reworded_text_follows_its_target(self):
        first = '<a href="https://example.com/a">odkaz</a>'
        second = '<a href="https://example.com/b">druhy</a>'
        self.set_blocks([("a", f"<p>{self.LONG_OLD} {first} a {second}</p>")])
        self.translate(
            "a",
            f'{self.LONG_OLD} <a id="a1">odkaz</a> a <a id="a2">druhy</a>',
            'A trip <a id="a1">link</a> and <a id="a2">second</a>',
        )

        self.set_blocks([("b", f"<p>{self.LONG_NEW} odkaz a {second}</p>")])

        carried = self.in_block("b")
        self.assertEqual(carried.data, 'A trip link and <a id="a1">second</a>')
        self.assertFalse(carried.has_error)

    @override_settings(WAGTAILLOCALIZE_OUTDATED_CROSS_BLOCK_SIMILARITY_THRESHOLD=0.8)
    def test_every_target_locale_gets_its_own_translation_of_moved_text(self):
        de_locale = Locale.objects.create(language_code="de")
        Translation.objects.create(source=self.source, target_locale=de_locale)
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])
        original = self.translate("a", self.LONG_OLD, self.LONG_TRANSLATION)
        StringTranslation.objects.create(
            translation_of=original.translation_of,
            context=original.context,
            locale=de_locale,
            data="Der erste Absatz beschreibt einen Ausflug",
            translation_type=StringTranslation.TRANSLATION_TYPE_MANUAL,
        )

        self.set_blocks([("b", f"<p>{self.LONG_NEW}</p>")])

        carried = StringTranslation.objects.filter(
            context__path="test_streamfield.b"
        ).values_list("locale__language_code", "data")
        self.assertEqual(
            dict(carried),
            {
                "fr": self.LONG_TRANSLATION,
                "de": "Der erste Absatz beschreibt einen Ausflug",
            },
        )

    def test_duplicated_block_gets_its_own_copy_and_the_original_keeps_its_own(self):
        self.set_blocks(
            [
                ("a", "<p>Jede v Praze na vylet</p>"),
                ("b", "<p>Jede v Praze na vylet</p>"),
            ]
        )

        copy = self.in_block("b")
        original = self.in_block("a")
        self.assertEqual(copy.data, "Goes to Prague on a trip")
        self.assertNotEqual(copy.id, original.id)

    def test_link_carried_from_a_removed_block_keeps_its_target_when_ids_renumber(self):
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Prvni <a href="https://example.com/a">odkaz</a> a '
                    '<a href="https://example.com/b">druhy</a> tady</p>',
                )
            ]
        )
        self.translate(
            "a",
            'Prvni <a id="a1">odkaz</a> a <a id="a2">druhy</a> tady',
            'First <a id="a1">link</a> and <a id="a2">second</a> here',
        )

        # The first link is gone, so the surviving link becomes a1 in the new block
        self.set_blocks(
            [
                (
                    "b",
                    '<p>Prvni odkaz a <a href="https://example.com/b">druhy</a> tady</p>',
                )
            ]
        )

        self.assertEqual(
            self.in_block("b").data, 'First link and <a id="a1">second</a> here'
        )

    def test_carry_that_the_target_links_cannot_take_creates_no_row(self):
        self.set_blocks(
            [("a", '<p>Prvni <a href="https://example.com/a">odkaz</a> tady</p>')]
        )
        self.translate(
            "a",
            'Prvni <a id="a1">odkaz</a> tady',
            'First <a id="a1">link</a> here',
        )
        self.set_blocks([("c", "<p>Jine uplne</p>")])
        # The orphaned translation now uses an id its source never had. Saving through
        # save() would flag it as an error, so the row is written around it on purpose.
        StringTranslation.objects.filter(
            translation_of__data='Prvni <a id="a1">odkaz</a> tady'
        ).update(data='First <a id="a1">link</a> and <a id="a3">x</a> here')

        self.set_blocks(
            [
                ("c", "<p>Jine uplne</p>"),
                ("d", '<p>Prvni <a href="https://example.com/a">odkaz</a> tady</p>'),
            ]
        )

        self.assertFalse(
            StringTranslation.objects.filter(
                context__path="test_streamfield.d"
            ).exists()
        )

    def test_carry_from_an_outdated_donor_inherits_its_original_source(self):
        self.set_blocks([("a", "<p>Jede v Praze na dlouhy vylet</p>")])
        self.set_blocks([("b", "<p>Jede v Praze na dlouhy vylet</p>")])

        carried = self.in_block("b")
        self.assertEqual(carried.data, "Goes to Prague on a trip")
        self.assertEqual(carried.outdated_kind, "text")
        self.assertEqual(carried.outdated_from.data, "Jede v Praze na vylet")

    def test_published_since_sync_after_publishing_an_edit(self):
        self.page.test_charfield = "Published edit"
        self.page.save_revision().publish()

        self.assertTrue(self.source.source_published_since_sync())

    def test_not_published_since_sync_after_a_plain_save(self):
        self.page.test_charfield = "Saved edit"
        self.page.save()

        self.assertFalse(self.source.source_published_since_sync())

    def test_not_published_since_sync_once_the_source_was_synced(self):
        self.page.test_charfield = "Published edit"
        self.page.save_revision().publish()
        self.source.update_from_db()

        self.assertFalse(self.source.source_published_since_sync())


class TestKeptOriginalOnSourceChange(StreamBlocksTestCase):
    """
    A string kept in the source language follows its text only through the exact tiers:
    spacing, formatting and a move. Reworded text is left for a translator.
    """

    LONG_OLD = (
        "Prvni odstavec popisuje dnesni vylet do hor kolem Prahy a pripomina vsem "
        "hracum, aby si s sebou vzali svacinu a dobrou naladu na celou cestu"
    )
    LONG_NEW = LONG_OLD.replace("dnesni", "zitrejsi")
    LONG_RESPACED = LONG_OLD.replace(" do ", " do\u00a0")
    LONG_BOLD = LONG_OLD.replace("vylet", "<b>vylet</b>")

    def setUp(self):
        self.fr_locale = Locale.objects.create(language_code="fr")
        self.page = create_test_page(title="Test page", slug="test-page")
        self.source, created = TranslationSource.get_or_create_from_instance(self.page)
        Translation.objects.create(source=self.source, target_locale=self.fr_locale)
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])
        self.keep_original("a", self.LONG_OLD)

    def carried_into(self, block_id, source_data):
        """The row of the new source text."""
        return StringTranslation.objects.get(
            context__path=f"test_streamfield.{block_id}",
            translation_of__data=source_data,
            locale=self.fr_locale,
        )

    def test_spacing_change_keeps_the_mark_with_the_new_text(self):
        new_source = self.LONG_RESPACED
        self.set_blocks([("a", f"<p>{new_source}</p>")])

        carried = self.carried_into("a", new_source)
        self.assertEqual(carried.data, new_source)
        self.assertEqual(
            carried.translation_type, StringTranslation.TRANSLATION_TYPE_ORIGINAL
        )
        self.assertEqual(carried.outdated_kind, "")
        self.assertIsNone(carried.outdated_from)

    def test_formatting_change_keeps_the_mark_with_the_new_text(self):
        bold_text = self.LONG_OLD.replace("dnesni vylet", "dnesni <b>vylet</b>")
        self.set_blocks([("a", f"<p>{bold_text}</p>")])

        carried = self.carried_into("a", bold_text)
        self.assertEqual(carried.data, bold_text)
        self.assertEqual(
            carried.translation_type, StringTranslation.TRANSLATION_TYPE_ORIGINAL
        )
        self.assertEqual(carried.outdated_kind, "")
        self.assertIsNone(carried.outdated_from)

    def test_text_moved_unchanged_keeps_the_mark_in_its_new_block(self):
        self.set_blocks([("b", f"<p>{self.LONG_OLD}</p>")])

        carried = self.carried_into("b", self.LONG_OLD)
        self.assertEqual(carried.data, self.LONG_OLD)
        self.assertEqual(
            carried.translation_type, StringTranslation.TRANSLATION_TYPE_ORIGINAL
        )
        self.assertEqual(carried.outdated_kind, "")

    def test_reworded_sentence_in_its_block_is_left_for_a_translator(self):
        self.set_blocks([("a", f"<p>{self.LONG_NEW}</p>")])

        self.assertFalse(
            StringTranslation.objects.filter(
                translation_of__data=self.LONG_NEW
            ).exists()
        )

    def test_reworded_sentence_moved_to_another_block_is_left_for_a_translator(self):
        self.set_blocks([("b", f"<p>{self.LONG_NEW}</p>")])

        self.assertFalse(
            StringTranslation.objects.filter(
                translation_of__data=self.LONG_NEW
            ).exists()
        )

    def rows_in(self, block_id):
        return list(
            StringTranslation.objects.filter(
                context__path=f"test_streamfield.{block_id}", locale=self.fr_locale
            ).values_list("translation_of__data", "data", "translation_type")
        )

    def test_mark_is_deleted_once_its_text_has_left_the_source(self):
        self.set_blocks([("a", f"<p>{self.LONG_NEW}</p>")])

        self.assertEqual(self.rows_in("a"), [])

    def test_undone_mark_does_not_come_back_when_the_edit_is_reverted(self):
        new_source = self.LONG_RESPACED
        self.set_blocks([("a", f"<p>{new_source}</p>")])
        self.carried_into("a", new_source).delete()

        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])

        self.assertEqual(self.rows_in("a"), [])

    def test_mark_on_text_of_another_source_locale_is_left_alone(self):
        de_locale = Locale.objects.create(language_code="de")
        other = String.objects.create(locale=de_locale, data="Klub Prag")
        mark = self.carried_into("a", self.LONG_OLD)
        StringTranslation.objects.create(
            translation_of=other,
            context=mark.context,
            locale=self.fr_locale,
            data=other.data,
            translation_type=StringTranslation.TRANSLATION_TYPE_ORIGINAL,
        )

        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])

        self.assertIn(("Klub Prag", "Klub Prag", "original"), self.rows_in("a"))

    def test_undone_mark_does_not_come_back_from_a_twin_in_another_block(self):
        new_source = self.LONG_RESPACED
        twin = ("b", f"<p>{self.LONG_OLD}</p>")
        self.set_blocks([("a", f"<p>{new_source}</p>"), twin])
        self.carried_into("a", new_source).delete()

        for text in (self.LONG_OLD, new_source):
            self.set_blocks([("a", f"<p>{text}</p>"), twin])
            self.assertEqual(self.rows_in("a"), [])
        self.assertEqual(len(self.rows_in("b")), 1)

    def test_edited_mark_is_not_replaced_by_a_translated_twin(self):
        twin = ("b", f"<p>{self.LONG_OLD}</p>")
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>"), twin])
        row = self.carried_into("b", self.LONG_OLD)
        row.data = "Translated twin"
        row.translation_type = StringTranslation.TRANSLATION_TYPE_MANUAL
        row.save()

        # Last, the text of both blocks is identical again
        for text in (self.LONG_RESPACED, self.LONG_BOLD, self.LONG_OLD):
            with self.subTest(text=text):
                self.set_blocks([("a", f"<p>{text}</p>"), twin])
                self.assertEqual(self.rows_in("a"), [(text, text, "original")])

    # Two paragraphs of one block with the same words, one with a word in bold
    SIBLING_EDITS = {
        "spacing": lambda text: text.replace(" do ", " do\u00a0"),
        "formatting": lambda text: text.replace("Prvni", "<i>Prvni</i>"),
    }

    def set_plain_and_bold(self, edit=lambda text: text):
        self.set_blocks(
            [("a", f"<p>{edit(self.LONG_OLD)}</p><p>{edit(self.LONG_BOLD)}</p>")]
        )

    def test_mark_does_not_replace_the_translation_of_a_sibling_in_bold(self):
        for name, edit in self.SIBLING_EDITS.items():
            with self.subTest(edit=name):
                self.set_plain_and_bold()
                StringTranslation.objects.all().delete()
                self.keep_original("a", self.LONG_OLD)
                row = self.keep_original("a", self.LONG_BOLD)
                row.data = "Translated"
                row.translation_type = StringTranslation.TRANSLATION_TYPE_MANUAL
                row.save()

                self.set_plain_and_bold(edit)

                carried = self.carried_into("a", edit(self.LONG_BOLD))
                self.assertEqual(carried.data, "Translated")

    def test_undone_mark_does_not_come_back_from_a_sibling_in_bold(self):
        for name, edit in self.SIBLING_EDITS.items():
            with self.subTest(edit=name):
                self.set_plain_and_bold()
                StringTranslation.objects.all().delete()
                self.keep_original("a", self.LONG_BOLD)

                self.set_plain_and_bold(edit)

                sources = [source for source, _data, _type in self.rows_in("a")]
                self.assertNotIn(edit(self.LONG_OLD), sources)

    def test_mark_that_followed_its_string_leaves_a_reworded_sibling_alone(self):
        sibling_old = self.LONG_OLD.replace("Prvni odstavec", "Uvodni text webu")
        sibling_new = self.LONG_OLD + " dnes"
        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p><p>{sibling_old}</p>")])
        row = self.keep_original("a", sibling_old)
        row.data = "Translated"
        row.translation_type = StringTranslation.TRANSLATION_TYPE_MANUAL
        row.save()

        self.set_blocks([("a", f"<p>{self.LONG_RESPACED}</p><p>{sibling_new}</p>")])

        self.assertEqual(self.carried_into("a", sibling_new).data, "Translated")

    def test_mark_is_deleted_when_the_source_loses_its_last_string(self):
        self.source.stringsegment_set.all().delete()

        self.source.carry_over_translations({}, [])

        self.assertEqual(self.rows_in("a"), [])

    def test_errored_mark_follows_a_spacing_change(self):
        StringTranslation.objects.update(has_error=True, field_error="Taken")
        new_source = self.LONG_RESPACED

        self.set_blocks([("a", f"<p>{new_source}</p>")])

        self.assertFalse(self.carried_into("a", new_source).has_error)

    def test_translation_replacing_a_mark_survives_a_reverted_edit(self):
        new_source = self.LONG_RESPACED
        self.set_blocks([("a", f"<p>{new_source}</p>")])
        carried = self.carried_into("a", new_source)
        carried.data = "Translated after all"
        carried.translation_type = StringTranslation.TRANSLATION_TYPE_MANUAL
        carried.save()

        self.set_blocks([("a", f"<p>{self.LONG_OLD}</p>")])

        self.assertEqual(
            self.carried_into("a", self.LONG_OLD).data, "Translated after all"
        )

    def test_rewording_a_former_mark_carries_the_translation_that_replaced_it(self):
        # The mark's text is closer to the last wording than the translated one is
        translated = self.LONG_OLD + " a zpatky domu vecernim vlakem"
        self.set_blocks([("a", f"<p>{translated}</p>")])
        StringTranslation.objects.create(
            translation_of=String.objects.get(data=translated),
            context=TranslationContext.objects.get(
                object_id=self.page.translation_key, path="test_streamfield.a"
            ),
            locale=self.fr_locale,
            data="A trip and back",
            translation_type=StringTranslation.TRANSLATION_TYPE_MANUAL,
        )

        self.set_blocks([("a", f"<p>{self.LONG_NEW}</p>")])

        carried = self.carried_into("a", self.LONG_NEW)
        self.assertEqual(carried.data, "A trip and back")
        self.assertEqual(carried.outdated_kind, "text")

    def test_undone_mark_does_not_come_back_on_the_next_sync(self):
        new_source = self.LONG_RESPACED
        self.set_blocks([("a", f"<p>{new_source}</p>")])
        self.carried_into("a", new_source).delete()

        self.set_blocks([("a", f"<p>{new_source}</p>")])

        self.assertFalse(
            StringTranslation.objects.filter(
                translation_of__data=new_source, locale=self.fr_locale
            ).exists()
        )


class TestCarryOverOfMergedAndSplitText(StreamBlocksTestCase):
    """
    Paragraphs that were joined into one, or one paragraph that was split, keep their
    translations: the new paragraph gets the translated text of the old ones.
    """

    def carried_for(self, source_data):
        return StringTranslation.objects.get(
            translation_of__data=source_data, locale=self.fr_locale
        )

    def test_two_paragraphs_joined_into_one_keep_both_translations(self):
        self.set_blocks([("a", "<p>Jede v Praze.</p><p>Na vylet jdeme.</p>")])
        self.translate("a", "Jede v Praze.", "Goes to Prague.")
        self.translate("a", "Na vylet jdeme.", "We walk on the trip.")

        self.set_blocks([("a", "<p>Jede v Praze. Na vylet jdeme.</p>")])

        carried = self.carried_for("Jede v Praze. Na vylet jdeme.")
        self.assertEqual(carried.data, "Goes to Prague. We walk on the trip.")
        self.assertEqual(carried.outdated_kind, "formatting")
        self.assertEqual(carried.outdated_from.data, "Jede v Praze. Na vylet jdeme.")

    def test_source_diff_of_a_pure_merge_has_no_added_or_removed_piece(self):
        self.set_blocks([("a", "<p>Jede v Praze.</p><p>Na vylet jdeme.</p>")])
        self.translate("a", "Jede v Praze.", "Goes to Prague.")
        self.translate("a", "Na vylet jdeme.", "We walk on the trip.")
        self.set_blocks([("a", "<p>Jede v Praze. Na vylet jdeme.</p>")])

        carried = self.carried_for("Jede v Praze. Na vylet jdeme.")
        kinds = {
            kind
            for kind, _text in source_diff(
                carried.outdated_from.data, carried.translation_of.data
            )
        }
        self.assertEqual(kinds, {"same"})

    def test_source_diff_of_a_split_has_no_added_or_removed_piece(self):
        self.set_blocks([("a", "<p>Jede v Praze na vylet. Zitra pujdeme do kina.</p>")])
        self.translate(
            "a",
            "Jede v Praze na vylet. Zitra pujdeme do kina.",
            "Goes to Prague on the trip. Tomorrow we go to the cinema.",
        )
        self.set_blocks(
            [("a", "<p>Jede v Praze na vylet.</p><p>Zitra pujdeme do kina.</p>")]
        )

        carried = self.carried_for("Zitra pujdeme do kina.")
        kinds = {
            kind
            for kind, _text in source_diff(
                carried.outdated_from.data, carried.translation_of.data
            )
        }
        self.assertEqual(kinds, {"same"})

    def test_merged_links_of_both_parts_are_renumbered_to_their_own_targets(self):
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede do <a href="https://example.com/a">Prahy</a>.</p>'
                    '<p>Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )
        self.translate(
            "a", 'Jede do <a id="a1">Prahy</a>.', 'Go to <a id="a1">Prague</a>.'
        )
        self.translate(
            "a", 'Vrat se <a id="a1">domu</a>.', 'Come back <a id="a1">home</a>.'
        )

        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede do <a href="https://example.com/a">Prahy</a>. '
                    'Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )

        carried = self.carried_for(
            'Jede do <a id="a1">Prahy</a>. Vrat se <a id="a2">domu</a>.'
        )
        self.assertEqual(
            carried.data, 'Go to <a id="a1">Prague</a>. Come back <a id="a2">home</a>.'
        )
        self.assertFalse(carried.has_error)

    def test_parts_linking_the_same_target_take_different_new_links(self):
        target = 'href="https://example.com/a"'
        self.set_blocks(
            [
                (
                    "a",
                    f"<p>Jede do <a {target}>Prahy</a>.</p><p>Vrat se <a {target}>domu</a>.</p>",
                )
            ]
        )
        self.translate(
            "a", 'Jede do <a id="a1">Prahy</a>.', 'Go to <a id="a1">Prague</a>.'
        )
        self.translate(
            "a", 'Vrat se <a id="a1">domu</a>.', 'Come back <a id="a1">home</a>.'
        )

        self.set_blocks(
            [
                (
                    "a",
                    f"<p>Jede do <a {target}>Prahy</a>. Vrat se <a {target}>domu</a>.</p>",
                )
            ]
        )

        carried = self.carried_for(
            'Jede do <a id="a1">Prahy</a>. Vrat se <a id="a2">domu</a>.'
        )
        self.assertEqual(
            carried.data, 'Go to <a id="a1">Prague</a>. Come back <a id="a2">home</a>.'
        )

    def test_split_part_with_a_link_gets_its_link_renumbered(self):
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede <a href="https://example.com/a">v Praze</a> na vylet. '
                    'Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )
        self.translate(
            "a",
            'Jede <a id="a1">v Praze</a> na vylet. Vrat se <a id="a2">domu</a>.',
            'Goes <a id="a1">to Prague</a> on the trip. Come back <a id="a2">home</a>.',
        )

        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede <a href="https://example.com/a">v Praze</a> na vylet.</p>'
                    '<p>Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )

        carried = self.carried_for('Vrat se <a id="a1">domu</a>.')
        self.assertEqual(carried.data, 'Come back <a id="a1">home</a>.')
        self.assertFalse(carried.has_error)

    def test_merge_and_revert_leaves_the_original_rows_unmarked(self):
        self.set_blocks([("a", "<p>Jede v Praze.</p><p>Na vylet jdeme.</p>")])
        self.translate("a", "Jede v Praze.", "Goes to Prague.")
        self.translate("a", "Na vylet jdeme.", "We walk on the trip.")
        self.set_blocks([("a", "<p>Jede v Praze. Na vylet jdeme.</p>")])

        self.set_blocks([("a", "<p>Jede v Praze.</p><p>Na vylet jdeme.</p>")])

        for source_data, translation in [
            ("Jede v Praze.", "Goes to Prague."),
            ("Na vylet jdeme.", "We walk on the trip."),
        ]:
            original = self.carried_for(source_data)
            self.assertEqual(original.data, translation)
            self.assertEqual(original.outdated_kind, "")

    def test_kept_original_paragraph_split_in_two_stays_kept(self):
        self.set_blocks([("a", "<p>Petr Novak prijde. Zitra pujdeme do kina.</p>")])
        self.keep_original("a", "Petr Novak prijde. Zitra pujdeme do kina.")

        self.set_blocks(
            [("a", "<p>Petr Novak prijde.</p><p>Zitra pujdeme do kina.</p>")]
        )

        for source_data in ["Petr Novak prijde.", "Zitra pujdeme do kina."]:
            carried = self.carried_for(source_data)
            self.assertEqual(carried.translation_type, "original")
            self.assertEqual(carried.data, source_data)
            self.assertEqual(carried.outdated_kind, "")

    def test_source_diff_of_a_merge_of_linked_paragraphs_has_no_added_or_removed_piece(
        self,
    ):
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede do <a href="https://example.com/a">Prahy</a>.</p>'
                    '<p>Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )
        self.translate(
            "a", 'Jede do <a id="a1">Prahy</a>.', 'Go to <a id="a1">Prague</a>.'
        )
        self.translate(
            "a", 'Vrat se <a id="a1">domu</a>.', 'Come back <a id="a1">home</a>.'
        )
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede do <a href="https://example.com/a">Prahy</a>. '
                    'Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )

        carried = self.carried_for(
            'Jede do <a id="a1">Prahy</a>. Vrat se <a id="a2">domu</a>.'
        )
        kinds = {
            kind
            for kind, _text in source_diff(
                carried.outdated_from.data, carried.translation_of.data
            )
        }
        self.assertEqual(kinds, {"same"})

    def test_source_diff_of_a_split_second_part_with_a_link_has_no_added_or_removed_piece(
        self,
    ):
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede do <a href="https://example.com/a">Prahy</a>. '
                    'Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )
        self.translate(
            "a",
            'Jede do <a id="a1">Prahy</a>. Vrat se <a id="a2">domu</a>.',
            'Go to <a id="a1">Prague</a>. Come back <a id="a2">home</a>.',
        )
        self.set_blocks(
            [
                (
                    "a",
                    '<p>Jede do <a href="https://example.com/a">Prahy</a>.</p>'
                    '<p>Vrat se <a href="https://example.com/b">domu</a>.</p>',
                )
            ]
        )

        carried = self.carried_for('Vrat se <a id="a1">domu</a>.')
        self.assertEqual(carried.data, 'Come back <a id="a1">home</a>.')
        kinds = {
            kind
            for kind, _text in source_diff(
                carried.outdated_from.data, carried.translation_of.data
            )
        }
        self.assertEqual(kinds, {"same"})
