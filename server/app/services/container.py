from __future__ import annotations

from dataclasses import dataclass

from app.bootstrap.initializer import DatabaseInitializer
from app.core.admin_auth import AdminAuthManager
from app.core.config import Settings, get_settings
from app.core.database import Database
from app.core.runtime import format_url_host, get_active_listen
from app.core.unmatched_tracker import UnmatchedRequestTracker
from app.repositories.cloudsave_repo import CloudSaveRepository
from app.repositories.liveops_repo import LiveOpsRepository
from app.repositories.pack_repo import PackRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.redeem_repo import RedeemRepository
from app.repositories.social_repo import SocialRepository
from app.repositories.system_state_repo import SystemStateRepository
from app.repositories.user_repo import UserRepository
from app.resources.registry import ResourceRegistry
from app.services.admin.billboard_service import BillboardService
from app.services.admin.liveops_service import LiveOpsService
from app.services.admin.metadata_service import MetadataService
from app.services.admin.pack_service import PackAdminService
from app.services.admin.profile_service import ProfileAdminService
from app.services.admin.save_service import SaveAdminService
from app.services.auth_service import AuthService
from app.services.catalog_service import CatalogService
from app.services.cloudsave_service import CloudSaveService
from app.services.economy_service import EconomyService
from app.services.save_codec import SaveCodec
from app.services.season_service import SeasonService
from app.services.social_service import SocialService


@dataclass
class ServiceContainer:
    """Dependency container wiring resources, repositories, domain services, and admin services."""

    settings: Settings
    db: Database
    resources: ResourceRegistry
    save_codec: SaveCodec
    unmatched_tracker: UnmatchedRequestTracker
    admin_auth: AdminAuthManager

    user_repo: UserRepository
    cloudsave_repo: CloudSaveRepository
    pack_repo: PackRepository
    liveops_repo: LiveOpsRepository
    system_state_repo: SystemStateRepository
    redeem_repo: RedeemRepository
    social_repo: SocialRepository
    payment_repo: PaymentRepository

    initializer: DatabaseInitializer

    auth_service: AuthService
    catalog_service: CatalogService
    cloudsave_service: CloudSaveService
    economy_service: EconomyService
    season_service: SeasonService
    social_service: SocialService

    metadata_service: MetadataService
    save_admin_service: SaveAdminService
    profile_admin_service: ProfileAdminService
    pack_admin_service: PackAdminService
    billboard_service: BillboardService
    liveops_service: LiveOpsService

    @classmethod
    def build(cls, settings: Settings | None = None) -> ServiceContainer:
        cfg = settings or get_settings()
        db = Database(cfg.db_path)
        db.init_schema()

        resources = ResourceRegistry(
            cfg.resources_dir,
            icons_dirs=[cfg.icons_dir],
        )
        save_codec = SaveCodec(resources.profile.crypto)
        unmatched_tracker = UnmatchedRequestTracker(maxlen=100)

        user_repo = UserRepository(db)
        cloudsave_repo = CloudSaveRepository(db, default_client_version=cfg.client_version)
        pack_repo = PackRepository(db)
        liveops_repo = LiveOpsRepository(db)
        system_state_repo = SystemStateRepository(db)
        redeem_repo = RedeemRepository(db)
        social_repo = SocialRepository(db)
        payment_repo = PaymentRepository(db)
        admin_auth = AdminAuthManager(
            password=cfg.admin_password,
            secret_hex=system_state_repo.get_or_create_admin_session_secret(),
        )

        initializer = DatabaseInitializer(
            resources=resources,
            user_repo=user_repo,
            cloudsave_repo=cloudsave_repo,
            pack_repo=pack_repo,
            liveops_repo=liveops_repo,
            system_state_repo=system_state_repo,
            decrypt_item_key_fn=save_codec.decrypt_item_key,
        )

        def pay_base_url_provider() -> str:
            listen_host, listen_port = get_active_listen(cfg.host, cfg.port)
            pay_host = "127.0.0.1" if listen_host in ("0.0.0.0", "::", "") else format_url_host(listen_host)
            return f"http://{pay_host}:{listen_port}"

        auth_service = AuthService(
            user_repo,
            system_state_repo,
            liveops_repo,
            resources,
            cloudsave_repo=cloudsave_repo,
        )
        catalog_service = CatalogService(resources, liveops_repo, user_repo)
        cloudsave_service = CloudSaveService(cloudsave_repo, user_repo, liveops_repo, resources)
        economy_service = EconomyService(
            user_repo=user_repo,
            catalog_service=catalog_service,
            pack_repo=pack_repo,
            payment_repo=payment_repo,
            redeem_repo=redeem_repo,
            liveops_repo=liveops_repo,
            resources=resources,
            save_codec=save_codec,
            pay_base_url_provider=pay_base_url_provider,
            db=db,
            cloudsave_service=cloudsave_service,
        )
        season_service = SeasonService(user_repo)
        social_service = SocialService(
            user_repo,
            social_repo,
            resources,
            cloudsave_repo=cloudsave_repo,
        )

        metadata_service = MetadataService(resources, cloudsave_repo)
        save_admin_service = SaveAdminService(
            cfg,
            resources,
            save_codec,
            user_repo,
            cloudsave_repo,
            pack_repo,
            liveops_repo,
            system_state_repo,
            cloudsave_service,
        )
        profile_admin_service = ProfileAdminService(
            save_admin_service,
            resources,
            user_repo,
            cloudsave_repo,
            cloudsave_service,
        )
        pack_admin_service = PackAdminService(
            save_admin_service,
            resources,
            save_codec,
            catalog_service,
            user_repo,
            cloudsave_repo,
            liveops_repo,
            pack_repo,
            cloudsave_service,
        )
        billboard_service = BillboardService(liveops_repo, resources)
        liveops_service = LiveOpsService(
            save_admin_service,
            metadata_service,
            billboard_service,
            catalog_service,
            resources,
            user_repo,
            cloudsave_repo,
            liveops_repo,
            system_state_repo,
        )

        if cfg.auto_seed_on_startup:
            initializer.initialize(cfg.seeds_dir, force=False)
        else:
            initializer.reconcile_legacy_overrides()
            active_id = initializer.ensure_active_save_id()
            if pack_repo.count() == 0 and user_repo.count() > 0:
                initializer.bootstrap_server_packs(active_user_id=active_id)
            else:
                initializer.sync_catalog_pack_candidates()

        return cls(
            settings=cfg,
            db=db,
            resources=resources,
            save_codec=save_codec,
            unmatched_tracker=unmatched_tracker,
            admin_auth=admin_auth,
            user_repo=user_repo,
            cloudsave_repo=cloudsave_repo,
            pack_repo=pack_repo,
            liveops_repo=liveops_repo,
            system_state_repo=system_state_repo,
            redeem_repo=redeem_repo,
            social_repo=social_repo,
            payment_repo=payment_repo,
            initializer=initializer,
            auth_service=auth_service,
            catalog_service=catalog_service,
            cloudsave_service=cloudsave_service,
            economy_service=economy_service,
            season_service=season_service,
            social_service=social_service,
            metadata_service=metadata_service,
            save_admin_service=save_admin_service,
            profile_admin_service=profile_admin_service,
            pack_admin_service=pack_admin_service,
            billboard_service=billboard_service,
            liveops_service=liveops_service,
        )
