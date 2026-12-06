<template>
  <section class="page transfer-page" data-module="transfer_env">
    <header class="page-head">
      <div>
        <h2>移库环境核验</h2>
        <p class="page-desc">
          管理员选定古籍拟移入的库房，按该库房温湿度阈值（16~24℃、40~60%RH，含边界）与最近
          <strong>已确认</strong>测量核验移库申请并取得核验单；交接时登记实际交接位置与岗位经办责任，
          入库前再次复核最近确认测量，冲突时保留实物交接并选择临时保管待复测或按原移出回执退回。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="transfer-open-create" type="button" @click="openCreate">
          新建移库申请
        </button>
        <button class="btn" data-testid="transfer-refresh" type="button" @click="reloadAll">刷新数据</button>
      </div>
    </header>

    <p v-if="notice" class="notice-bar" :class="notice.kind" role="status" data-testid="transfer-notice">
      {{ notice.text }}
    </p>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <!-- ============================ 交接工作台 ============================ -->
    <section class="panel" data-testid="handover-board">
      <header class="panel-head">
        <h3>转运交接工作台 <span class="panel-sub">馆藏已交转运岗后，在此查看具体经办责任与交接位置</span></h3>
        <span class="panel-count">在办交接 {{ queue.length }}</span>
      </header>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>核验单号</th><th>古籍</th><th>迁移路线</th><th>实际交接位置</th><th>交接时间</th>
              <th>移出经办人</th><th>转运经办人</th><th>接收管理员</th><th>当前状态/处置</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in queue" :key="`ho-${item.id}`" :data-testid="`handover-row-${item.id}`"
                :class="{ 'row-conflict': !!item.冲突 }">
              <td>{{ item.单号 }}</td>
              <td>{{ item.古籍编号 }}<span v-if="item.书名" class="sub-line">{{ item.书名 }}</span></td>
              <td>{{ item.原库房 }} → {{ item.拟移入库房 }}</td>
              <td><strong>{{ item.交接位置 }}</strong></td>
              <td>{{ item.交接时间 }}</td>
              <td>{{ item.经办责任.移出经办人 || '—' }}</td>
              <td>{{ item.经办责任.转运经办人 || '—' }}</td>
              <td>{{ item.经办责任.接收管理员 || '—' }}</td>
              <td>
                <span class="badge" :class="badgeClass(item.status)">{{ item.status }}</span>
                <span v-if="item.冲突" class="conflict-tag">
                  冲突：#{{ item.冲突.测量记录ID }} {{ item.冲突.温度 }}℃/{{ item.冲突.湿度 }}%RH
                </span>
                <span v-else-if="item.处置方式" class="sub-line">{{ item.处置方式 }}（{{ item.保管责任人 }}）</span>
              </td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`handover-process-${item.id}`"
                        @click="openDetailById(item.id)">处理核验单</button>
              </td>
            </tr>
            <tr v-if="!queue.length">
              <td colspan="10" class="empty-state">暂无处于转运交接环节的核验单；完成环境核验与实物交接后会出现在这里。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============================ 核验单列表 ============================ -->
    <section class="panel">
      <header class="panel-head">
        <h3>移库环境核验单</h3>
        <span class="panel-count">共 {{ orders.length }} 张</span>
      </header>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>单号</th><th>古籍编号</th><th>迁移路线</th><th>计划移库</th>
              <th>核验结论</th><th>交接位置 / 接收人</th><th>状态</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in orders" :key="row.id" :data-testid="`transfer-row-${row.id}`"
                :data-status="row.status" :class="{ 'row-conflict': !!row.冲突 }">
              <td>{{ row.单号 }}</td>
              <td>{{ row.古籍编号 }}<span v-if="row.书名" class="sub-line">{{ row.书名 }}</span></td>
              <td>{{ row.原库房 }} → {{ row.拟移入库房 }}</td>
              <td>{{ row.计划移库时间 || '—' }}</td>
              <td>
                <span v-if="row.核验结论" class="badge" :class="row.核验结论 === '正常' ? 'badge-ok' : 'badge-danger'">
                  {{ row.核验结论 }}
                </span>
                <span v-else class="muted">未核验</span>
              </td>
              <td>
                <template v-if="row.交接位置">{{ row.交接位置 }}<span class="sub-line">{{ row.接收管理员 }}</span></template>
                <span v-else class="muted">—</span>
              </td>
              <td><span class="badge" :class="badgeClass(row.status)">{{ row.status }}</span></td>
              <td class="row-actions">
                <button v-if="row.status === '待核验'" class="link" type="button"
                        :data-testid="`row-verify-${row.id}`" @click="quickVerify(row)">环境核验</button>
                <button v-if="row.status === '核验通过'" class="link" type="button"
                        :data-testid="`row-handover-${row.id}`" @click="openHandover(row)">登记实物交接</button>
                <button class="link" type="button" :data-testid="`row-detail-${row.id}`"
                        @click="openDetail(row)">{{ row.status === '待核验' ? '查看' : '查看/处置' }}</button>
              </td>
            </tr>
            <tr v-if="!orders.length">
              <td colspan="8" class="empty-state">暂无移库核验单，点击右上角“新建移库申请”开始。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ====================== 环境测量记录与补录 ====================== -->
    <section class="panel">
      <header class="panel-head">
        <h3>库房环境测量记录 <span class="panel-sub">测量发生时间与录入时间分别留存；补录不会改写已签发核验单</span></h3>
      </header>
      <form class="backfill-form" data-testid="temp-backfill-form" @submit.prevent="submitTemp">
        <label class="bf-field"><span>库房编号</span>
          <select v-model="tempForm.库房编号" data-testid="temp-field-库房编号">
            <option v-for="w in boards" :key="w.库房编号" :value="w.库房编号">{{ w.库房编号 }}（{{ w.阈值.阈值来源 || '标准阈值' }}）</option>
          </select>
        </label>
        <label class="bf-field"><span>测量发生时间</span>
          <input v-model="tempForm.测量时间" type="datetime-local" step="1" data-testid="temp-field-测量时间" />
        </label>
        <label class="bf-field"><span>录入时间（可补录）</span>
          <input v-model="tempForm.录入时间" type="datetime-local" step="1" data-testid="temp-field-录入时间" />
        </label>
        <label class="bf-field narrow"><span>温度℃</span>
          <input v-model="tempForm.温度" inputmode="decimal" data-testid="temp-field-温度" placeholder="26" />
        </label>
        <label class="bf-field narrow"><span>湿度%RH</span>
          <input v-model="tempForm.湿度" inputmode="decimal" data-testid="temp-field-湿度" placeholder="62" />
        </label>
        <label class="bf-field"><span>设备编号</span>
          <input v-model="tempForm.设备编号" data-testid="temp-field-设备编号" />
        </label>
        <label class="bf-check"><input type="checkbox" v-model="confirmNow" data-testid="temp-confirm" /> 补录后直接确认</label>
        <button class="btn primary" type="submit" data-testid="temp-submit" :disabled="tempSaving">
          {{ tempSaving ? '保存中…' : '补录测量' }}
        </button>
      </form>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>ID</th><th>库房</th><th>测量发生时间</th><th>录入时间</th><th>温度</th><th>湿度</th><th>状态</th><th>判定</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in tempRowsDesc" :key="`temp-${r.id}`" :data-testid="`temp-row-${r.id}`"
                :class="{ 'row-conflict': r.abnormal }">
              <td>#{{ r.id }}</td>
              <td>{{ r['库房编号'] }}</td>
              <td>{{ r['测量时间'] || r['记录时间'] || '—' }}</td>
              <td>{{ r['录入时间'] || '—' }}</td>
              <td>{{ r['温度'] }}</td>
              <td>{{ r['湿度'] }}</td>
              <td>{{ r.status }}</td>
              <td>
                <span class="badge" :class="r.abnormal ? 'badge-danger' : 'badge-ok'">
                  {{ r.abnormal ? '异常' : '正常' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ============================ 新建申请弹窗 ============================ -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal" @click.self="showCreate = false">
      <form class="modal wide" data-testid="create-form" @submit.prevent="submitCreate">
        <h3>新建移库申请</h3>
        <p class="modal-tip">选定原库房与古籍拟移入的库房；提交后在核验单上用目标库房的已确认测量完成环境核验。</p>
        <div class="form-grid">
          <label class="create-field"><span>古籍编号 / 册号 *</span>
            <input v-model="createForm.古籍编号" list="book-options" data-testid="create-古籍编号" placeholder="如 甲册" required />
            <datalist id="book-options">
              <option v-for="code in bookOptions" :key="code" :value="code" />
            </datalist>
          </label>
          <label class="create-field"><span>申请经办人</span>
            <input v-model="createForm.申请经办人" data-testid="create-申请经办人" placeholder="如 王明" />
          </label>
          <label class="create-field"><span>原库房（实际移出库房）*</span>
            <select v-model="createForm.原库房" data-testid="create-原库房" required>
              <option value="" disabled>请选择原库房</option>
              <option v-for="w in boards" :key="`src-${w.库房编号}`" :value="w.库房编号">{{ w.库房编号 }}（管理员 {{ w.阈值.库房管理员 || '未登记' }}）</option>
            </select>
          </label>
          <label class="create-field"><span>拟移入库房（核验目标）*</span>
            <select v-model="createForm.拟移入库房" data-testid="create-拟移入库房" required>
              <option value="" disabled>请选择拟移入的库房</option>
              <option v-for="w in boards" :key="`dst-${w.库房编号}`" :value="w.库房编号">
                {{ w.库房编号 }}（{{ w.阈值.温度下限 }}~{{ w.阈值.温度上限 }}℃ / {{ w.阈值.湿度下限 }}~{{ w.阈值.湿度上限 }}%RH）
              </option>
            </select>
          </label>
          <label class="create-field"><span>计划移库时间</span>
            <input v-model="createForm.计划移库时间" type="datetime-local" data-testid="create-计划移库时间" />
          </label>
          <label class="create-field"><span>原位置 / 架号层号</span>
            <input v-model="createForm.原位置" data-testid="create-原位置" placeholder="如 K1-A-1-3" />
          </label>
          <label class="create-field full"><span>备注</span>
            <input v-model="createForm.备注" data-testid="create-备注" />
          </label>
        </div>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" type="submit" data-testid="create-submit" :disabled="creating">
            {{ creating ? '提交中…' : '提交移库申请' }}
          </button>
        </div>
      </form>
    </div>

    <!-- ============================ 实物交接弹窗 ============================ -->
    <div v-if="hoOrder" class="modal-backdrop" data-testid="handover-modal" @click.self="hoOrder = null">
      <form class="modal" data-testid="handover-form" @submit.prevent="submitHandover">
        <h3>登记实物交接 — {{ hoOrder.单号 }}</h3>
        <p class="modal-tip">
          {{ hoOrder.古籍编号 }}：{{ hoOrder.原库房 }} → {{ hoOrder.拟移入库房 }}。
          实际交接位置与三个岗位的经办责任将写入移库环境核验单与交接回执。
        </p>
        <div class="form-grid">
          <label class="create-field full"><span>实际交接位置 *</span>
            <input v-model="hoForm.交接位置" data-testid="handover-位置" required placeholder="如 K2转运交接区" />
          </label>
          <label class="create-field"><span>交接时间</span>
            <input v-model="hoForm.交接时间" type="datetime-local" step="1" data-testid="handover-时间" />
          </label>
          <label class="create-field"><span>原位置</span>
            <input v-model="hoForm.原位置" data-testid="handover-原位置" />
          </label>
          <label class="create-field"><span>移出经办人（原库）*</span>
            <input v-model="hoForm.移出经办人" data-testid="handover-移出经办人" required />
          </label>
          <label class="create-field"><span>转运经办人（转运岗）*</span>
            <input v-model="hoForm.转运经办人" data-testid="handover-转运经办人" required />
          </label>
          <label class="create-field"><span>接收管理员（目标库）*</span>
            <input v-model="hoForm.接收管理员" data-testid="handover-接收管理员" required />
          </label>
          <label class="create-field full"><span>交接说明</span>
            <input v-model="hoForm.备注" data-testid="handover-备注" />
          </label>
        </div>
        <div class="page-actions modal-actions">
          <button class="btn" type="button" @click="hoOrder = null">取消</button>
          <button class="btn primary" type="submit" data-testid="handover-submit" :disabled="hoSaving">
            {{ hoSaving ? '登记中…' : '确认实物交接' }}
          </button>
        </div>
      </form>
    </div>

    <!-- ============================ 核验单详情/处置弹窗 ============================ -->
    <div v-if="detail" class="modal-backdrop detail-backdrop" data-testid="detail-modal" @click.self="closeDetail">
      <div class="modal wide detail-modal" data-testid="detail-content">
        <header class="detail-head">
          <div>
            <h3>移库环境核验单 {{ detail.单号 }}</h3>
            <p class="modal-tip">
              {{ detail.古籍编号 }}<span v-if="detail.书名">（{{ detail.书名 }}）</span>
              ：{{ detail.原库房 }} → {{ detail.拟移入库房 }}
              ｜ 计划 {{ detail.计划移库时间 || '未定' }} ｜ 申请经办 {{ detail.申请经办人 || '—' }}
            </p>
          </div>
          <span class="badge big" :class="badgeClass(detail.status)" data-testid="detail-status">{{ detail.status }}</span>
          <button class="link close-link" type="button" aria-label="关闭" @click="closeDetail">✕</button>
        </header>

        <div v-if="detailLoading" class="empty-state">正在读取核验单…</div>

        <div class="detail-body">
          <!-- 处置结论 -->
          <div v-if="detail.处置方式" class="outcome-banner" :class="detail.处置方式 === '退回原库' ? 'danger' : 'warn'"
               data-testid="outcome-banner">
            <strong>当前处置路径：{{ detail.处置方式 }}</strong>
            <span v-if="detail.保管责任人">保管责任人：{{ detail.保管责任人 }}；</span>
            <span v-if="detail.保管位置">保管位置：{{ detail.保管位置 }}；</span>
            <span>{{ detail.当前处置 }}</span>
          </div>

          <!-- 冲突告警 -->
          <div v-if="detail.冲突" class="conflict-card" data-testid="conflict-card">
            <h4>⚠ 补录异常与正式入库冲突</h4>
            <p>{{ detail.冲突.说明 }}</p>
            <dl class="kv-grid">
              <dt>冲突测量记录</dt><dd>#{{ detail.冲突.测量记录ID }}（测量时间 {{ detail.冲突.测量时间 }}，录入时间 {{ detail.冲突.录入时间 }}）</dd>
              <dt>实测值</dt><dd>{{ detail.冲突.温度 }}℃ / {{ detail.冲突.湿度 }}%RH</dd>
              <dt>阈值</dt><dd>{{ detail.冲突.阈值.温度下限 }}~{{ detail.冲突.阈值.温度上限 }}℃、{{ detail.冲突.阈值.湿度下限 }}~{{ detail.冲突.阈值.湿度上限 }}%RH</dd>
              <dt>交接回执（保留）</dt><dd>{{ detail.冲突.交接回执编号 || '—' }}</dd>
              <dt>原移出回执（保留）</dt><dd>{{ detail.冲突.原移出回执编号 || '—' }}</dd>
              <dt>书册当前位置</dt><dd>{{ detail.冲突.书册位置 }}</dd>
            </dl>
          </div>

          <!-- 环境核验单回执 -->
          <section v-if="detail.环境核验单" class="receipt-card" data-testid="verify-receipt">
            <h4>环境核验单 {{ detail.环境核验单.核验单号 }}
              <span class="badge" :class="detail.环境核验单.结论 === '正常' ? 'badge-ok' : 'badge-danger'">
                核验结论：{{ detail.环境核验单.结论 }}
              </span>
            </h4>
            <p class="receipt-basis">{{ detail.环境核验单.依据说明 }}</p>
            <p class="receipt-evidence" data-testid="receipt-evidence">{{ detail.环境核验单.回执说明 }}</p>
            <div class="table-scroll">
              <table class="data-table compact">
                <thead><tr><th>测量记录</th><th>库房</th><th>测量发生时间</th><th>录入时间</th><th>温度</th><th>湿度</th><th>状态</th></tr></thead>
                <tbody>
                  <tr v-for="m in detail.环境核验单.使用测量记录" :key="`used-${m.id}`"
                      :data-testid="`used-measure-${m.id}`">
                    <td>#{{ m.id }}</td><td>{{ m.库房编号 }}</td>
                    <td>{{ m.测量时间 }}</td><td>{{ m.录入时间 || '—' }}</td>
                    <td>{{ m.温度原文 ?? m.温度 }}℃</td><td>{{ m.湿度原文 ?? m.湿度 }}%RH</td><td>{{ m.状态 }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <!-- 移出回执与交接责任 -->
          <section v-if="detail.移出回执 || detail.交接记录" class="receipt-card" data-testid="handover-receipt">
            <h4>实物交接与经办责任</h4>
            <div class="responsibility-grid">
              <div class="resp-card">
                <span class="resp-role">原库移出经办</span>
                <strong>{{ detail.移出回执?.移出经办人 || detail.交接记录?.移出经办人 || '—' }}</strong>
                <small>原移出回执 {{ detail.移出回执?.移出回执编号 || '—' }}<br />
                  {{ detail.移出回执?.原库房 }} {{ detail.移出回执?.原位置 || '' }} ｜ 移出 {{ detail.移出回执?.移出时间 || '—' }}</small>
              </div>
              <div class="resp-card">
                <span class="resp-role">转运岗经办</span>
                <strong>{{ detail.交接记录?.转运经办人 || detail.移出回执?.转运经办人 || '—' }}</strong>
                <small>转运交接环节责任到人</small>
              </div>
              <div class="resp-card receiver">
                <span class="resp-role">目标库接收管理员</span>
                <strong>{{ detail.交接记录?.接收管理员 || detail.接收管理员 || '—' }}</strong>
                <small>交接回执 {{ detail.交接记录?.交接回执编号 || '—' }}<br />
                  实际交接位置：{{ detail.交接记录?.实际交接位置 || detail.交接位置 || '—' }}<br />
                  交接时间：{{ detail.交接记录?.交接时间 || '—' }}</small>
              </div>
            </div>
            <p class="location-line" data-testid="book-location">书册状态：{{ detail.册位状态 }}</p>
          </section>

          <!-- 入库 / 退回回执 -->
          <section v-if="detail.入库记录" class="receipt-card success-card" data-testid="warehouse-in-receipt">
            <h4>正式入库回执 {{ detail.入库记录.入库回执编号 }}</h4>
            <dl class="kv-grid">
              <dt>正式库位</dt><dd>{{ detail.入库记录.库房编号 }} {{ detail.入库记录.正式位置 }}（架 {{ detail.入库记录.架号 || '—' }} / 层 {{ detail.入库记录.层号 || '—' }}）</dd>
              <dt>入库时间 / 经办</dt><dd>{{ detail.入库记录.入库时间 }} ｜ {{ detail.入库记录.入库经办人 }}</dd>
              <dt>入库依据测量</dt><dd>记录 #{{ detail.入库记录.入库依据测量ID }}（{{ detail.入库记录.入库时环境?.测量时间 }}，{{ detail.入库记录.入库时环境?.温度 }}℃/{{ detail.入库记录.入库时环境?.湿度 }}%RH）</dd>
              <dt>对应回执</dt><dd>交接 {{ detail.入库记录.对应交接回执 }} ｜ 原移出 {{ detail.入库记录.对应原移出回执 }}</dd>
            </dl>
          </section>

          <section v-if="detail.退回回执" class="receipt-card return-card" data-testid="return-receipt">
            <h4>退回回执 {{ detail.退回回执.退回回执编号 }}</h4>
            <dl class="kv-grid">
              <dt>依据原移出回执</dt><dd>{{ detail.退回回执.依据原移出回执 }}</dd>
              <dt>退回库房/位置</dt><dd>{{ detail.退回回执.退回库房 }} {{ detail.退回回执.退回位置 }}</dd>
              <dt>退回时间 / 经办</dt><dd>{{ detail.退回回执.退回时间 }} ｜ {{ detail.退回回执.退回经办人 }}</dd>
              <dt>退回原因</dt><dd>{{ detail.退回回执.退回原因 }}</dd>
            </dl>
          </section>

          <!-- 操作区 -->
          <section v-if="!isTerminal(detail.status)" class="action-panel" data-testid="action-panel">
            <h4>办理处置</h4>

            <div v-if="detail.status === '待核验'" class="action-group">
              <label class="inline-field"><span>核验目标库房</span>
                <select v-model="verifyTarget" data-testid="detail-verify-target">
                  <option v-for="w in boards" :key="`v-${w.库房编号}`" :value="w.库房编号">{{ w.库房编号 }}</option>
                </select>
              </label>
              <button class="btn primary" type="button" data-testid="detail-verify-btn"
                      :disabled="actionBusy === 'verify'" @click="doVerify">
                {{ actionBusy === 'verify' ? '核验中…' : '用该库房最近确认测量执行环境核验' }}
              </button>
              <button class="btn ghost" type="button" data-testid="detail-cancel-btn" @click="doCancel">撤回申请</button>
            </div>

            <div v-if="detail.status === '核验不通过'" class="action-group">
              <p class="modal-tip">目标库房环境核验异常，不得安排交接；可待环境恢复后重新提交移库申请，或撤回本单。</p>
              <button class="btn ghost" type="button" data-testid="detail-cancel-btn" @click="doCancel">撤回申请</button>
            </div>

            <div v-if="detail.status === '核验通过'" class="action-group">
              <p class="modal-tip">环境核验正常（{{ detail.环境核验单?.核验单号 }}）。请在实物到达后登记实际交接位置与三岗位经办责任。</p>
              <button class="btn primary" type="button" data-testid="detail-open-handover" @click="openHandover(detail)">
                登记实物交接（位置与经办责任）
              </button>
              <button class="btn ghost" type="button" data-testid="detail-cancel-btn" @click="doCancel">撤回申请</button>
            </div>

            <template v-if="handoverStage(detail.status)">
              <div class="action-grid">
                <form class="action-box" @submit.prevent="doWarehouseIn">
                  <h5>① 入库前环境复核并正式入库</h5>
                  <div class="form-grid">
                    <label class="create-field"><span>架号</span><input v-model="inForm.架号" data-testid="in-架号" placeholder="B-2" /></label>
                    <label class="create-field"><span>层号</span><input v-model="inForm.层号" data-testid="in-层号" placeholder="1" /></label>
                    <label class="create-field full"><span>正式库位</span><input v-model="inForm.正式位置" data-testid="in-位置" placeholder="K2-B-2-1" /></label>
                    <label class="create-field"><span>入库经办人</span><input v-model="inForm.入库经办人" data-testid="in-经办人" /></label>
                    <label class="create-field"><span>入库时间</span><input v-model="inForm.入库时间" type="datetime-local" step="1" /></label>
                  </div>
                  <button class="btn primary" type="submit" data-testid="warehouse-in-btn"
                          :disabled="actionBusy === 'in'">
                    {{ actionBusy === 'in' ? '复核中…' : '按最近确认测量办理入库' }}
                  </button>
                </form>

                <form class="action-box" @submit.prevent="doHold">
                  <h5>② 接收管理员临时保管，等待 K2 复测</h5>
                  <label class="create-field"><span>保管责任人（接收管理员）</span>
                    <input v-model="holdForm.接收管理员" data-testid="hold-责任人" /></label>
                  <button class="btn" type="submit" data-testid="hold-btn" :disabled="actionBusy === 'hold'">
                    登记临时保管待复测
                  </button>
                </form>

                <form class="action-box" @submit.prevent="doRecheck">
                  <h5>③ K2 复测登记（本库房新确认测量）</h5>
                  <div class="form-grid">
                    <label class="create-field"><span>温度℃</span><input v-model="recheckForm.温度" inputmode="decimal" data-testid="recheck-温度" required /></label>
                    <label class="create-field"><span>湿度%RH</span><input v-model="recheckForm.湿度" inputmode="decimal" data-testid="recheck-湿度" required /></label>
                    <label class="create-field"><span>测量时间</span><input v-model="recheckForm.测量时间" type="datetime-local" step="1" data-testid="recheck-测量时间" /></label>
                    <label class="create-field"><span>录入时间</span><input v-model="recheckForm.录入时间" type="datetime-local" step="1" data-testid="recheck-录入时间" /></label>
                    <label class="create-field full"><span>测量人</span><input v-model="recheckForm.测量人" data-testid="recheck-测量人" /></label>
                  </div>
                  <button class="btn" type="submit" data-testid="recheck-btn" :disabled="actionBusy === 'recheck'">
                    登记复测并重新判定
                  </button>
                </form>

                <form class="action-box danger-box" @submit.prevent="doReturn">
                  <h5>④ 按原移出回执退回原库</h5>
                  <div class="form-grid">
                    <label class="create-field"><span>退回经办人</span><input v-model="returnForm.退回经办人" data-testid="return-经办人" /></label>
                    <label class="create-field full"><span>退回原因 / 备注</span><input v-model="returnForm.备注" data-testid="return-备注" /></label>
                  </div>
                  <button class="btn danger" type="submit" data-testid="return-btn" :disabled="actionBusy === 'return'">
                    依据原移出回执退回
                  </button>
                </form>
              </div>
              <button v-if="detail.status === '交接待处置'" class="btn ghost cancel-inline" type="button"
                      data-testid="detail-cancel-after-handover" @click="doCancel">撤回申请（需先处理交接）</button>
            </template>
          </section>

          <!-- 事件时间线 -->
          <section class="timeline-card">
            <h4>办理时间线（事实不可改写）</h4>
            <ol class="event-list" data-testid="event-timeline">
              <li v-for="ev in reversedEvents" :key="`ev-${ev.序号}-${ev.时间}`" class="event-item">
                <span class="event-time">{{ ev.时间 }}</span>
                <span class="event-type" :class="`ev-${ev.环节}`">{{ ev.环节 }}</span>
                <span class="event-actor" v-if="ev.经办人">{{ ev.经办人 }}</span>
                <p class="event-detail">{{ ev.说明 }}</p>
              </li>
            </ol>
          </section>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { transferApi } from '@/api/transfer'
import type { HandoverItem, TransferOrder, TransferResult, WarehouseBoard } from '@/api/transfer'
import type { EntryRow } from '@/data/types'

const loading = ref(false)
const notice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)
let noticeTimer: ReturnType<typeof setTimeout> | undefined

const orders = ref<TransferOrder[]>([])
const queue = ref<HandoverItem[]>([])
const boards = ref<WarehouseBoard[]>([])
const tempRows = ref<EntryRow[]>([])
const bookOptions = ref<string[]>([])

const showCreate = ref(false)
const creating = ref(false)
const createForm = ref<Record<string, string>>({
  古籍编号: '', 申请经办人: '', 原库房: '', 拟移入库房: '',
  计划移库时间: '', 原位置: '', 备注: '',
})

const hoOrder = ref<TransferOrder | null>(null)
const hoSaving = ref(false)
const hoForm = ref<Record<string, string>>({})

const detail = ref<TransferOrder | null>(null)
const detailLoading = ref(false)
const actionBusy = ref('')
const verifyTarget = ref('')
const inForm = ref<Record<string, string>>({ 架号: '', 层号: '', 正式位置: '', 入库经办人: '', 入库时间: '' })
const holdForm = ref<Record<string, string>>({ 接收管理员: '' })
const recheckForm = ref<Record<string, string>>({
  温度: '', 湿度: '', 测量时间: '', 录入时间: '', 测量人: '',
})
const returnForm = ref<Record<string, string>>({ 退回经办人: '', 备注: '' })

const tempSaving = ref(false)
const confirmNow = ref(true)
const tempForm = ref<Record<string, string>>({
  库房编号: 'K2', 测量时间: '', 录入时间: '', 温度: '26', 湿度: '62', 设备编号: 'TH-K2-01',
})

const stats = computed(() => [
  { label: '移库核验单', value: orders.value.length },
  { label: '待核验', value: orders.value.filter((o) => o.status === '待核验').length },
  { label: '交接区在办', value: queue.value.length },
  { label: '冲突/待处置', value: orders.value.filter((o) => ['交接待处置', '临时保管待复测'].includes(o.status)).length },
  { label: '已入库', value: orders.value.filter((o) => o.status === '已入库').length },
  { label: '已退回', value: orders.value.filter((o) => o.status === '已退回').length },
])

const tempRowsDesc = computed(() => [...tempRows.value].sort((a, b) => Number(b.id) - Number(a.id)))
const reversedEvents = computed(() => (detail.value?.events ?? []).slice().reverse())

function nowInput(): string {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

function normalizeTime(value: string): string {
  return value ? value.replace('T', ' ').slice(0, 16) : ''
}

function showNotice(kind: 'ok' | 'err', text: string) {
  notice.value = { kind, text }
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { notice.value = null }, 9000)
}

function badgeClass(status: string): string {
  if (status === '已入库') return 'badge-ok'
  if (['已退回', '核验不通过', '交接待处置'].includes(status)) return 'badge-danger'
  if (status === '临时保管待复测') return 'badge-warn'
  if (['核验通过', '复测待入库', '已交接'].includes(status)) return 'badge-info'
  if (status === '已撤回') return 'badge-muted'
  return 'badge'
}

function isTerminal(status: string): boolean {
  return ['已入库', '已退回', '已撤回'].includes(status)
}

function handoverStage(status: string): boolean {
  return ['已交接', '交接待处置', '临时保管待复测', '复测待入库'].includes(status)
}

function boardOf(code: string): WarehouseBoard | undefined {
  return boards.value.find((w) => w.库房编号 === code)
}

async function reloadAll() {
  loading.value = true
  try {
    const [orderPage, hoPage, boardPage, tempPage, books] = await Promise.all([
      transferApi.list(),
      transferApi.handovers(),
      transferApi.warehouses(),
      transferApi.tempRows(),
      transferApi.confirmedBooks().catch(() => ({ items: [] })),
    ])
    orders.value = orderPage.items
    queue.value = hoPage.items
    boards.value = boardPage.items
    tempRows.value = tempPage.items
    bookOptions.value = (books.items || []).map((b) => b.馆藏编号).filter((v): v is string => !!v)
    if (!tempForm.value.测量时间) tempForm.value.测量时间 = nowInput()
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '数据读取失败')
  } finally {
    loading.value = false
  }
}

function openCreate() {
  createForm.value = {
    古籍编号: '', 申请经办人: '', 原库房: '', 拟移入库房: '',
    计划移库时间: nowInput(), 原位置: '', 备注: '',
  }
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  try {
    const values: Record<string, string> = { ...createForm.value }
    if (values.计划移库时间) values.计划移库时间 = normalizeTime(values.计划移库时间)
    const res: TransferResult = await transferApi.create(values)
    if (!res.ok) {
      showNotice('err', res.message)
      return
    }
    showNotice('ok', res.message)
    showCreate.value = false
    await reloadAll()
    if (res.entry) await openDetail(res.entry)
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '登记失败')
  } finally {
    creating.value = false
  }
}

function initDetailForms(order: TransferOrder) {
  verifyTarget.value = order.拟移入库房 || ''
  const h = order.交接记录 || {}
  inForm.value = {
    架号: '', 层号: '', 正式位置: '',
    入库经办人: h.接收管理员 || order.接收管理员 || '', 入库时间: '',
  }
  holdForm.value = { 接收管理员: h.接收管理员 || order.接收管理员 || '' }
  recheckForm.value = { 温度: '', 湿度: '', 测量时间: nowInput(), 录入时间: '', 测量人: h.接收管理员 || '' }
  returnForm.value = { 退回经办人: h.接收管理员 || '', 备注: '' }
}

async function loadDetail(id: number) {
  detailLoading.value = true
  try {
    detail.value = await transferApi.detail(id)
    initDetailForms(detail.value)
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '核验单读取失败')
  } finally {
    detailLoading.value = false
  }
}

async function openDetail(row: TransferOrder) {
  detail.value = row
  await loadDetail(row.id)
}

async function openDetailById(id: number) {
  detail.value = { id } as TransferOrder
  await loadDetail(id)
}

function closeDetail() {
  detail.value = null
}

function openHandover(row: TransferOrder) {
  hoOrder.value = row
  const board = boardOf(row.拟移入库房)
  hoForm.value = {
    交接位置: `${row.拟移入库房}转运交接区`,
    交接时间: nowInput(),
    原位置: row.原位置 || '',
    移出经办人: '',
    转运经办人: '',
    接收管理员: board?.阈值.库房管理员 || row.接收管理员 || '',
    备注: '',
  }
}

async function submitHandover() {
  if (!hoOrder.value) return
  hoSaving.value = true
  try {
    const values: Record<string, string> = { ...hoForm.value }
    if (values.交接时间) values.交接时间 = normalizeTime(values.交接时间)
    const res = await transferApi.handover(hoOrder.value.id, values)
    if (!res.ok) {
      showNotice('err', res.message)
      if (res.entry && detail.value?.id === res.entry.id) detail.value = res.entry
      return
    }
    showNotice('ok', res.message)
    const orderId = hoOrder.value.id
    hoOrder.value = null
    await reloadAll()
    if (detail.value?.id === orderId && res.entry) detail.value = res.entry
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '交接登记失败')
  } finally {
    hoSaving.value = false
  }
}

async function quickVerify(row: TransferOrder) {
  try {
    const res = await transferApi.verify(row.id, { 库房编号: row.拟移入库房 })
    showNotice(res.ok ? 'ok' : 'err', res.message)
    await reloadAll()
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '核验失败')
  }
}

async function execAction(key: string, fn: () => Promise<TransferResult>) {
  actionBusy.value = key
  try {
    const res = await fn()
    if (res.entry) detail.value = res.entry
    showNotice(res.ok ? 'ok' : 'err', res.message)
    await reloadAll()
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '操作失败')
  } finally {
    actionBusy.value = ''
  }
}

function doVerify() {
  if (!detail.value) return
  return execAction('verify', () => transferApi.verify(detail.value!.id, { 库房编号: verifyTarget.value }))
}

function doWarehouseIn() {
  if (!detail.value) return
  const values: Record<string, string> = {
    架号: inForm.value.架号, 层号: inForm.value.层号, 正式位置: inForm.value.正式位置,
    入库经办人: inForm.value.入库经办人,
  }
  if (inForm.value.入库时间) values.入库时间 = normalizeTime(inForm.value.入库时间)
  return execAction('in', () => transferApi.warehouseIn(detail.value!.id, values))
}

function doHold() {
  if (!detail.value) return
  return execAction('hold', () => transferApi.hold(detail.value!.id, { 接收管理员: holdForm.value.接收管理员 }))
}

function doRecheck() {
  if (!detail.value) return
  const values: Record<string, string> = {
    温度: recheckForm.value.温度, 湿度: recheckForm.value.湿度, 测量人: recheckForm.value.测量人,
  }
  if (recheckForm.value.测量时间) values.测量时间 = normalizeTime(recheckForm.value.测量时间)
  if (recheckForm.value.录入时间) values.录入时间 = normalizeTime(recheckForm.value.录入时间)
  return execAction('recheck', () => transferApi.recheck(detail.value!.id, values))
}

function doReturn() {
  if (!detail.value) return
  if (!window.confirm(`确认按原移出回执将 ${detail.value.古籍编号} 退回 ${detail.value.原库房}？`)) return
  return execAction('return', () => transferApi.returnOrder(detail.value!.id, {
    退回经办人: returnForm.value.退回经办人, 备注: returnForm.value.备注,
  }))
}

async function doCancel() {
  if (!detail.value) return
  if (!window.confirm('确认撤回该移库申请？已完成实物交接的申请不能撤回。')) return
  await execAction('cancel', () => transferApi.cancel(detail.value!.id, {}))
}

async function submitTemp() {
  tempSaving.value = true
  try {
    const values: Record<string, string> = { ...tempForm.value }
    values.测量时间 = normalizeTime(values.测量时间)
    if (values.录入时间) values.录入时间 = normalizeTime(values.录入时间)
    const created = await transferApi.createTemp(values)
    if (!created.ok || !created.entry) throw new Error(created.message || '补录失败')
    let confirmMessage = ''
    if (confirmNow.value) {
      const a1 = await transferApi.runTempAction(created.entry.id, '提交确认')
      if (!a1.ok) throw new Error(a1.message)
      const a2 = await transferApi.runTempAction(created.entry.id, '提交环境数据')
      if (!a2.ok) throw new Error(a2.message)
      confirmMessage = '，并已提交确认'
    }
    showNotice('ok', `测量记录 #${created.entry.id} 已补录${confirmMessage}：测量时间 ${values.测量时间}、录入时间 ${values.录入时间 || '当前时间'}，不会改写已完成的搬迁事实。`)
    tempForm.value.温度 = ''
    tempForm.value.湿度 = ''
    await reloadAll()
  } catch (error) {
    showNotice('err', error instanceof Error ? error.message : '补录失败')
  } finally {
    tempSaving.value = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.transfer-page .panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  margin: 14px 0;
}
.panel-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.panel-head h3 { margin: 0; font-size: 17px; }
.panel-sub { font-size: 12px; color: var(--muted); font-weight: 400; margin-left: 8px; }
.panel-count { font-size: 12px; color: var(--muted); }
.notice-bar {
  border-radius: 8px;
  padding: 10px 14px;
  font-size: 13px;
  margin: 10px 0;
  border: 1px solid transparent;
}
.notice-bar.ok { background: #eaf6ec; border-color: #bfe3c6; color: #166534; }
.notice-bar.err { background: #fdeceb; border-color: #f3c2bd; color: #b42318; }
.badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  background: #eef2f7;
  color: #334155;
  white-space: nowrap;
}
.badge.big { font-size: 14px; padding: 5px 14px; }
.badge-ok { background: #e7f4ea; color: #166534; }
.badge-danger { background: #fdeceb; color: #b42318; }
.badge-warn { background: #fdf3e2; color: #9a6700; }
.badge-info { background: #e8f0fe; color: #1d4ed8; }
.badge-muted { background: #f1f5f9; color: #64748b; }
.sub-line { display: block; font-size: 11px; color: var(--muted); margin-top: 2px; }
.muted { color: var(--muted); }
.row-conflict { background: #fff7f6; }
.conflict-tag {
  display: inline-block;
  margin-top: 4px;
  padding: 1px 8px;
  border-radius: 6px;
  background: #fdeceb;
  color: #b42318;
  font-size: 11px;
}
.backfill-form {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
  padding: 12px;
  background: #f8faf8;
  border: 1px dashed var(--border);
  border-radius: 8px;
  margin-bottom: 12px;
}
.bf-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.bf-field.narrow { width: 96px; }
.bf-field input, .bf-field select {
  font: inherit;
  padding: 7px 9px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  min-width: 150px;
}
.bf-field.narrow input { min-width: 80px; }
.bf-check { display: flex; align-items: center; gap: 6px; font-size: 13px; padding-bottom: 8px; white-space: nowrap; }
.modal-tip { color: var(--muted); font-size: 13px; line-height: 1.6; margin: 6px 0 12px; }
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 14px; }
.create-field.full, .action-box.full { grid-column: 1 / -1; }
.modal-actions { justify-content: flex-end; margin-top: 14px; }
.btn.danger { background: #b42318; border-color: #b42318; color: #fff; }
.detail-backdrop { z-index: 30; }
.detail-modal { width: min(1040px, 100%); padding: 0; overflow: hidden; display: flex; flex-direction: column; max-height: 92vh; }
.detail-head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 22px 12px;
  border-bottom: 1px solid var(--border);
  position: sticky;
  top: 0;
  background: #fff;
  z-index: 2;
}
.detail-head h3 { margin: 0; font-size: 19px; }
.close-link { margin-left: auto; font-size: 18px; padding: 4px 8px; }
.detail-body { padding: 16px 22px 22px; overflow-y: auto; }
.outcome-banner {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  align-items: baseline;
  border-radius: 8px;
  padding: 10px 14px;
  font-size: 13px;
  line-height: 1.7;
  margin-bottom: 12px;
}
.outcome-banner.warn { background: #fdf3e2; border: 1px solid #f0d9a8; color: #7c4a03; }
.outcome-banner.danger { background: #fdeceb; border: 1px solid #f3c2bd; color: #912018; }
.conflict-card {
  border: 1px solid #f3c2bd;
  background: #fff7f6;
  border-radius: 10px;
  padding: 12px 16px;
  margin-bottom: 14px;
}
.conflict-card h4 { margin: 0 0 6px; color: #b42318; }
.conflict-card p { margin: 0 0 8px; font-size: 13px; line-height: 1.7; }
.receipt-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 16px;
  margin-bottom: 14px;
  background: #fcfdfc;
}
.receipt-card h4 { margin: 0 0 8px; font-size: 15px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.receipt-basis { font-size: 13px; line-height: 1.7; margin: 4px 0 8px; }
.receipt-evidence {
  font-size: 12px;
  background: #eef4f0;
  border-left: 3px solid #175849;
  padding: 8px 10px;
  border-radius: 4px;
  line-height: 1.7;
  margin: 8px 0;
  word-break: break-all;
}
.data-table.compact th, .data-table.compact td { padding: 6px 8px; font-size: 12px; }
.kv-grid { display: grid; grid-template-columns: 130px 1fr; gap: 6px 12px; margin: 8px 0 0; font-size: 13px; }
.kv-grid dt { color: var(--muted); }
.kv-grid dd { margin: 0; line-height: 1.6; }
.responsibility-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 8px 0; }
.resp-card {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 10px 12px;
  background: #fff;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.resp-card.receiver { border-color: #9fc3b2; background: #f2f8f4; }
.resp-role { font-size: 12px; color: var(--muted); }
.resp-card strong { font-size: 17px; color: #163e32; }
.resp-card small { color: var(--muted); line-height: 1.6; }
.location-line { font-size: 13px; margin: 8px 0 0; font-weight: 600; color: #163e32; }
.success-card { border-color: #bfe3c6; background: #f4faf5; }
.return-card { border-color: #f3c2bd; background: #fff7f6; }
.action-panel { border: 1px solid var(--border); border-radius: 10px; padding: 12px 16px; margin-bottom: 14px; background: #fff; }
.action-panel h4 { margin: 0 0 10px; font-size: 15px; }
.action-group { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.inline-field { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.inline-field select { padding: 7px 10px; border: 1px solid #9eafa4; border-radius: 6px; font: inherit; }
.action-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.action-box {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
  background: #fafbfa;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.action-box h5 { margin: 0; font-size: 13px; color: #344e40; }
.action-box .form-grid { grid-template-columns: 1fr 1fr; }
.action-box .create-field span { font-size: 11px; }
.danger-box { border-color: #f3c2bd; background: #fff7f6; }
.cancel-inline { margin-top: 10px; }
.timeline-card { border-top: 1px solid var(--border); padding-top: 12px; }
.timeline-card h4 { margin: 0 0 10px; font-size: 15px; }
.event-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.event-item {
  border-left: 3px solid #cfdbd5;
  background: #f8faf8;
  border-radius: 0 8px 8px 0;
  padding: 8px 12px;
  font-size: 13px;
}
.event-time { font-family: 'IBM Plex Mono', monospace; color: var(--muted); font-size: 12px; margin-right: 10px; }
.event-type {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 6px;
  background: #e6ede7;
  color: #344e40;
  font-size: 12px;
  margin-right: 8px;
}
.event-type.ev-入库环境冲突, .event-type.ev-退回原库, .event-type.ev-K2复测仍异常 { background: #fdeceb; color: #b42318; }
.event-type.ev-实物交接确认 { background: #e8f0fe; color: #1d4ed8; }
.event-type.ev-正式入库, .event-type.ev-K2复测合格 { background: #e7f4ea; color: #166534; }
.event-actor { color: #163e32; font-weight: 600; }
.event-detail { margin: 6px 0 0; line-height: 1.7; color: #374151; }
@media (max-width: 900px) {
  .form-grid, .action-grid, .responsibility-grid { grid-template-columns: 1fr; }
  .kv-grid { grid-template-columns: 100px 1fr; }
  .detail-modal { max-height: 96vh; }
}
</style>
