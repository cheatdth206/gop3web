# -*- coding: utf-8 -*-
"""
Track A1 Tests:
  1. Repo-wide AST + raw SQL check ensuring zero `.group_by(...)` calls contain PostgreSQL pg8000 `42803`-prone
     functions (`coalesce`, `upper`, `lower`, `case`) or literal bind parameters.
  2. Explicit `sqlalchemy.dialects.postgresql.dialect()` and `pg8000.dialect()` compilation check on BOTH
     the ORM query AND the live statement captured from `GET /api/admin/unmatched-transactions`
     (0 bind params in SELECT/GROUP BY vs 2 bind params in the old `upper(coalesce(..., 'PENDING'))` pattern).
  3. Live `GET /api/admin/unmatched-transactions` status count aggregation across `None` (SQL NULL), `""`, `"   "`,
     `"pending"`, `"PENDING"`, `"matched"`, `"MATCHED"`, `"ignored"`, `"IGNORED"`, whitespace variants,
     and `"REFUNDED"` on an isolated temp SQLite DB.
  4. Bank API key masking (`••••••••xxxx`), `bank_api_status` exposure in `/api/admin/settings-bundle`,
     and masked-value preservation on `POST /api/admin/config/payment` (0 writes to real config/DB).
"""

import ast
import copy
from pathlib import Path
import re

import pytest
from sqlalchemy import create_engine, event, func as sa_func, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import pg8000 as pg8000_dialect
from sqlalchemy.orm import Session, scoped_session, sessionmaker

import app as app_mod
import models
import routes.admin as admin_routes
from validation import is_masked_secret, mask_config_secrets, redact_config_secrets_for_backup

ROOT_DIR = Path(__file__).resolve().parent.parent
_FORBIDDEN_GROUPBY_CALLS = frozenset({"coalesce", "upper", "lower", "case"})
_SKIP_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", "tests"})
_RAW_GROUPBY_UNSAFE_RE = re.compile(
    r"\bgroup\s+by\b[^\n;]*\b(?:coalesce|upper|lower|case)\s*\(",
    re.IGNORECASE,
)


def _collect_repo_python_files() -> list[Path]:
    files: list[Path] = []
    for py_path in sorted(ROOT_DIR.rglob("*.py")):
        rel_parts = py_path.relative_to(ROOT_DIR).parts
        if any(part in _SKIP_DIRS for part in rel_parts):
            continue
        files.append(py_path)
    return files


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "pg_groupby_safety.db"
    tmp_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )
    tmp_session_factory = scoped_session(
        sessionmaker(autocommit=False, autoflush=False, bind=tmp_engine)
    )

    monkeypatch.setattr(models, "engine", tmp_engine)
    monkeypatch.setattr(models, "SessionLocal", tmp_session_factory)
    if hasattr(models, "_use_local_json_mirror"):
        monkeypatch.setattr(models, "_use_local_json_mirror", lambda: False)
    if hasattr(models, "_writable_data_dir"):
        monkeypatch.setattr(models, "_writable_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(models, "_DB_INITIALIZED", True)
    models.Base.metadata.create_all(bind=tmp_engine)
    app_mod.app.config["TESTING"] = True

    try:
        yield tmp_session_factory
    finally:
        tmp_session_factory.remove()
        tmp_engine.dispose()


def _login_admin(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "test-a1-admin-pass")
    res = client.post(
        "/api/admin/login",
        json={"password": "test-a1-admin-pass"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert res.status_code == 200
    return res.get_json()


def test_ast_repo_wide_groupby_pg8000_safety():
    """No `.group_by(...)` or raw SQL `GROUP BY` in repo may pass coalesce/upper/lower/case or literal bind params."""
    violations: list[str] = []
    py_files = _collect_repo_python_files()
    assert len(py_files) > 5

    for py_path in py_files:
        src = py_path.read_text(encoding="utf-8", errors="replace")
        rel_path = py_path.relative_to(ROOT_DIR)
        tree = ast.parse(src, filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if _RAW_GROUPBY_UNSAFE_RE.search(node.value):
                    violations.append(
                        f"{rel_path}:{node.lineno} unsafe raw SQL GROUP BY expression: {node.value!r}"
                    )
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "group_by"):
                continue
            for arg in node.args:
                for sub in ast.walk(arg):
                    if isinstance(sub, ast.Constant):
                        violations.append(
                            f"{rel_path}:{node.lineno} literal bind param in group_by: {sub.value!r}"
                        )
                    elif isinstance(sub, ast.Call):
                        fn_name = ""
                        if isinstance(sub.func, ast.Attribute):
                            fn_name = sub.func.attr.lower()
                        elif isinstance(sub.func, ast.Name):
                            fn_name = sub.func.id.lower()
                        if fn_name in _FORBIDDEN_GROUPBY_CALLS:
                            violations.append(
                                f"{rel_path}:{node.lineno} forbidden '{fn_name}()' in group_by"
                            )

    assert not violations, "Unsafe PostgreSQL GROUP BY detected:\n" + "\n".join(violations)


def test_postgresql_dialect_compile_unmatched_status_groupby(isolated_db, monkeypatch):
    """Compile both the ORM query and the live endpoint statement with PostgreSQL/pg8000 dialects -> 0 bind params."""
    db = isolated_db()
    try:
        # Prove why the old pattern failed pg8000 (2 separate bind params in SELECT and GROUP BY -> SQLSTATE 42803)
        legacy_buggy_query = (
            db.query(
                sa_func.upper(sa_func.coalesce(models.UnmatchedTransaction.status, "PENDING")),
                sa_func.count(models.UnmatchedTransaction.id),
            )
            .group_by(sa_func.upper(sa_func.coalesce(models.UnmatchedTransaction.status, "PENDING")))
        )
        legacy_compiled = legacy_buggy_query.statement.compile(dialect=postgresql.dialect())
        assert len(legacy_compiled.params) == 2

        direct_query = (
            db.query(
                models.UnmatchedTransaction.status,
                sa_func.count(models.UnmatchedTransaction.id),
            )
            .group_by(models.UnmatchedTransaction.status)
        )
        for dialect_obj in (postgresql.dialect(), pg8000_dialect.dialect()):
            compiled = direct_query.statement.compile(dialect=dialect_obj)
            sql_lower = str(compiled).lower()
            assert "group by unmatched_transactions.status" in sql_lower
            assert "coalesce" not in sql_lower
            assert "upper(" not in sql_lower
            assert "lower(" not in sql_lower
            assert not compiled.params, f"Expected 0 bind parameters in GROUP BY query, got {compiled.params}"
    finally:
        db.close()

    # Now intercept the ACTUAL SQLAlchemy Select emitted by live GET /api/admin/unmatched-transactions
    captured_groupby_stmts = []

    def _capture_orm_stmt(orm_execute_state):
        if orm_execute_state.is_select:
            stmt = orm_execute_state.statement
            raw_sql = str(stmt).lower()
            if "unmatched_transactions" in raw_sql and "group by" in raw_sql:
                captured_groupby_stmts.append(stmt)

    event.listen(Session, "do_orm_execute", _capture_orm_stmt)
    try:
        client = app_mod.app.test_client()
        _login_admin(client, monkeypatch)
        resp = client.get("/api/admin/unmatched-transactions")
        assert resp.status_code == 200
        assert resp.get_json()["ok"] is True
    finally:
        event.remove(Session, "do_orm_execute", _capture_orm_stmt)

    assert len(captured_groupby_stmts) == 1, (
        f"Expected 1 live GROUP BY query on unmatched_transactions, got {len(captured_groupby_stmts)}"
    )
    live_stmt = captured_groupby_stmts[0]
    for dialect_obj in (postgresql.dialect(), pg8000_dialect.dialect()):
        live_compiled = live_stmt.compile(dialect=dialect_obj)
        live_sql_lower = str(live_compiled).lower()
        assert "group by unmatched_transactions.status" in live_sql_lower
        assert "coalesce" not in live_sql_lower
        assert "upper(" not in live_sql_lower
        assert "lower(" not in live_sql_lower
        assert "case(" not in live_sql_lower
        assert not live_compiled.params, (
            f"Live /api/admin/unmatched-transactions GROUP BY query must have 0 bind params, got {live_compiled.params}"
        )


def test_unmatched_transactions_counts_mixed_null_and_case_statuses(isolated_db, monkeypatch):
    """Ensure SQL NULL, '', whitespace, lower/upper/trimmed statuses aggregate accurately."""
    now_dt = models.now_gmt7()
    db = isolated_db()
    try:
        samples = [
            ("TX_NULL_1", None),
            ("TX_EMPTY_1", ""),
            ("TX_SPACE_1", "   "),
            ("TX_PEND_LOW", "pending"),
            ("TX_PEND_UP", "PENDING"),
            ("TX_PEND_PAD", " pending "),
            ("TX_REFUNDED", "REFUNDED"),
            ("TX_MATCH_LOW", "matched"),
            ("TX_MATCH_UP", "MATCHED"),
            ("TX_MATCH_PAD", " matched "),
            ("TX_IGN_LOW", "ignored"),
            ("TX_IGN_UP", "IGNORED"),
            ("TX_IGN_PAD", " ignored "),
        ]
        for idx, (tid, st) in enumerate(samples):
            db.add(
                models.UnmatchedTransaction(
                    trans_id=tid,
                    amount=50000 + idx * 1000,
                    description=f"Khach chuyen khoan don {tid}",
                    trans_time=now_dt,
                    bank_name="BVBank - ZaloPay",
                    status=st if st is not None else "PENDING",
                )
            )
        db.commit()
        # Explicitly write a genuine SQL NULL into status to prove NULL groups aggregate into unmatched_count
        db.execute(text("UPDATE unmatched_transactions SET status = NULL WHERE trans_id = 'TX_NULL_1'"))
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()
    _login_admin(client, monkeypatch)

    resp = client.get("/api/admin/unmatched-transactions")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["unmatched_count"] == 7  # None + '' + '   ' + 'pending' + 'PENDING' + ' pending ' + 'REFUNDED'
    assert data["matched_count"] == 3    # 'matched' + 'MATCHED' + ' matched '
    assert data["ignored_count"] == 3    # 'ignored' + 'IGNORED' + ' ignored '
    assert data["total_count"] == 13

    by_tid = {item["trans_id"]: item for item in data["transactions"]}
    assert by_tid["TX_NULL_1"]["status"] is None
    assert by_tid["TX_NULL_1"]["status_group"] == "UNMATCHED"
    assert by_tid["TX_PEND_LOW"]["status_group"] == "UNMATCHED"
    assert by_tid["TX_MATCH_LOW"]["status_group"] == "MATCHED"
    assert by_tid["TX_IGN_LOW"]["status_group"] == "IGNORED"


def test_bank_api_key_masking_settings_bundle_and_payment_save_preservation(isolated_db, monkeypatch):
    """Verify ••••••••xxxx masking, bank_api_status hook, and non-destructive save when masked/empty."""
    fake_key = "demo-bank-secret-key-9876"
    fake_new_key = "rotated-bank-secret-4321"

    assert is_masked_secret("••••••••9876") is True
    assert is_masked_secret("••••••••") is True
    assert is_masked_secret("********") is True
    assert is_masked_secret("****9876") is True
    assert is_masked_secret(fake_key) is False

    raw_cfg = {
        "payment": {
            "bank_id": "970454",
            "bank_api_key": fake_key,
            "thueapibank_token": fake_key,
            "thueapibank": {"token": fake_key, "phone": "0901234567", "enabled": True},
        },
        "tangtim": {"api_key": "demo-tt-key-1111"},
    }
    masked = mask_config_secrets(raw_cfg)
    assert masked["payment"]["bank_api_key"] == "••••••••9876"
    assert masked["payment"]["thueapibank_token"] == "••••••••9876"
    assert masked["payment"]["thueapibank"]["token"] == "••••••••9876"
    assert masked["tangtim"]["api_key"] == "********"
    assert fake_key not in str(masked)

    redacted = redact_config_secrets_for_backup(raw_cfg)
    assert redacted["payment"]["bank_api_key"] == ""
    assert redacted["payment"]["thueapibank_token"] == ""
    assert redacted["payment"]["thueapibank"]["token"] == ""

    # In-memory config store so real config.json is NEVER written
    mem_cfg = copy.deepcopy(raw_cfg)
    monkeypatch.setattr(app_mod, "load_config", lambda: copy.deepcopy(mem_cfg))
    monkeypatch.setattr(admin_routes, "_load_admin_cfg", lambda: copy.deepcopy(mem_cfg))

    def fake_save_config(updated_cfg):
        mem_cfg.clear()
        mem_cfg.update(copy.deepcopy(updated_cfg))

    monkeypatch.setattr(app_mod, "save_config", fake_save_config)

    client = app_mod.app.test_client()
    _login_admin(client, monkeypatch)
    xhr = {"X-Requested-With": "XMLHttpRequest"}

    # 1) GET /api/admin/settings-bundle includes bank_api_status and never leaks plaintext key
    r_boot = client.get("/api/admin/settings-bundle")
    assert r_boot.status_code == 200
    assert fake_key not in r_boot.get_data(as_text=True)
    boot_data = r_boot.get_json()
    assert "bank_api_status" in boot_data
    assert isinstance(boot_data["bank_api_status"], dict)
    assert boot_data["config"]["payment"]["bank_api_key"] == "••••••••9876"

    # 2) POST /api/admin/config/payment with masked token preserves original key
    r_keep_masked = client.post(
        "/api/admin/config/payment",
        json={
            "bank_name": "BVBank",
            "bank_api_key": "••••••••9876",
            "thueapibank": {"token": "••••••••9876", "enabled": True},
        },
        headers=xhr,
    )
    assert r_keep_masked.status_code == 200
    assert mem_cfg["payment"]["bank_api_key"] == fake_key
    assert mem_cfg["payment"]["thueapibank"]["token"] == fake_key

    # 3) POST /api/admin/config/payment with empty token also preserves original key
    r_keep_empty = client.post(
        "/api/admin/config/payment",
        json={"bank_api_key": "", "thueapibank": {"token": ""}},
        headers=xhr,
    )
    assert r_keep_empty.status_code == 200
    assert mem_cfg["payment"]["bank_api_key"] == fake_key
    assert mem_cfg["payment"]["thueapibank"]["token"] == fake_key

    # 4) POST /api/admin/config/payment with real new key syncs both bank_api_key & thueapibank.token
    r_rotate = client.post(
        "/api/admin/config/payment",
        json={"bank_api_key": fake_new_key},
        headers=xhr,
    )
    assert r_rotate.status_code == 200
    assert mem_cfg["payment"]["bank_api_key"] == fake_new_key
    assert mem_cfg["payment"]["thueapibank"]["token"] == fake_new_key
    assert mem_cfg["payment"]["thueapibank_token"] == fake_new_key
