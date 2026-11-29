"""Public snapshot caching must retain read guards and exact revision identity."""
from datetime import datetime, timedelta
import json
from uuid import uuid4
import pytest

from app.core.config import get_settings
from app.models import DecisionBoardSnapshot
from app.services.decision_board_service import READ_MODEL_VERSION
from app.utils.hashing import stable_hash
from app.workspace import read_model


@pytest.fixture
def snapshot_db(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    engine = create_engine(f'sqlite:///{tmp_path / "snapshot-only.sqlite3"}')
    DecisionBoardSnapshot.__table__.create(engine)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def test_wire_cache_matches_projection_and_invalidates_revisions(snapshot_db, monkeypatch):
    db_session = snapshot_db
    settings = get_settings()
    generated = datetime.now(settings.timezone) - timedelta(minutes=2)
    payload = {
        'snapshot_id': uuid4().hex, 'generated_at': generated.isoformat(),
        'read_model_version': READ_MODEL_VERSION, 'config_hash': stable_hash(settings.load_strategy()),
        'freshness': 'fresh', 'rows': [
            {'ts_code': '512480.SH', 'name': '合成标的', 'grade': '中性观察',
             'theme_l1': '合成主题', 'history': [{'close': 1.23456789}],
             'forecasts': {'1': {'expected_return': 0.01234567}}},
        ],
    }
    snapshot = DecisionBoardSnapshot(snapshot_id=payload['snapshot_id'], generated_at=generated,
                                     payload_json=payload, freshness='fresh')
    db_session.add(snapshot); db_session.flush()
    expected = read_model.overview(db_session, settings)
    first = read_model.overview_response(db_session, settings)
    assert json.loads(first.body) == expected
    # A hit still checks the database. Reusing the same ID may not reuse old bytes.
    original = read_model.DecisionBoardService._read_snapshot
    calls = []
    def observed(self, *args, **kwargs):
        calls.append(1)
        return original(self, *args, **kwargs)
    monkeypatch.setattr(read_model.DecisionBoardService, '_read_snapshot', observed)
    assert read_model.overview_response(db_session, settings).body == first.body
    assert calls == []
    snapshot.payload_json = {**payload, 'rows': [{**payload['rows'][0], 'name': '修订后的标的'}]}
    db_session.flush()
    revised = json.loads(read_model.overview_response(db_session, settings).body)
    assert revised['rows'][0]['name'] == '修订后的标的' and len(calls) == 1
    # Neither a caller's decoded mutation nor a different theme/horizon may contaminate it.
    revised['rows'][0]['name'] = '调用者改写'
    assert json.loads(read_model.overview_response(db_session, settings).body)['rows'][0]['name'] == '修订后的标的'
    assert json.loads(read_model.overview_response(db_session, settings, theme='别的主题').body)['rows'] == []
    assert json.loads(read_model.overview_response(db_session, settings, horizon=7).body) == read_model.overview(db_session, settings, horizon=7)
    # A config file replacement inside one read must not make key A contain a B projection.
    strategy = settings.load_strategy()
    config_reads = []
    def interleaved_config(self):
        config_reads.append(1)
        # Construction also loads strategy for an unused SR service; the next
        # read is the overview key. A third read would reproduce the race.
        return strategy if len(config_reads) <= 2 else {**strategy, 'interleaved-revision': 1}
    read_model._OVERVIEW_WIRE.clear()
    monkeypatch.setattr(type(settings), 'load_strategy', interleaved_config)
    consistent = json.loads(read_model.overview_response(db_session, settings).body)
    assert len(config_reads) == 2 and consistent['rows'][0]['grade'] == '中性观察'
    assert json.loads(read_model.overview_response(db_session, settings).body)['rows'][0]['grade'] == '数据异常'
    monkeypatch.setattr(type(settings), 'load_strategy', lambda self: strategy)
    assert json.loads(read_model.overview_response(db_session, settings).body)['rows'][0]['grade'] == '中性观察'
    # Corrupt nonfinite persisted fields are not silently converted into cached nulls.
    snapshot.payload_json = {**payload, 'rows': [{**payload['rows'][0], 'forecasts': {'1': {'expected_return': float('nan')}}}]}
    db_session.flush()
    with pytest.raises(ValueError, match='Out of range float'):
        read_model.overview_response(db_session, settings)
    snapshot.payload_json = payload; db_session.flush()
    # A same-ID metadata revision into the future remains blocked, never falls back.
    snapshot.generated_at = datetime.now(settings.timezone) + timedelta(days=1)
    db_session.flush()
    blocked = json.loads(read_model.overview_response(db_session, settings).body)
    assert blocked['rows'] == [] and blocked['freshness_at_capture'] == 'blocked'
    # Changing the live strategy invalidates the cached read contract.
    snapshot.generated_at = generated; db_session.flush()
    strategy = settings.load_strategy()
    monkeypatch.setattr(type(settings), 'load_strategy', lambda self: {**strategy, 'revision-test': 1})
    stale = json.loads(read_model.overview_response(db_session, settings).body)
    assert stale['freshness_at_capture'] == 'stale'
    assert stale['rows'][0]['grade'] == '数据异常'
    db_session.delete(snapshot); db_session.flush()


def test_nonfinite_http_failure_isolated_between_successful_reads(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.db.session import get_db
    from app.main import app

    settings = get_settings()
    monkeypatch.setattr(settings, 'auth_enabled', False)
    monkeypatch.setattr(settings, 'workspace_research_source', 'database')
    engine = create_engine(f'sqlite:///{tmp_path / "http-only.sqlite3"}', connect_args={'check_same_thread': False})
    DecisionBoardSnapshot.__table__.create(engine)
    payload = {'read_model_version': READ_MODEL_VERSION, 'config_hash': stable_hash(settings.load_strategy()),
               'rows': [{'ts_code': '512480.SH', 'name': '合成标的', 'forecasts': {'1': {'expected_return': .0123}}}]}
    with Session(engine) as db, db.begin():
        db.add(DecisionBoardSnapshot(snapshot_id=uuid4().hex, generated_at=datetime.now(settings.timezone)-timedelta(minutes=1), payload_json=payload))
    def local_db():
        with Session(engine) as db:
            yield db
    overrides = dict(app.dependency_overrides)
    try:
        app.dependency_overrides[get_db] = local_db
        client = TestClient(app, raise_server_exceptions=False)
        before = client.get('/api/workspace/overview')
        assert before.status_code == 200
        with Session(engine) as db, db.begin():
            snapshot = db.query(DecisionBoardSnapshot).one()
            snapshot.payload_json = {**payload, 'rows': [{**payload['rows'][0], 'forecasts': {'1': {'expected_return': float('nan')}}}]}
        rejected = client.get('/api/workspace/overview')
        assert rejected.status_code == 500
        assert 'NaN' not in rejected.text and 'Traceback' not in rejected.text
        with Session(engine) as db, db.begin():
            db.query(DecisionBoardSnapshot).one().payload_json = payload
        after = client.get('/api/workspace/overview')
        assert after.status_code == 200 and after.json() == before.json()
    finally:
        app.dependency_overrides.clear(); app.dependency_overrides.update(overrides)
        engine.dispose()
