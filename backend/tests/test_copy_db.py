"""Database copy script and DB-embedded model artifact."""
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import services
from app.config import get_settings
from app.ml.train import load_bundle, train_and_register
from app.models import Base, Circuit, ModelVersion
from tests.test_tyres import enriched  # noqa: F401  (fixture: 8 ingested fixture races)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import copy_db  # noqa: E402


def test_model_loads_from_database_copy_when_file_is_gone(enriched: Any, tmp_path: Path) -> None:  # noqa: F811
    session, _, _ = enriched
    get_settings().artifacts_dir = tmp_path / "artifacts"
    services._bundles.clear()
    services._pace.clear()
    mv = train_and_register(session, test_races=2)
    assert mv.artifact_blob
    Path(mv.artifact_path).unlink()  # simulate an ephemeral disk wiped by a redeploy
    assert load_bundle(mv).numeric


def test_copy_moves_all_rows_and_embeds_artifact(tmp_path: Path) -> None:
    src_url, dst_url = f"sqlite:///{tmp_path / 'src.db'}", f"sqlite:///{tmp_path / 'dst.db'}"
    art = tmp_path / "m.joblib"
    art.write_bytes(b"model-bytes")
    for url in (src_url, dst_url):
        Base.metadata.create_all(create_engine(url))
    with Session(create_engine(src_url)) as s:
        s.add(Circuit(circuit_id="c1", name="Test Ring", country="X"))
        s.add(ModelVersion(name="laptime", is_active=True, artifact_path=str(art), feature_spec={}, hyperparameters={},
                           train_races=[], test_races=[], metrics={}, data_fingerprint="f", random_seed=1))
        s.commit()
    counts = copy_db.copy(src_url, dst_url)
    assert counts["circuits"] == 1 and counts["model_versions"] == 1
    with Session(create_engine(dst_url)) as t:
        assert t.scalar(select(ModelVersion.artifact_blob)) == b"model-bytes"  # embedded from the file
    with pytest.raises(SystemExit):  # copying into a non-empty target is refused
        copy_db.copy(src_url, dst_url)
    assert copy_db.copy(src_url, dst_url, replace=True)["circuits"] == 1
