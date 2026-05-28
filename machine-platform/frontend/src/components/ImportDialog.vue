<template>
  <el-dialog
    title="Excel 批量导入机器"
    :model-value="visible"
    width="980px"
    :close-on-click-modal="false"
    class="import-dialog"
    @update:model-value="$emit('update:visible', $event)"
    @closed="onClosed"
  >
    <!-- Step 1: 上传区域 -->
    <div v-if="step === 1" class="step-upload">
      <!-- 提示说明 -->
      <div class="tips-box">
        <el-icon><InfoFilled /></el-icon>
        <div>
          <div>请先下载 Excel 模板，按格式填写后上传。支持 <b>.xlsx</b> / <b>.xls</b> 格式。</div>
          <div class="tips-sub">必填字段：机器名称、IP地址、使用人、用途、用户名、密码</div>
        </div>
      </div>

      <!-- 下载模板按钮 -->
      <div class="template-row">
        <el-button class="btn-template" @click="downloadTemplate">
          <el-icon><Download /></el-icon>
          下载 Excel 模板
        </el-button>
        <span class="template-hint">模板包含字段说明和示例数据，请勿修改列标题</span>
      </div>

      <!-- 列字段说明 -->
      <div class="field-desc">
        <div class="field-desc-title">模板字段说明</div>
        <div class="field-list">
          <div v-for="f in FIELDS" :key="f.key" class="field-item">
            <span class="field-name">{{ f.label }}</span>
            <span class="field-example">示例：{{ f.example }}</span>
          </div>
        </div>
      </div>

      <!-- 拖拽上传区域 -->
      <div
        class="upload-area"
        :class="{ 'drag-over': isDragOver }"
        @dragover.prevent="isDragOver = true"
        @dragleave.prevent="isDragOver = false"
        @drop.prevent="onFileDrop"
        @click="triggerFileInput"
      >
        <input
          ref="fileInputRef"
          type="file"
          accept=".xlsx,.xls"
          style="display:none"
          @change="onFileChange"
        />
        <el-icon class="upload-icon"><UploadFilled /></el-icon>
        <div class="upload-text">点击或将 Excel 文件拖拽到此处</div>
        <div class="upload-hint">支持 .xlsx / .xls 格式，文件大小不超过 10MB</div>
      </div>
    </div>

    <!-- Step 2: 预览 & 确认 -->
    <div v-else-if="step === 2" class="step-preview">
      <div class="preview-header">
        <div class="preview-info">
          <el-icon color="#10b981"><CircleCheck /></el-icon>
          文件解析成功，共 <b>{{ previewRows.length }}</b> 条记录
          <span v-if="parseErrors.length" class="parse-warn">
            （<b>{{ parseErrors.length }}</b> 行数据有误，已标红）
          </span>
        </div>
        <el-button text class="btn-reupload" @click="step = 1">
          <el-icon><RefreshLeft /></el-icon>
          重新上传
        </el-button>
      </div>

      <!-- 数据预览表格 -->
      <el-table
        :data="previewRows"
        border
        class="preview-table"
        max-height="380"
        :row-class-name="rowClassName"
        :header-cell-style="headerStyle"
        :cell-style="{ padding: '6px 8px', fontSize: '12px' }"
      >
        <el-table-column type="index" label="#" width="46" align="center" />
        <el-table-column prop="name" label="机器名称" min-width="130">
          <template #default="{ row }">
            <span :class="{ 'cell-err': !row.name }">{{ row.name || '⚠ 必填' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="ip" label="IP地址" min-width="140">
          <template #default="{ row }">
            <span :class="{ 'cell-err': !row.ip || !isValidIP(row.ip) }">
              {{ row.ip || '⚠ 必填' }}
              <span v-if="row.ip && !isValidIP(row.ip)" class="cell-err"> ⚠ 格式错误</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="user" label="使用人" min-width="100">
          <template #default="{ row }">
            <span :class="{ 'cell-err': !row.user }">{{ row.user || '⚠ 必填' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="purpose" label="用途" min-width="110">
          <template #default="{ row }">
            <span :class="{ 'cell-err': !row.purpose }">{{ row.purpose || '⚠ 必填' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="username" label="用户名" min-width="100">
          <template #default="{ row }">
            <span :class="{ 'cell-err': !row.username }">{{ row.username || '⚠ 必填' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="password" label="密码" min-width="100">
          <template #default="{ row }">
            <span :class="{ 'cell-err': !row.password }">{{ row.password ? '•••' : '⚠ 必填' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="校验" width="90" align="center">
          <template #default="{ row }">
            <span v-if="isRowValid(row)" class="badge-ok">
              <el-icon><CircleCheck /></el-icon> 正常
            </span>
            <span v-else class="badge-err">
              <el-icon><CircleClose /></el-icon> 有误
            </span>
          </template>
        </el-table-column>
        <!-- 导入状态列（导入时显示） -->
        <el-table-column v-if="importing || imported" label="导入状态" min-width="180">
          <template #default="{ row }">
            <span v-if="row._status === 'pending'" class="status-badge pending">待导入</span>
            <span v-else-if="row._status === 'loading'" class="status-badge loading">
              <el-icon class="rotating"><Loading /></el-icon> 导入中
            </span>
            <span v-else-if="row._status === 'success'" class="status-badge success">
              <el-icon><CircleCheck /></el-icon> 成功
            </span>
            <div v-else-if="row._status === 'error'" class="status-error-wrap">
              <span class="status-badge error">
                <el-icon><CircleClose /></el-icon> 失败
              </span>
              <div class="error-detail">{{ row._errMsg }}</div>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <!-- 错误数量提醒 -->
      <div v-if="parseErrors.length" class="error-summary">
        <el-icon color="#f59e0b"><Warning /></el-icon>
        以下行存在数据问题（行号基于 Excel 中数据行）：
        <span v-for="(e, i) in parseErrors" :key="i" class="err-tag">第{{ e.row }}行: {{ e.msg }}</span>
      </div>

      <!-- 导入完成汇总 -->
      <div v-if="imported" class="import-summary" :class="{ 'has-fail': failCount > 0 }">
        <div class="summary-line">
          <el-icon :color="failCount === 0 ? '#10b981' : '#f59e0b'">
            <component :is="failCount === 0 ? CircleCheck : Warning" />
          </el-icon>
          导入完成：成功 <b class="cnt-ok">{{ successCount }}</b> 条
          <template v-if="failCount">，失败 <b class="cnt-fail">{{ failCount }}</b> 条</template>
        </div>
        <!-- 失败明细列表 -->
        <div v-if="failCount" class="fail-detail-list">
          <div class="fail-detail-title">失败原因明细：</div>
          <div
            v-for="(row, idx) in failedRows"
            :key="idx"
            class="fail-detail-item"
          >
            <span class="fail-row-label">第 {{ previewRows.indexOf(row) + 1 }} 行 ({{ row.name || row.ip }})</span>
            <span class="fail-row-msg">{{ row._errMsg }}</span>
          </div>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="dialog-footer">
        <el-button @click="$emit('update:visible', false)" plain :disabled="importing">取消</el-button>
        <el-button
          v-if="step === 2 && !imported"
          type="primary"
          class="import-btn"
          :loading="importing"
          :disabled="validRows.length === 0"
          @click="startImport"
        >
          <el-icon><Upload /></el-icon>
          {{ importing ? `导入中 (${doneCount}/${validRows.length})...` : `确认导入 (${validRows.length} 条)` }}
        </el-button>
        <el-button
          v-if="step === 2 && imported && failCount > 0"
          type="warning"
          plain
          @click="step = 1"
        >
          重新上传
        </el-button>
        <el-button
          v-if="step === 2 && imported && failCount === 0"
          type="primary"
          @click="$emit('update:visible', false)"
        >
          完成
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { CircleCheck, Warning } from '@element-plus/icons-vue'
import * as XLSX from 'xlsx'
import api from '@/api'

const props = defineProps({ visible: Boolean })
const emit = defineEmits(['update:visible', 'success'])

// ── 字段定义 ──
const FIELDS = [
  { key: 'name',     label: '机器名称', col: 'A', example: 'npu-server-01' },
  { key: 'ip',       label: 'IP地址',   col: 'B', example: '192.168.1.100' },
  { key: 'user',     label: '使用人',   col: 'C', example: '张三' },
  { key: 'purpose',  label: '用途',     col: 'D', example: 'AI训练' },
  { key: 'username', label: '用户名',   col: 'E', example: 'root' },
  { key: 'password', label: '密码',     col: 'F', example: 'Passw0rd!' },
]

// ── 状态 ──
const step = ref(1)            // 1=上传 2=预览
const isDragOver = ref(false)
const fileInputRef = ref(null)
const previewRows = ref([])
const parseErrors = ref([])
const importing = ref(false)
const imported = ref(false)

const IP_RE = /^(\d{1,3}\.){3}\d{1,3}$/
const isValidIP = ip => IP_RE.test((ip || '').trim())
const isRowValid = row =>
  row.name && row.ip && isValidIP(row.ip) && row.user && row.purpose && row.username && row.password

const validRows    = computed(() => previewRows.value.filter(r => isRowValid(r) && r._status !== 'success'))
const successCount = computed(() => previewRows.value.filter(r => r._status === 'success').length)
const failCount    = computed(() => previewRows.value.filter(r => r._status === 'error').length)
const doneCount    = computed(() => previewRows.value.filter(r => r._status === 'success' || r._status === 'error').length)
const failedRows   = computed(() => previewRows.value.filter(r => r._status === 'error'))

// ── 下载模板 ──
function downloadTemplate() {
  const wb = XLSX.utils.book_new()
  // 表头行
  const headers = FIELDS.map(f => f.label)
  // 示例数据行
  const example = FIELDS.map(f => f.example)
  // 字段说明行
  const desc = ['机器唯一名称', '标准IPv4格式', '机器负责人姓名', '机器主要用途', 'SSH登录用户名', 'SSH登录密码']
  const ws = XLSX.utils.aoa_to_sheet([headers, example])

  // 设置列宽
  ws['!cols'] = [{ wch: 18 }, { wch: 18 }, { wch: 12 }, { wch: 16 }, { wch: 14 }, { wch: 16 }]

  XLSX.utils.book_append_sheet(wb, ws, '机器导入模板')
  XLSX.writeFile(wb, '机器导入模板.xlsx')
  ElMessage.success('模板已下载')
}

// ── 文件选择 ──
function triggerFileInput() {
  fileInputRef.value?.click()
}

function onFileChange(e) {
  const file = e.target.files?.[0]
  if (file) parseFile(file)
  e.target.value = ''
}

function onFileDrop(e) {
  isDragOver.value = false
  const file = e.dataTransfer.files?.[0]
  if (!file) return
  if (!/\.(xlsx|xls)$/i.test(file.name)) {
    ElMessage.error('请上传 .xlsx 或 .xls 格式的文件')
    return
  }
  parseFile(file)
}

// ── 解析 Excel ──
function parseFile(file) {
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.error('文件大小超过 10MB，请拆分后上传')
    return
  }

  const reader = new FileReader()
  reader.onload = (e) => {
    try {
      const data = new Uint8Array(e.target.result)
      const wb = XLSX.read(data, { type: 'array' })
      const ws = wb.Sheets[wb.SheetNames[0]]
      const rawRows = XLSX.utils.sheet_to_json(ws, { header: 1, defval: '' })

      if (rawRows.length < 2) {
        ElMessage.error('文件内容为空或只有表头，请填写数据后重新上传')
        return
      }

      // 取第一行作为表头，映射列索引
      const headerRow = rawRows[0].map(h => String(h).trim())
      const colMap = {}
      const labelToKey = {}
      FIELDS.forEach(f => { labelToKey[f.label] = f.key })
      headerRow.forEach((h, i) => {
        const key = labelToKey[h]
        if (key) colMap[key] = i
      })

      // 检查关键列是否存在
      const missing = FIELDS.filter(f => colMap[f.key] === undefined).map(f => f.label)
      if (missing.length > 0) {
        ElMessage.error(`模板列标题缺失：${missing.join('、')}，请使用官方模板`)
        return
      }

      const rows = []
      const errors = []
      for (let i = 1; i < rawRows.length; i++) {
        const r = rawRows[i]
        // 跳过全空行
        if (FIELDS.every(f => !String(r[colMap[f.key]] ?? '').trim())) continue

        const row = {}
        FIELDS.forEach(f => {
          row[f.key] = String(r[colMap[f.key]] ?? '').trim()
        })
        row._status = 'pending'
        row._errMsg = ''

        // 收集错误
        const errs = []
        if (!row.name) errs.push('机器名称必填')
        if (!row.ip) errs.push('IP地址必填')
        else if (!isValidIP(row.ip)) errs.push('IP格式错误')
        if (!row.user) errs.push('使用人必填')
        if (!row.purpose) errs.push('用途必填')
        if (!row.username) errs.push('用户名必填')
        if (!row.password) errs.push('密码必填')
        if (errs.length) errors.push({ row: i + 1, msg: errs.join('、') })

        rows.push(row)
      }

      if (rows.length === 0) {
        ElMessage.error('未读取到有效数据行，请检查文件内容')
        return
      }

      previewRows.value = rows
      parseErrors.value = errors
      importing.value = false
      imported.value = false
      step.value = 2

      ElMessage.success(`解析完成：共 ${rows.length} 条数据`)
    } catch (err) {
      ElMessage.error('文件解析失败，请确认文件格式正确：' + err.message)
    }
  }
  reader.readAsArrayBuffer(file)
}

// ── 导入 ──
async function startImport() {
  if (validRows.value.length === 0) {
    ElMessage.warning('没有可导入的有效数据')
    return
  }

  importing.value = true
  imported.value = false

  for (const row of previewRows.value) {
    if (!isRowValid(row)) continue
    if (row._status === 'success') continue

    row._status = 'loading'
    row._errMsg = ''
    try {
      await api.post('/machines', {
        name:     row.name,
        ip:       row.ip,
        user:     row.user,
        purpose:  row.purpose,
        username: row.username,
        password: row.password,
      })
      row._status = 'success'
    } catch (err) {
      row._status = 'error'
      row._errMsg = err.response?.data?.detail || '导入失败'
    }
  }

  importing.value = false
  imported.value = true

  const sc = successCount.value
  const fc = failCount.value

  if (fc === 0) {
    ElMessage.success(`全部 ${sc} 条记录导入成功`)
    emit('success')
    emit('update:visible', false)
  } else {
    ElMessage.warning(`导入完成：成功 ${sc} 条，失败 ${fc} 条`)
    if (sc > 0) emit('success')
  }
}

// ── 工具函数 ──
function rowClassName({ row }) {
  return isRowValid(row) ? '' : 'row-invalid'
}

function headerStyle() {
  return {
    background: '#f8fafc',
    color: '#475569',
    fontWeight: '600',
    fontSize: '12px',
    padding: '8px',
    borderBottom: '1px solid #e2e8f0',
  }
}

function onClosed() {
  step.value = 1
  previewRows.value = []
  parseErrors.value = []
  importing.value = false
  imported.value = false
  isDragOver.value = false
}
</script>

<style scoped>
:deep(.import-dialog .el-dialog) {
  border-radius: 14px;
  overflow: hidden;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.15);
}
:deep(.import-dialog .el-dialog__header) {
  background: linear-gradient(135deg, #0f172a, #1e293b);
  padding: 18px 24px;
  margin: 0;
}
:deep(.import-dialog .el-dialog__title) {
  color: #f1f5f9;
  font-size: 15px;
  font-weight: 700;
}
:deep(.import-dialog .el-dialog__headerbtn .el-dialog__close) { color: #94a3b8; }
:deep(.import-dialog .el-dialog__headerbtn:hover .el-dialog__close) { color: #f1f5f9; }
:deep(.import-dialog .el-dialog__body) { padding: 18px 24px 10px; }
:deep(.import-dialog .el-dialog__footer) {
  padding: 10px 24px 16px;
  border-top: 1px solid #f1f5f9;
}

/* ── Step 1 Upload ── */
.tips-box {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  padding: 12px 16px;
  font-size: 13px;
  color: #1e40af;
  margin-bottom: 16px;
}
.tips-box .el-icon { margin-top: 2px; flex-shrink: 0; }
.tips-sub { color: #3b82f6; margin-top: 3px; font-size: 12px; }

.template-row {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 16px;
}
.btn-template {
  border-radius: 8px !important;
  background: #f0fdf4 !important;
  border-color: #86efac !important;
  color: #15803d !important;
  font-weight: 600;
}
.btn-template:hover {
  background: #dcfce7 !important;
}
.template-hint {
  font-size: 12px;
  color: #94a3b8;
}

.field-desc {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 16px;
}
.field-desc-title {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  margin-bottom: 8px;
}
.field-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
}
.field-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.field-name {
  font-size: 12px;
  font-weight: 600;
  color: #334155;
}
.field-example {
  font-size: 11px;
  color: #94a3b8;
}

.upload-area {
  border: 2px dashed #cbd5e1;
  border-radius: 12px;
  padding: 48px 24px;
  text-align: center;
  cursor: pointer;
  transition: all 0.2s;
  background: #fafafa;
}
.upload-area:hover,
.upload-area.drag-over {
  border-color: #4f8ef7;
  background: #f0f7ff;
}
.upload-icon {
  font-size: 48px;
  color: #94a3b8;
  margin-bottom: 12px;
}
.upload-area:hover .upload-icon,
.upload-area.drag-over .upload-icon {
  color: #4f8ef7;
}
.upload-text {
  font-size: 15px;
  font-weight: 600;
  color: #334155;
  margin-bottom: 6px;
}
.upload-hint {
  font-size: 12px;
  color: #94a3b8;
}

/* ── Step 2 Preview ── */
.preview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.preview-info {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  color: #334155;
}
.parse-warn { color: #f59e0b; }
.btn-reupload {
  font-size: 13px;
  color: #64748b !important;
}

.preview-table { width: 100%; }
:deep(.preview-table .row-invalid) { background: #fff8f8 !important; }

.cell-err { color: #ef4444; font-weight: 500; }

.badge-ok {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  color: #10b981;
}
.badge-err {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  color: #ef4444;
}

.error-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding: 10px 14px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 8px;
  font-size: 12px;
  color: #78350f;
}
.err-tag {
  background: #fef3c7;
  border: 1px solid #fde68a;
  border-radius: 4px;
  padding: 2px 6px;
  color: #b45309;
}

.import-summary {
  margin-top: 10px;
  padding: 10px 14px;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  border-radius: 8px;
  font-size: 13px;
  color: #065f46;
}
.import-summary.has-fail {
  background: #fffbeb;
  border-color: #fde68a;
  color: #78350f;
}
.summary-line {
  display: flex;
  align-items: center;
  gap: 6px;
}
.cnt-ok   { color: #10b981; }
.cnt-fail { color: #ef4444; }

.fail-detail-list {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.fail-detail-title {
  font-size: 12px;
  font-weight: 600;
  color: #92400e;
  margin-bottom: 2px;
}
.fail-detail-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 5px 8px;
  background: #fff;
  border: 1px solid #fde68a;
  border-radius: 6px;
  font-size: 12px;
}
.fail-row-label {
  flex-shrink: 0;
  font-weight: 600;
  color: #b45309;
  min-width: 120px;
}
.fail-row-msg {
  color: #ef4444;
  word-break: break-all;
  line-height: 1.5;
}

/* 状态 badge */
.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 20px;
}
.status-badge.pending { color: #64748b; background: #f1f5f9; }
.status-badge.loading { color: #3b82f6; background: #eff6ff; }
.status-badge.success { color: #10b981; background: #ecfdf5; }
.status-badge.error   { color: #ef4444; background: #fff5f5; }

.status-error-wrap {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.error-detail {
  font-size: 11px;
  color: #ef4444;
  line-height: 1.4;
  word-break: break-all;
  padding: 2px 4px;
  background: #fff5f5;
  border-radius: 4px;
  border-left: 2px solid #ef4444;
}

@keyframes rotate {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
.rotating { animation: rotate 1s linear infinite; }

/* Footer */
.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.import-btn {
  background: linear-gradient(135deg, #4f8ef7, #7c3aed) !important;
  border: none !important;
  border-radius: 8px !important;
  font-weight: 600;
  padding: 0 20px;
  box-shadow: 0 3px 10px rgba(79, 142, 247, 0.4);
}
</style>
