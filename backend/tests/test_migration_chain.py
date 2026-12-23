from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_repair_revision_is_linear_and_does_not_change_schema():
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("9f41d6b30a72")
    assert revision.down_revision == "46720e92d170"
    assert revision.module.upgrade() is None
    assert revision.module.downgrade() is None
