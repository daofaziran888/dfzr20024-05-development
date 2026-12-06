#!/usr/bin/env python3
"""移库环境核验：甲册 -> K2 完整业务场景端到端校验脚本。

使用独立临时 SQLite（WORKBENCH_DB 在导入应用前指定），不污染开发库。
运行：.venv/bin/python scripts/transfer_scenario_check.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

_tmp = tempfile.mkdtemp(prefix="transfer-e2e-")
os.environ["WORKBENCH_DB"] = str(Path(_tmp) / "workbench.sqlite3")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)

failures: list[str] = []
checks = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global checks
    checks += 1
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}" + (f" -- {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(f"{name}: {detail}")


def post(path: str, payload: dict | None = None):
    resp = client.post(path, json=payload or {})
    assert resp.status_code == 200, (path, resp.status_code, resp.text)
    return resp.json()


def get(path: str):
    resp = client.get(path)
    assert resp.status_code == 200, (path, resp.status_code, resp.text)
    return resp.json()


# ---------------------------------------------------------------- 0. 基线数据
health = get("/api/health")
check("健康检查模块数=21", health["modules"] == 21, str(health["modules"]))

board = get("/api/transfer/warehouses")
wh = {item["库房编号"]: item for item in board["items"]}
check("看板含 K1/K2", {"K1", "K2"} <= set(wh), str(sorted(wh)))
k2 = wh["K2"]
check("K2 阈值 16-24/40-60",
      k2["阈值"]["温度下限"] == 16 and k2["阈值"]["温度上限"] == 24
      and k2["阈值"]["湿度下限"] == 40 and k2["阈值"]["湿度上限"] == 60,
      str(k2["阈值"]))
check("K2 最近确认测量为种子 #3（09:45 24/58 正常）",
      k2["latest"]["id"] == 3 and k2["latest"]["测量时间"] == "2026-12-06 09:45"
      and k2["latest"]["录入时间"] == "2026-12-06 09:47"
      and k2["evaluation"]["正常"] is True,
      str(k2.get("latest")))
check("边界值 24℃/58%RH 判定在范围内", k2["环境资格"] == "正常", k2["环境资格"])

# 其他库房（K1）有正常记录，但核验 K2 时绝不能引用 K1。
k1_env = get("/api/transfer/environment/K1")
check("K1 记录独立可查且为 #4", k1_env["测量记录"][0]["id"] == 4)

# ---------------------------------------------------------------- 1. 申请 A（主场景：甲册 -> K2）
create_a = post("/api/transfer/applications", {"values": {
    "古籍编号": "甲册", "原库房": "K1", "拟移入库房": "K2",
    "计划移库时间": "2026-12-06 10:00", "申请经办人": "王明",
}})
check("创建甲册移库申请成功", create_a["ok"], create_a["message"])
a_id = create_a["entry"]["id"]
check("申请初始状态=待核验", create_a["entry"]["status"] == "待核验")

# 重复提交同一申请 -> 幂等返回原单，不新增
dup_a = post("/api/transfer/applications", {"values": {
    "古籍编号": "甲册", "原库房": "K1", "拟移入库房": "K2",
    "计划移库时间": "2026-12-06 10:00", "申请经办人": "王明",
}})
check("重复提交同一申请幂等(duplicated)", dup_a["ok"] and dup_a.get("duplicated") is True,
      str(dup_a)[:200])
check("重复提交返回同一单号", dup_a["entry"]["id"] == a_id)
orders = get("/api/transfer/applications?size=200")["items"]
check("甲册->K2 在办单只有 1 张",
      sum(1 for o in orders if o["古籍编号"] == "甲册" and o["拟移入库房"] == "K2") == 1,
      str([(o["id"], o["单号"]) for o in orders]))

# 申请 B（乙册 -> K2，用于退回路径）与 C（丙册 -> K2，用于“核验正常≠已移库”）
b = post("/api/transfer/applications", {"values": {
    "古籍编号": "乙册", "原库房": "K1", "拟移入库房": "K2", "申请经办人": "王明"}})
b_id = b["entry"]["id"]
c = post("/api/transfer/applications", {"values": {
    "古籍编号": "丙册", "原库房": "K1", "拟移入库房": "K2", "申请经办人": "李芳"}})
c_id = c["entry"]["id"]

# ---------------------------------------------------------------- 2. 环境核验出单
verify_a = post(f"/api/transfer/applications/{a_id}/verify", {"values": {"库房编号": "K2", "核验人": "周岚"}})
check("A 核验成功", verify_a["ok"], verify_a["message"])
a = verify_a["entry"]
sheet = a["环境核验单"]
check("A 状态=核验通过", a["status"] == "核验通过", a["status"])
check("核验结论=正常", sheet["结论"] == "正常")
check("核验单实际引用测量记录 #3", sheet["使用测量记录IDs"] == [3], str(sheet["使用测量记录IDs"]))
used = sheet["使用测量记录"][0]
check("回执记录含测量时间与录入时间",
      used["测量时间"] == "2026-12-06 09:45" and used["录入时间"] == "2026-12-06 09:47",
      str(used))
check("回执说明载明记录编号与两个时间",
      "temp_monitor#3" in sheet["回执说明"] and "测量时间=2026-12-06 09:45" in sheet["回执说明"]
      and "录入时间=2026-12-06 09:47" in sheet["回执说明"], sheet["回执说明"])
check("核验依据只含 K2（不引用 K1 #4）",
      all(r["库房编号"] == "K2" for r in sheet["使用测量记录"]) and "#4" not in sheet["依据说明"]
      or "其他库房记录未参与替代核验" in sheet["依据说明"], sheet["依据说明"][:120])

# B、C 同样核验通过（都基于 09:45）
post(f"/api/transfer/applications/{b_id}/verify", {"values": {"库房编号": "K2"}})
post(f"/api/transfer/applications/{c_id}/verify", {"values": {"库房编号": "K2"}})

# 重复核验不改写原单
reverify = post(f"/api/transfer/applications/{a_id}/verify", {"values": {"库房编号": "K2"}})
check("重复核验幂等且不另开单", reverify.get("duplicated") is True
      and reverify["entry"]["环境核验单"]["核验单号"] == sheet["核验单号"])

# C 只核验、不交接 -> 入库必须被拒绝，且状态不得变成已移库/已入库
cin = post(f"/api/transfer/applications/{c_id}/warehouse-in", {"values": {}})
check("未交接不能入库（核验正常也不行）", cin["ok"] is False and "转运交接" in cin["message"], cin["message"])
c_detail = get(f"/api/transfer/applications/{c_id}")
check("C 仍为核验通过、册位仍在 K1",
      c_detail["status"] == "核验通过" and "K1" in c_detail["册位状态"]
      and c_detail.get("入库记录") is None, c_detail["status"] + "|" + c_detail["册位状态"])

# ---------------------------------------------------------------- 3. 实物交接（A、B）
handover_payload_a = {"values": {
    "交接位置": "K2转运交接区", "移出经办人": "陈立", "转运经办人": "赵虎",
    "接收管理员": "周岚", "交接时间": "2026-12-06 09:52", "原位置": "K1-A-1-3",
}}
h_a = post(f"/api/transfer/applications/{a_id}/handover", handover_payload_a)
check("A 交接登记成功", h_a["ok"], h_a["message"])
a = h_a["entry"]
check("A 状态=已交接", a["status"] == "已交接")
check("实际交接位置已登记", a["交接位置"] == "K2转运交接区")
check("三岗位经办责任齐全",
      a["经办责任"]["移出经办人"] == "陈立"
      and a["经办责任"]["转运经办人"] == "赵虎"
      and a["经办责任"]["接收管理员"] == "周岚", str(a["经办责任"]))
check("生成原移出回执 YC- 并关联",
      a["移出回执"]["移出回执编号"] == f"YC-{a['单号']}"
      and a["移出回执"]["原库房"] == "K1"
      and a["交接记录"]["对应原移出回执"] == a["移出回执"]["移出回执编号"])
check("册位状态=转运交接区保管（未进正式库房）",
      "K2转运交接区" in a["册位状态"] and "尚未进入K2正式库房" in a["册位状态"], a["册位状态"])
handover_events = [e for e in a["events"] if e["环节"] == "实物交接确认"]
check("实物交接事件仅 1 条", len(handover_events) == 1, str(len(handover_events)))

# 重复交接 -> 不产生第二次确认
h_a_dup = post(f"/api/transfer/applications/{a_id}/handover", handover_payload_a)
check("重复交接幂等", h_a_dup.get("duplicated") is True, str(h_a_dup)[:200])
a_after_dup = get(f"/api/transfer/applications/{a_id}")
check("重复交接后交接事件仍仅 1 条、回执号不变",
      len([e for e in a_after_dup["events"] if e["环节"] == "实物交接确认"]) == 1
      and a_after_dup["交接记录"]["交接回执编号"] == a["交接记录"]["交接回执编号"])

h_b = post(f"/api/transfer/applications/{b_id}/handover", {"values": {
    "交接位置": "K2转运交接区", "移出经办人": "陈立", "转运经办人": "赵虎",
    "接收管理员": "周岚", "交接时间": "2026-12-06 09:53", "原位置": "K1-A-1-4"}})
check("B 交接成功", h_b["ok"], h_b["message"])

# 交接页面队列可见具体责任
queue = get("/api/transfer/handovers")
q_ids = {item["id"]: item for item in queue["items"]}
check("交接队列含 A/B 且不含 C", {a_id, b_id} <= set(q_ids) and c_id not in q_ids,
      str(sorted(q_ids)))
check("交接页能看见具体经办责任",
      q_ids[a_id]["经办责任"]["接收管理员"] == "周岚"
      and q_ids[a_id]["经办责任"]["转运经办人"] == "赵虎"
      and q_ids[a_id]["交接位置"] == "K2转运交接区")

# ---------------------------------------------------------------- 4. 补录 09:55 异常测量并确认
backfill = post("/api/temp_monitor", {"values": {
    "库房编号": "K2", "记录时间": "2026-12-06 09:55",
    "测量时间": "2026-12-06 09:55", "录入时间": "2026-12-06 10:03",
    "温度": "26℃", "湿度": "62%RH", "设备编号": "TH-K2-01",
}})
check("补录测量创建成功且自动判异常", backfill["ok"] and backfill["entry"]["abnormal"] is True,
      str(backfill)[:200])
bf_id = backfill["entry"]["id"]
conf = post(f"/api/temp_monitor/{bf_id}/actions", {"action": "提交确认"})
check("补录记录提交确认", conf["ok"], conf["message"])
conf2 = post(f"/api/temp_monitor/{bf_id}/actions", {"action": "提交环境数据"})
check("补录记录确认（已确认且异常标记保留）",
      conf2["ok"] and conf2["entry"]["status"] == "已确认" and conf2["entry"]["abnormal"] is True,
      conf2["message"])
bf_detail = get(f"/api/temp_monitor/{bf_id}")
check("测量时间与录入时间分别可查",
      bf_detail["测量时间"] == "2026-12-06 09:55" and bf_detail["录入时间"] == "2026-12-06 10:03"
      and bf_detail["记录时间"] == "2026-12-06 09:55", str(bf_detail))

# 看板最近确认已切换为 09:55 超标
board2 = get("/api/transfer/warehouses")
k2_now = {item["库房编号"]: item for item in board2["items"]}["K2"]
check("最近确认测量变为补录 #%s（09:55 26/62 异常）" % bf_id,
      k2_now["latest"]["id"] == bf_id and k2_now["evaluation"]["正常"] is False
      and k2_now["环境资格"] == "异常", str(k2_now["latest"]))
check("边界外判定越界项含温度/湿度",
      any("温度" in x for x in k2_now["evaluation"]["越界项"])
      and any("湿度" in x for x in k2_now["evaluation"]["越界项"]),
      str(k2_now["evaluation"]["越界项"]))

# ---------------------------------------------------------------- 5. A 正式入库与补录异常冲突
in_a = post(f"/api/transfer/applications/{a_id}/warehouse-in", {"values": {
    "架号": "B-2", "层号": "1", "入库经办人": "周岚"}})
check("A 入库被冲突拦截 ok=False", in_a["ok"] is False, in_a["message"])
a = in_a["entry"]
check("A 状态=交接待处置", a["status"] == "交接待处置", a["status"])
check("冲突引用补录记录 #%s 与 09:55" % bf_id,
      a["冲突"]["测量记录ID"] == bf_id and a["冲突"]["测量时间"] == "2026-12-06 09:55"
      and a["冲突"]["录入时间"] == "2026-12-06 10:03", str(a.get("冲突")))
check("冲突时实物交接完整保留（同一回执号）",
      a["交接记录"]["交接回执编号"] == f"JJ-{a['单号']}"
      and a["移出回执"]["移出回执编号"] == f"YC-{a['单号']}")
check("冲突时书册仍在转运交接区，未进正式库房",
      "K2转运交接区" in a["册位状态"] and a.get("入库记录") is None
      and "已进入K2正式库房" not in a["册位状态"], a["册位状态"])
check("已签发核验单未被补录改写（仍引用 #3 正常）",
      a["环境核验单"]["使用测量记录IDs"] == [3]
      and a["环境核验单"]["结论"] == "正常")
check("冲突说明保留原回执且明确不得视为放进超标库房",
      "JJ-" in a["冲突"]["说明"] and "YC-" in a["冲突"]["说明"]
      and "不得视为已放进" in a["冲突"]["说明"], a["冲突"]["说明"][:200])

# B 同样冲突 -> 走退回路径
in_b = post(f"/api/transfer/applications/{b_id}/warehouse-in", {"values": {}})
check("B 入库同样被拦截", in_b["ok"] is False and in_b["entry"]["status"] == "交接待处置")

# ---------------------------------------------------------------- 6a. A 路径一：临时保管待复测 -> K2 复测合格 -> 入库
hold_a = post(f"/api/transfer/applications/{a_id}/hold", {"values": {
    "接收管理员": "周岚", "备注": "等待K2复测后继续"}})
check("A 登记临时保管成功", hold_a["ok"], hold_a["message"])
a = hold_a["entry"]
check("A 状态=临时保管待复测，责任人为周岚，位置仍是交接区",
      a["status"] == "临时保管待复测" and a["处置方式"] == "临时保管待复测"
      and a["保管责任人"] == "周岚" and a["保管位置"] == "K2转运交接区",
      f"{a['status']}|{a.get('保管责任人')}|{a.get('保管位置')}")

recheck_a = post(f"/api/transfer/applications/{a_id}/recheck", {"values": {
    "温度": "23.5", "湿度": "57", "测量时间": "2026-12-06 10:20",
    "录入时间": "2026-12-06 10:21", "测量人": "周岚", "设备编号": "TH-K2-01"}})
check("A K2 复测合格", recheck_a["ok"], recheck_a["message"])
a = recheck_a["entry"]
check("A 复测后状态=复测待入库", a["status"] == "复测待入库", a["status"])
recheck_id = a["events"][-1].get("测量记录ID")
check("复测生成已确认测量记录且双时间可查", isinstance(recheck_id, int) and recheck_id > bf_id)
rc = get(f"/api/temp_monitor/{recheck_id}")
check("复测记录状态已确认、测量/录入时间分别保存",
      rc["status"] == "已确认" and rc["测量时间"] == "2026-12-06 10:20"
      and rc["录入时间"] == "2026-12-06 10:21" and rc["库房编号"] == "K2", str(rc))

in_a2 = post(f"/api/transfer/applications/{a_id}/warehouse-in", {"values": {
    "架号": "B-2", "层号": "1", "正式位置": "K2-B-2-1", "入库经办人": "周岚",
    "入库时间": "2026-12-06 10:25"}})
check("A 复测合格后正式入库成功", in_a2["ok"], in_a2["message"])
a = in_a2["entry"]
check("A 状态=已入库且登记正式库位",
      a["status"] == "已入库" and a["入库记录"]["正式位置"] == "K2-B-2-1"
      and a["入库记录"]["入库依据测量ID"] == recheck_id, str(a.get("入库记录")))
check("A 册位状态对应正式库房", "已进入K2正式库房：K2-B-2-1" in a["册位状态"], a["册位状态"])
check("A 入库依据为复测正常记录而非 09:55 超标记录",
      a["入库记录"]["入库时环境"]["测量记录ID"] == recheck_id
      and a["入库记录"]["入库时环境"]["判定"] == "正常")

# 重复入库幂等
in_a3 = post(f"/api/transfer/applications/{a_id}/warehouse-in", {"values": {}})
check("A 重复入库幂等", in_a3.get("duplicated") is True and in_a3["entry"]["status"] == "已入库")

# ---------------------------------------------------------------- 6b. B 路径二：按原移出回执退回原库
ret_b = post(f"/api/transfer/applications/{b_id}/return", {"values": {
    "退回经办人": "陈立", "退回时间": "2026-12-06 10:12",
    "备注": "09:55补录超标，按原移出回执退回K1后重新办理"}})
check("B 退回成功", ret_b["ok"], ret_b["message"])
b_detail = ret_b["entry"]
check("B 状态=已退回、处置方式=退回原库",
      b_detail["status"] == "已退回" and b_detail["处置方式"] == "退回原库")
check("退回回执对应原移出回执且退回 K1 原位置",
      b_detail["退回回执"]["依据原移出回执"] == b_detail["移出回执"]["移出回执编号"]
      and b_detail["退回回执"]["退回库房"] == "K1"
      and b_detail["退回回执"]["退回位置"] == "K1-A-1-4", str(b_detail.get("退回回执")))
check("B 册位状态与原回执一致（退回 K1-A-1-4）",
      "已退回K1：K1-A-1-4" in b_detail["册位状态"] and "YC-" in b_detail["册位状态"],
      b_detail["册位状态"])
check("B 交接事实保留（交接记录仍在）", b_detail.get("交接记录") is not None)
ret_b_dup = post(f"/api/transfer/applications/{b_id}/return", {"values": {}})
check("B 重复退回幂等", ret_b_dup.get("duplicated") is True)

# 无原移出回执不能退回（C 只有核验，没有交接/移出回执）
ret_c = post(f"/api/transfer/applications/{c_id}/return", {"values": {}})
check("C 无原移出回执拒绝退回", ret_c["ok"] is False and "原移出回执" in ret_c["message"], ret_c["message"])

# ---------------------------------------------------------------- 7. 通用资源路由/动作别名兼容性
gen_list = get("/api/transfer_env?size=200")
check("通用模块列表含 3 张核验单", gen_list["total"] >= 3, str(gen_list["total"]))
gen_action = post(f"/api/transfer_env/{c_id}/actions", {"action": "撤回申请"})
check("通用动作路由可撤回未交接申请", gen_action["ok"] and gen_action["entry"]["status"] == "已撤回",
      gen_action["message"])
alias = client.get("/api/move_verify?size=1")
check("别名模块键 move_verify 可访问同一聚合", alias.status_code == 200 and alias.json()["total"] >= 3)

# 其他库房记录不能替代：直接核验一个只有 K1 记录、没有 K9 记录的目标应失败
d = post("/api/transfer/applications", {"values": {
    "古籍编号": "丁册", "原库房": "K1", "拟移入库房": "K9", "申请经办人": "测试"}})
d_id = d["entry"]["id"]
v_d = post(f"/api/transfer/applications/{d_id}/verify", {"values": {"库房编号": "K9"}})
check("目标库房无确认测量时核验失败", v_d["ok"] is False and "尚无" in v_d["message"], v_d["message"])

# 用 K1 的记录冒充 K9 不行：为 K9 造一条？改为验证 K2 核验永远只选 K2：
# 新增一条 K1 的 10:05 正常记录（时间晚于 K2 09:55），不应影响 A 已完成单；
# 对新单 E（目标 K2）核验时最近确认仍是 K2 的 10:20 复测正常。
post("/api/temp_monitor", {"values": {
    "库房编号": "K1", "记录时间": "2026-12-06 10:05", "测量时间": "2026-12-06 10:05",
    "录入时间": "2026-12-06 10:06", "温度": "19.9", "湿度": "48.0"}})
e = post("/api/transfer/applications", {"values": {
    "古籍编号": "戊册", "原库房": "K1", "拟移入库房": "K2", "申请经办人": "测试"}})
e_id = e["entry"]["id"]
v_e = post(f"/api/transfer/applications/{e_id}/verify", {"values": {"库房编号": "K2"}})
check("跨库房记录不替代：E 核验引用 K2 记录 #%s（10:20 复测）而非 K1 10:05" % recheck_id,
      v_e["ok"] and v_e["entry"]["环境核验单"]["使用测量记录IDs"] == [recheck_id],
      str(v_e["entry"].get("环境核验单", {}).get("使用测量记录IDs")))

# ---------------------------------------------------------------- 8. 概览纳入新模块
snap = get("/api/cross/snapshot")
check("跨模块快照含 transfer_env", "transfer_env" in snap["modules"])
ov = get("/api/overview")
te_row = next(m for m in ov["modules"] if m["name"] == "transfer_env")
check("概览 transfer_env 记录数=5（A/B/C/D/E）", te_row["created"] == 5, str(te_row))

print(f"\n共 {checks} 项检查，失败 {len(failures)} 项。")
if failures:
    for f in failures:
        print(" -", f)
    sys.exit(1)
print("全部场景断言通过 ✅")
