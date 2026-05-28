<template>
  <el-dialog
    :title="mode === 'create' ? '新增机器' : '编辑机器'"
    :model-value="visible"
    width="680px"
    :close-on-click-modal="false"
    class="machine-dialog"
    @update:model-value="$emit('update:visible', $event)"
    @closed="onClosed"
  >
    <el-form
      ref="formRef"
      :model="form"
      :rules="rules"
      label-width="88px"
      size="default"
    >
      <!-- 基础信息 -->
      <div class="section-header">
        <div class="section-dot basic"></div>
        <span>基础信息</span>
      </div>
      <el-row :gutter="16">
        <el-col :span="12">
          <el-form-item label="机器名称" prop="name">
            <el-input v-model="form.name" placeholder="如：npu-server-01" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="机器IP" prop="ip">
            <el-input v-model="form.ip" placeholder="如：192.168.1.100" />
          </el-form-item>
        </el-col>
      </el-row>
      <el-row :gutter="16">
        <el-col :span="12">
          <el-form-item label="使用人" prop="user">
            <el-input v-model="form.user" placeholder="如：张三" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="用途" prop="purpose">
            <el-input v-model="form.purpose" placeholder="如：AI训练" />
          </el-form-item>
        </el-col>
      </el-row>

      <!-- SSH凭证 -->
      <div class="section-header">
        <div class="section-dot ssh"></div>
        <span>SSH 凭证</span>
      </div>
      <el-row :gutter="16">
        <el-col :span="12">
          <el-form-item label="用户名" prop="username">
            <el-input v-model="form.username" placeholder="SSH用户名，如：root">
              <template #prefix><el-icon><User /></el-icon></template>
            </el-input>
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              type="password"
              show-password
              :placeholder="mode === 'edit' ? '不修改请留空' : '请输入SSH密码'"
            >
              <template #prefix><el-icon><Lock /></el-icon></template>
            </el-input>
          </el-form-item>
        </el-col>
      </el-row>

      <!-- 测试连接 -->
      <el-form-item label=" ">
        <el-button
          :loading="testingConn"
          :type="connTestResult === true ? 'success' : connTestResult === false ? 'danger' : 'default'"
          class="test-btn"
          plain
          @click="testConn"
        >
          <el-icon><Connection /></el-icon>
          {{ testingConn ? '连接中...' : '测试连接' }}
        </el-button>
        <transition name="fade">
          <span v-if="connTestMsg" class="conn-msg" :class="connTestResult ? 'success' : 'fail'">
            <el-icon v-if="connTestResult"><CircleCheck /></el-icon>
            <el-icon v-else><CircleClose /></el-icon>
            {{ connTestMsg }}
          </span>
        </transition>
      </el-form-item>

      <!-- 采集信息（编辑模式） -->
      <template v-if="mode === 'edit' && machineData">
        <div class="section-header">
          <div class="section-dot collect"></div>
          <span>采集信息 <span class="optional">（只读，点击刷新更新）</span></span>
        </div>
        <div class="collect-grid">
          <div class="collect-item">
            <span class="collect-label">状态</span>
            <div class="status-cell">
              <span class="status-dot" :class="statusClass(machineData.status)"></span>
              <span class="collect-value">{{ statusLabel(machineData.status) }}</span>
            </div>
          </div>
          <div class="collect-item">
            <span class="collect-label">操作系统</span>
            <span class="collect-value">{{ machineData.os_version || '-' }}</span>
          </div>
          <div class="collect-item">
            <span class="collect-label">CPU型号</span>
            <span class="collect-value">{{ machineData.cpu_model || '-' }}</span>
          </div>
          <div class="collect-item">
            <span class="collect-label">CPU架构</span>
            <span class="collect-value">{{ machineData.cpu_arch || '-' }}</span>
          </div>
          <div class="collect-item">
            <span class="collect-label">内存</span>
            <span class="collect-value">
              {{ machineData.mem_used && machineData.mem_total
                  ? `${machineData.mem_used} / ${machineData.mem_total}`
                  : '-' }}
            </span>
          </div>
          <div class="collect-item">
            <span class="collect-label">AI卡</span>
            <span class="collect-value">{{ machineData.gpu_model || '-' }}</span>
          </div>
          <div class="collect-item">
            <span class="collect-label">HMSW版本</span>
            <span class="collect-value sdk-val">{{ machineData.hmsw_version || '-' }}</span>
          </div>
          <div class="collect-item">
            <span class="collect-label">大道版本</span>
            <span class="collect-value sdk-val">{{ machineData.daodao_version || '-' }}</span>
          </div>
          <div class="collect-item">
            <span class="collect-label">揽月版本</span>
            <span class="collect-value sdk-val">{{ machineData.lanyue_version || '-' }}</span>
          </div>
          <div class="collect-item full">
            <span class="collect-label">最后采集</span>
            <span class="collect-value">{{ machineData.last_collect_time ? formatTime(machineData.last_collect_time) : '-' }}</span>
          </div>
        </div>
        <el-alert
          v-if="machineData.collect_error"
          type="warning"
          :title="`采集错误：${machineData.collect_error}`"
          show-icon
          :closable="false"
          style="margin-top: 8px; border-radius: 8px"
        />
      </template>
    </el-form>

    <template #footer>
      <div class="dialog-footer">
        <el-button @click="$emit('update:visible', false)" plain>取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit" class="submit-btn">
          <el-icon><Check /></el-icon>
          {{ mode === 'create' ? '提交并采集' : '保存' }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, reactive, watch } from 'vue'
import { ElMessage } from 'element-plus'
import api from '@/api'

const props = defineProps({
  visible: Boolean,
  mode: { type: String, default: 'create' },
  machineData: { type: Object, default: null },
})

const emit = defineEmits(['update:visible', 'success'])

const formRef = ref(null)
const submitting = ref(false)
const testingConn = ref(false)
const connTestResult = ref(null)
const connTestMsg = ref('')

const form = reactive({
  name: '',
  ip: '',
  user: '',
  purpose: '',
  username: '',
  password: '',
})

const rules = {
  name: [{ required: true, message: '请输入机器名称', trigger: 'blur' }],
  ip: [
    { required: true, message: '请输入机器IP', trigger: 'blur' },
    { pattern: /^(\d{1,3}\.){3}\d{1,3}$/, message: 'IP格式不正确', trigger: 'blur' },
  ],
  user: [{ required: true, message: '请输入使用人', trigger: 'blur' }],
  purpose: [{ required: true, message: '请输入用途', trigger: 'blur' }],
  username: [{ required: true, message: '请输入SSH用户名', trigger: 'blur' }],
  password: [
    {
      validator: (rule, value, callback) => {
        if (props.mode === 'create' && !value) {
          callback(new Error('请输入SSH密码'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
}

watch(
  () => props.visible,
  (v) => {
    if (v) {
      connTestResult.value = null
      connTestMsg.value = ''
      if (props.mode === 'edit' && props.machineData) {
        Object.assign(form, {
          name: props.machineData.name,
          ip: props.machineData.ip,
          user: props.machineData.user,
          purpose: props.machineData.purpose,
          username: props.machineData.username,
          password: '',
        })
      } else {
        Object.assign(form, {
          name: '', ip: '', user: '', purpose: '',
          username: '', password: '',
        })
      }
    }
  }
)

async function testConn() {
  if (!form.ip || !form.username) {
    ElMessage.warning('请先填写IP和用户名')
    return
  }
  if (props.mode === 'create' && !form.password) {
    ElMessage.warning('请先填写密码')
    return
  }

  testingConn.value = true
  connTestResult.value = null
  connTestMsg.value = ''
  try {
    const res = await api.post('/machines/test-connect', {
      ip: form.ip,
      username: form.username,
      password: form.password,
    })
    connTestResult.value = res.data.success
    connTestMsg.value = res.data.message
  } catch (err) {
    connTestResult.value = false
    connTestMsg.value = err.response?.data?.detail || '测试失败'
  } finally {
    testingConn.value = false
  }
}

async function handleSubmit() {
  await formRef.value.validate()
  submitting.value = true
  try {
    const payload = { ...form }
    if (props.mode === 'create') {
      await api.post('/machines', payload)
      ElMessage.success('新增成功，已触发采集')
    } else {
      if (!payload.password) delete payload.password
      await api.put(`/machines/${props.machineData.id}`, payload)
      ElMessage.success('保存成功')
    }
    emit('update:visible', false)
    emit('success')
  } catch (err) {
    const msg = err.response?.data?.detail || '操作失败'
    ElMessage.error(msg)
  } finally {
    submitting.value = false
  }
}

function onClosed() {
  formRef.value?.resetFields()
}

function statusClass(s) {
  return { online: 'green', offline: 'red', collecting_failed: 'orange', unknown: 'gray' }[s] || 'gray'
}
function statusLabel(s) {
  return { online: '在线', offline: '离线', collecting_failed: '采集失败', unknown: '未知' }[s] || s
}
function formatTime(t) {
  if (!t) return '-'
  const d = new Date(t + (t.endsWith('Z') ? '' : 'Z'))
  return d.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
}
</script>

<style scoped>
/* ── Dialog 覆盖 ── */
:deep(.machine-dialog .el-dialog) {
  border-radius: 14px;
  overflow: hidden;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.15);
}

:deep(.machine-dialog .el-dialog__header) {
  background: linear-gradient(135deg, #0f172a, #1e293b);
  padding: 18px 24px;
  margin: 0;
}

:deep(.machine-dialog .el-dialog__title) {
  color: #f1f5f9;
  font-size: 15px;
  font-weight: 700;
}

:deep(.machine-dialog .el-dialog__headerbtn .el-dialog__close) {
  color: #94a3b8;
}
:deep(.machine-dialog .el-dialog__headerbtn:hover .el-dialog__close) {
  color: #f1f5f9;
}

:deep(.machine-dialog .el-dialog__body) {
  padding: 20px 24px 10px;
}

:deep(.machine-dialog .el-dialog__footer) {
  padding: 12px 24px 18px;
  border-top: 1px solid #f1f5f9;
}

:deep(.el-form-item__label) {
  color: #475569;
  font-weight: 500;
  font-size: 13px;
}

:deep(.el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 !important;
  transition: box-shadow 0.2s;
}
:deep(.el-input__wrapper:hover) {
  box-shadow: 0 0 0 1px #4f8ef7 !important;
}
:deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 2px rgba(79, 142, 247, 0.25) !important;
}

/* ── 区块标题 ── */
.section-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 700;
  color: #1e293b;
  margin: 16px 0 14px;
  padding-bottom: 8px;
  border-bottom: 1px solid #f1f5f9;
}

.section-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.section-dot.basic { background: #4f8ef7; }
.section-dot.ssh { background: #10b981; }
.section-dot.version { background: #7c3aed; }
.section-dot.collect { background: #f59e0b; }

.optional {
  font-weight: 400;
  color: #94a3b8;
  font-size: 12px;
}

/* 测试连接 */
.test-btn {
  border-radius: 8px !important;
  font-weight: 500;
}

.conn-msg {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 12px;
  font-size: 13px;
  font-weight: 500;
}
.conn-msg.success { color: #10b981; }
.conn-msg.fail { color: #ef4444; }

.fade-enter-active, .fade-leave-active { transition: opacity 0.25s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }

/* 采集信息网格 */
.collect-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 16px;
  background: #f8fafc;
  border-radius: 10px;
  padding: 14px 16px;
  border: 1px solid #f1f5f9;
}

.collect-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.collect-item.full {
  grid-column: span 2;
}

.collect-label {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.collect-value {
  font-size: 13px;
  color: #334155;
  font-weight: 500;
}
.sdk-val {
  color: #3b82f6;
  font-weight: 600;
}

.status-cell {
  display: flex;
  align-items: center;
  gap: 6px;
}
.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.status-dot.green { background: #22c55e; }
.status-dot.red { background: #ef4444; }
.status-dot.orange { background: #f59e0b; }
.status-dot.gray { background: #94a3b8; }

/* Footer */
.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.submit-btn {
  background: linear-gradient(135deg, #4f8ef7, #7c3aed) !important;
  border: none !important;
  border-radius: 8px !important;
  font-weight: 600;
  padding: 0 20px;
  box-shadow: 0 3px 10px rgba(79, 142, 247, 0.4);
}
.submit-btn:hover {
  box-shadow: 0 4px 14px rgba(79, 142, 247, 0.55) !important;
}
</style>
