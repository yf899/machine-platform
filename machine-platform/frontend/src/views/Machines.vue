<template>
  <div class="machines-page">
    <!-- 页面标题栏 -->
    <div class="page-header">
      <div class="page-title-wrap">
        <div class="page-icon">
          <el-icon size="20"><Monitor /></el-icon>
        </div>
        <div>
          <h2 class="page-title">机器管理</h2>
          <p class="page-sub">共 {{ total }} 台机器</p>
        </div>
      </div>
      <div class="header-actions">
        <el-button class="btn-export" @click="exportMachines" :loading="exporting" plain>
          <el-icon><Download /></el-icon>
          导出
        </el-button>
        <el-button class="btn-import" @click="openImportDialog" plain>
          <el-icon><Upload /></el-icon>
          导入
        </el-button>
        <el-button class="btn-refresh-all" @click="batchRefresh" :loading="batchRefreshing" plain>
          <el-icon><RefreshRight /></el-icon>
          全局刷新
        </el-button>
        <el-button type="primary" class="btn-add" @click="openCreateDialog">
          <el-icon><CirclePlus /></el-icon>
          新增机器
        </el-button>
      </div>
    </div>

    <!-- 搜索/筛选栏 -->
    <div class="filter-bar">
      <el-input
        v-model="searchText"
        placeholder="搜索机器名称、IP、使用人、系统..."
        clearable
        class="search-input"
        @keyup.enter="fetchMachines"
        @clear="fetchMachines"
      >
        <template #prefix>
          <el-icon style="color:#94a3b8"><Search /></el-icon>
        </template>
      </el-input>

      <el-select v-model="statusFilter" placeholder="全部状态" clearable class="status-select" @change="fetchMachines">
        <el-option value="online">
          <span class="opt-dot online"></span> 在线
        </el-option>
        <el-option value="offline">
          <span class="opt-dot offline"></span> 离线
        </el-option>
        <el-option value="collecting_failed">
          <span class="opt-dot failed"></span> 采集失败
        </el-option>
      </el-select>

      <el-button class="btn-search" @click="fetchMachines">
        <el-icon><Search /></el-icon>
        搜索
      </el-button>

      <!-- 统计 badges -->
      <div class="stat-badges">
        <span class="badge badge-online">
          <i class="dot-s green"></i>
          在线 {{ onlineCount }}
        </span>
        <span class="badge badge-offline">
          <i class="dot-s red"></i>
          离线 {{ offlineCount }}
        </span>
        <span class="badge badge-failed" v-if="failedCount">
          <i class="dot-s orange"></i>
          异常 {{ failedCount }}
        </span>
      </div>
    </div>

    <!-- 表格卡片 -->
    <div class="table-card">
      <el-table
        v-loading="loading"
        :data="machines"
        style="width: 100%"
        border
        stripe
        size="small"
        :row-class-name="rowClassName"
        :header-cell-style="headerCellStyle"
        :cell-style="{ padding: '7px 10px' }"
        @sort-change="handleSortChange"
        scroll-x
      >
        <el-table-column prop="id" label="ID" width="56" fixed="left" align="center" sortable="custom" />
        <el-table-column prop="name" label="机器名称" width="150" fixed="left" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="ip" label="IP地址" width="140" sortable="custom" />

        <!-- 状态 -->
        <el-table-column label="状态" width="115" fixed="left" prop="status" sortable="custom">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small" effect="light" class="status-tag">
              <span class="status-dot-sm" :class="statusClass(row.status)"></span>
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>

        <el-table-column prop="user" label="使用人" width="90" sortable="custom" />
        <el-table-column prop="purpose" label="用途" width="120" show-overflow-tooltip />
        <el-table-column prop="username" label="用户名" width="90" />
        <el-table-column label="密码" width="80" align="center">
          <template #default>
            <span class="password-mask">•••</span>
          </template>
        </el-table-column>

        <el-table-column prop="os_type" label="操作系统" width="140" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="os_version" label="系统版本" width="160" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="kernel_version" label="操作系统内核" width="150" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="gpu_model" label="AI卡型号" width="180" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <span v-if="row.gpu_model">{{ row.gpu_model }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>

        <!-- HMSW版本/大道/揽月版本 放在AI卡型号和CPU型号之间 -->
        <el-table-column prop="hmsw_version" label="HMSW版本" width="115" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <span v-if="row.hmsw_version" class="version-tag sdk">{{ row.hmsw_version }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="daodao_version" label="大道版本" width="110" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <span v-if="row.daodao_version" class="version-tag daodao">{{ row.daodao_version }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="firmware_version" label="固件版本" width="110" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <span v-if="row.firmware_version" class="version-tag firmware">{{ row.firmware_version }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="lanyue_version" label="揽月版本" width="110" show-overflow-tooltip sortable="custom">
          <template #default="{ row }">
            <span v-if="row.lanyue_version" class="version-tag lanyue">{{ row.lanyue_version }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>

        <el-table-column prop="cpu_model" label="CPU型号" width="200" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="cpu_arch" label="CPU架构" width="110" align="center" sortable="custom">
          <template #default="{ row }">
            <el-tag v-if="row.cpu_arch" size="small" effect="plain" type="info" class="arch-tag">{{ row.cpu_arch }}</el-tag>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column label="CPU核数" width="82" align="center" prop="cpu_cores" sortable="custom">
          <template #default="{ row }">
            <span class="num-val">{{ row.cpu_cores ?? '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="CPU使用率" width="105" align="center" prop="cpu_usage" sortable="custom">
          <template #default="{ row }">
            <div v-if="row.cpu_usage != null" class="usage-cell">
              <el-progress
                :percentage="Math.min(row.cpu_usage, 100)"
                :color="progressColor(row.cpu_usage)"
                :stroke-width="4"
                :show-text="false"
                style="width:48px;display:inline-block"
              />
              <span class="usage-pct">{{ row.cpu_usage.toFixed(1) }}%</span>
            </div>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>

        <el-table-column label="内存" width="155" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.mem_total" class="mem-text">{{ row.mem_used }} / {{ row.mem_total }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column label="内存使用率" width="105" align="center" prop="mem_usage" sortable="custom">
          <template #default="{ row }">
            <div v-if="row.mem_usage != null" class="usage-cell">
              <el-progress
                :percentage="Math.min(row.mem_usage, 100)"
                :color="progressColor(row.mem_usage)"
                :stroke-width="4"
                :show-text="false"
                style="width:48px;display:inline-block"
              />
              <span class="usage-pct">{{ row.mem_usage.toFixed(1) }}%</span>
            </div>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>

        <el-table-column label="磁盘" width="155" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.disk_total" class="mem-text">{{ row.disk_used }} / {{ row.disk_total }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column label="磁盘使用率" width="105" align="center" prop="disk_usage" sortable="custom">
          <template #default="{ row }">
            <div v-if="row.disk_usage != null" class="usage-cell">
              <el-progress
                :percentage="Math.min(row.disk_usage, 100)"
                :color="progressColor(row.disk_usage)"
                :stroke-width="4"
                :show-text="false"
                style="width:48px;display:inline-block"
              />
              <span class="usage-pct">{{ row.disk_usage.toFixed(1) }}%</span>
            </div>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>

        <el-table-column label="AI卡数量" width="82" align="center" prop="gpu_count" sortable="custom">
          <template #default="{ row }">
            <span class="num-val">{{ row.gpu_count ?? '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="AI卡利用率" width="105" align="center" prop="gpu_util" sortable="custom">
          <template #default="{ row }">
            <div v-if="row.gpu_util != null" class="usage-cell">
              <el-progress
                :percentage="Math.min(row.gpu_util, 100)"
                :color="progressColor(row.gpu_util)"
                :stroke-width="4"
                :show-text="false"
                style="width:48px;display:inline-block"
              />
              <span class="usage-pct">{{ row.gpu_util.toFixed(1) }}%</span>
            </div>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="gpu_mem_usage" label="AI卡显存" width="135" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="mem-text" v-if="row.gpu_mem_usage">{{ row.gpu_mem_usage }}</span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column label="AI卡温度" width="95" align="center" prop="gpu_temperature" sortable="custom">
          <template #default="{ row }">
            <span v-if="row.gpu_temperature != null" :class="['temp-val', tempClass(row.gpu_temperature)]">
              <el-icon size="11"><Sunny /></el-icon>
              {{ row.gpu_temperature }}°C
            </span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>
        <el-table-column label="CPU温度" width="95" align="center" prop="cpu_temperature" sortable="custom">
          <template #default="{ row }">
            <span v-if="row.cpu_temperature != null" :class="['temp-val', tempClass(row.cpu_temperature)]">
              <el-icon size="11"><Sunny /></el-icon>
              {{ row.cpu_temperature }}°C
            </span>
            <span v-else class="empty-val">-</span>
          </template>
        </el-table-column>

        <el-table-column prop="uptime" label="运行时长" width="145" show-overflow-tooltip>
          <template #default="{ row }">{{ row.uptime || '-' }}</template>
        </el-table-column>
        <el-table-column label="最后采集时间" width="160" prop="last_collect_time" sortable="custom">
          <template #default="{ row }">
            <span class="time-val">{{ row.last_collect_time ? formatTime(row.last_collect_time) : '-' }}</span>
          </template>
        </el-table-column>

        <!-- 操作列 -->
        <el-table-column label="操作" width="165" fixed="right" align="center">
          <template #default="{ row }">
            <div class="action-btns">
              <!-- 编辑 -->
              <el-tooltip content="编辑" placement="top" :show-after="300">
                <button class="icon-btn edit-btn" @click="openEditDialog(row)">
                  <svg viewBox="0 0 20 20" fill="none">
                    <path d="M14.7 3.3a1 1 0 0 1 1.41 0l.59.59a1 1 0 0 1 0 1.41L7.5 14H5.5v-2L14.7 3.3z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
                    <path d="M3 17h14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
                  </svg>
                </button>
              </el-tooltip>

              <!-- 刷新采集 -->
              <el-tooltip content="刷新采集" placement="top" :show-after="300">
                <button class="icon-btn refresh-btn" :class="{ spinning: refreshingIds.has(row.id) }" @click="refreshMachine(row)" :disabled="refreshingIds.has(row.id)">
                  <svg viewBox="0 0 20 20" fill="none">
                    <path d="M17 10A7 7 0 1 1 10 3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>
                    <path d="M10 1v4l3-2-3-2z" fill="currentColor"/>
                  </svg>
                </button>
              </el-tooltip>

              <!-- 依赖检查部署 -->
              <el-tooltip content="依赖检查部署" placement="top" :show-after="300">
                <button
                  class="icon-btn deps-btn"
                  :class="{ spinning: checkingDepsIds.has(row.id) }"
                  @click="checkDeps(row)"
                  :disabled="checkingDepsIds.has(row.id)"
                >
                  <svg viewBox="0 0 20 20" fill="none">
                    <path d="M10 2a3 3 0 0 1 2.83 2H15a1 1 0 0 1 0 2h-.17A3.001 3.001 0 0 1 7.17 6H5a1 1 0 0 1 0-2h2.17A3 3 0 0 1 10 2z" fill="currentColor" opacity=".3"/>
                    <circle cx="10" cy="5" r="1.5" fill="currentColor"/>
                    <path d="M7.5 10.5l1.5 1.5 3-3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
                    <path d="M16 11a5 5 0 1 1-10 0 5 5 0 0 1 10 0z" stroke="currentColor" stroke-width="1.5"/>
                    <path d="M14.5 8.5L16 7M13.5 6.5L15 5" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/>
                    <!-- 扳手图标 -->
                    <path d="M12.9 3.1a4 4 0 0 0-5.5 5.5L3 13a1.4 1.4 0 0 0 2 2l4.4-4.4a4 4 0 0 0 5.5-5.5l-2 2-1.5-.5-.5-1.5 2-2z" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
                  </svg>
                </button>
              </el-tooltip>

              <!-- 查看采集错误 -->
              <el-tooltip v-if="row.collect_error" :content="row.collect_error" placement="top" :show-after="300">
                <button class="icon-btn warn-btn">
                  <svg viewBox="0 0 20 20" fill="none">
                    <path d="M10 2L2 17h16L10 2z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>
                    <path d="M10 9v3M10 14.5v.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
                  </svg>
                </button>
              </el-tooltip>

              <!-- 删除 -->
              <el-tooltip content="删除" placement="top" :show-after="300">
                <button class="icon-btn delete-btn" @click="deleteMachine(row)">
                  <svg viewBox="0 0 20 20" fill="none">
                    <path d="M3 5h14M8 5V3h4v2M6 5l1 11h6l1-11" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
                  </svg>
                </button>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @change="fetchMachines"
        />
      </div>
    </div>

    <!-- 新增/编辑弹窗 -->
    <MachineDialog
      v-model:visible="dialogVisible"
      :mode="dialogMode"
      :machine-data="editingMachine"
      @success="onDialogSuccess"
    />

    <!-- 批量导入弹窗 -->
    <ImportDialog
      v-model:visible="importDialogVisible"
      @success="onDialogSuccess"
    />

    <!-- 依赖检查部署结果弹窗 -->
    <el-dialog
      v-model="depsDialogVisible"
      :title="`依赖检查部署 — ${depsDialogMachine}`"
      width="660px"
      :close-on-click-modal="false"
    >
      <!-- OS 识别信息 -->
      <div v-if="depsOsLabel" class="deps-os-bar">
        <el-icon size="13"><Monitor /></el-icon>
        <span>检测到系统：<b>{{ depsOsLabel }}</b>（{{ depsOsKindLabel }}）</span>
      </div>

      <!-- 汇总行 -->
      <div v-if="depsChecking" class="deps-summary summary-running">
        <el-icon class="is-loading" size="16"><Loading /></el-icon>
        <span>{{ depsProgressMsg }}</span>
      </div>
      <div v-else-if="depsResult.summary" class="deps-summary" :class="depsResult.success ? 'summary-ok' : 'summary-fail'">
        <el-icon size="16"><component :is="depsResult.success ? 'CircleCheck' : 'CircleClose'" /></el-icon>
        <span>{{ depsResult.summary }}</span>
      </div>

      <!-- 依赖列表 -->
      <el-table :data="depsItems" size="small" border style="width:100%;margin-top:10px">
        <el-table-column prop="name" label="依赖" width="90" />
        <el-table-column label="状态" width="130">
          <template #default="{ row }">
            <span v-if="row.status === 'pending'" class="deps-status-pending">— 待检查</span>
            <span v-else-if="row.status === 'checking'" class="deps-status-checking">
              <el-icon class="is-loading" size="12"><Loading /></el-icon>&nbsp;检查中…
            </span>
            <span v-else-if="row.status === 'installing'" class="deps-status-checking">
              <el-icon class="is-loading" size="12"><Loading /></el-icon>
              &nbsp;安装中{{ row.installLabel ? '·' + row.installLabel : '…' }}
            </span>
            <el-tag v-else-if="row.status === 'already_installed'" type="info" size="small" effect="light">已安装</el-tag>
            <el-tag v-else-if="row.status === 'installed'" type="success" size="small" effect="light">安装成功</el-tag>
            <el-tag v-else-if="row.status === 'failed'" type="danger" size="small" effect="light">安装失败</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="详情 / 报错">
          <template #default="{ row }">
            <!-- 已安装：简单一行版本号 -->
            <span v-if="row.status === 'already_installed' || row.status === 'installed'"
                  class="deps-detail">{{ row.detail || row.message }}</span>
            <!-- 失败：展开完整报错 -->
            <div v-else-if="row.status === 'failed'" class="deps-error-block">
              <div class="deps-error-title">{{ row.message }}</div>
              <pre v-if="row.detail" class="deps-error-pre">{{ row.detail }}</pre>
            </div>
            <!-- 其他状态 -->
            <span v-else class="deps-detail">{{ row.message || '' }}</span>
          </template>
        </el-table-column>
      </el-table>

      <template #footer>
        <el-button @click="depsDialogVisible = false" :disabled="depsChecking">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '@/api'
import MachineDialog from '@/components/MachineDialog.vue'
import ImportDialog from '@/components/ImportDialog.vue'

const machines = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(10)
const loading = ref(false)
const searchText = ref('')
const statusFilter = ref('')
const batchRefreshing = ref(false)
const refreshingIds = ref(new Set())
const exporting = ref(false)
const sortBy = ref('')
const sortOrder = ref('desc')

const dialogVisible = ref(false)
const dialogMode = ref('create')
const editingMachine = ref(null)

const importDialogVisible = ref(false)

const onlineCount = ref(0)
const offlineCount = ref(0)
const failedCount = ref(0)

// 依赖检查部署
const _DEP_NAMES = ['python3', 'pip3', 'pytest', 'numpy', 'docker', 'uv']
const checkingDepsIds = ref(new Set())
const depsDialogVisible = ref(false)
const depsDialogMachine = ref('')
const depsChecking = ref(false)
const depsProgressMsg = ref('')
const depsResult = ref({ success: false, summary: '' })
const depsItems = ref([])
const depsOsLabel = ref('')
const depsOsKindLabel = ref('')

const OS_KIND_LABELS = {
  debian: 'Debian/Ubuntu 系',
  rhel: 'RHEL/CentOS 系',
  alpine: 'Alpine',
  windows: 'Windows',
  unknown: '通用 Linux',
}

async function exportMachines() {
  exporting.value = true
  try {
    const token = localStorage.getItem('token')
    const res = await fetch('/api/v1/machines/export', {
      headers: { Authorization: `Bearer ${token}` },
    })
    if (!res.ok) throw new Error('导出失败')
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    const cd = res.headers.get('content-disposition') || ''
    const match = cd.match(/filename=(.+)/)
    a.download = match ? match[1] : `machines_${Date.now()}.csv`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.error('导出失败：' + e.message)
  } finally {
    exporting.value = false
  }
}

function handleSortChange({ prop, order }) {
  sortBy.value = prop || ''
  // element-plus: 'ascending'/'descending'/null
  sortOrder.value = order === 'ascending' ? 'asc' : 'desc'
  currentPage.value = 1
  fetchMachines()
}

async function fetchMachines() {
  loading.value = true
  try {
    const params = { page: currentPage.value, page_size: pageSize.value }
    if (searchText.value) params.search = searchText.value
    if (statusFilter.value) params.status = statusFilter.value
    if (sortBy.value) { params.sort_by = sortBy.value; params.sort_order = sortOrder.value }
    const res = await api.get('/machines', { params })
    machines.value = res.data.items
    total.value = res.data.total
    onlineCount.value = res.data.online_count ?? 0
    offlineCount.value = res.data.offline_count ?? 0
    failedCount.value = res.data.failed_count ?? 0
  } finally {
    loading.value = false
  }
}

async function refreshMachine(row) {
  refreshingIds.value = new Set([...refreshingIds.value, row.id])
  try {
    const res = await api.post(`/machines/${row.id}/refresh`)
    if (res.data.success) {
      ElMessage.success('采集成功')
      Object.assign(row, res.data.data)
    } else {
      ElMessage.warning(res.data.message || '采集失败')
      if (res.data.data) Object.assign(row, res.data.data)
    }
  } finally {
    const s = new Set(refreshingIds.value)
    s.delete(row.id)
    refreshingIds.value = s
  }
}

async function batchRefresh() {
  batchRefreshing.value = true
  try {
    const res = await api.post('/machines/batch-refresh')
    ElMessage.success(res.data.message || '批量刷新已触发')
    setTimeout(() => fetchMachines(), 5000)
  } finally {
    batchRefreshing.value = false
  }
}

async function checkDeps(row) {
  checkingDepsIds.value = new Set([...checkingDepsIds.value, row.id])
  depsDialogMachine.value = `${row.name}（${row.ip}）`
  depsChecking.value = true
  depsProgressMsg.value = '正在连接机器…'
  depsResult.value = { success: false, summary: '' }
  depsOsLabel.value = ''
  depsOsKindLabel.value = ''
  depsItems.value = _DEP_NAMES.map(n => ({ name: n, status: 'pending', message: '', detail: '', installLabel: '' }))
  depsDialogVisible.value = true

  const token = localStorage.getItem('token')
  try {
    const response = await fetch(`/api/v1/machines/${row.id}/check-deps-stream`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({}))
      throw new Error(err.detail || `HTTP ${response.status}`)
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const lines = buf.split('\n')
      buf = lines.pop()
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        let evt
        try { evt = JSON.parse(line.slice(6)) } catch { continue }

        if (evt.type === 'os_detecting') {
          depsProgressMsg.value = '正在识别操作系统…'
        } else if (evt.type === 'os_detected') {
          depsOsLabel.value = evt.os_label || ''
          depsOsKindLabel.value = OS_KIND_LABELS[evt.os_kind] || evt.os_kind || ''
          depsProgressMsg.value = `已识别：${evt.os_label}，开始检查依赖…`
        } else if (evt.type === 'checking') {
          depsProgressMsg.value = `检查 ${evt.name}…`
          const idx = depsItems.value.findIndex(i => i.name === evt.name)
          if (idx >= 0) depsItems.value[idx] = { ...depsItems.value[idx], status: 'checking', installLabel: '' }
        } else if (evt.type === 'installing') {
          depsProgressMsg.value = `安装 ${evt.name}${evt.label ? '（' + evt.label + '）' : ''}…`
          const idx = depsItems.value.findIndex(i => i.name === evt.name)
          if (idx >= 0) depsItems.value[idx] = { ...depsItems.value[idx], status: 'installing', installLabel: evt.label || '' }
        } else if (evt.type === 'item') {
          const idx = depsItems.value.findIndex(i => i.name === evt.name)
          if (idx >= 0) {
            depsItems.value[idx] = {
              name: evt.name,
              status: evt.status,
              message: evt.message || '',
              detail: evt.detail || '',
              installLabel: '',
            }
          }
        } else if (evt.type === 'done') {
          depsResult.value = { success: evt.success, summary: evt.summary }
          if (evt.success) ElMessage.success('依赖检查部署完成')
          else ElMessage.warning('部分依赖安装失败，请查看详情')
        } else if (evt.type === 'error') {
          depsResult.value = { success: false, summary: evt.message }
          ElMessage.error('依赖检查失败：' + evt.message)
        }
      }
    }
  } catch (e) {
    const msg = e.message || '请求失败'
    depsResult.value = { success: false, summary: msg }
    ElMessage.error('依赖检查失败：' + msg)
  } finally {
    depsChecking.value = false
    const ids = new Set(checkingDepsIds.value)
    ids.delete(row.id)
    checkingDepsIds.value = ids
  }
}

async function deleteMachine(row) {
  await ElMessageBox.confirm(
    `确认删除机器 "${row.name}"（${row.ip}）？此操作不可恢复。`,
    '删除确认',
    { type: 'warning', confirmButtonText: '确认删除', confirmButtonClass: 'el-button--danger' }
  )
  await api.delete(`/machines/${row.id}`)
  ElMessage.success('删除成功')
  fetchMachines()
}

function openImportDialog() {
  importDialogVisible.value = true
}

function openCreateDialog() {
  dialogMode.value = 'create'
  editingMachine.value = null
  dialogVisible.value = true
}

function openEditDialog(row) {
  dialogMode.value = 'edit'
  editingMachine.value = { ...row }
  dialogVisible.value = true
}

function onDialogSuccess() { fetchMachines() }

// ── 工具函数 ──
function statusClass(s) {
  return { online: 'green', offline: 'red', collecting_failed: 'orange', unknown: 'gray' }[s] || 'gray'
}
function statusTagType(s) {
  return { online: 'success', offline: 'danger', collecting_failed: 'warning', unknown: 'info' }[s] || 'info'
}
function statusLabel(s) {
  return { online: '在线', offline: '离线', collecting_failed: '采集失败', unknown: '未知' }[s] || s
}
function tempClass(t) {
  if (t >= 85) return 'temp-critical'
  if (t >= 70) return 'temp-high'
  return 'temp-normal'
}
function rowClassName({ row }) {
  if (row.status === 'offline') return 'row-offline'
  if (row.status === 'collecting_failed') return 'row-failed'
  return ''
}
function formatTime(t) {
  if (!t) return '-'
  const d = new Date(t + (t.endsWith('Z') ? '' : 'Z'))
  return d.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
}
function progressColor(pct) {
  if (pct >= 90) return '#f56c6c'
  if (pct >= 70) return '#e6a23c'
  return '#4f8ef7'
}
function headerCellStyle() {
  return {
    background: '#f8fafc',
    color: '#475569',
    fontWeight: '600',
    fontSize: '12px',
    padding: '9px 10px',
    borderBottom: '1px solid #e2e8f0',
  }
}

onMounted(fetchMachines)
</script>

<style scoped>
.machines-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* ── 页面标题栏 ── */
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-radius: 12px;
  padding: 16px 20px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.06);
  border: 1px solid #e8edf3;
}

.page-title-wrap {
  display: flex;
  align-items: center;
  gap: 14px;
}

.page-icon {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: linear-gradient(135deg, #4f8ef7, #7c3aed);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  box-shadow: 0 4px 12px rgba(79, 142, 247, 0.35);
}

.page-title {
  font-size: 17px;
  font-weight: 700;
  color: #1e293b;
  margin: 0;
  line-height: 1.3;
}

.page-sub {
  font-size: 12px;
  color: #94a3b8;
  margin: 2px 0 0;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.btn-add {
  background: linear-gradient(135deg, #4f8ef7, #7c3aed) !important;
  border: none !important;
  border-radius: 8px !important;
  font-weight: 600;
  padding: 0 16px;
  height: 36px;
  box-shadow: 0 3px 10px rgba(79, 142, 247, 0.4);
  transition: all 0.2s;
}
.btn-add:hover {
  box-shadow: 0 4px 14px rgba(79, 142, 247, 0.55);
  transform: translateY(-1px);
}

.btn-refresh-all {
  border-radius: 8px !important;
  height: 36px;
  font-weight: 500;
  color: #475569;
  border-color: #e2e8f0 !important;
}
.btn-refresh-all:hover {
  border-color: #4f8ef7 !important;
  color: #4f8ef7 !important;
}

.btn-export {
  border-radius: 8px !important;
  height: 36px;
  font-weight: 500;
  color: #475569;
  border-color: #e2e8f0 !important;
}
.btn-export:hover {
  border-color: #10b981 !important;
  color: #10b981 !important;
}

.btn-import {
  border-radius: 8px !important;
  height: 36px;
  font-weight: 500;
  color: #475569;
  border-color: #e2e8f0 !important;
}
.btn-import:hover {
  border-color: #4f8ef7 !important;
  color: #4f8ef7 !important;
}

/* ── 筛选栏 ── */
.filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  background: #fff;
  border-radius: 10px;
  padding: 12px 16px;
  box-shadow: 0 1px 4px rgba(0,0,0,0.05);
  border: 1px solid #e8edf3;
}

.search-input {
  width: 290px;
}
.search-input :deep(.el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 !important;
}
.search-input :deep(.el-input__wrapper:hover),
.search-input :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #4f8ef7 !important;
}

.status-select {
  width: 130px;
}
.status-select :deep(.el-select__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 !important;
}

.btn-search {
  border-radius: 8px !important;
  background: #f8fafc;
  border-color: #e2e8f0 !important;
  color: #475569;
  height: 32px;
}
.btn-search:hover {
  background: #eff6ff;
  border-color: #4f8ef7 !important;
  color: #4f8ef7;
}

.opt-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-right: 6px;
  vertical-align: middle;
}
.opt-dot.online { background: #22c55e; }
.opt-dot.offline { background: #ef4444; }
.opt-dot.failed { background: #f59e0b; }

.stat-badges {
  margin-left: 4px;
  display: flex;
  gap: 8px;
}

.badge {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 600;
  padding: 3px 10px;
  border-radius: 20px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  color: #64748b;
}

.dot-s {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;
}
.dot-s.green { background: #22c55e; box-shadow: 0 0 4px #22c55e88; }
.dot-s.red { background: #ef4444; box-shadow: 0 0 4px #ef444488; }
.dot-s.orange { background: #f59e0b; }

/* ── 表格卡片 ── */
.table-card {
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 1px 6px rgba(0,0,0,0.06);
  border: 1px solid #e8edf3;
  overflow: hidden;
}

:deep(.el-table) {
  border-radius: 0;
  border: none;
}

:deep(.el-table__header-wrapper) {
  border-bottom: 2px solid #e2e8f0;
}

:deep(.el-table--striped .el-table__body tr.el-table__row--striped td) {
  background: #fafbfd;
}

:deep(.el-table__body tr:hover > td) {
  background: #eff6ff !important;
}

/* 状态 tag */
.status-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border-radius: 20px;
  font-size: 12px;
  font-weight: 500;
  padding: 2px 10px;
}

.status-dot-sm {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}
.status-dot-sm.green { background: #22c55e; box-shadow: 0 0 4px #22c55e88; animation: pulse 2s infinite; }
.status-dot-sm.red { background: #ef4444; }
.status-dot-sm.orange { background: #f59e0b; }
.status-dot-sm.gray { background: #94a3b8; }

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

/* 密码 */
.password-mask {
  color: #94a3b8;
  letter-spacing: 3px;
  font-size: 14px;
}

/* 版本标签 */
.version-tag {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
  letter-spacing: 0.3px;
}
.version-tag.sdk {
  background: rgba(79, 142, 247, 0.1);
  color: #3b82f6;
  border: 1px solid rgba(79, 142, 247, 0.2);
}
.version-tag.daodao {
  background: rgba(16, 185, 129, 0.1);
  color: #059669;
  border: 1px solid rgba(16, 185, 129, 0.2);
}
.version-tag.firmware {
  background: rgba(245, 158, 11, 0.1);
  color: #d97706;
  border: 1px solid rgba(245, 158, 11, 0.2);
}
.version-tag.lanyue {
  background: rgba(139, 92, 246, 0.1);
  color: #7c3aed;
  border: 1px solid rgba(139, 92, 246, 0.2);
}

.empty-val { color: #cbd5e1; font-size: 12px; }
.num-val { font-weight: 600; color: #374151; }
.mem-text { color: #374151; font-size: 12px; }
.time-val { color: #64748b; font-size: 11px; }
.arch-tag { font-size: 11px; font-weight: 500; letter-spacing: 0.3px; }

/* 使用率 */
.usage-cell {
  display: flex;
  align-items: center;
  gap: 5px;
}
.usage-pct {
  font-size: 11px;
  font-weight: 600;
  color: #374151;
  min-width: 36px;
}

/* 温度 */
.temp-val {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  font-weight: 600;
}
.temp-normal { color: #10b981; }
.temp-high { color: #f59e0b; }
.temp-critical { color: #ef4444; }

/* 行状态 */
:deep(.row-offline) td { background-color: #fff5f5 !important; }
:deep(.row-failed) td { background-color: #fffbf0 !important; }

/* ── 精美操作按钮 ── */
.action-btns {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
}

.icon-btn {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
  padding: 0;
  outline: none;
}

.icon-btn svg {
  width: 14px;
  height: 14px;
}

.edit-btn {
  background: rgba(59, 130, 246, 0.1);
  color: #3b82f6;
}
.edit-btn:hover {
  background: #3b82f6;
  color: #fff;
  box-shadow: 0 3px 8px rgba(59, 130, 246, 0.4);
  transform: translateY(-1px);
}

.refresh-btn {
  background: rgba(16, 185, 129, 0.1);
  color: #10b981;
}
.refresh-btn:hover {
  background: #10b981;
  color: #fff;
  box-shadow: 0 3px 8px rgba(16, 185, 129, 0.4);
  transform: translateY(-1px);
}
.refresh-btn.spinning svg {
  animation: spin 0.8s linear infinite;
}
.refresh-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
  transform: none !important;
}

.warn-btn {
  background: rgba(245, 158, 11, 0.1);
  color: #f59e0b;
}
.warn-btn:hover {
  background: #f59e0b;
  color: #fff;
  box-shadow: 0 3px 8px rgba(245, 158, 11, 0.4);
  transform: translateY(-1px);
}

.delete-btn {
  background: rgba(239, 68, 68, 0.1);
  color: #ef4444;
}
.delete-btn:hover {
  background: #ef4444;
  color: #fff;
  box-shadow: 0 3px 8px rgba(239, 68, 68, 0.4);
  transform: translateY(-1px);
}

/* 依赖检查部署按钮 */
.deps-btn {
  background: rgba(139, 92, 246, 0.1);
  color: #8b5cf6;
}
.deps-btn:hover {
  background: #8b5cf6;
  color: #fff;
  box-shadow: 0 3px 8px rgba(139, 92, 246, 0.4);
  transform: translateY(-1px);
}
.deps-btn.spinning svg {
  animation: spin 1s linear infinite;
}
.deps-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
  transform: none !important;
}

/* 依赖检查弹窗 */
.deps-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  margin-bottom: 2px;
}
.summary-running {
  background: #f0f4ff;
  color: #4f46e5;
  border: 1px solid #c7d2fe;
}
.summary-ok {
  background: #f0fdf4;
  color: #16a34a;
  border: 1px solid #bbf7d0;
}
.summary-fail {
  background: #fff7ed;
  color: #ea580c;
  border: 1px solid #fed7aa;
}
.deps-status-pending {
  color: #94a3b8;
  font-size: 13px;
}
.deps-status-checking {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #6366f1;
  font-size: 13px;
}
.deps-detail {
  font-size: 11px;
  color: #94a3b8;
  font-family: monospace;
}
.deps-os-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #64748b;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 6px 12px;
  margin-bottom: 8px;
}
.deps-error-block {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.deps-error-title {
  font-size: 12px;
  color: #dc2626;
  font-weight: 500;
}
.deps-error-pre {
  margin: 0;
  padding: 6px 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 4px;
  font-size: 11px;
  color: #7f1d1d;
  font-family: monospace;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 120px;
  overflow-y: auto;
  line-height: 1.5;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* ── 分页 ── */
.pagination {
  padding: 14px 16px;
  display: flex;
  justify-content: flex-end;
  border-top: 1px solid #f1f5f9;
}

:deep(.el-pagination .el-pager li.is-active) {
  background: linear-gradient(135deg, #4f8ef7, #7c3aed);
  border-radius: 6px;
  color: #fff;
}
</style>
