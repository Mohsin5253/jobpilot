"""Track referral outcomes independently of application stages."""
import sqlalchemy as sa
from alembic import op

revision = "79daaf2168cb"
down_revision = "5c1e7a9d3f62"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("outreach_drafts", sa.Column("referral_status", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("outreach_drafts", "referral_status")
