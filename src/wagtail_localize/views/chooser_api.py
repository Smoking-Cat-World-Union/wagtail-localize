"""
Read-only lookups for the translation editor's page, image and document choosers.

Wagtail 8.1 removed the internal admin API (``/admin/api/main/``) that these
choosers used to query, so wagtail-localize serves the few fields it needs itself.
"""

from rest_framework import fields, serializers, viewsets
from wagtail.documents import get_document_model
from wagtail.images import get_image_model
from wagtail.models import Page


# The rendition the admin API's image endpoint served as ``thumbnail``
THUMBNAIL_FILTER_SPEC = "max-165x165"


class TitledObjectSerializer(serializers.Serializer):
    id = fields.ReadOnlyField(source="pk")
    title = fields.ReadOnlyField()


class ImageSerializer(TitledObjectSerializer):
    thumbnail = fields.SerializerMethodField()

    def get_thumbnail(self, image):
        rendition = image.get_rendition(THUMBNAIL_FILTER_SPEC)
        return {
            "url": rendition.url,
            "width": rendition.width,
            "height": rendition.height,
        }


class PageViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TitledObjectSerializer

    def get_queryset(self):
        return Page.objects.all()


class ImageViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ImageSerializer

    def get_queryset(self):
        return get_image_model().objects.all()


class DocumentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TitledObjectSerializer

    def get_queryset(self):
        return get_document_model().objects.all()
