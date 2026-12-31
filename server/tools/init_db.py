from __future__ import annotations

import argparse
import sys
from pathlib import Path

SERVER_ROOT = Path(__file__).resolve().parents[1]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from app.core.config import Settings, get_settings
from app.services.container import ServiceContainer


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Initialize and seed the FloriServer SQLite database.")
    parser.add_argument("--force", action="store_true", help="Force re-seed default user, notices, and pack catalog.")
    parser.add_argument("--db", type=Path, default=None, help="Override SQLite database path.")
    parser.add_argument("--tables", type=Path, default=None, help="Override Tables root directory path.")
    parser.add_argument("--seeds", type=Path, default=None, help="Override seeds directory path.")
    parser.add_argument("--resources", type=Path, default=None, help="Override resources directory path.")
    args = parser.parse_args()

    base = get_settings()
    tables_dir = args.tables or base.tables_dir
    settings = Settings(
        tables_dir=tables_dir,
        data_dir=base.data_dir,
        resources_dir=args.resources or args.tables or base.resources_dir,
        icons_dir=(args.tables / "icons") if args.tables else base.icons_dir,
        db_path=args.db or base.db_path,
        seeds_dir=args.seeds or ((args.tables / "seeds") if args.tables else base.seeds_dir),
        client_version=base.client_version,
        auto_seed_on_startup=False,
    )
    container = ServiceContainer.build(settings)
    stats = container.initializer.initialize(settings.seeds_dir, force=args.force)

    first_user = container.user_repo.get_first()
    print(f"Database ready: {settings.db_path}")
    print(f"Initialized -> users={stats['users']}, notices={stats['notices']}, packs={stats['packs']}")
    print(
        f"Totals -> users={container.user_repo.count()}, "
        f"listings={container.catalog_service.count_listings()}, "
        f"packs={container.pack_repo.count()}"
    )
    if first_user:
        print(
            f"Primary user -> objectId={first_user['object_id']}, "
            f"shortId={first_user['short_id']}, name={first_user['display_name']}"
        )


if __name__ == "__main__":
    main()
