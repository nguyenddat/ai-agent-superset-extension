import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from uuid import uuid4

import pytest
import superset.extensions
from flask import Flask, g
from flask_login import LoginManager, UserMixin, current_user


def test_ingestion_worker_preserves_requesting_user_for_superset_acl(monkeypatch):
    class User(UserMixin):
        id = 7

    user = User()
    job = SimpleNamespace(id=uuid4(), database_id=1, topic="table", requested_by_user_id=user.id)
    completed, closed = [], []
    session = SimpleNamespace(get=lambda model, identifier: user, commit=lambda: None, rollback=lambda: None)
    services = SimpleNamespace(
        index=SimpleNamespace(close=lambda: closed.append("index")),
        embedding=SimpleNamespace(close=lambda: closed.append("embedding")),
    )

    def sync(database_id, topics):
        assert g.user is user
        assert current_user.get_id() == str(user.id)
        assert (database_id, topics) == (1, ["table"])
        return SimpleNamespace(database_id=1, topics=topics, total=1, indexed=0, unchanged=1, deleted=0)

    repository = SimpleNamespace(
        claim=lambda identifier: job, get=lambda identifier: job,
        complete=lambda selected, payload: completed.append((selected, payload)),
        fail=lambda *args: pytest.fail("Ingestion unexpectedly failed"),
    )
    package = "text_to_bi.superset_text_to_bi.modules.text2sql"
    modules = {
        package + ".dependencies": {
            "index_services": lambda: services, "ingestion_service": lambda selected: SimpleNamespace(sync=sync),
        },
        package + ".migrations": {"ensure_text2sql_tables": lambda: None},
        package + ".repositories.ingestion_job_repository": {
            "IngestionJobRepository": lambda selected: repository, "retry_delay_seconds": lambda attempts: 0,
        },
        "text_to_bi.superset_text_to_bi.modules.auth.models": {"User": User},
    }
    for name, values in modules.items():
        module = ModuleType(name)
        module.__dict__.update(values)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(superset.extensions, "db", SimpleNamespace(session=session))
    celery_app = SimpleNamespace(task=lambda **options: lambda function: function)
    monkeypatch.setattr(superset.extensions, "celery_app", celery_app, raising=False)
    path = Path(__file__).parents[1] / "src/text_to_bi/superset_text_to_bi/modules/text2sql/worker.py"
    specification = importlib.util.spec_from_file_location(package + ".worker_under_test", path)
    worker = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(worker)

    app = Flask("ingestion-worker-test")
    app.secret_key = "test-only"
    LoginManager(app)
    task = SimpleNamespace(retry=lambda **options: pytest.fail("Ingestion unexpectedly retried"))
    with app.app_context():
        result = worker._process_ingestion_job(task, str(job.id), app)
    assert result == {"database_id": 1, "topics": ["table"], "total": 1, "indexed": 0, "unchanged": 1, "deleted": 0}
    assert completed == [(job, result)]
    assert closed == ["index", "embedding"]
