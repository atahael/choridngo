"""Scoped direct-transfer tickets and storage reservations."""
from alembic import op
import sqlalchemy as sa
revision="0002_transfers_and_quotas"
down_revision="0001_initial"
branch_labels=None
depends_on=None
def upgrade():
    op.add_column("analyses",sa.Column("storage_bytes",sa.BigInteger(),nullable=False,server_default="0"))
    op.add_column("analyses",sa.Column("reserved_bytes",sa.BigInteger(),nullable=False,server_default="0"))
    op.create_table("transfer_tickets",sa.Column("id",sa.String(64),primary_key=True),sa.Column("owner_id",sa.String(64),sa.ForeignKey("owner_sessions.id"),nullable=False),sa.Column("purpose",sa.String(12),nullable=False),sa.Column("resource_id",sa.String(36)),sa.Column("payload",sa.JSON(),nullable=False),sa.Column("consumed",sa.Boolean(),nullable=False),sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False))
    for column in ("owner_id","purpose","expires_at"):
        op.create_index("ix_transfer_tickets_"+column,"transfer_tickets",[column])
def downgrade():
    op.drop_table("transfer_tickets")
    op.drop_column("analyses","reserved_bytes")
    op.drop_column("analyses","storage_bytes")
