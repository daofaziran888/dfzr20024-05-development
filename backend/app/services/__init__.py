"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.book import BookService
from app.services.restore import RestoreService
from app.services.paper_test import PaperTestService
from app.services.scan_batch import ScanBatchService
from app.services.version_diff import VersionDiffService
from app.services.storage import StorageService
from app.services.lend import LendService
from app.services.expert import ExpertService
from app.services.damage import DamageService
from app.services.publish import PublishService
from app.services.catalog import CatalogService
from app.services.feedback import FeedbackService
from app.services.grant import GrantService
from app.services.exhibit import ExhibitService
from app.services.insurance import InsuranceService
from app.services.transcript import TranscriptService
from app.services.temp_monitor import TempMonitorService
from app.services.microfilm import MicrofilmService
from app.services.bind_repair import BindRepairService
from app.services.emergency import EmergencyService
from app.services.transfer_env import TransferEnvService

_transfer_env_svc = TransferEnvService()

SERVICES: dict[str, BaseModuleService] = {
    "book": BookService(),
    "restore": RestoreService(),
    "paper_test": PaperTestService(),
    "scan_batch": ScanBatchService(),
    "version_diff": VersionDiffService(),
    "storage": StorageService(),
    "lend": LendService(),
    "expert": ExpertService(),
    "damage": DamageService(),
    "publish": PublishService(),
    "catalog": CatalogService(),
    "feedback": FeedbackService(),
    "grant": GrantService(),
    "exhibit": ExhibitService(),
    "insurance": InsuranceService(),
    "transcript": TranscriptService(),
    "temp_monitor": TempMonitorService(),
    "microfilm": MicrofilmService(),
    "bind_repair": BindRepairService(),
    "emergency": EmergencyService(),
    # 移库环境核验：主模块键 transfer_env；下列别名指向同一聚合服务，
    # 便于按“移库核验/搬迁核验”等不同命名约定通过统一资源路由访问。
    "transfer_env": _transfer_env_svc,
    "transfer": _transfer_env_svc,
    "transfer_verify": _transfer_env_svc,
    "move_verify": _transfer_env_svc,
    "transfer_check": _transfer_env_svc,
    "move_check": _transfer_env_svc,
    "env_verify": _transfer_env_svc,
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
