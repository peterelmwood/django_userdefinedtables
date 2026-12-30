"""Helpers that turn the library's generic columns and entries into their specific types."""

from django.core.exceptions import ObjectDoesNotExist

from userdefinedtables.models import COLUMN_TYPES, ENTRY_TYPES, ChoiceEntry, LookupColumnEntry


def with_column_types(columns):
    """Load each column's specific type in the same query, so looking it up needs no more queries."""
    return columns.select_related(*[column_type._meta.model_name for column_type in COLUMN_TYPES])


def get_column_type_instance(column):
    """Get the specific column type instance for a column."""
    for col_type in COLUMN_TYPES:
        try:
            return getattr(column, col_type._meta.model_name)
        except (AttributeError, ObjectDoesNotExist):
            continue
    return None


def get_entries(entry_type, **filters):
    entries = entry_type.objects.filter(**filters)
    # A choice is shown by its text, which is on the related model
    return entries.select_related("value") if entry_type is ChoiceEntry else entries


def get_display_values(entries):
    """
    Map each entry's id to the value to show for it.

    A lookup entry only points to another entry, so it shows the value of the entry at the end of its lookups.
    """
    known = {entry.pk: entry for entry in entries}
    while (
        missing := {entry.value_id for entry in known.values() if isinstance(entry, LookupColumnEntry)} - known.keys()
    ):
        found = {entry.pk: entry for entry_type in ENTRY_TYPES for entry in get_entries(entry_type, pk__in=missing)}
        known |= dict.fromkeys(missing) | found

    values = {}
    for entry in entries:
        shown, seen = entry, set()
        while isinstance(shown, LookupColumnEntry) and shown.pk not in seen:
            seen.add(shown.pk)
            shown = known[shown.value_id]
        values[entry.pk] = shown.value if shown else ""
    return values
