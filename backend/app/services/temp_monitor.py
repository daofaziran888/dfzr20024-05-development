"""温湿度监控领域服务：温度/湿度范围验证，关联库房管理。"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _now_minute() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _parse_value(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(match.group(0)) if match else None


class TempMonitorService(BaseModuleService):
    MODULE = "temp_monitor"
    ENTITY = "环境数据"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    # 测量发生时间（测量时间）与录入时间（录入时间）分开留存、分别可查；
    # 记录时间保留为列表主时间列，兼容既有数据与导出。
    LIST_FIELDS = ["库房编号", "记录时间", "测量时间", "录入时间", "温度", "湿度",
                  "设备编号", "是否异常", "处置措施"]
    REQUIRED_FIELDS = ["库房编号", "记录时间", "温度", "湿度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交环境数据": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        temp_str = str(values.get("温度", "")).strip().rstrip("℃")
        try:
            temp = float(temp_str)
            if temp < -10 or temp > 60:
                return None, [f"温度 {temp_str}℃ 超出合理范围，请输入-10~60℃之间的值"]
        except ValueError:
            return None, [f"温度 '{temp_str}' 不是有效数值"]

        hum_str = str(values.get("湿度", "")).strip().rstrip("%RH").rstrip("%")
        try:
            hum = float(hum_str)
            if hum < 0 or hum > 100:
                return None, [f"湿度 {hum_str}% 超出合理范围，请输入0~100之间的值"]
        except ValueError:
            return None, [f"湿度 '{hum_str}' 不是有效数值"]

        # 自动判定是否异常：温度超过16-24℃或湿度超过40-60%RH范围
        is_abnormal = False
        if temp < 16 or temp > 24 or hum < 40 or hum > 60:
            is_abnormal = True
            if not values.get("是否异常"):
                values["是否异常"] = "是"
            if not values.get("处置措施"):
                values["处置措施"] = f"环境超标：温度{temp}℃/湿度{hum}%"

        record_time = str(values.get("记录时间", "")).strip()
        measure_time = str(values.get("测量时间", "")).strip() or record_time
        entry_time = str(values.get("录入时间", "")).strip() or _now_minute()
        values["测量时间"] = measure_time
        values["录入时间"] = entry_time

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = is_abnormal
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """确认/撤回流转时保持温湿度异常判定为领域派生结果。

        通用骨架会把 ``abnormal`` 置为“是否否定动作”，对温湿度记录不合适：
        一条 26℃/62%RH 的补录在“提交环境数据”确认后仍应标记为异常，
        供移库核验的冲突判定与概览异常量使用。
        """
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        if action in self.NEGATIVE_ACTIONS:
            entry["abnormal"] = True
        elif target == "已确认":
            temp = _parse_value(entry.get("温度"))
            hum = _parse_value(entry.get("湿度"))
            is_abnormal = (
                temp is not None and hum is not None
                and (temp < 16 or temp > 24 or hum < 40 or hum > 60)
            )
            entry["abnormal"] = is_abnormal
            if is_abnormal:
                if not entry.get("是否异常"):
                    entry["是否异常"] = "是"
                if not entry.get("处置措施"):
                    entry["处置措施"] = f"环境超标：温度{temp:g}℃/湿度{hum:g}%"
        return entry, f"{self.ENTITY}已{action}"

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        storage_rows = store.rows("storage")
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "related_storage": len(storage_rows),
        }