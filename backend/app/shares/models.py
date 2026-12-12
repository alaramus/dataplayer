"""The share record, the log of who opened it, and what the API says about both.

D58: none of this carries a right. A row here names a place in the application
and who made the address; whether the person holding it may read anything is
still a grant on the connection (D33).
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, field_validator
from pydantic import Field as PydanticField
from sqlalchemy import Column, DateTime, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.core.access import Grant
from app.core.schemas import get_datetime_utc
from app.shares.view import MAX_COLUMNS, SharedView, SnapshotData

# 128 bits in base64url is 22 characters. The column is wider so that a longer
# token can be issued later without a migration.
TOKEN_BYTES = 16
MAX_NODE_ID = 1024
MAX_LABEL = 255


class Share(SQLModel, table=True):
    """One address: a connection, a node, and the view over it.

    The names of the connection and the node are copied in at creation, because
    the screen shown to a reader without a grant cannot ask the source what
    anything is called. They are as they were then, and the owner — who can
    read the source — sees the current ones.

    `view` is stored as JSON and validated through `SharedView` on the way in
    and on the way out. The column is storage; the boundary is the model.
    """

    __table_args__ = (
        # D59: the same view shared twice is the same record. Held by the
        # database and not only by the lookup before an insert, because two
        # windows of one person press the button at the same moment.
        UniqueConstraint("author_id", "fingerprint", name="uq_share_author_view"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    token: str = Field(max_length=64, unique=True, index=True)
    author_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    connector_id: uuid.UUID = Field(
        foreign_key="connector.id", nullable=False, ondelete="CASCADE", index=True
    )
    node_id: str = Field(max_length=MAX_NODE_ID)
    connector_label: str = Field(max_length=MAX_LABEL)
    node_label: str = Field(max_length=MAX_LABEL)
    view: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    fingerprint: str = Field(max_length=64)
    created_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )


class ShareSnapshot(SQLModel, table=True):
    """The captured page a snapshot link carries, and when it was taken (D552).

    Present only on a snapshot link: a live link has no row here and reads
    the source instead. The columns and rows are storage; the boundary is
    `SnapshotData`, validated on the way in and out like `Share.view`.
    """

    __tablename__ = "share_snapshot"

    share_id: uuid.UUID = Field(
        foreign_key="share.id", primary_key=True, ondelete="CASCADE"
    )
    snapshot_columns: list[dict[str, Any]] = Field(sa_column=Column(JSONB, nullable=False))
    snapshot_rows: list[Any] = Field(sa_column=Column(JSONB, nullable=False))
    captured_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )


class ShareOpen(SQLModel, table=True):
    """That somebody opened a link, once per person.

    The question this answers is "did it reach them", so the author's own opens
    are not written: their own name in their own log is noise to filter out by
    eye every time.
    """

    share_id: uuid.UUID = Field(
        foreign_key="share.id", primary_key=True, ondelete="CASCADE"
    )
    user_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    opens: int = Field(default=1)
    first_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    last_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )


# Open, and the three ways it stops being open. Kept as one column rather than
# a pair of booleans: "declined" and "cancelled" are different answers, and a
# row can only be in one of these states.
RequestState = Literal["pending", "approved", "declined", "cancelled"]


class AccessRequest(SQLModel, table=True):
    """Somebody asking the owner of a connection for access to it.

    D61: it hangs off the connection and not off the link, because rights live
    on the connection — deleting a link must not silently withdraw an ask the
    owner has already been told about. The link is kept beside it as context
    and is cleared when it goes.

    Durable on purpose: a notification fired at whoever happens to be connected
    is lost when the owner is offline, and the person who asked has no way of
    knowing that it was.
    """

    __table_args__ = (
        # One open ask per person and connection. Partial, because the rule is
        # about what is waiting: somebody refused today may ask again next
        # month, and a closed row must not stand in the way of that.
        Index(
            "uq_accessrequest_pending",
            "connector_id",
            "requester_id",
            unique=True,
            postgresql_where=text("state = 'pending'"),
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    connector_id: uuid.UUID = Field(
        foreign_key="connector.id", nullable=False, ondelete="CASCADE", index=True
    )
    requester_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    # The link it came through, so the owner can see where somebody arrived
    # from. Nulled rather than cascaded: the ask outlives the address.
    share_id: uuid.UUID | None = Field(
        default=None, foreign_key="share.id", ondelete="SET NULL"
    )
    state: str = Field(default="pending", max_length=16)
    created_at: datetime | None = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    answered_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )


class AccessRequestPublic(BaseModel):
    """One ask, as the owner of the connection sees it."""

    id: uuid.UUID
    connector_id: uuid.UUID
    connector_label: str
    requester_id: uuid.UUID
    requester_email: str
    requester_name: str | None = None
    node_label: str | None = None
    state: RequestState
    created_at: datetime | None = None


class AccessRequestsPublic(BaseModel):
    data: list[AccessRequestPublic]


class RequestApproval(BaseModel):
    """The level the owner decides on when they say yes.

    `read` by default: the ask itself is always for `read` (D61), and giving
    more is a deliberate movement rather than a default.
    """

    access: Grant = "read"


class ShareCreate(BaseModel):
    """Make an address for what the caller is looking at.

    The node's label comes from the client because it is what the catalog put
    on screen, and the server would have to walk the source to learn it. The
    connection's name is not accepted: the server has the row.
    """

    connector_id: uuid.UUID
    node_id: str = PydanticField(min_length=1, max_length=MAX_NODE_ID)
    node_label: str = PydanticField(min_length=1, max_length=MAX_LABEL)
    view: SharedView


class SnapshotCreate(ShareCreate):
    """Capture the page at `page` as the sender's grid draws it now (D552).

    `columns` are the columns drawn in the grid, in drawn order: the server
    re-reads the page and keeps only these, so a hidden column's values never
    enter the stored copy. `spend_bytes` is what the sender already accepted
    for this read, when a source charges by the byte.
    """

    page: int = PydanticField(ge=0, le=100_000)
    columns: list[str] = PydanticField(min_length=1, max_length=MAX_COLUMNS)
    spend_bytes: int | None = PydanticField(default=None, ge=0)

    @field_validator("columns")
    @classmethod
    def _columns_are_unique(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("snapshot columns must be unique")
        if any(len(name) > MAX_LABEL or not name for name in value):
            raise ValueError("snapshot column names are bounded")
        return value


class ShareOpener(BaseModel):
    """One person who opened a link, and how often."""

    user_id: uuid.UUID
    email: str
    full_name: str | None = None
    opens: int
    first_at: datetime | None = None
    last_at: datetime | None = None


class SharePublic(BaseModel):
    """A link as the person who may see it does.

    `can_delete` is the answer to "may I remove this from here", decided by the
    server: the author removes their own, the owner of the connection removes
    any made to it.

    The body of the view is not here. A list of links is a list of addresses;
    the body matters only when one is followed, and leaving it out means a body
    written by a future version cannot spoil the list it appears in.
    """

    id: uuid.UUID
    token: str
    connector_id: uuid.UUID
    connector_label: str
    node_id: str
    node_label: str
    created_at: datetime | None = None
    shared_by: str
    can_delete: bool
    snapshot: bool = False
    captured_at: datetime | None = None
    openers: list[ShareOpener] = PydanticField(default_factory=list)


class SharesPublic(BaseModel):
    data: list[SharePublic]


class ShareTarget(BaseModel):
    """A resolved link the caller may follow."""

    state: Literal["open"] = "open"
    share_id: uuid.UUID
    connector_id: uuid.UUID
    connector_label: str
    node_id: str
    node_label: str
    view: SharedView
    shared_by: str


class ShareSnapshotTarget(BaseModel):
    """A resolved snapshot link: the captured page, and nothing to fetch it with.

    D552: the exception to D58. A snapshot carries its rows, so following the
    link needs no standing on the connection — only a signed-in account
    holding the token. No connector or node id is sent: there is nothing a
    reader could ask the source with them.
    """

    state: Literal["snapshot"] = "snapshot"
    share_id: uuid.UUID
    connector_label: str
    node_label: str
    view: SharedView
    snapshot: SnapshotData
    shared_by: str


class ShareBarred(BaseModel):
    """A resolved link the caller has no standing for.

    D60: a normal outcome of this route, not an error. It names the connection
    on purpose — a deliberate deviation from D33's silence, argued in
    `docs/architecture/sharing.md` — because a request for access that cannot
    say what it is about is not answerable.
    """

    state: Literal["no_access"] = "no_access"
    connector_label: str
    node_label: str
    shared_by: str
    # Whether this reader has already asked and is waiting, so the screen
    # offers the button or the answer to it rather than both.
    requested: bool = False


ShareResolved = Annotated[
    ShareTarget | ShareSnapshotTarget | ShareBarred,
    PydanticField(discriminator="state"),
]
