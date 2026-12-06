"""移库环境核验领域服务。

把“移库申请 → 目标库房环境核验（取得移库环境核验单）→ 原库移出 / 转运交接
（登记实际交接位置与岗位经办责任）→ 入库前最近确认测量复核 → 正式入库或退回”
做成一条不可割裂的业务闭环。

验收口径（与需求逐条对应）：
1. 环境资格只按“拟移入库房”核对：温度 16~24℃、湿度 40~60%RH，均含边界才正常；
   其他库房的测量记录不能替代本库房记录。
2. 只采用目标库房 ``status == "已确认"`` 的最近一条测量；测量发生时间
   （``测量时间``）与录入时间（``录入时间``）分别保存、分别可查。
3. 核验单冻结实际引用的测量记录（id、两个时间、数值），移库回执可说明实际用于
   核验的测量记录；之后补录的新测量不改写已签发核验单与已完成的搬迁事实。
4. 同一在办移库申请重复提交幂等；实物交接确认只产生一次，重复提交不出现第二次
   实物搬迁确认。
5. 环境核验正常本身不改变册位：只有“正式入库”才把书移入目标库房正式库位；
   尚未交接的书不能仅因核验正常被标为已移库。
6. 交接后遇到补录超标与正式入库冲突时，已完成的实物交接（含原移出回执）必须保留，
   书册仍在转运交接区，不得被当作已放进超标库房。
7. 冲突后只有两条处置路径：接收管理员临时保管等待 K2 复测后继续，或按原移出回执
   退回原库后重新办理；核验单与时间线让参与者能查明当前路径、责任人和位置。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

#: 移库环境核验的默认阈值（K2 普通古籍库口径，含边界）。
DEFAULT_TEMP_RANGE: tuple[float, float] = (16.0, 24.0)
DEFAULT_HUM_RANGE: tuple[float, float] = (40.0, 60.0)

TERMINAL_STATUSES = {"已入库", "已退回", "已撤回"}
HANDOVER_STAGE_STATUSES = {"已交接", "交接待处置", "临时保管待复测", "复测待入库"}

VERIFY_ACTIONS = {"环境核验", "移库环境核验", "核验"}
HANDOVER_ACTIONS = {"确认实物交接", "实物交接", "登记交接", "交接确认", "确认交接"}
WAREHOUSE_IN_ACTIONS = {"办理正式入库", "正式入库", "办理入库", "入库"}
HOLD_ACTIONS = {"临时保管待复测", "登记临时保管", "暂停入库", "临时保管"}
RECHECK_ACTIONS = {"K2复测", "复测登记", "复测", "复测通过", "登记复测"}
RETURN_ACTIONS = {"退回原库", "按原回执退回", "退回"}
CANCEL_ACTIONS = {"撤回申请", "撤回记录", "撤回"}


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def parse_dt(value: Any) -> datetime | None:
    """宽容解析测量/业务时间，支持 ``YYYY-MM-DD HH:MM[:SS]`` 与 ISO ``T`` 分隔。"""
    if value is None:
        return None
    text = str(value).strip().replace("T", " ")
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def time_sort_key(row: dict[str, Any], *fields: str) -> tuple[datetime, int]:
    for field in fields:
        parsed = parse_dt(row.get(field))
        if parsed is not None:
            return parsed, int(row.get("id", 0) or 0)
    return datetime.min, int(row.get("id", 0) or 0)


def parse_number(value: Any) -> float | None:
    """从 ``"24℃"``、``"58%RH"``、``"26.8"`` 或数值中提取浮点数。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(match.group(0)) if match else None


def parse_range(value: Any, default: tuple[float, float]) -> tuple[float, float]:
    """解析 ``"16-24℃"`` / ``"40~60%RH"`` 之类的区间文本。"""
    if not value:
        return default
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*[-~～至]\s*(-?\d+(?:\.\d+)?)", str(value))
    if not match:
        return default
    low, high = float(match.group(1)), float(match.group(2))
    if low > high:
        low, high = high, low
    return low, high


def s(values: dict[str, Any], *keys: str) -> str:
    """从请求值中按候选键取去空白字符串。"""
    for key in keys:
        value = values.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def evaluate_values(
    temp: float,
    humidity: float,
    temp_range: tuple[float, float] = DEFAULT_TEMP_RANGE,
    hum_range: tuple[float, float] = DEFAULT_HUM_RANGE,
) -> dict[str, Any]:
    """按含边界阈值判定环境资格。"""
    t_lo, t_hi = temp_range
    h_lo, h_hi = hum_range
    temp_ok = t_lo <= temp <= t_hi
    hum_ok = h_lo <= humidity <= h_hi
    violations: list[str] = []
    if not temp_ok:
        if temp < t_lo:
            violations.append(f"温度 {temp:g}℃ 低于下限 {t_lo:g}℃")
        else:
            violations.append(f"温度 {temp:g}℃ 高于上限 {t_hi:g}℃")
    if not hum_ok:
        if humidity < h_lo:
            violations.append(f"湿度 {humidity:g}%RH 低于下限 {h_lo:g}%RH")
        else:
            violations.append(f"湿度 {humidity:g}%RH 高于上限 {h_hi:g}%RH")
    return {
        "温度": temp,
        "湿度": humidity,
        "温度下限": t_lo,
        "温度上限": t_hi,
        "湿度下限": h_lo,
        "湿度上限": h_hi,
        "温度正常": temp_ok,
        "湿度正常": hum_ok,
        "正常": temp_ok and hum_ok,
        "越界项": violations,
    }


def measurement_view(row: dict[str, Any]) -> dict[str, Any]:
    """把一条温湿度记录整理成回执可引用的快照。"""
    temp = parse_number(row.get("温度"))
    hum = parse_number(row.get("湿度"))
    return {
        "id": row.get("id"),
        "库房编号": row.get("库房编号"),
        "记录时间": row.get("记录时间", ""),
        "测量时间": row.get("测量时间") or row.get("记录时间", ""),
        "录入时间": row.get("录入时间", ""),
        "温度原文": row.get("温度", ""),
        "湿度原文": row.get("湿度", ""),
        "温度": temp,
        "湿度": hum,
        "状态": row.get("status"),
        "设备编号": row.get("设备编号", ""),
        "是否异常": row.get("是否异常", ""),
    }


def find_storage(code: str) -> dict[str, Any] | None:
    """按库房编号精确匹配库房登记（K2 与 K002 视为不同库房，不互相替代）。"""
    code = str(code or "").strip()
    if not code:
        return None
    rows = store.rows("storage")
    return next((r for r in rows if str(r.get("库房编号", "")).strip() == code), None)


def resolve_thresholds(code: str) -> dict[str, Any]:
    """读取目标库房登记阈值；登记缺失时回落到平台标准 16-24/40-60。"""
    row = find_storage(code)
    if row is not None:
        t_range = parse_range(row.get("温控范围"), DEFAULT_TEMP_RANGE)
        h_range = parse_range(row.get("湿度范围"), DEFAULT_HUM_RANGE)
        return {
            "温度下限": t_range[0],
            "温度上限": t_range[1],
            "湿度下限": h_range[0],
            "湿度上限": h_range[1],
            "阈值来源": f"库房登记阈值：{row.get('温控范围', '')} / {row.get('湿度范围', '')}",
            "库房管理员": row.get("管理员", ""),
            "架号": row.get("架号", ""),
            "层号": row.get("层号", ""),
        }
    return {
        "温度下限": DEFAULT_TEMP_RANGE[0],
        "温度上限": DEFAULT_TEMP_RANGE[1],
        "湿度下限": DEFAULT_HUM_RANGE[0],
        "湿度上限": DEFAULT_HUM_RANGE[1],
        "阈值来源": "平台移库核验标准阈值：温度16-24℃、湿度40-60%RH（含边界）",
        "库房管理员": "",
        "架号": "",
        "层号": "",
    }


def confirmed_measurements(code: str) -> list[dict[str, Any]]:
    """目标库房全部已确认测量，按测量发生时间升序（同时间按 id）。"""
    code = str(code or "").strip()
    rows = [
        r
        for r in store.rows("temp_monitor")
        if str(r.get("库房编号", "")).strip() == code and r.get("status") == "已确认"
    ]
    rows.sort(key=lambda r: time_sort_key(r, "测量时间", "记录时间"))
    return rows


def latest_confirmed(code: str) -> dict[str, Any] | None:
    rows = confirmed_measurements(code)
    return rows[-1] if rows else None


def warehouse_board(code: str) -> dict[str, Any]:
    """单个库房的核验看板：阈值 + 最近确认测量 + 判定。"""
    thresholds = resolve_thresholds(code)
    latest_row = latest_confirmed(code)
    latest = measurement_view(latest_row) if latest_row else None
    evaluation = None
    if latest is not None and latest["温度"] is not None and latest["湿度"] is not None:
        evaluation = evaluate_values(
            latest["温度"],
            latest["湿度"],
            (thresholds["温度下限"], thresholds["温度上限"]),
            (thresholds["湿度下限"], thresholds["湿度上限"]),
        )
    return {"库房编号": code, "阈值": thresholds, "latest_row": latest_row,
            "latest": latest, "evaluation": evaluation}


def _result(ok: bool, message: str, order: dict[str, Any] | None = None,
            duplicated: bool = False) -> dict[str, Any]:
    return {"ok": ok, "message": message, "entry": order, "duplicated": duplicated}


def add_event(order: dict[str, Any], event_type: str, actor: str, detail: str,
              **extra: Any) -> dict[str, Any]:
    events = order.setdefault("events", [])
    event: dict[str, Any] = {
        "序号": len(events) + 1,
        "时间": now_str(),
        "环节": event_type,
        "经办人": actor or "",
        "说明": detail,
    }
    event.update(extra)
    events.append(event)
    return event


class TransferEnvService(BaseModuleService):
    """移库环境核验单聚合服务：通用资源路由与专用工作流路由共用本服务。"""

    MODULE = "transfer_env"
    ENTITY = "移库环境核验单"
    LIST_FIELDS = [
        "单号", "申请编号", "古籍编号", "书名", "原库房", "拟移入库房",
        "计划移库时间", "申请经办人", "核验结论", "交接位置", "接收管理员",
        "当前处置",
    ]
    REQUIRED_FIELDS = ["古籍编号", "原库房", "拟移入库房"]
    STATUS_ORDER = [
        "待核验", "核验通过", "核验不通过", "已交接", "交接待处置",
        "临时保管待复测", "复测待入库", "已入库", "已退回", "已撤回",
    ]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS = ["退回原库", "撤回申请"]

    # ------------------------------------------------------------------ 通用入口
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """通用 ``POST /api/transfer_env`` 入口；业务校验错误走 missing 通道。"""
        with store.edit(self.MODULE):
            result = self._locked_create(values or {})
        if result["ok"]:
            return result["entry"], []
        return None, [result["message"]]

    def run_action(self, entry_id: int, action: str, payload: Any = None) -> tuple[dict[str, Any] | None, str]:
        """通用 ``POST /api/transfer_env/{id}/actions`` 入口，动作分派到工作流。"""
        values = dict(getattr(payload, "values", None) or {})
        remark = getattr(payload, "remark", None)
        if remark:
            values.setdefault("备注", remark)
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            result = self._dispatch(order, str(action).strip(), values)
        # 通用资源动作契约：成功返回记录；业务拦截（如冲突未解除）返回 None，
        # 由路由层映射为 ok=False，详细冲突状态可再走详情/专用工作流接口读取。
        if result["ok"]:
            return result["entry"], result["message"]
        return None, result["message"]

    # ------------------------------------------------------------- 专用路由入口
    def create_application(self, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            return self._locked_create(values or {})

    def verify_application(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_verify(order, values or {})

    def register_handover(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_handover(order, values or {})

    def warehouse_in(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_warehouse_in(order, values or {})

    def hold_for_recheck(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_hold(order, values or {})

    def recheck(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_recheck(order, values or {})

    def return_to_source(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_return(order, values or {})

    def cancel_application(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            order = store.find(self.MODULE, entry_id)
            if order is None:
                return _result(False, f"{self.ENTITY} {entry_id} 不存在或已归档")
            return self._locked_cancel(order, values or {})

    # --------------------------------------------------------------- 查询/看板
    def warehouse_board_list(self) -> list[dict[str, Any]]:
        rows = store.rows("storage")
        codes: list[str] = []
        for row in rows:
            code = str(row.get("库房编号", "")).strip()
            if code and code not in codes:
                codes.append(code)
        # 即使库房登记缺失也允许直接按标准阈值核验（创建时会校验目标存在？不强制）。
        return [warehouse_board(code) for code in codes]

    def environment_detail(self, code: str) -> dict[str, Any]:
        board = warehouse_board(code)
        board["测量记录"] = [measurement_view(r) for r in reversed(confirmed_measurements(code))]
        return board

    def handover_queue(self) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for order in store.rows(self.MODULE):
            handover = order.get("交接记录")
            if not handover or order.get("status") in TERMINAL_STATUSES:
                continue
            items.append({
                "id": order["id"],
                "单号": order.get("单号"),
                "古籍编号": order.get("古籍编号"),
                "书名": order.get("书名", ""),
                "原库房": order.get("原库房"),
                "拟移入库房": order.get("拟移入库房"),
                "status": order.get("status"),
                "当前处置": order.get("当前处置"),
                "交接位置": handover.get("实际交接位置"),
                "交接时间": handover.get("交接时间"),
                "经办责任": {
                    "移出经办人": handover.get("移出经办人", ""),
                    "转运经办人": handover.get("转运经办人", ""),
                    "接收管理员": handover.get("接收管理员", ""),
                },
                "处置方式": order.get("处置方式", ""),
                "保管责任人": order.get("保管责任人", ""),
                "冲突": order.get("冲突"),
            })
        items.sort(key=lambda x: str(x.get("交接时间") or ""), reverse=True)
        return {"items": items, "total": len(items)}

    # ----------------------------------------------------------------- 分派
    def _dispatch(self, order: dict[str, Any], action: str, values: dict[str, Any]) -> dict[str, Any]:
        if action in VERIFY_ACTIONS:
            return self._locked_verify(order, values)
        if action in HANDOVER_ACTIONS:
            return self._locked_handover(order, values)
        if action in WAREHOUSE_IN_ACTIONS:
            return self._locked_warehouse_in(order, values)
        if action in HOLD_ACTIONS:
            return self._locked_hold(order, values)
        if action in RECHECK_ACTIONS:
            return self._locked_recheck(order, values)
        if action in RETURN_ACTIONS:
            return self._locked_return(order, values)
        if action in CANCEL_ACTIONS:
            return self._locked_cancel(order, values)
        return _result(False, f"动作「{action}」不属于{self.MODULE}可执行范围")

    # ------------------------------------------------------------- 1. 建申请单
    def _locked_create(self, values: dict[str, Any]) -> dict[str, Any]:
        book = s(values, "古籍编号", "古籍")
        source = s(values, "原库房", "原库", "移出库房")
        target = s(values, "拟移入库房", "目标库房", "移入库房", "库房编号")
        if not book:
            return _result(False, "缺少必填字段：古籍编号（如甲册的馆藏/册号）")
        if not source:
            return _result(False, "缺少必填字段：原库房（实际移出库房，用于原移出回执与退回核对）")
        if not target:
            return _result(False, "缺少必填字段：拟移入库房（请管理员选定目标库房后再核验）")

        orders = store.rows(self.MODULE)
        client_no = s(values, "申请编号", "幂等键", "request_id")
        if client_no:
            existed = next(
                (o for o in orders
                 if str(o.get("申请编号", "")) == client_no or str(o.get("单号", "")) == client_no),
                None,
            )
            if existed is not None:
                return _result(True, f"移库申请 {client_no} 已存在（核验单 {existed.get('单号')}），重复提交未重复建档",
                               existed, True)

        # 同一古籍 + 同一目标库房存在在办单时，重复提交直接回原单。
        active = next(
            (o for o in orders
             if str(o.get("古籍编号", "")) == book
             and str(o.get("拟移入库房", "")) == target
             and o.get("status") not in TERMINAL_STATUSES),
            None,
        )
        if active is not None:
            return _result(
                True,
                f"同一移库申请（{book}：{source} → {target}，核验单 {active.get('单号')}）已在办理中，"
                "重复提交未重复建档，也不会产生第二次实物搬迁确认",
                active, True,
            )

        new_id = max((int(o.get("id", 0) or 0) for o in orders), default=0) + 1
        date_tag = datetime.now().strftime("%Y%m%d")
        order: dict[str, Any] = {
            "id": new_id,
            "单号": f"YKH-{date_tag}-{new_id:03d}",
            "申请编号": client_no or f"SQ-{date_tag}-{new_id:03d}",
            "status": "待核验",
            "pending": True,
            "abnormal": False,
            "古籍编号": book,
            "书名": s(values, "书名"),
            "原库房": source,
            "原位置": s(values, "原位置", "原架位"),
            "拟移入库房": target,
            "计划移库时间": s(values, "计划移库时间", "拟移时间"),
            "申请经办人": s(values, "申请经办人", "经办人"),
            "备注": s(values, "备注"),
            "核验结论": "",
            "核验时间": "",
            "核验测量记录IDs": [],
            "交接位置": "",
            "接收管理员": "",
            "经办责任": {},
            "当前处置": "移库申请已提交，等待管理员选定目标库房并做环境核验",
            "册位状态": f"仍在{source}原库，未发生移库",
            "环境核验单": None,
            "移出回执": None,
            "交接记录": None,
            "入库记录": None,
            "退回回执": None,
            "冲突": None,
            "冲突历史": [],
            "处置方式": "",
            "保管责任人": "",
            "保管位置": "",
            "events": [],
            "created_at": now_str(),
        }
        if not order["书名"]:
            book_row = next((r for r in store.rows("book")
                             if str(r.get("馆藏编号", "")).strip() == book), None)
            if book_row is not None:
                order["书名"] = book_row.get("书名", "")
        orders.append(order)
        add_event(
            order, "提交移库申请", order["申请经办人"],
            f"登记移库申请：{book}（{order['书名'] or '书名待补'}）计划 {order['计划移库时间'] or '时间未定'} "
            f"从 {source} 移至 {target}；此时仅申请，书册状态仍为在原库。",
        )
        return _result(
            True,
            f"移库申请已登记，移库环境核验单编号 {order['单号']}；请选定 {target} 并用该库房最近确认测量完成核验。",
            order,
        )

    # ------------------------------------------------------------- 2. 环境核验
    def _locked_verify(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        existing_sheet = order.get("环境核验单")
        if existing_sheet is not None:
            return _result(
                True,
                f"移库环境核验单 {existing_sheet.get('核验单号')} 已签发（结论：{existing_sheet.get('结论')}，"
                f"依据测量记录 #{existing_sheet.get('最近确认测量', {}).get('id')}）；"
                "核验单冻结当时依据，补录测量不会改写本单，重复核验不另开单",
                order, True,
            )

        target = s(values, "库房编号", "拟移入库房", "目标库房") or str(order.get("拟移入库房", ""))
        if not target:
            return _result(False, "请先选定古籍拟移入的库房，再使用该库房环境数据核验移库申请")
        order["拟移入库房"] = target

        board = warehouse_board(target)
        latest_row = board["latest_row"]
        if latest_row is None or board["evaluation"] is None:
            return _result(False, f"库房 {target} 尚无「已确认」的温湿度测量记录，无法依据最近确认测量出具核验单")

        latest = board["latest"]
        evaluation = board["evaluation"]
        thresholds = board["阈值"]
        sheet_no = f"YH-{order['单号']}"
        measure_time = latest["测量时间"] or "—"
        entry_time = latest["录入时间"] or "—"
        t_desc = f"{evaluation['温度']:g}℃（阈值 {evaluation['温度下限']:g}~{evaluation['温度上限']:g}℃）"
        h_desc = f"{evaluation['湿度']:g}%RH（阈值 {evaluation['湿度下限']:g}~{evaluation['湿度上限']:g}%RH）"
        basis = (
            f"按拟移入库房 {target} 的温湿度阈值（温度 {evaluation['温度下限']:g}~{evaluation['温度上限']:g}℃、"
            f"湿度 {evaluation['湿度下限']:g}~{evaluation['湿度上限']:g}%RH，均含边界）核对该库房最近一条"
            f"已确认测量记录 #{latest['id']}：测量发生时间 {measure_time}、录入时间 {entry_time}，"
            f"温度 {t_desc}，{'在范围内' if evaluation['温度正常'] else '越界'}；"
            f"湿度 {h_desc}，{'在范围内' if evaluation['湿度正常'] else '越界'}。"
            f"核验结论：{'正常' if evaluation['正常'] else '异常'}。"
            "仅使用本库房记录，其他库房记录未参与替代核验。"
        )
        sheet = {
            "核验单号": sheet_no,
            "单号": order["单号"],
            "核验时间": now_str(),
            "核验人": s(values, "核验人", "管理员") or order.get("申请经办人", ""),
            "库房编号": target,
            "阈值": {
                "温度下限": thresholds["温度下限"],
                "温度上限": thresholds["温度上限"],
                "湿度下限": thresholds["湿度下限"],
                "湿度上限": thresholds["湿度上限"],
                "阈值来源": thresholds["阈值来源"],
            },
            "结论": "正常" if evaluation["正常"] else "异常",
            "判定明细": evaluation,
            "最近确认测量": latest,
            "使用测量记录": [latest],
            "使用测量记录IDs": [latest["id"]],
            "测量时间可查": {"测量发生时间": measure_time, "录入时间": entry_time},
            "依据说明": basis,
            "回执说明": (
                f"移库回执/核验单 {sheet_no} 实际用于核验的测量记录：temp_monitor#{latest['id']} "
                f"（库房={target}，测量时间={measure_time}，录入时间={entry_time}，"
                f"温度={latest['温度原文'] or evaluation['温度']}，湿度={latest['湿度原文'] or evaluation['湿度']}，"
                f"状态=已确认）。"
            ),
        }
        order["环境核验单"] = sheet
        order["核验结论"] = sheet["结论"]
        order["核验时间"] = sheet["核验时间"]
        order["核验测量记录IDs"] = [latest["id"]]
        order["pending"] = True
        if evaluation["正常"]:
            order["status"] = "核验通过"
            order["abnormal"] = False
            order["当前处置"] = f"{target} 环境核验正常（依据 #{latest['id']}），可安排原库移出与转运交接"
        else:
            order["status"] = "核验不通过"
            order["abnormal"] = True
            order["当前处置"] = f"{target} 最近确认测量超标，环境核验异常，不得安排移库交接"
        add_event(
            order, "环境核验", sheet["核验人"], basis,
            核验单号=sheet_no, 测量记录ID=latest["id"], 结论=sheet["结论"],
            测量时间=measure_time, 录入时间=entry_time,
        )
        message = (
            f"已取得移库环境核验单 {sheet_no}：{target} 最近确认测量 #{latest['id']}"
            f"（测量时间 {measure_time}、录入时间 {entry_time}）{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH，"
            f"核验结论「{sheet['结论']}」；回执已载明实际使用的测量记录，其他库房记录不能替代。"
        )
        if not evaluation["正常"]:
            message += " 当前环境不满足移库条件，应待环境恢复并复测确认后重新核验/办理。"
        return _result(True, message, order)

    # ------------------------------------------------------------- 3. 实物交接
    def _locked_handover(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        existed = order.get("交接记录")
        if existed is not None:
            return _result(
                True,
                f"实物搬迁确认已存在（交接回执 {existed.get('交接回执编号')}，位置 {existed.get('实际交接位置')}）；"
                "重复提交同一移库申请不会产生第二次实物搬迁确认",
                order, True,
            )
        sheet = order.get("环境核验单")
        if sheet is None:
            return _result(False, "尚未取得移库环境核验单，请先选定目标库房并完成环境核验，再办理实物交接")
        if sheet.get("结论") == "异常" or order.get("status") == "核验不通过":
            return _result(False, f"目标库房 {order.get('拟移入库房')} 环境核验结论为异常，不得办理实物交接")

        target = str(order.get("拟移入库房", ""))
        source = str(order.get("原库房", ""))
        thresholds = resolve_thresholds(target)
        location = s(values, "交接位置", "实际交接位置", "交接地点") or f"{target}转运交接区"
        receiver = s(values, "接收管理员", "接收人", "接收经办") or str(thresholds.get("库房管理员") or "")
        out_actor = s(values, "移出经办人", "原库经办人", "交出人", "移出管理员")
        transport_actor = s(values, "转运经办人", "转运岗", "承运人", "转运员")
        handover_time = s(values, "交接时间", "接收时间") or now_str()
        move_out_time = s(values, "移出时间") or handover_time
        origin_pos = s(values, "原位置", "原架位") or str(order.get("原位置") or "")
        remark = s(values, "备注", "交接说明")

        move_out_no = f"YC-{order['单号']}"
        handover_no = f"JJ-{order['单号']}"
        move_out_receipt = {
            "移出回执编号": move_out_no,
            "移库单号": order.get("单号"),
            "古籍编号": order.get("古籍编号"),
            "原库房": source,
            "原位置": origin_pos,
            "移出时间": move_out_time,
            "移出经办人": out_actor or "（待登记）",
            "转运经办人": transport_actor or "（待登记）",
            "接收方": f"{target}转运交接区",
            "接收管理员": receiver or "（待登记）",
            "说明": f"{order.get('古籍编号')} 已实际从 {source} 原库移出并交转运岗，原移出事实以本回执为准。",
        }
        handover = {
            "交接回执编号": handover_no,
            "移库单号": order.get("单号"),
            "交接时间": handover_time,
            "实际交接位置": location,
            "移出经办人": out_actor or "（待登记）",
            "转运经办人": transport_actor or "（待登记）",
            "接收管理员": receiver or "（待登记）",
            "原位置": origin_pos,
            "对应原移出回执": move_out_no,
            "说明": remark or f"{target} 在转运交接区接收 {order.get('古籍编号')}，书册尚未进入正式库房。",
        }
        order["移出回执"] = move_out_receipt
        order["交接记录"] = handover
        order["交接位置"] = location
        order["接收管理员"] = receiver
        order["经办责任"] = {
            "移出经办人": handover["移出经办人"],
            "转运经办人": handover["转运经办人"],
            "接收管理员": handover["接收管理员"],
            "实际交接位置": location,
            "交接时间": handover_time,
        }
        order["status"] = "已交接"
        order["pending"] = True
        order["abnormal"] = False
        order["处置方式"] = ""
        order["当前处置"] = f"已交转运交接区：{receiver or '接收管理员'} 接收保管，待入库前环境复核"
        order["册位状态"] = f"{location}（{receiver or '接收管理员'} 临时接收保管，尚未进入{target}正式库房）"
        add_event(
            order, "实物交接确认",
            " / ".join(x for x in [out_actor, transport_actor, receiver] if x),
            f"已完成实物交接：{order.get('古籍编号')} 从 {source}（原位置 {origin_pos or '未登记'}）实际移出，"
            f"凭原移出回执 {move_out_no} 交转运岗 {transport_actor or '待登记'}，"
            f"由 {receiver or '待登记'} 于 {handover_time} 在「{location}」接收（交接回执 {handover_no}）。"
            "书册停留在转运交接区，未进入目标正式库房。",
            交接回执编号=handover_no, 原移出回执编号=move_out_no,
            实际交接位置=location,
            经办责任=order["经办责任"],
        )
        return _result(
            True,
            f"实物交接已确认并登记实际交接位置「{location}」（交接回执 {handover_no}）："
            f"移出经办 {out_actor or '待登记'}、转运经办 {transport_actor or '待登记'}、"
            f"接收管理员 {receiver or '待登记'}；原移出回执 {move_out_no} 已关联，重复提交不会再次确认。",
            order,
        )

    # ------------------------------------------------------------- 4. 正式入库
    def _locked_warehouse_in(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        handover = order.get("交接记录")
        if handover is None:
            return _result(
                False,
                "尚未完成转运交接、无实物交接回执：环境核验正常只代表环境资格，"
                "不能仅凭核验正常把尚未搬入的古籍标记为已移库/已入库",
                order,
            )
        if order.get("status") == "已入库" and order.get("入库记录"):
            rec = order["入库记录"]
            return _result(True, f"该单已办理正式入库（入库回执 {rec.get('入库回执编号')}），重复提交未重复入库",
                           order, True)

        target = str(order.get("拟移入库房", ""))
        board = warehouse_board(target)
        latest_row = board["latest_row"]
        if latest_row is None or board["evaluation"] is None:
            return _result(False, f"{target} 没有已确认测量记录，无法按最近确认测量做入库复核", order)
        latest = board["latest"]
        evaluation = board["evaluation"]
        thresholds = board["阈值"]

        if not evaluation["正常"]:
            return self._apply_environment_conflict(
                order, latest, evaluation, thresholds, stage="正式入库复核",
            )

        shelf = s(values, "架号")
        layer = s(values, "层号")
        position = s(values, "正式位置", "库位", "架位") or " / ".join(x for x in [shelf, layer] if x) \
            or f"{target}正式库房"
        actor = s(values, "入库经办人", "经办人") or str(handover.get("接收管理员") or "")
        in_time = s(values, "入库时间") or now_str()
        in_no = f"RK-{order['单号']}"
        in_record = {
            "入库回执编号": in_no,
            "移库单号": order.get("单号"),
            "入库时间": in_time,
            "库房编号": target,
            "架号": shelf,
            "层号": layer,
            "正式位置": position,
            "入库经办人": actor or "（待登记）",
            "入库依据测量ID": latest["id"],
            "入库时环境": {
                "测量记录ID": latest["id"],
                "测量时间": latest["测量时间"],
                "录入时间": latest["录入时间"],
                "温度": evaluation["温度"],
                "湿度": evaluation["湿度"],
                "判定": "正常",
            },
            "对应交接回执": handover.get("交接回执编号"),
            "对应原移出回执": (order.get("移出回执") or {}).get("移出回执编号"),
        }
        order["入库记录"] = in_record
        order["status"] = "已入库"
        order["pending"] = False
        order["abnormal"] = False
        order["冲突"] = None
        order["处置方式"] = "入库完成"
        order["保管责任人"] = ""
        order["当前处置"] = (
            f"已正式入 {target}（{position}）；入库复核采用最近确认测量 #{latest['id']} "
            f"（测量时间 {latest['测量时间']}）{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH 正常"
        )
        order["册位状态"] = f"已进入{target}正式库房：{position}（入库回执 {in_no}）"
        add_event(
            order, "正式入库", actor,
            f"入库前按 {target} 阈值复核最近确认测量 #{latest['id']}"
            f"（测量时间 {latest['测量时间']}，录入时间 {latest['录入时间']}）："
            f"{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH 在范围内，准予入库；"
            f"书册由转运交接区移入正式库位「{position}」（入库回执 {in_no}）。",
            入库回执编号=in_no, 测量记录ID=latest["id"], 正式位置=position,
        )
        return _result(
            True,
            f"正式入库完成（入库回执 {in_no}）：{order.get('古籍编号')} 已入 {target}「{position}」；"
            f"入库依据测量记录 #{latest['id']}（{latest['测量时间']}，{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH）。",
            order,
        )

    # ------------------------------------------------- 5. 补录异常冲突的统一处理
    def _apply_environment_conflict(
        self, order: dict[str, Any], latest: dict[str, Any], evaluation: dict[str, Any],
        thresholds: dict[str, Any], *, stage: str,
    ) -> dict[str, Any]:
        target = str(order.get("拟移入库房", ""))
        handover = order.get("交接记录") or {}
        move_out = order.get("移出回执") or {}
        location = handover.get("实际交接位置") or f"{target}转运交接区"
        conflict = {
            "环节": stage,
            "发现时间": now_str(),
            "库房编号": target,
            "测量记录ID": latest["id"],
            "测量时间": latest["测量时间"],
            "录入时间": latest["录入时间"],
            "温度": evaluation["温度"],
            "湿度": evaluation["湿度"],
            "阈值": {
                "温度下限": thresholds["温度下限"],
                "温度上限": thresholds["温度上限"],
                "湿度下限": thresholds["湿度下限"],
                "湿度上限": thresholds["湿度上限"],
            },
            "判定明细": evaluation,
            "交接回执编号": handover.get("交接回执编号", ""),
            "原移出回执编号": move_out.get("移出回执编号", ""),
            "书册位置": location,
            "说明": (
                f"补录/最新确认测量 #{latest['id']}（测量发生时间 {latest['测量时间']}、"
                f"录入时间 {latest['录入时间']}）显示 {target} 为 {evaluation['温度']:g}℃/"
                f"{evaluation['湿度']:g}%RH，越界项：{'；'.join(evaluation['越界项'])}。"
                f"该异常与正式入库申请冲突；已完成的实物交接（{handover.get('交接回执编号', '—')}）"
                f"与原移出回执（{move_out.get('移出回执编号', '—')}）必须保留，"
                f"书册仍在「{location}」，不得视为已放进 {target} 正式/超标库房。"
            ),
        }
        order["冲突"] = conflict
        order.setdefault("冲突历史", []).append(conflict)
        if order.get("status") not in ("临时保管待复测",):
            order["status"] = "交接待处置"
        order["pending"] = True
        order["abnormal"] = True
        order["当前处置"] = (
            f"最新确认测量 #{latest['id']} 超标，{stage}受阻；实物交接保留，书册在「{location}」，"
            "请选择：①接收管理员临时保管等待K2复测后继续；②按原移出回执退回原库重新办理"
        )
        add_event(
            order, "入库环境冲突", "库房管理员", conflict["说明"],
            测量记录ID=latest["id"], 冲突环节=stage,
        )
        return _result(
            False,
            f"正式入库被拦截：{target} 最近确认测量 #{latest['id']}（测量时间 {latest['测量时间']}，"
            f"录入时间 {latest['录入时间']}）{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH 超出 "
            f"{evaluation['温度下限']:g}~{evaluation['温度上限']:g}℃、"
            f"{evaluation['湿度下限']:g}~{evaluation['湿度上限']:g}%RH 阈值。"
            f"已完成实物交接（{handover.get('交接回执编号', '—')}）保留，书册仍在「{location}」。"
            "可办理「临时保管待复测」或「退回原库」。",
            order,
        )

    # ------------------------------------------------- 6a. 临时保管待复测路径
    def _locked_hold(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        if order.get("交接记录") is None:
            return _result(False, "尚未完成实物交接，不能登记接收管理员临时保管", order)
        if order.get("status") in TERMINAL_STATUSES:
            return _result(False, f"核验单已终结为「{order.get('status')}」，不能再登记临时保管", order)
        handover = order["交接记录"]
        actor = s(values, "接收管理员", "保管责任人", "保管人") or str(order.get("接收管理员") or handover.get("接收管理员") or "")
        location = handover.get("实际交接位置") or order.get("交接位置") or f"{order.get('拟移入库房')}转运交接区"
        order["处置方式"] = "临时保管待复测"
        order["保管责任人"] = actor
        order["保管位置"] = location
        order["status"] = "临时保管待复测"
        order["pending"] = True
        order["abnormal"] = True
        order["当前处置"] = (
            f"由接收管理员 {actor or '（待登记）'} 在「{location}」临时保管，"
            f"等待 {order.get('拟移入库房')} 复测合格后继续办理入库"
        )
        add_event(
            order, "登记临时保管待复测", actor,
            f"参与者处置路径确认：{order.get('古籍编号')} 不退回、不入库，"
            f"由接收管理员 {actor or '待登记'} 在「{location}」临时保管，"
            f"等待 {order.get('拟移入库房')} 复测；原交接回执 {handover.get('交接回执编号')} 继续有效。",
        )
        return _result(
            True,
            f"已登记临时保管路径：{order.get('古籍编号')} 由接收管理员 {actor or '（待登记）'} "
            f"在「{location}」保管，等待 {order.get('拟移入库房')} 复测后继续；核验单与交接页面可查明该责任与位置。",
            order,
        )

    # ------------------------------------------------- 6b. K2 复测登记
    def _locked_recheck(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        if order.get("交接记录") is None:
            return _result(False, "尚未完成实物交接，复测仅针对交接区待入库书册", order)
        if order.get("status") in ("已入库", "已退回"):
            return _result(False, f"核验单已终结为「{order.get('status')}」，无需复测", order)
        target = str(order.get("拟移入库房", ""))
        record_id = s(values, "测量记录ID", "记录ID")

        if record_id:
            try:
                mid = int(record_id)
            except ValueError:
                return _result(False, f"测量记录ID「{record_id}」不是有效编号", order)
            measure_row = store.find("temp_monitor", mid)
            if measure_row is None:
                return _result(False, f"测量记录 #{mid} 不存在", order)
            if str(measure_row.get("库房编号", "")).strip() != target:
                return _result(False, f"复测记录 #{mid} 属于库房 {measure_row.get('库房编号')}，不能替代 {target} 本库房复测", order)
            if measure_row.get("status") != "已确认":
                return _result(False, f"复测记录 #{mid} 尚未确认（当前状态：{measure_row.get('status')}），请先确认测量", order)
        else:
            temp = parse_number(values.get("温度"))
            humidity = parse_number(values.get("湿度"))
            if temp is None:
                return _result(False, "复测登记缺少有效温度数值", order)
            if humidity is None:
                return _result(False, "复测登记缺少有效湿度数值", order)
            measure_time = s(values, "测量时间", "测量发生时间", "记录时间") or now_str()
            entry_time = s(values, "录入时间", "录入时刻") or now_str()
            thresholds = resolve_thresholds(target)
            check = evaluate_values(
                temp, humidity,
                (thresholds["温度下限"], thresholds["温度上限"]),
                (thresholds["湿度下限"], thresholds["湿度上限"]),
            )
            temp_rows = store.rows("temp_monitor")
            mid = max((int(r.get("id", 0) or 0) for r in temp_rows), default=0) + 1
            temp_text = s(values, "温度原文") or (str(values.get("温度")).strip() if values.get("温度") is not None else f"{temp:g}℃")
            hum_text = s(values, "湿度原文") or (str(values.get("湿度")).strip() if values.get("湿度") is not None else f"{humidity:g}%RH")
            measure_row = {
                "id": mid,
                "status": "已确认",
                "pending": False,
                "abnormal": not check["正常"],
                "库房编号": target,
                "记录时间": measure_time,
                "测量时间": measure_time,
                "录入时间": entry_time,
                "温度": temp_text,
                "湿度": hum_text,
                "设备编号": s(values, "设备编号") or "TH-K2-01",
                "是否异常": "否" if check["正常"] else "是",
                "处置措施": s(values, "处置措施") or ("K2复测合格，可继续入库" if check["正常"] else "复测仍超标，继续保管或退回"),
                "复测关联单号": order.get("单号"),
                "测量人": s(values, "测量人", "复测人"),
            }
            temp_rows.append(measure_row)
            store.save_rows("temp_monitor", temp_rows)

        board = warehouse_board(target)
        latest_row = board["latest_row"]
        latest = board["latest"]
        evaluation = board["evaluation"]
        if latest is None or evaluation is None:
            return _result(False, f"{target} 复测后仍无可用确认测量", order)

        actor = s(values, "测量人", "复测人", "经办人") or order.get("接收管理员", "")
        if evaluation["正常"]:
            order["status"] = "复测待入库"
            order["处置方式"] = "复测通过待入库"
            order["abnormal"] = False
            order["冲突"] = None
            order["当前处置"] = (
                f"K2 复测记录 #{latest['id']}（测量时间 {latest['测量时间']}）"
                f"{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH 恢复正常，可办理正式入库"
            )
            add_event(
                order, "K2复测合格", actor,
                f"K2 复测采用本库房已确认测量 #{latest['id']}（测量时间 {latest['测量时间']}，"
                f"录入时间 {latest['录入时间']}）：{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH 在阈值内；"
                "临时保管结束，可继续正式入库流程。",
                测量记录ID=latest["id"],
            )
            return _result(
                True,
                f"K2 复测合格：测量记录 #{latest['id']}（{latest['测量时间']}）"
                f"{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH 在范围内，现在可办理正式入库。",
                order,
            )

        # 复测仍异常：保持临时保管路径并刷新冲突依据。
        conflict_result = self._apply_environment_conflict(
            order, latest, evaluation, board["阈值"], stage="K2复测复核",
        )
        if order.get("status") != "临时保管待复测":
            order["status"] = "临时保管待复测"
        order["处置方式"] = "临时保管待复测"
        add_event(order, "K2复测仍异常", actor,
                  f"复测记录 #{latest['id']} 仍超标（{'；'.join(evaluation['越界项'])}），书册继续由接收管理员临时保管。",
                  测量记录ID=latest["id"])
        conflict_result["message"] = (
            f"K2 复测记录 #{latest['id']}（{latest['测量时间']}）仍为 "
            f"{evaluation['温度']:g}℃/{evaluation['湿度']:g}%RH，超出阈值；书册继续在交接区临时保管，"
            "可再次复测或按原移出回执退回原库。"
        )
        return conflict_result

    # ------------------------------------------------- 6c. 按原回执退回原库
    def _locked_return(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        move_out = order.get("移出回执")
        if move_out is None:
            return _result(False, "缺少原移出回执：实物交接及库房状态必须对应原回执，不能无依据退回", order)
        if order.get("status") == "已退回" and order.get("退回回执"):
            ret = order["退回回执"]
            return _result(True, f"已按原移出回执 {ret.get('依据原移出回执')} 办理退回（退回回执 {ret.get('退回回执编号')}），重复提交未重复退回",
                           order, True)
        if order.get("status") == "已入库":
            return _result(False, "书册已进入目标正式库房，不能按交接区退回流程处理，请走出库/调阅流程", order)

        source = str(move_out.get("原库房", ""))
        origin_pos = str(move_out.get("原位置", "") or "")
        actor = s(values, "退回经办人", "经办人") or str(order.get("接收管理员") or move_out.get("接收管理员") or "")
        return_time = s(values, "退回时间") or now_str()
        return_no = f"TH-{order['单号']}"
        reason = s(values, "备注", "退回原因") or (
            f"目标库房 {order.get('拟移入库房')} 补录环境超标且复测未通过，按原移出回执 "
            f"{move_out.get('移出回执编号')} 退回 {source} 原库后重新办理移库"
        )
        return_receipt = {
            "退回回执编号": return_no,
            "移库单号": order.get("单号"),
            "退回时间": return_time,
            "退回经办人": actor or "（待登记）",
            "依据原移出回执": move_out.get("移出回执编号"),
            "原移出时间": move_out.get("移出时间", ""),
            "原移出经办人": move_out.get("移出经办人", ""),
            "退回库房": source,
            "退回位置": origin_pos,
            "原库接收人": s(values, "原库接收人", "接收人") or str(resolve_thresholds(source).get("库房管理员") or ""),
            "退回原因": reason,
            "对应交接回执": (order.get("交接记录") or {}).get("交接回执编号", ""),
        }
        order["退回回执"] = return_receipt
        order["处置方式"] = "退回原库"
        order["status"] = "已退回"
        order["pending"] = False
        order["abnormal"] = True
        order["保管责任人"] = ""
        order["当前处置"] = (
            f"已按原移出回执 {move_out.get('移出回执编号')} 退回 {source}"
            f"（{origin_pos or '原架位'}），到库后凭退回回执 {return_no} 重新办理移库"
        )
        order["册位状态"] = (
            f"已退回{source}" + (f"：{origin_pos}" if origin_pos else "")
            + f"（对应原移出回执 {move_out.get('移出回执编号')}）"
        )
        add_event(
            order, "退回原库", actor,
            f"处置路径选择「退回原库」：依据原移出回执 {move_out.get('移出回执编号')}，"
            f"将 {order.get('古籍编号')} 从 {order.get('交接位置') or order.get('拟移入库房') + '转运交接区'} "
            f"退回 {source} {origin_pos or '原架位'}（退回回执 {return_no}）。"
            "已完成的实物交接与搬迁事实保留，库房状态与原回执一一对应；退回后需重新提交移库申请。",
            退回回执编号=return_no, 原移出回执编号=move_out.get("移出回执编号"),
            退回库房=source,
        )
        return _result(
            True,
            f"已按原移出回执 {move_out.get('移出回执编号')} 办理退回（退回回执 {return_no}）："
            f"{order.get('古籍编号')} 退回 {source}{('（' + origin_pos + '）') if origin_pos else ''}，"
            "实物交接事实保留；参与者可凭核验单与两张回执查明退回路径，之后需重新办理移库。",
            order,
        )

    # ------------------------------------------------------------- 7. 撤回申请
    def _locked_cancel(self, order: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        if order.get("交接记录") is not None:
            return _result(False, "已完成实物交接的申请不能撤回；请按入库或退回流程处置", order)
        if order.get("status") in TERMINAL_STATUSES:
            return _result(True, f"申请已是终态「{order.get('status')}」", order, True)
        order["status"] = "已撤回"
        order["pending"] = False
        order["abnormal"] = False
        order["当前处置"] = "移库申请已撤回"
        add_event(order, "撤回申请", s(values, "经办人") or order.get("申请经办人", ""),
                  s(values, "备注") or "申请在实物交接前撤回，未产生搬迁确认。")
        return _result(True, f"移库申请 {order.get('单号')} 已撤回（尚未发生实物交接）", order)

    # --------------------------------------------------------------- 快照统计
    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {status: sum(1 for r in rows if r.get("status") == status)
                     for status in self.STATUS_ORDER}
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "handover_pending": self.handover_queue()["total"],
        }
