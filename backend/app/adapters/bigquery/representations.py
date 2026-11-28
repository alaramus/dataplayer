"""What a BigQuery node may be opened as (D481)."""

from app.adapters.content import NodeRepresentation
from app.core.translation import N_

TABLE_REPRESENTATION = NodeRepresentation(kind="table", title=N_("View as table"))
DDL_REPRESENTATION = NodeRepresentation(kind="sql", title=N_("View DDL"))
