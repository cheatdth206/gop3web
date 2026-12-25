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
from admin_helpers import arm_admin_csrf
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
_GROUPBY_AND_HAVING_METHODS = frozenset({"group_by", "having"})
_SKIP_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", "tests"})
_RAW_GROUPBY_UNSAFE_RE = re.compile(
    r"\bgroup\s+by\b[^;]*\b(?:coalesce|upper|lower|case)\s*\(",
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


def _extract_string_expr(node: ast.AST, env: dict[str, ast.AST] | None = None, seen: set[str] | None = None) -> str | None:
    """Reconstruct static text from Constant, BinOp(+), and JoinedStr (f-string) AST nodes."""
    seen_set = seen or set()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and env and node.id in env and node.id not in seen_set:
        return _extract_string_expr(env[node.id], env, seen_set | {node.id})
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _extract_string_expr(node.left, env, seen_set)
        right = _extract_string_expr(node.right, env, seen_set)
        if left is not None or right is not None:
            return f"{left or ''}{right or ''}"
    if isinstance(node, ast.JoinedStr):
        parts = []
        for val in node.values:
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                parts.append(val.value)
            elif isinstance(val, ast.FormattedValue):
                resolved = _extract_string_expr(val.value, env, seen_set)
                parts.append(resolved if resolved is not None else ast.unparse(val.value))
        return "".join(parts)
    return None


def _iter_scope_nodes_shallow(node: ast.AST):
    """Yield AST nodes inside a scope without descending into nested function/class definitions."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield child
        yield from _iter_scope_nodes_shallow(child)


def _scan_source_for_unsafe_groupby(src: str, rel_label: str) -> list[str]:
    """Scan Python source AST for unsafe `.group_by(...)`/`.having(...)` and raw SQL `GROUP BY`."""
    violations: list[str] = []
    tree = ast.parse(src, filename=rel_label)

    def _collect_scope_bindings(scope_node: ast.AST, parent_env: dict[str, ast.AST]) -> dict[str, ast.AST]:
        env = dict(parent_env)
        for sub in _iter_scope_nodes_shallow(scope_node):
            if isinstance(sub, ast.Assign):
                for tgt in sub.targets:
                    if isinstance(tgt, ast.Name):
                        env[tgt.id] = sub.value
            elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name) and sub.value is not None:
                env[sub.target.id] = sub.value
        return env

    def _inspect_clause_arg(arg_node: ast.AST, call_lineno: int, method_name: str, env: dict[str, ast.AST], seen: set[str]):
        for sub in ast.walk(arg_node):
            if isinstance(sub, ast.Constant):
                violations.append(
                    f"{rel_label}:{call_lineno} literal bind param in {method_name}: {sub.value!r}"
                )
            elif isinstance(sub, ast.Call):
                fn_name = ""
                if isinstance(sub.func, ast.Attribute):
                    fn_name = sub.func.attr.lower()
                elif isinstance(sub.func, ast.Name):
                    fn_name = sub.func.id.lower()
                if fn_name in _FORBIDDEN_GROUPBY_CALLS:
                    violations.append(
                        f"{rel_label}:{call_lineno} forbidden '{fn_name}()' in {method_name}"
                    )
            elif isinstance(sub, ast.Name) and sub.id in env and sub.id not in seen:
                seen.add(sub.id)
                _inspect_clause_arg(env[sub.id], call_lineno, method_name, env, seen)

    def _walk_scope(scope_node: ast.AST, parent_env: dict[str, ast.AST]):
        local_env = _collect_scope_bindings(scope_node, parent_env)
        for node in _iter_scope_nodes_shallow(scope_node):
            extracted = _extract_string_expr(node, local_env)
            if extracted and _RAW_GROUPBY_UNSAFE_RE.search(extracted):
                violations.append(
                    f"{rel_label}:{getattr(node, 'lineno', 0)} unsafe raw SQL GROUP BY expression: {extracted!r}"
                )
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _GROUPBY_AND_HAVING_METHODS:
                for arg in node.args:
                    _inspect_clause_arg(arg, node.lineno, node.func.attr, local_env, set())
        for child in ast.iter_child_nodes(scope_node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                _walk_scope(child, local_env)

    _walk_scope(tree, {})
    return violations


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
    arm_admin_csrf(client)
    return res.get_json()


def test_ast_repo_wide_groupby_pg8000_safety():
    """No `.group_by(...)`, `.having(...)`, or raw SQL `GROUP BY` in repo may use coalesce/upper/lower/case or bind params."""
    # Self-check: prove detector catches inline, variable-bound, .having(), concatenated, and f-string anti-patterns
    assert _scan_source_for_unsafe_groupby(
        'q.group_by(func.upper(func.coalesce(UnmatchedTransaction.status, "PENDING")))',
        "synthetic_inline.py",
    )
    assert _scan_source_for_unsafe_groupby(
        'def f(db):\n    expr = func.coalesce(UnmatchedTransaction.status, "PENDING")\n    return db.query(expr).group_by(expr).all()\n',
        "synthetic_var.py",
    )
    assert _scan_source_for_unsafe_groupby(
        'sql = "SELECT status FROM t " + "GROUP BY UPPER(COALESCE(status, \'PENDING\'))"',
        "synthetic_concat.py",
    )
    assert _scan_source_for_unsafe_groupby(
        'fn = "UPPER"\nsql = f"SELECT status FROM t GROUP BY {fn}(status)"',
        "synthetic_fstring.py",
    )
    assert _scan_source_for_unsafe_groupby(
        'q.group_by(Col).having(func.coalesce(Col, "X") != "Y")',
        "synthetic_having.py",
    )
    # Clean raw column grouping passes
    assert not _scan_source_for_unsafe_groupby(
        'db.query(UnmatchedTransaction.status, func.count(UnmatchedTransaction.id)).group_by(UnmatchedTransaction.status).all()',
        "synthetic_clean.py",
    )

    violations: list[str] = []
    py_files = _collect_repo_python_files()
    assert len(py_files) > 5

    for py_path in py_files:
        src = py_path.read_text(encoding="utf-8", errors="replace")
        rel_path = py_path.relative_to(ROOT_DIR).as_posix()
        violations.extend(_scan_source_for_unsafe_groupby(src, rel_path))

    assert not violations, "Unsafe PostgreSQL GROUP BY detected:\n" + "\n".join(violations)


def test_postgresql_dialect_compile_unmatched_status_groupby(isolated_db, monkeypatch):
    """Compile both the ORM query and the live endpoint statement with PostgreSQL/pg8000 dialects -> 0 bind params."""
    db = isolated_db()
    try:
        # 1a) Prove why the old 2-call pattern failed pg8000 (2 separate bind params in SELECT and GROUP BY -> SQLSTATE 42803)
        legacy_buggy_query = (
            db.query(
                sa_func.upper(sa_func.coalesce(models.UnmatchedTransaction.status, "PENDING")),
                sa_func.count(models.UnmatchedTransaction.id),
            )
            .group_by(sa_func.upper(sa_func.coalesce(models.UnmatchedTransaction.status, "PENDING")))
        )
        legacy_pg = legacy_buggy_query.statement.compile(dialect=postgresql.dialect())
        legacy_pg8000 = legacy_buggy_query.statement.compile(dialect=pg8000_dialect.dialect())
        assert len(legacy_pg.params) == 2
        assert len(legacy_pg8000.positiontup or ()) == 2

        # 1b) Prove even reusing a single SQLAlchemy expression object STILL emits 2 positional `%s` placeholders in pg8000!
        shared_expr = sa_func.upper(sa_func.coalesce(models.UnmatchedTransaction.status, "PENDING"))
        reused_expr_query = (
            db.query(shared_expr, sa_func.count(models.UnmatchedTransaction.id))
            .group_by(shared_expr)
        )
        reused_pg8000 = reused_expr_query.statement.compile(dialect=pg8000_dialect.dialect())
        assert len(reused_pg8000.positiontup or ()) == 2

        # 2) Direct column GROUP BY has 0 bind params and 0 positional placeholders
        direct_query = (
            db.query(
                models.UnmatchedTransaction.status,
                sa_func.count(models.UnmatchedTransaction.id),
            )
            .group_by(models.UnmatchedTransaction.status)
        )
        for dialect_obj in (postgresql.dialect(), pg8000_dialect.dialect()):
            compiled = direct_query.statement.compile(dialect=dialect_obj)
            sql_lower = " ".join(str(compiled).lower().split())
            assert sql_lower.startswith("select unmatched_transactions.status, count(unmatched_transactions.id)")
            assert "group by unmatched_transactions.status" in sql_lower
            assert "coalesce" not in sql_lower
            assert "upper(" not in sql_lower
            assert "lower(" not in sql_lower
            assert not compiled.params, f"Expected 0 bind parameters in GROUP BY query, got {compiled.params}"
            assert not getattr(compiled, "positiontup", None), (
                f"Expected 0 positional placeholders in GROUP BY query, got {compiled.positiontup}"
            )
    finally:
        db.close()

    # 3) Intercept the ACTUAL SQLAlchemy Select emitted by live GET /api/admin/unmatched-transactions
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
        live_sql_lower = " ".join(str(live_compiled).lower().split())
        assert live_sql_lower.startswith("select unmatched_transactions.status")
        assert "count(unmatched_transactions.id)" in live_sql_lower
        assert "group by unmatched_transactions.status" in live_sql_lower
        assert "coalesce" not in live_sql_lower
        assert "upper(" not in live_sql_lower
        assert "lower(" not in live_sql_lower
        assert "case(" not in live_sql_lower
        assert "%s" not in live_sql_lower
        assert not live_compiled.params, (
            f"Live /api/admin/unmatched-transactions GROUP BY query must have 0 bind params, got {live_compiled.params}"
        )
        assert not getattr(live_compiled, "positiontup", None), (
            f"Live /api/admin/unmatched-transactions GROUP BY query must have 0 positional placeholders, got {live_compiled.positiontup}"
        )


def test_unmatched_transactions_counts_mixed_null_and_case_statuses(isolated_db, monkeypatch):
    """Ensure SQL NULL, '', whitespace, lower/upper/trimmed statuses with count > 1 aggregate accurately."""
    now_dt = models.now_gmt7()
    db = isolated_db()
    try:
        # Include MULTIPLE rows per identical raw status so SQL COUNT(id) > 1 is actually exercised
        samples = [
            ("TX_NULL_1", None),
            ("TX_NULL_2", None),
            ("TX_EMPTY_1", ""),
            ("TX_EMPTY_2", ""),
            ("TX_SPACE_1", "   "),
            ("TX_SPACE_2", "   "),
            ("TX_PEND_LOW_1", "pending"),
            ("TX_PEND_LOW_2", "pending"),
            ("TX_PEND_UP", "PENDING"),
            ("TX_PEND_PAD", " pending "),
            ("TX_REFUNDED", "REFUNDED"),
            ("TX_MATCH_LOW_1", "matched"),
            ("TX_MATCH_LOW_2", "matched"),
            ("TX_MATCH_UP", "MATCHED"),
            ("TX_MATCH_PAD", " matched "),
            ("TX_IGN_LOW_1", "ignored"),
            ("TX_IGN_LOW_2", "ignored"),
            ("TX_IGN_UP", "IGNORED"),
            ("TX_IGN_PAD", " ignored "),
        ]
        null_ids = []
        for idx, (tid, st) in enumerate(samples):
            if st is None:
                null_ids.append(tid)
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
        # Explicitly write genuine SQL NULLs into status to prove NULL groups (with count=2) aggregate into unmatched_count
        for nid in null_ids:
            db.execute(text("UPDATE unmatched_transactions SET status = NULL WHERE trans_id = :tid"), {"tid": nid})
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()
    _login_admin(client, monkeypatch)

    resp = client.get("/api/admin/unmatched-transactions")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["unmatched_count"] == 11  # 2xNone + 2x'' + 2x'   ' + 2x'pending' + 1x'PENDING' + 1x' pending ' + 1x'REFUNDED'
    assert data["matched_count"] == 4     # 2x'matched' + 1x'MATCHED' + 1x' matched '
    assert data["ignored_count"] == 4     # 2x'ignored' + 1x'IGNORED' + 1x' ignored '
    assert data["total_count"] == 19

    by_tid = {item["trans_id"]: item for item in data["transactions"]}
    assert by_tid["TX_NULL_1"]["status"] is None
    assert by_tid["TX_NULL_2"]["status"] is None
    assert by_tid["TX_NULL_1"]["status_group"] == "UNMATCHED"
    assert by_tid["TX_SPACE_1"]["status_group"] == "UNMATCHED"
    assert by_tid["TX_PEND_LOW_1"]["status_group"] == "UNMATCHED"
    assert by_tid["TX_MATCH_LOW_1"]["status_group"] == "MATCHED"
    assert by_tid["TX_IGN_LOW_1"]["status_group"] == "IGNORED"


def test_unmatched_transactions_groupby_counts_full_db_beyond_limit_100(isolated_db, monkeypatch):
    """Ensure full-DB GROUP BY counts include rows beyond the 100-item display limit."""
    now_dt = models.now_gmt7()
    db = isolated_db()
    try:
        for idx in range(52):
            db.add(
                models.UnmatchedTransaction(
                    trans_id=f"TX_BULK_NULL_{idx}",
                    amount=10000 + idx,
                    description=f"Khach chuyen khoan {idx}",
                    trans_time=now_dt,
                    bank_name="BVBank - ZaloPay",
                    status="PENDING",
                )
            )
        for idx in range(50):
            db.add(
                models.UnmatchedTransaction(
                    trans_id=f"TX_BULK_PEND_{idx}",
                    amount=20000 + idx,
                    description=f"Khach chuyen khoan low {idx}",
                    trans_time=now_dt,
                    bank_name="BVBank - ZaloPay",
                    status="pending",
                )
            )
        for idx in range(2):
            db.add(
                models.UnmatchedTransaction(
                    trans_id=f"TX_BULK_MATCH_{idx}",
                    amount=30000 + idx,
                    description=f"Khach chuyen khoan match {idx}",
                    trans_time=now_dt,
                    bank_name="BVBank - ZaloPay",
                    status="matched",
                )
            )
        db.add(
            models.UnmatchedTransaction(
                trans_id="TX_BULK_IGN_0",
                amount=40000,
                description="Khach chuyen khoan ign 0",
                trans_time=now_dt,
                bank_name="BVBank - ZaloPay",
                status="ignored",
            )
        )
        db.commit()
        db.execute(text("UPDATE unmatched_transactions SET status = NULL WHERE trans_id LIKE 'TX_BULK_NULL_%'"))
        db.commit()
    finally:
        db.close()

    client = app_mod.app.test_client()
    _login_admin(client, monkeypatch)

    resp = client.get("/api/admin/unmatched-transactions")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    # The display cap is per status, so a long unmatched list cannot push out the other tabs.
    shown = [str(t.get("status") or "PENDING").upper() for t in data["transactions"]]
    assert (shown.count("PENDING"), shown.count("MATCHED"), shown.count("IGNORED")) == (100, 2, 1)
    assert data["unmatched_count"] == 102
    assert data["matched_count"] == 2
    assert data["ignored_count"] == 1
    assert data["total_count"] == 105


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
