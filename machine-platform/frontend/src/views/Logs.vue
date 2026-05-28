<template>
  <div class="logs-page">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span class="title">操作日志</span>
          <div class="header-actions">
            <!-- 选中提示 -->
            <span v-if="selectedIds.length" class="selected-tip">
              已选 {{ selectedIds.length }} 条
            </span>

            <!-- 导出 -->
            <el-button size="small" type="primary" plain @click="exportCSV">
              <el-icon><Download /></el-icon>
              {{ selectedIds.length ? `导出已选(${selectedIds.length})` : '导出全部' }}
            </el-button>

            <!-- 批量删除 -->
            <el-button
              size="small" type="danger" plain
              :disabled="!selectedIds.length"
              @click="batchDelete"
            >
              <el-icon><Delete /></el-icon>
              删除已选({{ selectedIds.length }})
            </el-button>

            <!-- 清空全部 -->
            <el-popconfirm
              title="确定清空全部操作日志？此操作不可恢复！"
              confirm-button-text="清空"
              cancel-button-text="取消"
              confirm-button-type="danger"
              @confirm="deleteAll"
            >
              <template #reference>
                <el-button size="small" type="danger">
                  <el-icon><Delete /></el-icon>清空全部
                </el-button>
              </template>
            </el-popconfirm>

            <el-divider direction="vertical" />

            <el-button size="small" @click="fetchLogs">
              <el-icon><Refresh /></el-icon>刷新
            </el-button>
          </div>
        </div>
      </template>

      <el-table
        v-loading="loading"
        :data="logs"
        border stripe size="small"
        @selection-change="onSelectionChange"
        ref="tableRef"
      >
        <el-table-column type="selection" width="42" align="center" />
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="operator" label="操作人" width="100" />
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-tag :type="actionType(row.action)" size="small">{{ actionLabel(row.action) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="target_ip" label="操作对象" width="140" />
        <el-table-column prop="target_name" label="目标名称" width="150" show-overflow-tooltip />
        <el-table-column prop="detail" label="详情" show-overflow-tooltip />
        <el-table-column label="操作时间" width="170">
          <template #default="{ row }">
            {{ formatTime(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="64" align="center">
          <template #default="{ row }">
            <el-popconfirm
              title="确定删除该条日志？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              confirm-button-type="danger"
              @confirm="deleteSingle(row)"
            >
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @change="fetchLogs"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Delete, Download } from '@element-plus/icons-vue'
import api from '@/api'

const logs = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const selectedIds = ref([])
const tableRef = ref(null)

async function fetchLogs() {
  loading.value = true
  selectedIds.value = []
  try {
    const res = await api.get('/logs', { params: { page: currentPage.value, page_size: pageSize.value } })
    logs.value = res.data.items
    total.value = res.data.total
  } finally {
    loading.value = false
  }
}

function onSelectionChange(rows) {
  selectedIds.value = rows.map(r => r.id)
}

// ── 单条删除 ──────────────────────────────────────────────────────────────────
async function deleteSingle(row) {
  await api.delete('/logs/batch', { data: { ids: [row.id] } })
  ElMessage.success('已删除')
  fetchLogs()
}

// ── 批量删除 ──────────────────────────────────────────────────────────────────
async function batchDelete() {
  if (!selectedIds.value.length) return
  await ElMessageBox.confirm(
    `确定删除选中的 ${selectedIds.value.length} 条日志？`,
    '批量删除',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' }
  )
  await api.delete('/logs/batch', { data: { ids: selectedIds.value } })
  ElMessage.success(`已删除 ${selectedIds.value.length} 条`)
  fetchLogs()
}

// ── 清空全部 ──────────────────────────────────────────────────────────────────
async function deleteAll() {
  await api.delete('/logs/all')
  ElMessage.success('日志已清空')
  currentPage.value = 1
  fetchLogs()
}

// ── 导出 CSV ──────────────────────────────────────────────────────────────────
async function exportCSV() {
  const params = selectedIds.value.length ? { ids: selectedIds.value.join(',') } : {}
  const res = await api.get('/logs/export', { params, responseType: 'blob' })
  const url = URL.createObjectURL(new Blob([res.data], { type: 'text/csv;charset=utf-8;' }))
  const a = document.createElement('a')
  a.href = url
  const now = new Date().toISOString().slice(0, 19).replace(/[T:]/g, '-')
  a.download = `audit_log_${now}.csv`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('导出成功')
}

// ── 辅助 ─────────────────────────────────────────────────────────────────────
function actionLabel(a) {
  const map = {
    create: '新增机器', update: '修改机器', delete: '删除机器',
    refresh: '刷新采集', restore: '恢复机器',
    check_deps: '依赖检查部署',
    cert_create: '新建认证', cert_cancel: '取消认证', cert_delete: '删除认证',
    cert_retry: '重新认证', cert_clone: '复制认证',
    testcase_create: '新建测例', testcase_update: '修改测例',
    testcase_delete: '删除测例', testcase_rename: '重命名测例',
    testsuite_create: '新建测试套', testsuite_update: '修改测试套',
    testsuite_delete: '删除测试套', testsuite_clone_cases: '复制测例到套件',
  }
  return map[a] || a
}

function actionType(a) {
  const map = {
    create: 'success', update: 'primary', delete: 'danger',
    refresh: '', restore: 'warning',
    check_deps: 'warning',
    cert_create: 'success', cert_cancel: 'warning', cert_delete: 'danger',
    cert_retry: 'primary', cert_clone: '',
    testcase_create: 'success', testcase_update: 'primary',
    testcase_delete: 'danger', testcase_rename: 'warning',
    testsuite_create: 'success', testsuite_update: 'primary',
    testsuite_delete: 'danger', testsuite_clone_cases: '',
  }
  return map[a] ?? 'info'
}

function formatTime(t) {
  if (!t) return '-'
  const d = new Date(t + (t.endsWith('Z') ? '' : 'Z'))
  return d.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
}

onMounted(fetchLogs)
</script>

<style scoped>
.logs-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.title {
  font-size: 16px;
  font-weight: 600;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.selected-tip {
  font-size: 12px;
  color: #1677ff;
  background: #e6f4ff;
  border: 1px solid #91caff;
  border-radius: 4px;
  padding: 2px 8px;
}

.pagination {
  padding: 16px 0 0;
  display: flex;
  justify-content: flex-end;
}
</style>
