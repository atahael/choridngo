"""Initial private sessions, audio analyses and durable jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("owner_sessions", sa.Column("id", sa.String(64), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_owner_sessions_expires_at", "owner_sessions", ["expires_at"])
    op.create_table("analyses", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("owner_id", sa.String(64), sa.ForeignKey("owner_sessions.id"), nullable=False),
                    sa.Column("title", sa.String(200), nullable=False), sa.Column("source", sa.String(20), nullable=False),
                    sa.Column("youtube_video_id", sa.String(11)), sa.Column("audio_path", sa.Text(), nullable=False),
                    sa.Column("storage_key", sa.Text()), sa.Column("result", sa.JSON()), sa.Column("settings", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_analyses_owner_id", "analyses", ["owner_id"])
    op.create_index("ix_analyses_created_at", "analyses", ["created_at"])
    op.create_table("jobs", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id"), nullable=False),
                    sa.Column("owner_id", sa.String(64), sa.ForeignKey("owner_sessions.id"), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("stage", sa.String(100), nullable=False),
                    sa.Column("progress", sa.Integer(), nullable=False), sa.Column("error", sa.Text()),
                    sa.Column("retryable", sa.Boolean(), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
                    sa.Column("transcribe", sa.Boolean(), nullable=False), sa.Column("language", sa.String(10)),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_jobs_analysis_id", "jobs", ["analysis_id"])
    op.create_index("ix_jobs_owner_id", "jobs", ["owner_id"])


def downgrade():
    op.drop_table("jobs")
    op.drop_table("analyses")
    op.drop_table("owner_sessions")
