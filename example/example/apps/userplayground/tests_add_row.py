import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from model_bakery import baker
from PIL import Image

from userdefinedtables.models import (
    BinaryColumnEntry,
    ChoiceEntry,
    CurrencyEntry,
    DateTimeColumnEntry,
    LookupColumnEntry,
    MultipleLineTextColumnEntry,
    NumberEntry,
    PictureColumnEntry,
    Row,
    SingleLineOfTextColumnEntry,
    URLColumnEntry,
)


def make_picture(name="picture.png"):
    content = BytesIO()
    Image.new("RGB", (2, 2)).save(content, format="PNG")
    return SimpleUploadedFile(name, content.getvalue(), content_type="image/png")


class RowViewsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.list = baker.make("userdefinedtables.list", name="Books")
        cls.url = reverse("add_row", args=[cls.list.pk])

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def make_column(self, model, **kwargs):
        kwargs.setdefault("list", self.list)
        return baker.make(f"userdefinedtables.{model}", **kwargs)

    def make_entry(self, column, model, value):
        row = baker.make("userdefinedtables.row", list=column.list)
        return baker.make(f"userdefinedtables.{model}", row=row, column=column, value=value)

    def make_lookup_column(self, source, **kwargs):
        return self.make_column("lookupcolumn", lookup_list=source.list, lookup_column=source, **kwargs)

    def post(self, values):
        return self.client.post(self.url, {f"column_{column.pk}": value for column, value in values.items()})

    def assertRejected(self, response, column):
        """The form is shown again with an error on the column, and no row is left behind."""
        self.assertEqual(response.status_code, 200)
        self.assertIn(f"column_{column.pk}", response.context["form"].errors)
        self.assertFalse(Row.objects.filter(list=self.list).exists())


class AddRowTests(RowViewsTestCase):
    def test_every_column_type_is_saved(self):
        choice = baker.make("userdefinedtables.choice", choice="Red")
        source = self.make_column("singlelineoftextcolumn", list=baker.make("userdefinedtables.list"))
        source_entry = self.make_entry(source, "singlelineoftextcolumnentry", "Tolkien")
        cases = [
            ("singlelineoftextcolumn", {}, "text", SingleLineOfTextColumnEntry, "text"),
            ("multiplelinetextcolumn", {}, "a\nb", MultipleLineTextColumnEntry, "a\nb"),
            ("choicecolumn", {}, choice.pk, ChoiceEntry, choice),
            ("numbercolumn", {"minimum": 1}, "0001.2345", NumberEntry, Decimal("1.2345")),
            ("currencycolumn", {}, "0", CurrencyEntry, Decimal("0")),
            ("datetimecolumn", {}, "2026-01-02T03:04", DateTimeColumnEntry, datetime(2026, 1, 2, 3, 4, tzinfo=UTC)),
            ("binarycolumn", {}, "false", BinaryColumnEntry, False),
            ("urlcolumn", {}, "https://example.com/", URLColumnEntry, "https://example.com/"),
            (
                "lookupcolumn",
                {"lookup_list": source.list, "lookup_column": source},
                source_entry.pk,
                LookupColumnEntry,
                source_entry.entry_ptr,
            ),
        ]
        columns = [self.make_column(model, required=True, **kwargs) for model, kwargs, *_ in cases]

        response = self.post({column: case[2] for column, case in zip(columns, cases, strict=True)})

        self.assertRedirects(response, reverse("list_detail", args=[self.list.pk]))
        row = Row.objects.get(list=self.list)
        for column, (model, _, _, entry_type, expected) in zip(columns, cases, strict=True):
            with self.subTest(model):
                self.assertEqual(entry_type.objects.get(row=row, column=column).value, expected)

    def test_picture_is_saved_and_shown(self):
        column = self.make_column("picturecolumn", name="Cover")

        response = self.client.post(self.url, {f"column_{column.pk}": make_picture()}, follow=True)

        entry = PictureColumnEntry.objects.get(column=column)
        self.assertContains(response, f'<img src="{entry.value.url}" alt="Cover"')

    def test_empty_optional_columns_create_only_the_row(self):
        columns = [
            self.make_column(model)
            for model in ("singlelineoftextcolumn", "choicecolumn", "picturecolumn", "numbercolumn")
        ]

        response = self.post(dict.fromkeys(columns, ""))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Row.objects.get(list=self.list).row_entries.exists())

    def test_missing_required_value_is_rejected_and_other_input_is_kept(self):
        title = self.make_column("singlelineoftextcolumn")
        for model in ("singlelineoftextcolumn", "choicecolumn", "picturecolumn", "binarycolumn"):
            with self.subTest(model):
                column = self.make_column(model, required=True)
                response = self.post({title: "The Hobbit", column: ""})
                self.assertRejected(response, column)
                self.assertContains(response, 'value="The Hobbit"')

    def test_invalid_values_are_rejected(self):
        cases = [
            ("singlelineoftextcolumn", {"maximum_length": 3}, "four"),
            ("numbercolumn", {}, "abc"),
            ("numbercolumn", {"minimum": 5}, "4"),
            ("currencycolumn", {"maximum": 5}, "6"),
            ("datetimecolumn", {}, "not a date"),
            ("datetimecolumn", {}, "1960-01-01T00:00"),
            ("binarycolumn", {}, "maybe"),
            ("urlcolumn", {}, "javascript:alert(1)"),
            ("choicecolumn", {}, "0"),
            ("choicecolumn", {}, "abc"),
        ]
        for model, kwargs, value in cases:
            with self.subTest(model, value=value):
                column = self.make_column(model, **kwargs)
                self.assertRejected(self.post({column: value}), column)

    def test_picture_must_be_an_image_within_the_size_limit(self):
        column = self.make_column("picturecolumn")

        not_an_image = SimpleUploadedFile("picture.png", b"not an image", content_type="image/png")
        self.assertRejected(self.post({column: not_an_image}), column)

        with mock.patch("example.apps.userplayground.forms.MAX_PICTURE_BYTES", 10):
            self.assertRejected(self.post({column: make_picture()}), column)

    def test_lookup_rejects_entries_outside_its_list_and_column(self):
        other_list = baker.make("userdefinedtables.list")
        source = self.make_column("singlelineoftextcolumn", list=other_list)
        lookup = self.make_lookup_column(source)
        same_list = self.make_column("singlelineoftextcolumn", list=other_list)
        unrelated = self.make_column("singlelineoftextcolumn", list=baker.make("userdefinedtables.list"))

        for column in (same_list, unrelated):
            entry = self.make_entry(column, "singlelineoftextcolumnentry", "Elsewhere")
            with self.subTest(column=column):
                self.assertRejected(self.post({lookup: entry.pk}), lookup)

    def test_form_offers_choices_lookup_values_and_the_maximum_length(self):
        baker.make("userdefinedtables.choice", choice="Red")
        self.make_column("choicecolumn")
        source = self.make_column("singlelineoftextcolumn", list=baker.make("userdefinedtables.list"))
        entry = self.make_entry(source, "singlelineoftextcolumnentry", "Tolkien")
        self.make_lookup_column(source)
        self.make_column("singlelineoftextcolumn", maximum_length=12)

        response = self.client.get(self.url)

        self.assertContains(response, ">Red</option>")
        self.assertContains(response, f'<option value="{entry.pk}">Tolkien</option>')
        self.assertContains(response, 'maxlength="12"')
        self.assertContains(response, 'enctype="multipart/form-data"')

    def test_column_text_is_escaped(self):
        self.make_column("singlelineoftextcolumn", name="<b>name</b>", description="<b>description</b>")

        response = self.client.get(self.url)

        self.assertNotContains(response, "<b>name</b>")
        self.assertNotContains(response, "<b>description</b>")
        self.assertContains(response, "&lt;b&gt;description&lt;/b&gt;")

    def test_query_count_does_not_grow_with_columns(self):
        self.make_column("urlcolumn")
        with self.assertNumQueries(2):  # the list and its columns
            self.client.get(self.url)
        for _ in range(5):
            self.make_column("urlcolumn")
        with self.assertNumQueries(2):
            self.client.get(self.url)


class ListDetailTests(RowViewsTestCase):
    def test_choices_and_lookups_show_readable_values(self):
        source = self.make_column("choicecolumn", list=baker.make("userdefinedtables.list"))
        choice = baker.make("userdefinedtables.choice", choice="Red")
        source_entry = self.make_entry(source, "choiceentry", choice)
        # A lookup of a lookup of a choice
        middle = self.make_lookup_column(source, list=baker.make("userdefinedtables.list"))
        middle_entry = self.make_entry(middle, "lookupcolumnentry", source_entry.entry_ptr)
        last = self.make_lookup_column(middle)

        self.assertContains(self.client.get(self.url), f'<option value="{middle_entry.pk}">Red</option>')
        self.make_entry(last, "lookupcolumnentry", middle_entry.entry_ptr)

        response = self.client.get(reverse("list_detail", args=[self.list.pk]))
        self.assertContains(response, "Red")
        self.assertNotContains(response, "object (")

    def test_numbers_are_not_shown_as_yes_or_no(self):
        column = self.make_column("numbercolumn")
        self.make_entry(column, "numberentry", Decimal(1))
        self.make_entry(column, "numberentry", Decimal(0))

        response = self.client.get(reverse("list_detail", args=[self.list.pk]))

        self.assertNotContains(response, ">Yes<")
        self.assertNotContains(response, ">No<")
        self.assertContains(response, "0.0000")


class DeleteTests(RowViewsTestCase):
    def test_deleting_requires_post(self):
        column = self.make_column("urlcolumn")
        row = baker.make("userdefinedtables.row", list=self.list)
        for name, item, items in (("delete_column", column, self.list.columns), ("delete_row", row, self.list.rows)):
            with self.subTest(name):
                url = reverse(name, args=[self.list.pk, item.pk])
                self.assertEqual(self.client.get(url).status_code, 405)
                self.assertTrue(items.exists())
                self.assertEqual(self.client.post(url).status_code, 302)
                self.assertFalse(items.exists())
