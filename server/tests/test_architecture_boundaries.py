from __future__ import annotations

import ast
import shutil
import sqlite3
from pathlib import Path

from app.core.config import Settings
from app.core.database import SCHEMA_VERSION
from app.resources.validator import validate_resources
from app.services.container import ServiceContainer


SERVER_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = SERVER_ROOT / "app"


def _collect_app_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("app.") or alias.name == "app":
                    imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("app.") or node.module == "app":
                imports.append(node.module)
    return imports


def _layer_of(py_file: Path) -> str:
    rel = py_file.relative_to(APP_ROOT)
    if len(rel.parts) == 1:
        return "root"
    return rel.parts[0]


def test_all_static_resources_valid() -> None:
    report = validate_resources(SERVER_ROOT / "Tables", icons_dirs=[SERVER_ROOT / "Tables" / "icons"])
    assert report.ok, f"Resource validation errors: {report.errors}"
    assert report.counts["items"] >= 100
    assert report.counts["shop_items"] >= 94
    assert report.counts["characters"] >= 59
    assert report.counts["badges"] >= 800
    assert report.counts["events"] >= 50
    assert report.counts["seasons"] >= 1


def test_ast_layer_dependency_boundaries() -> None:
    forbidden_by_layer: dict[str, tuple[str, ...]] = {
        "core": ("app.resources", "app.repositories", "app.bootstrap", "app.services", "app.protocols", "app.api"),
        "resources": ("app.repositories", "app.bootstrap", "app.services", "app.protocols", "app.api"),
        "repositories": ("app.resources", "app.bootstrap", "app.services", "app.protocols", "app.api"),
        "bootstrap": ("app.services", "app.protocols", "app.api"),
        "schemas": ("app.resources", "app.repositories", "app.bootstrap", "app.services", "app.protocols", "app.api"),
        "services": ("app.protocols", "app.api"),
    }

    violations: list[str] = []
    for py_file in APP_ROOT.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        layer = _layer_of(py_file)
        forbidden = forbidden_by_layer.get(layer)
        if not forbidden:
            continue

        imports = _collect_app_imports(py_file)
        rel_path = py_file.relative_to(APP_ROOT).as_posix()

        for mod in imports:
            for prefix in forbidden:
                if mod == prefix or mod.startswith(prefix + "."):
                    violations.append(f"{rel_path} imports forbidden module {mod}")

        # Only container.py (composition root) may reference app.bootstrap or app.core.runtime inside services/
        if layer == "services" and rel_path != "services/container.py":
            for mod in imports:
                if mod == "app.bootstrap" or mod.startswith("app.bootstrap."):
                    violations.append(f"{rel_path} imports app.bootstrap outside container.py")
                if mod == "app.core.runtime" or mod.startswith("app.core.runtime."):
                    violations.append(f"{rel_path} couples directly to app.core.runtime")

    assert violations == [], "Architecture dependency violations:\n" + "\n".join(violations)


def test_real_runtime_db_copy_migration_if_present(tmp_path: Path) -> None:
    real_db = SERVER_ROOT / "data" / "runtime" / "rotaeno.db"
    if not real_db.is_file():
        return

    src_conn = sqlite3.connect(str(real_db))
    src_users = src_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    src_packs = src_conn.execute("SELECT COUNT(*) FROM server_packs WHERE raw_key_b64 != ''").fetchone()[0]
    src_conn.close()

    copy_db = tmp_path / "rotaeno_copy.db"
    shutil.copy2(real_db, copy_db)

    cfg = Settings(
        config_path=tmp_path / "cfg.json",
        tables_dir=SERVER_ROOT / "Tables",
        data_dir=SERVER_ROOT / "data",
        resources_dir=SERVER_ROOT / "Tables",
        icons_dir=SERVER_ROOT / "Tables" / "icons",
        seeds_dir=SERVER_ROOT / "Tables" / "seeds",
        db_path=copy_db,
        auto_seed_on_startup=True,
    )
    container = ServiceContainer.build(cfg)
    assert container.user_repo.count() == src_users
    assert sum(1 for sp in container.pack_repo.list_all() if sp["raw_key_b64"]) == src_packs
    assert container.save_admin_service.get_active_save_id() is not None

    with container.db.session() as conn:
        ver = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()[0]
        assert int(ver) == SCHEMA_VERSION == 4
