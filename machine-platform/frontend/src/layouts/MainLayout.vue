<template>
  <el-container class="main-layout">
    <!-- 顶部导航 -->
    <el-header class="header">
      <div class="header-left">
        <div class="logo-wrap">
          <svg width="28" height="28" viewBox="0 0 28 28" fill="none">
            <rect width="28" height="28" rx="7" fill="url(#grad)"/>
            <path d="M8 14h4l2-5 2 10 2-5h2" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            <defs>
              <linearGradient id="grad" x1="0" y1="0" x2="28" y2="28">
                <stop offset="0%" stop-color="#4f8ef7"/>
                <stop offset="100%" stop-color="#7c3aed"/>
              </linearGradient>
            </defs>
          </svg>
        </div>
        <span class="brand">IDH 认证平台</span>
        <span class="brand-tag">M50 Certification</span>
      </div>
      <div class="header-right">
        <!-- 帮助文档入口 -->
        <el-tooltip content="帮助文档" placement="bottom" :show-after="300">
          <el-button link class="help-btn" @click="showHelp = true">
            <el-icon><QuestionFilled /></el-icon>
          </el-button>
        </el-tooltip>
        <div class="divider-v"></div>
        <div class="user-info">
          <div class="user-avatar">{{ auth.username?.charAt(0)?.toUpperCase() }}</div>
          <span class="username">{{ auth.username }}</span>
        </div>
        <div class="divider-v"></div>
        <el-button link class="logout-btn" @click="handleLogout">
          <el-icon><SwitchButton /></el-icon>
          退出
        </el-button>
      </div>

      <!-- 帮助文档弹窗 -->
      <el-dialog v-model="showHelp" title="使用帮助" width="780px" top="6vh" :close-on-click-modal="true">
        <div class="help-body">
          <el-tabs tab-position="left" class="help-tabs">
            <el-tab-pane label="快速入门">
              <h3>快速入门</h3>
              <p class="help-intro">IDH 认证平台用于漫界® M50 芯片第三方认证测试管理，完整认证流程如下：</p>
              <el-steps direction="vertical" :active="5" finish-status="success" class="help-steps">
                <el-step title="添加被测机器" description="在「机器管理」中添加待认证的目标机器，填写 IP、SSH 账号密码，保存后系统自动采集机器基础信息。" />
                <el-step title="检查并部署依赖" description="机器添加后，在列表操作列点击紫色扳手图标「依赖检查部署」，系统将通过 SSH 逐项检查并自动安装 python3、pip3、pytest、numpy、docker、uv 等运行时依赖，状态实时更新，无需等待全部完成；若自动安装失败，请根据报错在目标机器手动排障安装后再重试。" />
                <el-step title="配置测试套" description="在「认证测例」→「测试套」中创建或选择测试套，绑定所需测例，配置软件包 URL。" />
                <el-step title="新建认证任务" description="在「认证平台」点击「新建认证任务」，选择机器和测试套，如含长稳测例可自定义运行时长。" />
                <el-step title="查看结果与下载报告" description="任务执行完成后点击「详情」查看每个测例的通过/失败结果、原始日志及长稳监控数据；任务列表操作列点击「报告」按钮（任务完成后显示）可在新标签页打开完整认证报告，详情弹窗底部也有「查看完整报告」按钮。" />
              </el-steps>
            </el-tab-pane>

            <el-tab-pane label="机器管理">
              <h3>机器管理</h3>
              <el-descriptions :column="1" border class="help-desc">
                <el-descriptions-item label="添加机器">填写机器名称、IP 地址、SSH 用户名和密码后保存，系统自动采集 CPU/内存/系统等基础信息。</el-descriptions-item>
                <el-descriptions-item label="连通性测试">点击「测试连接」验证 SSH 是否可达，结果实时显示。</el-descriptions-item>
                <el-descriptions-item label="依赖检查部署">
                  点击操作列紫色扳手图标，系统通过 SSH 逐项检查并自动安装以下运行时依赖：<br>
                  <b>python3、pip3、pytest、numpy、docker、uv</b><br>
                  • 弹窗打开后立即展示全部依赖项（待检查状态），逐条实时更新检查/安装进度。<br>
                  • 已安装的依赖跳过安装直接标绿；未安装的自动执行安装命令并显示结果。<br>
                  • 建议在首次添加机器后、执行认证任务前完成依赖部署。
                </el-descriptions-item>
                <el-descriptions-item label="编辑/删除">列表中点击操作按钮可编辑机器信息或删除记录（已有任务的机器不建议删除）。</el-descriptions-item>
              </el-descriptions>

              <h4 class="help-subtitle">依赖部署系统支持</h4>
              <p class="help-sub-intro">系统通过 SSH 自动识别目标机器的操作系统类型，并选用对应包管理器安装依赖。支持以下系统：</p>
              <el-descriptions :column="1" border class="help-desc" style="margin-bottom:12px">
                <el-descriptions-item label="Debian/Ubuntu 系">
                  <b>包括：</b>Ubuntu、Debian、麒麟（Kylin）、bianbu、deepin、UOS（统信）、Linx、银河麒麟、Kali、Raspbian、Mint、ElementaryOS、Pop!_OS、Zorin 等<br>
                  <b>包管理器：</b><code>apt-get</code>，pip 包优先用 <code>python3 -m pip --break-system-packages</code> 兜底<br>
                  <b>docker：</b>从官方 Docker CE 源安装（自动识别发行版 ID），备选 <code>docker.io</code>
                </el-descriptions-item>
                <el-descriptions-item label="RHEL/CentOS 系">
                  <b>包括：</b>CentOS、RHEL、Fedora、Rocky Linux、AlmaLinux、openEuler、龙蜥（Anolis）、Oracle Linux、Scientific Linux、Amazon Linux、Red Hat 等<br>
                  <b>包管理器：</b><code>dnf</code> 优先，自动回退 <code>yum</code><br>
                  <b>docker：</b>从官方 Docker CE for CentOS 源安装
                </el-descriptions-item>
                <el-descriptions-item label="Alpine Linux">
                  <b>包管理器：</b><code>apk add --no-cache</code>，docker 使用 <code>apk add docker docker-cli</code>
                </el-descriptions-item>
                <el-descriptions-item label="Windows">
                  <b>要求：</b>目标机器已安装 OpenSSH Server<br>
                  <b>python3/docker：</b>使用 <code>winget</code> 静默安装<br>
                  <b>pip/pytest/numpy/uv：</b>通过 PowerShell 调用 <code>pip install</code>
                </el-descriptions-item>
                <el-descriptions-item label="未知/其他 Linux">
                  顺序尝试 <code>apt-get → dnf → yum</code>，pip 类依赖直接用 <code>pip3 install</code>
                </el-descriptions-item>
              </el-descriptions>

              <p class="help-hint">
                <b>sudo 免交互：</b>安装过程中所有 <code>sudo</code> 命令自动通过 <code>sudo -S</code> 注入 SSH 登录密码，无需手动授权，也不依赖 tty 终端。<br>
                <b>多方案回退：</b>每个依赖配置多条安装命令，前一条失败时自动尝试下一条，最大化安装成功率。<br>
                <b>安装失败排查：</b>失败项会展开完整报错信息（红色区域），可直接复制到目标机器上手动排查。
              </p>
            </el-tab-pane>

            <el-tab-pane label="认证测例">
              <h3>认证测例</h3>
              <el-descriptions :column="1" border class="help-desc">
                <el-descriptions-item label="测例分类">
                  支持「功能」「性能」「稳定性」等分类。<br>
                  <b>分类为「稳定性」的测例将自动走长稳引擎</b>，执行推理监控（温度、利用率、服务存活），无需手动指定。
                </el-descriptions-item>
                <el-descriptions-item label="自定义命令">
                  可为测例配置多条 Shell 命令步骤，按顺序逐步执行；每步可设置步骤名、命令内容、超时时间（秒，空则不限）。<br>
                  命令中支持 <code>$变量名</code> 或 <code>&#123;&#123;变量名&#125;&#125;</code> 语法引用测试套中配置的变量。
                </el-descriptions-item>
                <el-descriptions-item label="断言配置">支持正则/包含/不包含等多种断言方式，用于验证命令输出。可配置全局断言（对所有步骤的合并输出生效）或单步断言。</el-descriptions-item>
                <el-descriptions-item label="测试套">将多个测例组合为测试套，并统一配置软件包 URL（pkg_links），方便批量执行。</el-descriptions-item>
                <el-descriptions-item label="执行前检查">执行认证测例前，请先在「机器管理」完成「依赖检查部署」；如自动安装失败，请按失败日志在目标机器手动排障安装后再执行任务。</el-descriptions-item>
              </el-descriptions>

              <h4 class="help-subtitle">多命令步骤高级功能</h4>
              <el-descriptions :column="1" border class="help-desc" style="margin-bottom:12px">
                <el-descriptions-item label="并行组（多终端并发）">
                  在命令步骤中填写<b>相同的「并行组名」</b>，这些步骤将在独立 SSH 会话中<b>同时并发执行</b>，全部完成后才继续后续步骤。<br>
                  • <b>典型场景：</b>双终端场景，如终端1启动监控服务、终端2同时运行压测，二者需要同步跑完后才验证结果。<br>
                  • 同一并行组内各步骤互不阻塞；不同并行组之间顺序执行。<br>
                  • 并行组中任意步骤失败（断言不通过或非零退出码）将使该组整体失败。<br>
                  • 普通步骤（不填并行组名）在遇到并行组时会先等待上一批普通步骤完成，再触发并行组。
                </el-descriptions-item>
                <el-descriptions-item label="忽略退出码">
                  勾选后，即使该步骤命令返回非零退出码，只要断言通过，该步骤也视为成功。<br>
                  <b>适用场景：</b>后台启动进程（<code>nohup xxx &amp;</code>）、执行 <code>kill</code> 或 <code>pkill</code> 等退出码不可靠的命令。
                </el-descriptions-item>
                <el-descriptions-item label="重启后重连">
                  勾选后，该步骤命令执行完毕后系统会等待目标机器重启，并自动重新建立 SSH 连接，继续执行后续步骤。<br>
                  • <b>重连前等待（秒）：</b>发送重启命令后等待机器开始重启的缓冲时间，默认 15 秒。<br>
                  • <b>最长等待（秒）：</b>重连超时时间，默认 300 秒（5 分钟），超时则该步骤失败。<br>
                  • <b>适用场景：</b>固件刷写、内核升级后需要重启验证的测例。
                </el-descriptions-item>
              </el-descriptions>

              <p class="help-hint">
                <b>执行顺序规则：</b>普通步骤按配置顺序串行执行 → 遇到并行组时，将当前积累的普通步骤先全部完成，再并发执行并行组内全部步骤，并行组结束后继续后续步骤。<br>
                <b>调试建议：</b>并行组步骤的完整输出会分别记录在任务详情的日志中，可展开查看每条步骤结果。
              </p>
            </el-tab-pane>

            <el-tab-pane label="认证平台">
              <h3>认证平台</h3>
              <el-descriptions :column="1" border class="help-desc">
                <el-descriptions-item label="新建任务">选择机器和测试套后提交，系统自动按测例顺序执行。</el-descriptions-item>
                <el-descriptions-item label="长稳时长配置">
                  当测试套中含「稳定性」分类测例时，新建任务弹窗中会显示「运行时长」输入框。<br>
                  • 时间来源优先级（从高到低）：<br>
                  &nbsp;&nbsp;① <b>新建任务弹窗中手动输入的值</b>（在「认证平台」点击「新建认证任务」后弹出的对话框中修改）<br>
                  &nbsp;&nbsp;② 切换测试套时从 pkg_links 同步过来的默认值<br>
                  &nbsp;&nbsp;③ 系统兜底默认 5 分钟<br>
                  • 配置时长<b>仅对稳定性测例生效</b>，不影响其他测例执行。<br>
                  • 验证方法：打开任务详情 → 稳定性测例行 → 查看「长稳时长 X 分钟」即为实际生效值。
                </el-descriptions-item>
                <el-descriptions-item label="任务状态">running（执行中）/ completed（完成）/ cancelled（已取消）</el-descriptions-item>
                <el-descriptions-item label="查看详情">点击任务行「详情」按钮，可查看每个测例结果、长稳进度、原始日志（超长日志分页加载）。</el-descriptions-item>
                <el-descriptions-item label="下载报告">
                  任务完成（completed）后有两个入口：<br>
                  ① 任务列表操作列 →「报告」按钮（绿色，任务完成后出现）<br>
                  ② 点击「详情」打开弹窗 → 弹窗底部「查看完整报告」按钮<br>
                  两者均会在新标签页打开 HTML 格式认证报告。
                </el-descriptions-item>
              </el-descriptions>
            </el-tab-pane>

            <el-tab-pane label="常见问题">
              <h3>常见问题</h3>
              <el-collapse accordion>
                <el-collapse-item title="Q：任务一直显示 running，如何处理？" name="1">
                  <p>1. 检查目标机器 SSH 是否可达（机器管理→测试连接）。</p>
                  <p>2. 长稳测例按配置时长运行，进度可在任务详情中实时查看。</p>
                  <p>3. 如确认异常，可刷新页面后重新创建任务。</p>
                </el-collapse-item>
                <el-collapse-item title="Q：长稳时长配置了 5 分钟，实际花了多久？" name="2">
                  <p>系统将在配置的总时长内均匀采样 5 次（间隔 = 总时长 / 5），实际执行时间约等于配置时长。</p>
                  <p>每次采样含推理请求和指标采集，通常耗时约 30 秒，配置 5 分钟时总执行时间 ≈ 5 分钟。</p>
                </el-collapse-item>
                <el-collapse-item title="Q：认证报告在哪下载？" name="3">
                  <p>任务状态变为 completed/partial 后，在「认证平台」任务列表操作列点击「导出」按钮，即可在新标签页打开 HTML 格式认证报告。</p>
                  <p>也可以点击任务行「详情」按钮，在详情弹窗底部点击「查看完整报告」打开同一报告。</p>
                </el-collapse-item>
                <el-collapse-item title="Q：如何新增自定义测例？" name="4">
                  <p>进入「认证测例」，点击「新增测例」，填写测例ID、名称、分类，配置命令和断言后保存，再将其加入测试套即可。</p>
                </el-collapse-item>
                <el-collapse-item title="Q：服务重启后如何访问界面？" name="5">
                  <p>双击运行项目根目录下的 <code>watchdog.bat</code>，服务启动后访问 <code>http://&lt;本机IP&gt;:8000</code>。</p>
                  <p>watchdog 会在服务崩溃后自动重启，无需人工干预。</p>
                </el-collapse-item>
              </el-collapse>
            </el-tab-pane>
          </el-tabs>
        </div>
        <template #footer>
          <el-button @click="showHelp = false">关闭</el-button>
        </template>
      </el-dialog>
    </el-header>

    <el-container class="body">
      <!-- 侧边菜单 -->
      <el-aside width="210px" class="sidebar">
        <div class="nav-section-label">导航</div>
        <el-menu
          :default-active="activeMenu"
          router
          background-color="transparent"
          text-color="#94a3b8"
          active-text-color="#e2e8f0"
        >
          <el-menu-item index="/machines">
            <div class="menu-icon-wrap machines-icon">
              <el-icon><Monitor /></el-icon>
            </div>
            <span>机器管理</span>
          </el-menu-item>
          <el-menu-item index="/testcases">
            <div class="menu-icon-wrap testcases-icon">
              <el-icon><Files /></el-icon>
            </div>
            <span>认证测例</span>
          </el-menu-item>
          <el-menu-item index="/cert">
            <div class="menu-icon-wrap cert-icon">
              <el-icon><CircleCheck /></el-icon>
            </div>
            <span>认证平台</span>
          </el-menu-item>
          <el-menu-item index="/logs">
            <div class="menu-icon-wrap logs-icon">
              <el-icon><Document /></el-icon>
            </div>
            <span>操作日志</span>
          </el-menu-item>
        </el-menu>
      </el-aside>

      <!-- 主内容区 -->
      <el-main class="content">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { CircleCheck, Monitor, Document, Files, QuestionFilled, SwitchButton } from '@element-plus/icons-vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const activeMenu = computed(() => '/' + route.path.split('/')[1])
const showHelp = ref(false)

async function handleLogout() {
  await ElMessageBox.confirm('确认退出登录？', '提示', { type: 'warning' })
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.main-layout {
  height: 100vh;
  flex-direction: column;
  background: #f1f5f9;
}

/* ── Header ── */
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: linear-gradient(135deg, #0f172a 0%, #1e293b 60%, #1e3a5f 100%);
  color: #fff;
  padding: 0 24px;
  height: 58px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.25);
  z-index: 100;
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.logo-wrap {
  display: flex;
  align-items: center;
  filter: drop-shadow(0 2px 6px rgba(79, 142, 247, 0.5));
}

.brand {
  font-size: 17px;
  font-weight: 700;
  color: #f1f5f9;
  letter-spacing: 1px;
}

.brand-tag {
  font-size: 10px;
  color: #64748b;
  background: rgba(255,255,255,0.08);
  border: 1px solid rgba(255,255,255,0.12);
  border-radius: 4px;
  padding: 1px 6px;
  letter-spacing: 0.5px;
  font-weight: 500;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 14px;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: linear-gradient(135deg, #4f8ef7, #7c3aed);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
}

.username {
  color: #cbd5e1;
  font-size: 13px;
  font-weight: 500;
}

.divider-v {
  width: 1px;
  height: 20px;
  background: rgba(255,255,255,0.12);
}

.logout-btn {
  color: #94a3b8 !important;
  font-size: 13px;
  gap: 4px;
  transition: color 0.2s;
}
.logout-btn:hover {
  color: #f87171 !important;
}

.help-btn {
  color: #94a3b8 !important;
  font-size: 18px;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: color 0.2s, background 0.2s;
  padding: 0;
}
.help-btn:hover {
  color: #4f8ef7 !important;
  background: rgba(79, 142, 247, 0.12) !important;
}

/* 帮助弹窗内容 */
.help-body {
  max-height: 62vh;
  overflow-y: auto;
}
.help-tabs {
  min-height: 380px;
}
.help-tabs :deep(.el-tabs__nav-wrap::after) {
  display: none;
}
.help-tabs :deep(.el-tab-pane) {
  padding: 0 20px 0 8px;
}
.help-tabs h3 {
  margin: 0 0 14px;
  font-size: 15px;
  color: #1e293b;
  font-weight: 600;
  border-bottom: 2px solid #e2e8f0;
  padding-bottom: 8px;
}
.help-intro {
  color: #475569;
  font-size: 13px;
  margin-bottom: 16px;
}
.help-steps {
  padding-left: 4px;
}
.help-steps :deep(.el-step__description) {
  font-size: 12px;
  color: #64748b;
}
.help-desc :deep(.el-descriptions__label) {
  width: 130px;
  font-weight: 600;
  color: #334155;
  white-space: nowrap;
}
.help-desc :deep(.el-descriptions__content) {
  font-size: 13px;
  color: #475569;
  line-height: 1.8;
}
.help-subtitle {
  margin: 18px 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
  border-left: 3px solid #4f8ef7;
  padding-left: 8px;
}
.help-sub-intro {
  font-size: 12px;
  color: #64748b;
  margin-bottom: 8px;
}
.help-hint {
  font-size: 12px;
  color: #475569;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 10px 14px;
  line-height: 1.9;
  margin-top: 4px;
}
.help-body code {
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 3px;
  padding: 1px 5px;
  font-size: 11px;
  color: #0f172a;
  font-family: 'Consolas', 'Monaco', monospace;
}

/* ── Sidebar ── */
.body {
  flex: 1;
  overflow: hidden;
}

.sidebar {
  background: #0f172a;
  border-right: 1px solid #1e293b;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}

.nav-section-label {
  font-size: 10px;
  font-weight: 700;
  color: #334155;
  letter-spacing: 2px;
  text-transform: uppercase;
  padding: 20px 20px 8px;
}

.sidebar :deep(.el-menu) {
  border-right: none;
  background: transparent;
}

.sidebar :deep(.el-menu-item) {
  height: 44px;
  margin: 2px 10px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 10px;
  transition: all 0.2s;
  padding: 0 14px !important;
}

.sidebar :deep(.el-menu-item:hover) {
  background: rgba(255,255,255,0.06) !important;
  color: #e2e8f0 !important;
}

.sidebar :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, rgba(79,142,247,0.18), rgba(124,58,237,0.1)) !important;
  color: #e2e8f0 !important;
  box-shadow: inset 3px 0 0 #4f8ef7;
}

.menu-icon-wrap {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 14px;
  transition: all 0.2s;
}

.machines-icon {
  background: rgba(79, 142, 247, 0.15);
  color: #4f8ef7;
}

.testcases-icon {
  background: rgba(99, 102, 241, 0.15);
  color: #6366f1;
}

.logs-icon {
  background: rgba(16, 185, 129, 0.15);
  color: #10b981;
}

.cert-icon {
  background: rgba(245, 158, 11, 0.15);
  color: #f59e0b;
}

.sidebar :deep(.el-menu-item.is-active) .machines-icon {
  background: rgba(79, 142, 247, 0.25);
}
.sidebar :deep(.el-menu-item.is-active) .testcases-icon {
  background: rgba(99, 102, 241, 0.25);
}
.sidebar :deep(.el-menu-item.is-active) .logs-icon {
  background: rgba(16, 185, 129, 0.25);
}
.sidebar :deep(.el-menu-item.is-active) .cert-icon {
  background: rgba(245, 158, 11, 0.25);
}

/* ── Content ── */
.content {
  background: #f1f5f9;
  overflow-y: auto;
  padding: 20px 24px;
}
</style>
