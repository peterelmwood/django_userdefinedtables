from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import transaction
from django.template.defaultfilters import filesizeformat
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from example.apps.userplayground.columns import (
    get_column_type_instance,
    get_display_values,
    get_entries,
    with_column_types,
)
from userdefinedtables.models import (
    COLUMN_TYPES,
    BinaryColumn,
    Column,
    DateTimeColumn,
    Entry,
    List,
    LookupColumn,
    NumericalColumn,
    PictureColumn,
    Row,
    SingleLineOfTextColumn,
    get_entry_type_for_column,
)

MAX_PICTURE_BYTES = 5 * 1024 * 1024

column_names = [col_type._meta.object_name for col_type in COLUMN_TYPES]


class AddTableForm(forms.ModelForm):
    class Meta:
        model = List
        exclude = []


class AddColumnForm(forms.ModelForm):
    column = forms.ChoiceField(
        widget=forms.RadioSelect,
        choices=enumerate(column_names),
        required=True,
        help_text="Determine which column type matches your needs.",
        error_messages={"required": _("Column selection is required.")},
    )

    class Meta:
        model = Column
        fields = ["column", "name", "description", "required", "unique"]

    def __init__(self, *args, list=None, **kwargs):
        """
        ``list`` is the ``List`` the new column will belong to. It is excluded from the form's
        fields, so the model's per-list name uniqueness constraint is not checked by the ModelForm
        machinery; passing it in lets ``clean`` enforce that constraint before anything is saved.
        """
        super().__init__(*args, **kwargs)
        self.list = list

    def clean_column(self):
        # Only runs once the ChoiceField has validated the submitted value, so a missing or
        # out-of-range selection keeps its field error instead of raising here.
        column_type_index = int(self.cleaned_data["column"])
        try:
            return COLUMN_TYPES[column_type_index]
        except IndexError:
            raise forms.ValidationError(
                _("Cannot select a column that doesn't exist."),
                params={"column": column_type_index},
            ) from None

    def clean(self):
        cleaned_data = super().clean()
        name = cleaned_data.get("name")
        if name and self.list is not None and self.list.columns.filter(name=name).exists():
            self.add_error(
                "name",
                forms.ValidationError(
                    _("A column named '%(name)s' already exists in this list."),
                    code="duplicate_name",
                    params={"name": name},
                ),
            )
        return cleaned_data


class LookupChoiceField(forms.ModelChoiceField):
    """Offers the entries of a lookup column's configured list and column, and accepts no others."""

    def __init__(self, *, lookup_column, **kwargs):
        source = get_column_type_instance(with_column_types(Column.objects).get(pk=lookup_column.lookup_column_id))
        if source:
            queryset = get_entries(
                get_entry_type_for_column(type(source)), column=source, row__list=lookup_column.lookup_list_id
            )
        else:
            queryset = Entry.objects.none()
        super().__init__(queryset, **kwargs)
        self.display_values = get_display_values(queryset)

    def label_from_instance(self, entry):
        return str(self.display_values.get(entry.pk, ""))


def validate_picture_size(picture):
    if picture.size > MAX_PICTURE_BYTES:
        raise forms.ValidationError(
            _("The picture is larger than %(limit)s."),
            code="picture_too_large",
            params={"limit": filesizeformat(MAX_PICTURE_BYTES)},
        )


def build_entry_field(column):
    """
    Build the form field for one column.

    The entry model's own ``value`` field supplies the form field, which already fits most column types.
    Only the differences are listed here, so this is the one place to change when a column type is added.
    """
    options = {
        "label": f"{column.name} *" if column.required else column.name,
        "required": column.required,
        # Help text is rendered as HTML, and the description is typed in by users
        "help_text": format_html("{} ({})" if column.description else "{1}", column.description, type(column).__name__),
    }
    match column:
        case SingleLineOfTextColumn():
            options["max_length"] = column.maximum_length
        case NumericalColumn():
            options |= {"min_value": column.minimum, "max_value": column.maximum}
        case DateTimeColumn():
            limits = ((MinValueValidator, column.earliest_date), (MaxValueValidator, column.latest_date))
            options |= {
                "widget": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                "validators": [validator(limit) for validator, limit in limits if limit is not None],
            }
        case BinaryColumn():
            # A checkbox can't tell "no" from "not answered"
            options |= {
                "form_class": forms.TypedChoiceField,
                "choices": [("", _("-- Select --")), ("true", _("Yes")), ("false", _("No"))],
                "coerce": lambda value: value == "true",
                "empty_value": None,
            }
        case PictureColumn():
            options["validators"] = [validate_picture_size]
        case LookupColumn():
            return LookupChoiceField(lookup_column=column, **options)
    return get_entry_type_for_column(type(column))._meta.get_field("value").formfield(**options)


class AddRowForm(forms.Form):
    """One field per column of a list. Saving creates the row and an entry for each value that was filled in."""

    def __init__(self, *args, list, **kwargs):
        super().__init__(*args, **kwargs)
        self.list = list
        columns = map(get_column_type_instance, with_column_types(list.columns).order_by("index"))
        self.columns = {f"column_{column.pk}": column for column in columns if column}
        for name, column in self.columns.items():
            self.fields[name] = build_entry_field(column)

    @transaction.atomic
    def save(self):
        row = Row.objects.create(list=self.list)
        for name, column in self.columns.items():
            value = self.cleaned_data[name]
            if value not in self.fields[name].empty_values:
                get_entry_type_for_column(type(column)).objects.create(row=row, column=column, value=value)
        return row
