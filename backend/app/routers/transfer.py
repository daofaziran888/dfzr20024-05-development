"""移库环境核验专用工作流路由。

通用资源路由（``/api/{module}``）负责列表/登记/动作的统一分派；本路由承载
移库闭环中需要结构化请求体与核验单回执的环节：

- ``GET  /api/transfer/warehouses``              库房阈值与最近确认测量看板
- ``GET  /api/transfer/environment/{code}``       某库房全部已确认测量（双时间）
- ``GET  /api/transfer/applications``            移库核验单列表
- ``GET  /api/transfer/applications/{id}``      核验单详情（回执/事件/冲突）
- ``POST /api/transfer/applications``            提交移库申请（幂等）
- ``POST /api/transfer/applications/{id}/verify``       目标库房环境核验出单
- ``POST /api/transfer/applications/{id}/handover``      实物交接登记（位置+责任）
- ``POST /api/transfer/applications/{id}/warehouse-in`` 入库前复核并正式入库
- ``POST /api/transfer/applications/{id}/hold``          临时保管待复测
- ``POST /api/transfer/applications/{id}/recheck``       K2 复测登记/引用
- ``POST /api/transfer/applications/{id}/return``         按原移出回执退回原库
- ``GET  /api/transfer/handovers``               交接页面队列（具体经办责任）

请求体同时接受 ``{"values": {...}}`` 与扁平字段，方便前端与验收脚本调用。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from app.services.transfer_env import TransferEnvService

router = APIRouter(prefix="/api/transfer", tags=["移库环境核验"])

transfer_svc = TransferEnvService()


def _values(body: dict[str, Any] | None) -> dict[str, Any]:
    body = body or {}
    nested = body.get("values")
    if isinstance(nested, dict):
        return nested
    return body


def _result_response(result: dict[str, Any]) -> dict[str, Any]:
    """业务校验失败也返回 200 + ok=False，与通用动作接口契约保持一致。"""
    return {
        "ok": bool(result.get("ok")),
        "message": result.get("message", ""),
        "entry": result.get("entry"),
        "duplicated": bool(result.get("duplicated")),
    }


@router.get("/warehouses")
def list_warehouse_environment() -> dict[str, Any]:
    """库房环境资格看板：阈值、最近确认测量与判定（仅本库房记录）。"""
    items = transfer_svc.warehouse_board_list()
    for item in items:
        evaluation = item.get("evaluation")
        item["环境资格"] = (
            "正常" if evaluation and evaluation.get("正常")
            else "异常" if evaluation else "无已确认测量"
        )
        # 列表不需要携带原始行。
        item.pop("latest_row", None)
    return {"items": items, "total": len(items)}


@router.get("/environment/{warehouse_code}")
def get_warehouse_environment(warehouse_code: str) -> dict[str, Any]:
    """查询指定库房的阈值与已确认测量；测量时间与录入时间分别返回。"""
    return transfer_svc.environment_detail(warehouse_code)


@router.get("/handovers")
def handover_queue() -> dict[str, Any]:
    """交接页面数据：处于交接环节的核验单及其具体经办责任。"""
    return transfer_svc.handover_queue()


@router.get("/applications")
def list_applications(
    status: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    items, total = transfer_svc.list_entries(
        status=status, keyword=keyword, page=page, size=size,
    )
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/applications/{entry_id}")
def get_application(entry_id: int) -> dict[str, Any]:
    entry = transfer_svc.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"移库环境核验单 {entry_id} 不存在或已归档")
    return entry


@router.post("/applications")
def create_application(body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.create_application(_values(body)))


@router.post("/applications/{entry_id}/verify")
def verify_application(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.verify_application(entry_id, _values(body)))


@router.post("/applications/{entry_id}/handover")
def register_handover(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.register_handover(entry_id, _values(body)))


@router.post("/applications/{entry_id}/warehouse-in")
def warehouse_in(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.warehouse_in(entry_id, _values(body)))


@router.post("/applications/{entry_id}/hold")
def hold_for_recheck(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.hold_for_recheck(entry_id, _values(body)))


@router.post("/applications/{entry_id}/recheck")
def recheck(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.recheck(entry_id, _values(body)))


@router.post("/applications/{entry_id}/return")
def return_to_source(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.return_to_source(entry_id, _values(body)))


@router.post("/applications/{entry_id}/cancel")
def cancel_application(entry_id: int, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return _result_response(transfer_svc.cancel_application(entry_id, _values(body)))
