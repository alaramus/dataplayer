"""Where a field goes in the window that edits it.

Declared by the model that declares the field, because it is a statement about
the fields: that a host and a port together are an address, and that both
belong on the connection tab. The screen cannot know that. Left to it, the rule
would be inferred — "a number is narrow, so it fits beside the thing above it"
— which is a rule about addresses living in a component that has never heard of
one.

It travels as `json_schema_extra`, so it reaches the client through the same
JSON Schema as the titles and the defaults, and needs no second channel.
"""

from pydantic.config import JsonDict

# The tab a field lands on when its model says nothing else. One tab is not a
# choice, so a window showing only this group draws no tab strip at all.
DEFAULT_GROUP = "general"

# What a file picker offers for a field read from a file. A filter, not a
# rule: the picker still lets a person choose any file, and what is read is
# checked as the text it is, by the field's own validator.
PEM_FILE = ".pem,.crt,.cer,.key"
JSON_FILE = ".json"


def layout(
    *,
    group: str = DEFAULT_GROUP,
    row: str | None = None,
    multiline: bool = False,
    purpose: str | None = None,
    file: str | None = None,
    shown_when: tuple[str, list[str]] | None = None,
) -> JsonDict:
    """Fields sharing a `row` are laid out on one line, in declaration order.

    The row is named rather than numbered so that inserting a field between
    two others does not renumber everything after it.

    `multiline` says the value is written on several lines — the members of a
    Redis set, one per line — so the form gives it a box instead of a line.
    A statement about the field, made where the field is: the type is `str`
    either way, and a screen inferring "long" from "string" would give every
    host name six lines.

    `purpose` says what the value means when a box would not do — the id of
    one of the owner's SSH keys, the key a server proved itself with — so the
    form can offer the right control without knowing which source asked.

    `file` says the value is usually the text of a file somebody has — a PEM
    certificate, a key in JSON — and names the extensions to offer. The form
    reads the chosen or dropped file in the browser and puts its text in the
    field, so what reaches the server is the same text a paste would give.

    `shown_when` names another field and the values of it under which this one
    is shown: the day of the week only when a schedule runs once a week. A
    field out of sight still travels, and the model ignores it there.
    """
    extra: JsonDict = {"group": group}
    if row is not None:
        extra["row"] = row
    if multiline:
        extra["x-ui-multiline"] = True
    if purpose is not None:
        extra["x-ui-purpose"] = purpose
    if file is not None:
        extra["x-ui-file"] = file
    if shown_when is not None:
        extra["x-ui-shown-when"] = {"field": shown_when[0], "values": list(shown_when[1])}
    return extra
