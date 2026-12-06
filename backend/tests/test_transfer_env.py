"""移库环境核验功能的业务验收测试。

覆盖需求中的关键不变量：
- 环境资格只按拟移入库房核对（16-24℃ / 40-60%RH，含边界），其他库房记录不可替代；
- 测量发生时间与录入时间分别可查，核验回执引用实际使用的测量记录；
- 重复提交同一申请 / 重复交接幂等，不产生两次实物搬迁确认；
- 核验正常不等于已移库，未交接不能入库；
- 补录超标与正式入库冲突时保留实物交接，书册留在转运交接区；
- 两条处置路径：临时保管待复测后入库、按原移出回执退回原库。

每个用例使用独立的唯一库房/册号前缀，模块结束统一清理，
可与 tests/test_business.py 同进程运行。
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.store import store

client = TestClient(app)

TAG = f"TE{uuid.uuid4().hex[:10].upper()}"
SRC = f"{TAG}-SRC"


def _post(path: str, payload: dict | None = None) -> dict:
    resp = client.post(path, json=payload or {})
    assert resp.status_code == 200, (path, resp.status_code, resp.text)
    return resp.json()


def _get(path: str) -> dict:
    resp = client.get(path)
    assert resp.status_code == 200, (path, resp.status_code, resp.text)
    return resp.json()


def _new_target(temp_range: str = "16-24℃", hum_range: str = "40-60%RH",
                admin: str = "周岚") -> str:
    code = f"{TAG}-K{uuid.uuid4().hex[:8]}"
    result = _post("/api/storage", {"values": {
        "库房编号": code, "架号": "B-2", "层号": "1",
        "温控范围": temp_range, "湿度范围": hum_range,
        "管理员": admin, "备注": "移库核验测试库房"}})
    assert result["ok"], result
    return code


def _new_book() -> str:
    return f"{TAG}-册{uuid.uuid4().hex[:8]}"


def _create_confirmed_measurement(warehouse: str, measure_time: str, entry_time: str,
                                  temp: str, humidity: str) -> int:
    result = _post("/api/temp_monitor", {"values": {
        "库房编号": warehouse, "记录时间": measure_time,
        "测量时间": measure_time, "录入时间": entry_time,
        "温度": temp, "湿度": humidity, "设备编号": "TH-TEST"}})
    assert result["ok"], result
    mid = result["entry"]["id"]
    r1 = _post(f"/api/temp_monitor/{mid}/actions", {"action": "提交确认"})
    assert r1["ok"], r1
    r2 = _post(f"/api/temp_monitor/{mid}/actions", {"action": "提交环境数据"})
    assert r2["ok"] and r2["entry"]["status"] == "已确认", r2
    return mid


def _create_order(book: str, source: str, target: str) -> int:
    result = _post("/api/transfer/applications", {"values": {
        "古籍编号": book, "原库房": source, "拟移入库房": target,
        "计划移库时间": "2026-12-06 10:00", "申请经办人": "测试员"}})
    assert result["ok"], result
    return result["entry"]["id"]


def _verify(order_id: int, target: str) -> dict:
    result = _post(f"/api/transfer/applications/{order_id}/verify",
                   {"values": {"库房编号": target, "核验人": "周岚"}})
    assert result["ok"], result["message"]
    return result["entry"]


def _handover(order_id: int, target: str, *, location: str | None = None,
              receiver: str = "周岚", out_actor: str = "陈立",
              transport: str = "赵虎", origin: str = "A-1-3") -> dict:
    return _post(f"/api/transfer/applications/{order_id}/handover", {"values": {
        "交接位置": location or f"{target}转运交接区",
        "移出经办人": out_actor, "转运经办人": transport, "接收管理员": receiver,
        "交接时间": "2026-12-06 09:52", "原位置": origin}})


def _purge() -> None:
    with store.edit("transfer_env"):
        rows = store.rows("transfer_env")
        rows[:] = [
            r for r in rows
            if not any(TAG in str(r.get(f, "")) for f in
                       ("古籍编号", "原库房", "拟移入库房", "申请编号"))
        ]
    with store.edit("temp_monitor"):
        rows = store.rows("temp_monitor")
        rows[:] = [r for r in rows if TAG not in str(r.get("库房编号", ""))]
    with store.edit("storage"):
        rows = store.rows("storage")
        rows[:] = [r for r in rows if TAG not in str(r.get("库房编号", ""))]


def setup_module(_module) -> None:
    _purge()
    result = _post("/api/storage", {"values": {
        "库房编号": SRC, "架号": "A-1", "层号": "3",
        "温控范围": "18-22℃", "湿度范围": "45-55%RH",
        "管理员": "陈立", "备注": "测试原库"}})
    assert result["ok"], result


def teardown_module(_module) -> None:
    _purge()


# ---------------------------------------------------------------------------
def test_module_registered_in_health_and_overview():
    health = _get("/api/health")
    assert health["modules"] >= 21
    snapshot = _get("/api/cross/snapshot")
    assert "transfer_env" in snapshot["modules"]
    overview = _get("/api/overview")
    assert any(m["name"] == "transfer_env" for m in overview["modules"])


def test_threshold_boundaries_inclusive_and_target_scoped():
    target = _new_target()
    other = _new_target()
    normal_id = _create_confirmed_measurement(
        target, "2026-12-06 09:45", "2026-12-06 09:47", "24℃", "58%RH")
    # 其他库房在更晚时间有正常记录，不能替代目标库房。
    _create_confirmed_measurement(other, "2026-12-06 09:50",
                                  "2026-12-06 09:51", "20.0", "49.0")
    board = _get("/api/transfer/warehouses")
    by_code = {item["库房编号"]: item for item in board["items"]}
    assert by_code[target]["latest"]["id"] == normal_id
    assert by_code[target]["evaluation"]["正常"] is True
    assert by_code[other]["evaluation"]["正常"] is True

    env = _get(f"/api/transfer/environment/{target}")
    assert (env["阈值"]["温度下限"], env["阈值"]["温度上限"]) == (16.0, 24.0)
    assert (env["阈值"]["湿度下限"], env["阈值"]["湿度上限"]) == (40.0, 60.0)

    # 无确认测量的库房核验必须失败。
    no_env = _new_target()
    oid = _create_order(_new_book(), SRC, no_env)
    result = _post(f"/api/transfer/applications/{oid}/verify",
                   {"values": {"库房编号": no_env}})
    assert result["ok"] is False and "尚无" in result["message"]


def test_duplicate_application_and_handover_are_idempotent():
    target = _new_target()
    _create_confirmed_measurement(target, "2026-12-06 09:45",
                                   "2026-12-06 09:47", "24℃", "58%RH")
    book = _new_book()
    oid = _create_order(book, SRC, target)
    dup = _post("/api/transfer/applications", {"values": {
        "古籍编号": book, "原库房": SRC, "拟移入库房": target}})
    assert dup["ok"] is True and dup.get("duplicated") is True
    assert dup["entry"]["id"] == oid
    listed = _get("/api/transfer/applications?size=200")["items"]
    assert sum(1 for o in listed if o["古籍编号"] == book and o["拟移入库房"] == target) == 1

    order = _verify(oid, target)
    assert order["status"] == "核验通过"
    sheet_no = order["环境核验单"]["核验单号"]

    h1 = _handover(oid, target)
    assert h1["ok"] and h1["entry"]["status"] == "已交接"
    h2 = _handover(oid, target)
    assert h2.get("duplicated") is True
    detail = _get(f"/api/transfer/applications/{oid}")
    assert len([e for e in detail["events"] if e["环节"] == "实物交接确认"]) == 1
    assert detail["交接记录"]["交接回执编号"] == h1["entry"]["交接记录"]["交接回执编号"]
    # 重复核验也不另开单。
    reverify = _post(f"/api/transfer/applications/{oid}/verify",
                     {"values": {"库房编号": target}})
    assert reverify.get("duplicated") is True
    assert reverify["entry"]["环境核验单"]["核验单号"] == sheet_no


def test_verify_receipt_cites_exact_measurement_with_two_times():
    target = _new_target()
    mid = _create_confirmed_measurement(
        target, "2026-12-06 09:45", "2026-12-06 09:47", "24℃", "58%RH")
    oid = _create_order(_new_book(), SRC, target)
    order = _verify(oid, target)
    sheet = order["环境核验单"]
    assert sheet["结论"] == "正常"
    assert sheet["使用测量记录IDs"] == [mid]
    used = sheet["使用测量记录"][0]
    assert used["测量时间"] == "2026-12-06 09:45"
    assert used["录入时间"] == "2026-12-06 09:47"
    assert f"temp_monitor#{mid}" in sheet["回执说明"]
    assert order["核验测量记录IDs"] == [mid]


def test_verify_normal_does_not_mark_book_transferred():
    target = _new_target()
    _create_confirmed_measurement(target, "2026-12-06 09:45",
                                   "2026-12-06 09:47", "24℃", "58%RH")
    oid = _create_order(_new_book(), SRC, target)
    _verify(oid, target)
    blocked = _post(f"/api/transfer/applications/{oid}/warehouse-in", {"values": {}})
    assert blocked["ok"] is False and "转运交接" in blocked["message"]
    detail = _get(f"/api/transfer/applications/{oid}")
    assert detail["status"] == "核验通过"
    assert detail.get("入库记录") is None
    assert SRC in detail["册位状态"]


def test_backfill_conflict_preserves_handover_then_hold_recheck_in():
    """主路径：交接后补录 09:55 超标 -> 入库冲突 -> 临时保管 -> 复测正常 -> 入库。"""
    target = _new_target()
    m1 = _create_confirmed_measurement(target, "2026-12-06 09:45",
                                       "2026-12-06 09:47", "24℃", "58%RH")
    oid = _create_order(_new_book(), SRC, target)
    order = _verify(oid, target)
    assert order["环境核验单"]["使用测量记录IDs"] == [m1]

    handover = _handover(oid, target, origin="B-1-1")
    assert handover["ok"]
    original_jj = handover["entry"]["交接记录"]["交接回执编号"]
    original_yc = handover["entry"]["移出回执"]["移出回执编号"]

    bad_id = _create_confirmed_measurement(
        target, "2026-12-06 09:55", "2026-12-06 10:03", "26℃", "62%RH")
    bad_detail = _get(f"/api/temp_monitor/{bad_id}")
    assert bad_detail["测量时间"] == "2026-12-06 09:55"
    assert bad_detail["录入时间"] == "2026-12-06 10:03"
    # 确认流转不得把超标记录的异常标记清掉。
    assert bad_detail["abnormal"] is True and bad_detail["是否异常"] == "是"

    blocked = _post(f"/api/transfer/applications/{oid}/warehouse-in",
                   {"values": {"架号": "B-2", "层号": "1"}})
    assert blocked["ok"] is False
    conflict_order = blocked["entry"]
    assert conflict_order["status"] == "交接待处置"
    assert conflict_order["冲突"]["测量记录ID"] == bad_id
    assert conflict_order["冲突"]["判定明细"]["正常"] is False
    # 实物交接与原回执保留，书册仍在交接区，核验单仍引用 09:45 正常记录。
    assert conflict_order["交接记录"]["交接回执编号"] == original_jj
    assert conflict_order["移出回执"]["移出回执编号"] == original_yc
    assert conflict_order.get("入库记录") is None
    assert "转运交接区" in conflict_order["册位状态"]
    assert conflict_order["环境核验单"]["使用测量记录IDs"] == [m1]
    assert conflict_order["环境核验单"]["结论"] == "正常"

    queue = _get("/api/transfer/handovers")["items"]
    item = next(q for q in queue if q["id"] == oid)
    assert item["经办责任"] == {
        "移出经办人": "陈立", "转运经办人": "赵虎", "接收管理员": "周岚"}
    assert item["冲突"]["测量记录ID"] == bad_id

    hold = _post(f"/api/transfer/applications/{oid}/hold",
                 {"values": {"接收管理员": "周岚", "备注": "等 K2 复测"}})
    assert hold["ok"]
    assert hold["entry"]["status"] == "临时保管待复测"
    assert hold["entry"]["处置方式"] == "临时保管待复测"
    assert hold["entry"]["保管责任人"] == "周岚"
    assert hold["entry"]["保管位置"] == f"{target}转运交接区"

    recheck = _post(f"/api/transfer/applications/{oid}/recheck", {"values": {
        "温度": "23.5", "湿度": "57", "测量时间": "2026-12-06 10:20",
        "录入时间": "2026-12-06 10:21", "测量人": "周岚"}})
    assert recheck["ok"], recheck["message"]
    assert recheck["entry"]["status"] == "复测待入库"
    recheck_id = recheck["entry"]["events"][-1]["测量记录ID"]
    rc = _get(f"/api/temp_monitor/{recheck_id}")
    assert rc["status"] == "已确认" and rc["库房编号"] == target

    done = _post(f"/api/transfer/applications/{oid}/warehouse-in", {"values": {
        "正式位置": f"{target}-B-2-1", "入库经办人": "周岚",
        "入库时间": "2026-12-06 10:25"}})
    assert done["ok"], done["message"]
    final = done["entry"]
    assert final["status"] == "已入库"
    assert final["入库记录"]["入库依据测量ID"] == recheck_id
    assert final["入库记录"]["入库依据测量ID"] != bad_id
    assert f"已进入{target}正式库房" in final["册位状态"]
    assert final["交接记录"] is not None and final["移出回执"] is not None
    assert len([e for e in final["events"] if e["环节"] == "实物交接确认"]) == 1

    # 已入库后重复入库幂等。
    again = _post(f"/api/transfer/applications/{oid}/warehouse-in", {"values": {}})
    assert again.get("duplicated") is True


def test_return_path_uses_original_move_out_receipt():
    """路径二：冲突后按原移出回执退回原库，库房状态与回执对应。"""
    target = _new_target()
    m1 = _create_confirmed_measurement(target, "2026-12-06 09:45",
                                       "2026-12-06 09:47", "24℃", "58%RH")
    oid = _create_order(_new_book(), SRC, target)
    order = _verify(oid, target)
    assert order["环境核验单"]["使用测量记录IDs"] == [m1]
    handover = _handover(oid, target, origin="SRC-A-1-9")
    assert handover["ok"]
    yc_no = handover["entry"]["移出回执"]["移出回执编号"]

    _create_confirmed_measurement(target, "2026-12-06 09:55",
                                  "2026-12-06 10:03", "26℃", "62%RH")
    blocked = _post(f"/api/transfer/applications/{oid}/warehouse-in", {"values": {}})
    assert blocked["ok"] is False

    returned = _post(f"/api/transfer/applications/{oid}/return", {"values": {
        "退回经办人": "陈立", "退回时间": "2026-12-06 10:12"}})
    assert returned["ok"], returned["message"]
    final = returned["entry"]
    assert final["status"] == "已退回"
    assert final["处置方式"] == "退回原库"
    assert final["退回回执"]["依据原移出回执"] == yc_no
    assert final["退回回执"]["退回库房"] == SRC
    assert final["退回回执"]["退回位置"] == "SRC-A-1-9"
    assert f"已退回{SRC}：SRC-A-1-9" in final["册位状态"]
    assert final["交接记录"] is not None

    again = _post(f"/api/transfer/applications/{oid}/return", {"values": {}})
    assert again.get("duplicated") is True


def test_generic_action_endpoint_and_alias_dispatch_workflow():
    """统一资源动作路由（含 ActionPayload.values）与模块别名均可驱动流程。"""
    target = _new_target()
    _create_confirmed_measurement(target, "2026-12-06 09:45",
                                   "2026-12-06 09:47", "24℃", "58%RH")
    oid = _create_order(_new_book(), SRC, target)
    result = _post(f"/api/transfer_env/{oid}/actions",
                   {"action": "环境核验", "values": {"库房编号": target}})
    assert result["ok"] and result["entry"]["status"] == "核验通过", result
    cancel = _post(f"/api/transfer_env/{oid}/actions", {"action": "撤回申请"})
    assert cancel["ok"] and cancel["entry"]["status"] == "已撤回"

    resp = client.get("/api/transfer_verify?size=5")
    assert resp.status_code == 200 and resp.json()["total"] >= 1


def test_generic_action_conflict_reports_not_ok_but_persists_state():
    """统一动作路由遇到入库冲突时 ok=False，但冲突状态已落库且交接保留。"""
    target = _new_target()
    _create_confirmed_measurement(target, "2026-12-06 09:45",
                                   "2026-12-06 09:47", "24℃", "58%RH")
    oid = _create_order(_new_book(), SRC, target)
    verified = _post(f"/api/transfer_env/{oid}/actions",
                     {"action": "环境核验", "values": {"库房编号": target}})
    assert verified["ok"] and verified["entry"]["status"] == "核验通过"
    assert _handover(oid, target)["ok"]
    _create_confirmed_measurement(target, "2026-12-06 09:55",
                                  "2026-12-06 10:03", "26℃", "62%RH")
    blocked = _post(f"/api/transfer_env/{oid}/actions", {"action": "办理正式入库"})
    assert blocked["ok"] is False and "超出" in blocked["message"]
    detail = _get(f"/api/transfer/applications/{oid}")
    assert detail["status"] == "交接待处置"
    assert detail["冲突"] is not None and detail["交接记录"] is not None
    assert detail.get("入库记录") is None
