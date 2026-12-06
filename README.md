# 古籍数字化修复管理平台

图书馆登记古籍、管理修复工序与扫描批次，追踪每册从入库到数字化的全流程。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台（通用列表/登记/动作）
│   ├── src/views/TransferEnvView.vue     移库环境核验专用工作台（交接页/核验单/冲突处置）
│   ├── src/data/modules.ts              21个业务模块配置
│   ├── src/api/              统一请求封装（含 transfer.ts 工作流接口）
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/transfer.py  移库环境核验工作流接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/transfer_env.py 移库核验单聚合（核验/交接/入库/退回/冲突）
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存+SQLite JSON 仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 古籍登记 | `book` | 古籍 | 书名、著者、版本年代 |
| 修复工序 | `restore` | 修复单 | 古籍编号、损坏描述、修复方案 |
| 纸页检测 | `paper_test` | 检测记录 | 古籍编号、页号、纤维成分 |
| 扫描批次 | `scan_batch` | 扫描批 | 古籍编号、扫描页数、分辨率 |
| 版本比对 | `version_diff` | 比对记录 | 古籍编号、对照版本、异文条数 |
| 库房管理 | `storage` | 库房位置 | 库房编号、架号、层号 |
| 调阅记录 | `lend` | 调阅单 | 古籍编号、调阅人、调阅目的 |
| 专家鉴定 | `expert` | 鉴定单 | 古籍编号、鉴定领域、指派专家 |
| 损坏报告 | `damage` | 损坏记录 | 古籍编号、损坏类型、发现日期 |
| 数字发布 | `publish` | 数字版本 | 古籍编号、文件大小、开放范围 |
| 编目扩展 | `catalog` | 编目条目 | 古籍编号、分类号、主题词 |
| 读者反馈 | `feedback` | 反馈记录 | 古籍编号、反馈内容、反馈人 |
| 经费项目 | `grant` | 项目档案 | 项目名称、经费来源、金额 |
| 展览策划 | `exhibit` | 展览活动 | 展览主题、展品数量、开展日期 |
| 保险登记 | `insurance` | 保险单 | 古籍编号、保险公司、保额 |
| 释读记录 | `transcript` | 释读稿 | 古籍编号、原文段落、释读结果 |
| 温湿度监控 | `temp_monitor` | 环境数据 | 库房编号、记录时间、测量时间、录入时间、温度 |
| 移库环境核验 | `transfer_env` | 移库核验单 | 单号、古籍编号、原库房、拟移入库房、核验结论、交接位置、经办责任、处置方式 |
| 缩微拍摄 | `microfilm` | 缩微胶卷 | 古籍编号、胶卷编号、拍摄帧数 |
| 装帧修复 | `bind_repair` | 装帧记录 | 古籍编号、装帧类型、修复材料 |
| 应急方案 | `emergency` | 应急记录 | 方案名称、适用场景、演练日期 |

## 移库环境核验（`transfer_env`）

温湿度监控只标记测量异常；本模块补上“库房实际移库”的环境复核闭环。前端入口为侧边栏
「移库环境核验」（`/transfer_env`，专用工作台），后端同时暴露通用资源路由
`/api/transfer_env` 与工作流路由 `/api/transfer`。

业务闭环与硬规则：

1. **申请**：选定古籍、原库房与拟移入库房（如甲册 K1 → K2，计划 10:00）。
   同一古籍+目标库房的在办申请重复提交返回原单（幂等），不重复建档。
2. **环境核验出单**：只按**拟移入库房**核对阈值——温度 16~24℃、湿度 40~60%RH
   （含边界），且只采用该库房 `已确认` 的最近一条测量；其他库房记录不能替代。
   核验单（`环境核验单`）冻结实际引用的测量记录 id、`测量时间` 与 `录入时间`、数值，
   回执 `回执说明` 写明实际用于核验的记录。测量发生时间与录入时间在
   `temp_monitor` 的 `测量时间` / `录入时间` 两个字段分别可查；补录不改写已签发核验单。
3. **实物交接**：核验通过后登记实际交接位置（如 `K2转运交接区`）与
   移出经办人、转运经办人、接收管理员三类责任，生成原移出回执（`YC-`）与交接回执
   （`JJ-`）。重复提交交接只返回原回执，不产生第二次实物搬迁确认。
   交接页 `/api/transfer/handovers` 展示具体经办责任。
4. **入库复核**：办理正式入库时重新读取目标库房最近确认测量。若补录的
   09:55 `26℃/62%RH` 已确认且超标，入库被拦截并生成 `冲突`；已完成的实物交接与
   原回执保留，书册状态仍是“转运交接区保管”，不会被当作已放进超标正式库房；
   核验正常但尚未交接的书也不能被标为已移库。
5. **两条处置路径**（核验单与时间线均可查明）：
   - `临时保管待复测`：接收管理员在交接区临时保管，登记 K2 复测（`/recheck`，
     可直接生成已确认复测记录或引用已有记录），合格后 `/warehouse-in` 入库；
   - `退回原库`：凭原移出回执 `/return` 退回原库房原位置，生成退回回执（`TH-`），
     之后重新办理移库。

主要工作流接口（请求体接受 `{"values": {...}}` 或扁平字段，业务拦截返回
HTTP 200 + `ok:false`）：

```text
GET  /api/transfer/warehouses            库房阈值 + 最近确认测量看板
GET  /api/transfer/environment/{code}     某库房已确认测量（双时间）
GET  /api/transfer/handovers              交接工作台队列（经办责任）
POST /api/transfer/applications           提交移库申请（幂等）
POST /api/transfer/applications/{id}/verify        环境核验出单
POST /api/transfer/applications/{id}/handover      实物交接登记
POST /api/transfer/applications/{id}/warehouse-in   入库前复核 + 正式入库
POST /api/transfer/applications/{id}/hold           临时保管待复测
POST /api/transfer/applications/{id}/recheck        K2 复测登记
POST /api/transfer/applications/{id}/return         按原移出回执退回
POST /api/transfer_env/{id}/actions       通用动作路由（环境核验/确认实物交接/办理正式入库/
                                          临时保管待复测/K2复测/退回原库/撤回申请）
```

仓库预置了与验收场景一致的基线数据：古籍「甲册」（馆藏编号 `甲册`）、
库房 `K1`（原库，管理员陈立）与 `K2`（目标库，阈值 16-24℃/40-60%RH，管理员周岚）、
K2 在 `2026-12-06 09:45` 已确认的 `24℃/58%RH`（测量时间 09:45、录入时间 09:47，
记录 id=3）以及 K1 同时段干扰记录。`backend/scripts/transfer_scenario_check.py`
用独立临时库跑通包含补录冲突与两条处置路径的 72 项断言：

```bash
cd backend && .venv/bin/python scripts/transfer_scenario_check.py
.venv/bin/python -m pytest tests/ -q      # 26 项后端测试
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
