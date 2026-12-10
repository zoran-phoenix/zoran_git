"""Keep explicit confirmations separate across credential rotations."""

import sqlalchemy as sa
from alembic import op

revision = "f17100000017"
down_revision = "f17000000017"
branch_labels = None
depends_on = None

SOURCE = ["owner_id", "alert_id", "alert_version", "tracking_version", "language"]
NAME = "uq_notification_confirmation_credential"


def upgrade():
    constraints = sa.inspect(op.get_bind()).get_unique_constraints("notificationconfirmation")
    old = next(c for c in constraints if c["column_names"] == SOURCE)
    op.drop_constraint(old["name"], "notificationconfirmation", type_="unique")
    op.create_unique_constraint(NAME, "notificationconfirmation", [*SOURCE, "credential_version"])


def downgrade():
    # PostgreSQL rejects duplicates atomically; never merge or delete historical consent.
    op.create_unique_constraint("uq_notification_confirmation_source", "notificationconfirmation", SOURCE)
    op.drop_constraint(NAME, "notificationconfirmation", type_="unique")
