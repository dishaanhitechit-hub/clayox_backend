"""Sessions remember which refresh token the device has received"""
import sqlalchemy as sa
from alembic import op

revision = '0005_session_confirmation'
down_revision = '0004_documents'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('user_sessions', sa.Column('confirmed_generation', sa.Integer(),
                                             server_default='0', nullable=False))


def downgrade():
    op.drop_column('user_sessions', 'confirmed_generation')
