<template>
  <div class="tc-page">
    <!-- 页面标题栏 -->
    <div class="page-header">
      <div class="page-title-wrap">
        <div class="page-icon">
          <el-icon size="20"><Files /></el-icon>
        </div>
        <div>
          <h2 class="page-title">认证测例</h2>
          <p class="page-sub">测例与测试套的可视化管理</p>
        </div>
      </div>
      <div class="header-actions">
        <el-button size="small" plain @click="openSuiteDialog(null)">
          <el-icon><FolderAdd /></el-icon> 新建测试套
        </el-button>
        <el-button type="primary" size="small" @click="openCaseDialog(null)">
          <el-icon><DocumentAdd /></el-icon> 新建测例
        </el-button>
        <el-button size="small" plain @click="exportTestcasesBundle">导出测例</el-button>
        <el-button size="small" plain @click="openRecycleBinDialog">回收站</el-button>
      </div>
    </div>

    <!-- 三栏主体 -->
    <div class="tc-body">
      <!-- 左侧树 -->
      <div class="tc-tree-panel">
        <div class="tree-header">
          <el-input
            v-model="treeSearch"
            placeholder="搜索测例/测试套"
            size="small"
            clearable
            @input="filterTree"
          >
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
        </div>
        <div class="tree-body" v-loading="loadingTree">
          <!-- 测试套节点（支持拖拽排序） -->
          <div
            v-for="suite in orderedSuites"
            :key="'suite-' + suite.id"
            class="tree-group"
            draggable="true"
            @dragstart="onSuiteDragStart($event, suite)"
            @dragover.prevent="onSuiteDragOver($event, suite)"
            @dragleave="onSuiteDragLeave($event)"
            @drop="onSuiteDrop($event, suite)"
            :class="{ 'drag-over': dragOverSuiteId === suite.id }"
          >
            <div
              class="tree-suite-node"
              :class="{ active: selectedNode?.type === 'suite' && selectedNode.id === suite.id }"
              @click="selectSuite(suite)"
            >
              <!-- 折叠切换箭头 -->
              <el-icon
                class="node-icon collapse-arrow"
                :class="{ collapsed: collapsedSuites.has(suite.id) }"
                @click="(e) => toggleSuiteCollapse(e, suite.id)"
              ><ArrowDown /></el-icon>
              <el-icon class="node-icon folder-icon"><Folder /></el-icon>
              <span class="node-label">{{ suite.name }}</span>
              <span class="node-count">{{ (suite.case_ids || []).length }}</span>
              <div class="node-actions" @click.stop>
                <el-tooltip content="复制套件（只复制配置）" placement="top">
                  <el-icon class="act-icon" @click="openCloneSuiteDialog(suite)"><CopyDocument /></el-icon>
                </el-tooltip>
                <el-tooltip content="编辑" placement="top">
                  <el-icon class="act-icon" @click="openSuiteDialog(suite)"><EditPen /></el-icon>
                </el-tooltip>
                <el-tooltip content="删除" placement="top">
                  <el-icon class="act-icon danger-icon" @click="deleteSuite(suite)"><Delete /></el-icon>
                </el-tooltip>
              </div>
            </div>
            <!-- 测试套下的测例（折叠时隐藏） -->
            <template v-if="!collapsedSuites.has(suite.id)">
              <div
                v-for="c in getSuiteCases(suite)"
                :key="'sc-' + suite.id + '-' + c.case_id"
                class="tree-case-node"
                :class="{
                  active: selectedNode?.type === 'case' && selectedNode.case_id === c.case_id,
                  'case-drag-over': caseDragOver?.suiteId === suite.id && caseDragOver?.caseId === c.case_id
                }"
                draggable="true"
                @click="selectCase(c)"
                @dragstart="onCaseDragStart($event, suite, c)"
                @dragover.prevent="onCaseDragOver($event, suite, c)"
                @dragleave="onCaseDragLeave"
                @drop="onCaseDrop($event, suite, c)"
              >
                <el-icon class="node-icon case-icon drag-handle" style="cursor:grab"><DCaret /></el-icon>
                <span class="case-id-label">{{ c.case_id }}</span>
                <span class="node-label">{{ c.name }}</span>
                <el-tag v-if="c.category" size="small" class="cat-tag" :type="catType(c.category)">{{ c.category }}</el-tag>
              </div>
            </template>
          </div>

          <!-- 未归属测例 -->
          <div class="tree-group" v-if="unassignedCases.length">
            <div class="tree-suite-node unassigned-header">
              <el-icon class="node-icon"><Files /></el-icon>
              <span class="node-label">未归属测例</span>
              <span class="node-count">{{ unassignedCases.length }}</span>
            </div>
            <div
              v-for="c in unassignedCases"
              :key="'uc-' + c.case_id"
              class="tree-case-node"
              :class="{ active: selectedNode?.type === 'case' && selectedNode.case_id === c.case_id }"
              @click="selectCase(c)"
            >
              <el-icon class="node-icon case-icon"><Document /></el-icon>
              <span class="case-id-label">{{ c.case_id }}</span>
              <span class="node-label">{{ c.name }}</span>
              <el-tag v-if="c.category" size="small" class="cat-tag" :type="catType(c.category)">{{ c.category }}</el-tag>
            </div>
          </div>

          <div v-if="!filteredSuites.length && !unassignedCases.length" class="tree-empty">
            <el-icon size="32" color="#c0c4cc"><FolderOpened /></el-icon>
            <p>暂无数据，请新建测试套或测例</p>
          </div>
        </div>
      </div>

      <!-- 右侧详情/编辑区 -->
      <div class="tc-detail-panel">
        <!-- 未选中 -->
        <div v-if="!selectedNode" class="detail-empty">
          <el-icon size="60" color="#e0e3eb"><Files /></el-icon>
          <p>请从左侧选择测例或测试套</p>
        </div>

        <!-- 测试套详情 -->
        <div v-else-if="selectedNode.type === 'suite'" class="detail-content">
          <div class="detail-header">
            <div class="dh-left">
              <el-icon class="dh-icon folder-color"><Folder /></el-icon>
              <div>
                <h3>{{ selectedSuiteData?.name }}</h3>
                <p class="dh-sub">{{ selectedSuiteData?.description || '暂无描述' }}</p>
              </div>
            </div>
            <div class="dh-actions">
              <el-tag v-if="selectedSuiteData?.is_published" type="success" size="small">已发布</el-tag>
              <el-tag v-else type="info" size="small">草稿</el-tag>
              <el-button size="small" plain @click="openCloneSuiteDialog(selectedSuiteData)">
                <el-icon><CopyDocument /></el-icon>复制套件
              </el-button>
              <el-button size="small" @click="openSuiteDialog(selectedSuiteData)">编辑</el-button>
            </div>
          </div>

          <!-- 测例列表 -->
          <div class="suite-cases-section">
            <div class="sc-header">
              <span class="sc-title">包含测例（{{ (selectedSuiteData?.cases || []).length }} 项）</span>
              <el-button size="small" text type="primary" @click="openAddCasesToSuite">
                <el-icon><Plus /></el-icon> 添加测例
              </el-button>
            </div>
            <el-table
              :data="selectedSuiteData?.cases || []"
              size="small"
              :border="false"
              empty-text="暂无测例，请点击添加"
              :header-cell-style="{ background:'#f8fafc', color:'#475569', fontWeight:600, fontSize:'12px' }"
              row-key="case_id"
            >
              <el-table-column label="" width="32" align="center">
                <template #default="{ row, $index }">
                  <span
                    class="table-drag-handle"
                    draggable="true"
                    @dragstart="onTableCaseDragStart($event, $index)"
                    @dragover.prevent="onTableCaseDragOver($event, $index)"
                    @dragleave="tableDragOverIndex = null"
                    @drop="onTableCaseDrop($event, $index)"
                    :class="{ 'table-drag-over': tableDragOverIndex === $index }"
                  >⠿</span>
                </template>
              </el-table-column>
              <el-table-column label="测例ID" width="130">
                <template #default="{ row }">
                  <span class="tc-id-badge">{{ row.case_id }}</span>
                </template>
              </el-table-column>
              <el-table-column prop="name" label="名称" min-width="100" max-width="200" show-overflow-tooltip />
              <el-table-column label="分类" width="80">
                <template #default="{ row }">
                  <el-tag v-if="row.category" size="small" :type="catType(row.category)">{{ row.category }}</el-tag>
                  <span v-else>—</span>
                </template>
              </el-table-column>
              <el-table-column label="超时" width="80" align="center">
                <template #default="{ row }">
                  <span class="mono">{{ row.timeout_sec }}s</span>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="100" align="center">
                <template #default="{ row }">
                  <el-button link type="primary" size="small" @click="selectCase(row)">查看</el-button>
                  <el-button link type="danger" size="small" @click="removeCaseFromSuite(row)">移除</el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>

          <!-- 软件包链接（全局参数）展示 -->
          <div class="suite-pkg-section" v-if="selectedSuiteData">
            <div class="sc-header">
              <span class="sc-title">软件包链接（全局参数）</span>
              <el-button size="small" text type="primary" @click="openSuiteDialog(selectedSuiteData)">
                <el-icon><EditPen /></el-icon> 编辑
              </el-button>
            </div>
            <div class="pkg-hint-bar" v-if="hasPkgLinks(selectedSuiteData?.pkg_links)">
              <el-icon style="font-size:11px;vertical-align:middle;margin-right:3px"><InfoFilled /></el-icon>
              用例命令中可通过 <code>$参数名</code>、<code>${参数名}</code> 或 <code>{{参数名}}</code> 引用，如 <code>$driver_url</code>
            </div>
            <div class="pkg-grid" v-if="hasPkgLinks(selectedSuiteData?.pkg_links)">
              <template v-for="(label, key) in pkgLinkLabels" :key="key">
                <template v-if="selectedSuiteData.pkg_links?.[key] && key !== 'stability_duration_min'">
                  <div class="pkg-label-wrap">
                    <span class="pkg-label">{{ label }}</span>
                    <code class="pkg-param-name">${{ key }}</code>
                  </div>
                  <span class="pkg-val mono">{{ selectedSuiteData.pkg_links[key] }}</span>
                </template>
              </template>
            </div>
            <div v-else class="empty-hint" style="padding:8px 0;font-size:12px">
              暂未配置软件包链接，点击"编辑"添加
            </div>
          </div>
        </div>
        <div v-else-if="selectedNode.type === 'case'" class="detail-content">
          <div class="detail-header">
            <div class="dh-left">
              <el-icon class="dh-icon case-color"><Document /></el-icon>
              <div>
                <h3>
                  <span class="tc-id-badge large">{{ selectedCaseData?.case_id }}</span>
                  {{ selectedCaseData?.name }}
                </h3>
                <p class="dh-sub">{{ selectedCaseData?.description || '暂无描述' }}</p>
              </div>
            </div>
            <div class="dh-actions">
              <el-tag v-if="selectedCaseData?.category" size="small" :type="catType(selectedCaseData?.category)">
                {{ selectedCaseData?.category }}
              </el-tag>
              <el-button size="small" @click="openCaseDialog(selectedCaseData)">编辑</el-button>
              <el-button size="small" type="danger" plain @click="deleteCaseConfirm(selectedCaseData)">删除</el-button>
            </div>
          </div>

          <!-- 基本信息 -->
          <el-tabs v-model="caseTab" class="case-tabs">
            <el-tab-pane label="基本信息" name="info">
              <div class="info-grid">
                <div class="info-item">
                  <label>测例ID</label>
                  <span class="mono">{{ selectedCaseData?.case_id }}</span>
                </div>
                <div class="info-item">
                  <label>超时时间</label>
                  <span>{{ selectedCaseData?.timeout_sec }} 秒</span>
                </div>
                <div class="info-item">
                  <label>重试次数</label>
                  <span>{{ selectedCaseData?.retry_count }}</span>
                </div>
                <div class="info-item">
                  <label>分类</label>
                  <span>{{ selectedCaseData?.category || '—' }}</span>
                </div>
                <div class="info-item">
                  <label>执行模式</label>
                  <el-tag type="info" size="small">💻 命令行</el-tag>
                </div>
                <div class="info-item span-2">
                  <label>适用平台</label>
                  <div class="platform-tags">
                    <template v-if="(selectedCaseData?.applicable_platforms || []).length">
                      <el-tag
                        v-for="p in selectedCaseData.applicable_platforms"
                        :key="p"
                        size="small"
                        type="info"
                        style="margin:2px"
                      >{{ p }}</el-tag>
                    </template>
                    <span v-else class="empty-val">任意平台</span>
                  </div>
                </div>
                <div class="info-item span-2">
                  <label>描述</label>
                  <span>{{ selectedCaseData?.description || '—' }}</span>
                </div>
                <div class="info-item span-2">
                  <label>创建人 / 时间</label>
                  <span>{{ selectedCaseData?.created_by || '—' }}
                    <em class="time-em">{{ selectedCaseData?.created_at ? fmtTime(selectedCaseData.created_at) : '' }}</em>
                  </span>
                </div>
              </div>
            </el-tab-pane>



            <!-- AI 判题描述 Tab 已隐藏 -->

            <el-tab-pane name="commands">
              <template #label>
                操作步骤
                <el-badge :value="(selectedCaseData?.commands || []).length" class="tab-badge" />
              </template>
              <div class="cmd-list">
                <div
                  v-for="(cmd, idx) in (selectedCaseData?.commands || [])"
                  :key="idx"
                  class="cmd-card"
                >
                  <div class="cmd-card-header">
                    <span class="cmd-step">Step {{ idx + 1 }}</span>
                    <span v-if="cmd.parallel_group" class="cmd-parallel-badge">
                      <el-icon style="vertical-align:middle;font-size:11px"><Monitor /></el-icon>
                      并行组: {{ cmd.parallel_group }}
                    </span>
                    <span class="cmd-name">{{ cmd.name || cmd.cmd || '' }}</span>
                  </div>
                  <pre class="cmd-code">{{ cmd.cmd || cmd.command || '' }}</pre>
                  <div class="cmd-note">超时：{{ cmd.timeout ? cmd.timeout + '秒' : '不限' }}</div>
                  <div v-if="cmd.reboot" class="cmd-note">
                    重启后重连：是；重连前等待 {{ cmd.reboot_delay_sec || 15 }} 秒；最长等待 {{ cmd.reboot_wait_sec || 300 }} 秒
                  </div>
                  <div v-if="cmd.note" class="cmd-note">{{ cmd.note }}</div>
                </div>
                <div v-if="!(selectedCaseData?.commands || []).length" class="empty-hint">
                  暂无操作步骤，请编辑测例添加
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane name="assertions">
              <template #label>
                预期结果
                <el-badge :value="(selectedCaseData?.assertions || []).length" class="tab-badge" />
              </template>
              <div class="assert-list">
                <div
                  v-for="(a, idx) in (selectedCaseData?.assertions || [])"
                  :key="idx"
                  class="assert-card"
                >
                  <!-- 步骤绑定标签 -->
                  <span
                    v-if="a.step_index !== null && a.step_index !== undefined"
                    class="assert-step-badge"
                  >Step {{ a.step_index + 1 }}{{ selectedCaseData.commands?.[a.step_index]?.name ? ' · ' + selectedCaseData.commands[a.step_index].name : '' }}</span>
                  <span v-else class="assert-step-badge assert-step-global">全局</span>
                  <span class="assert-type" :class="{'numeric-type': a.type==='numeric_compare'}">
                    {{ a.type === 'numeric_compare' ? '数值比较' : a.type === 'stdout_contains' ? '输出包含' : a.type === 'exit_code' ? '退出码' : a.type || 'exit_code' }}
                  </span>
                  <span class="assert-op">{{ a.operator || '==' }}</span>
                  <span class="assert-val">{{ a.expected }}{{ a.unit || '' }}</span>
                  <span v-if="a.extract" class="assert-extract">← {{ a.extract }}</span>
                  <span v-if="a.description" class="assert-desc">— {{ a.description }}</span>
                </div>
                <div v-if="!(selectedCaseData?.assertions || []).length" class="empty-hint">
                  暂无预期结果，请编辑测例添加
                </div>
              </div>
            </el-tab-pane>
          </el-tabs>
        </div>
      </div>
    </div>

    <!-- 新建/编辑测例弹窗 -->
    <el-dialog
      v-model="showCaseDialog"
      :title="editingCase?.case_id ? '编辑测例' : '新建测例'"
      width="680px"
      destroy-on-close
    >
      <el-form :model="caseForm" label-width="90px" size="small" ref="caseFormRef" :rules="caseRules">
        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="测例ID" prop="case_id">
              <el-input v-model="caseForm.case_id" placeholder="如 TC_001" />
              <div v-if="editingCase?.case_id && caseForm.case_id !== editingCase.case_id" style="font-size:11px;color:#f59e0b;margin-top:2px">
                ID将从 <b>{{ editingCase.case_id }}</b> 改为 <b>{{ caseForm.case_id }}</b>，保存时将检查唯一性
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="16">
            <el-form-item label="名称" prop="name">
              <el-input v-model="caseForm.name" placeholder="测例名称" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="描述">
          <el-input v-model="caseForm.description" type="textarea" :rows="2" placeholder="测例详细说明" />
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="8">
            <el-form-item label="分类">
              <el-select v-model="caseForm.category" clearable style="width:100%">
                <el-option v-for="c in categories" :key="c" :label="c" :value="c" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="超时(秒)">
              <el-input-number v-model="caseForm.timeout_sec" :min="1" :max="86400" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="重试次数">
              <el-input-number v-model="caseForm.retry_count" :min="0" :max="10" style="width:100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="归属测试套">
          <el-select
            v-model="caseForm.suite_id"
            clearable
            placeholder="选择归属的测试套（可不选）"
            style="width:100%"
          >
            <el-option
              v-for="s in allSuites"
              :key="s.id"
              :label="s.name"
              :value="s.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="适用平台">
          <el-select v-model="caseForm.applicable_platforms" multiple clearable placeholder="不选则适用任意平台" style="width:100%">
            <el-option label="Ubuntu 20.04" value="Ubuntu 20.04" />
            <el-option label="Ubuntu 22.04" value="Ubuntu 22.04" />
            <el-option label="CentOS 7" value="CentOS 7" />
            <el-option label="x86_64" value="x86_64" />
            <el-option label="aarch64" value="aarch64" />
            <el-option label="Loongson" value="Loongson" />
            <el-option label="M50" value="M50" />
          </el-select>
        </el-form-item>

        <!-- 变量定义 -->
        <div class="form-section-title"><span class="sec-num">0</span>变量定义 <span class="sec-hint">命令中可用 <code>$变量名</code>、<code>${变量名}</code> 或 <code>{{变量名}}</code> 引用；测试套软件包参数也可直接用 <code>$driver_url</code> 等</span></div>
        <div class="var-editor">
          <div v-if="caseForm.variables.length === 0" class="var-empty-hint">暂无变量，点击下方添加</div>
          <div v-for="(v, idx) in caseForm.variables" :key="idx" class="var-edit-row">
            <el-input v-model="v.name" placeholder="变量名" style="width:140px;flex-shrink:0" size="small" />
            <el-input v-model="v.default" placeholder="默认值（可选）" style="width:160px;flex-shrink:0" size="small" />
            <el-input v-model="v.description" placeholder="说明（可选）" style="flex:1" size="small" />
            <el-button link type="danger" size="small" @click="caseForm.variables.splice(idx, 1)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </div>
          <el-button size="small" text type="primary" @click="caseForm.variables.push({ name:'', default:'', description:'' })">
            <el-icon><Plus /></el-icon> 添加变量
          </el-button>
        </div>

        <!-- 执行模式已固定为命令行，AI判题模式已隐藏 -->

        <!-- 命令操作步骤 -->
        <template v-if="true">
          <div class="form-section-title"><span class="sec-num">1</span>操作步骤（命令）</div>
          <div class="cmd-editor">
            <div
              v-for="(cmd, idx) in caseForm.commands"
              :key="idx"
              class="cmd-edit-row"
              style="flex-wrap:wrap;row-gap:4px"
              :class="{ 'cmd-row-drag-over': cmdDragOverIndex === idx, 'cmd-row-dragging': cmdDraggingIndex === idx }"
              @dragover.prevent="onCmdStepDragOver($event, idx)"
              @dragleave="cmdDragOverIndex = null"
              @drop.prevent="onCmdStepDrop($event, idx)"
            >
              <span
                class="step-num drag-handle"
                title="拖动调整顺序"
                draggable="true"
                @dragstart="onCmdStepDragStart($event, idx)"
                @dragend="cmdDraggingIndex = null; cmdDragOverIndex = null"
              >⠿ {{ idx + 1 }}</span>
              <el-input v-model="cmd.name" placeholder="步骤名（可选）" style="width:120px;flex-shrink:0" size="small" />
              <el-input v-model="cmd.cmd" placeholder="命令，支持 $变量名 或 {{变量名}}" style="flex:1;min-width:160px" size="small" />
              <el-input v-model="cmd.timeout" placeholder="超时(秒/空不限)" style="width:120px;flex-shrink:0" size="small" />
              <el-input v-model="cmd.parallel_group" placeholder="并行组名（同组并发）" style="width:150px;flex-shrink:0" size="small">
                <template #prefix><el-icon style="color:#6366f1"><Monitor /></el-icon></template>
              </el-input>
              <el-checkbox v-model="cmd.ignore_exit_code" size="small" style="flex-shrink:0" title="断言通过时忽略非零退出码（适用于后台启动、kill等退出码不可靠的命令）">忽略退出码</el-checkbox>
              <el-checkbox v-model="cmd.reboot" size="small" style="flex-shrink:0">重启后重连</el-checkbox>
              <el-input v-if="cmd.reboot" v-model="cmd.reboot_delay_sec" placeholder="重连前等待(秒)" style="width:125px;flex-shrink:0" size="small" />
              <el-input v-if="cmd.reboot" v-model="cmd.reboot_wait_sec" placeholder="最长等待(秒)" style="width:115px;flex-shrink:0" size="small" />
              <el-button link type="danger" size="small" @click="caseForm.commands.splice(idx, 1)">
                <el-icon><Delete /></el-icon>
              </el-button>
            </div>
            <div style="font-size:11px;color:#94a3b8;margin:2px 0 4px 22px">
              <el-icon style="vertical-align:middle;color:#6366f1"><Monitor /></el-icon>
              填写相同「并行组名」的步骤将同时在独立终端中并发执行（用于需要双终端的场景，如终端1监控、终端2压测）
            </div>
            <el-button size="small" text type="primary" @click="caseForm.commands.push({ name:'', cmd:'', timeout:'', reboot:false, reboot_delay_sec:15, reboot_wait_sec:300, parallel_group:'', ignore_exit_code:false })">
              <el-icon><Plus /></el-icon> 添加步骤
            </el-button>
          </div>
        </template>

        <!-- 预期结果（断言） -->
        <div class="form-section-title">
          <span class="sec-num">2</span>预期结果（断言）
          <span class="sec-hint">可绑定到某个步骤，不绑定则针对所有步骤的合并输出</span>
        </div>
        <div class="assert-editor">
          <div v-for="(a, idx) in caseForm.assertions" :key="idx" class="assert-edit-row" style="flex-wrap:wrap;row-gap:4px">
            <!-- 绑定步骤选择 -->
            <el-select
              v-model="a.step_index"
              style="width:100px;flex-shrink:0"
              size="small"
              placeholder="全局"
              clearable
            >
              <el-option label="全局（所有步骤）" :value="null" />
              <el-option
                v-for="(cmd, si) in caseForm.commands"
                :key="si"
                :label="`Step ${si+1}${cmd.name ? ' '+cmd.name : ''}`"
                :value="si"
              />
            </el-select>
            <el-select v-model="a.type" style="width:110px;flex-shrink:0" size="small"
              @change="onAssertTypeChange(a)">
              <el-option label="退出码" value="exit_code" />
              <el-option label="输出包含" value="stdout_contains" />
              <el-option label="数值比较" value="numeric_compare" />
              <el-option label="正则匹配" value="regex_match" />
              <el-option label="变量比较" value="var_compare" />
            </el-select>
            <!-- 数值比较：operator 支持 >=、>、<=、< -->
            <el-select v-model="a.operator" style="width:76px;flex-shrink:0" size="small">
              <template v-if="a.type === 'numeric_compare'">
                <el-option label=">=" value=">=" />
                <el-option label=">"  value=">"  />
                <el-option label="<=" value="<=" />
                <el-option label="<"  value="<"  />
                <el-option label="==" value="==" />
              </template>
              <template v-else>
                <el-option label="==" value="==" />
                <el-option label="!=" value="!=" />
                <el-option label="包含" value="contains" />
                <el-option label="不含" value="not_contains" />
                <el-option label="匹配" value="matches" />
              </template>
            </el-select>
            <el-input v-model="a.expected" :placeholder="a.type==='numeric_compare'?'阈值（数字）':'期望值'"
              style="width:90px;flex-shrink:0" size="small" />
            <!-- 数值比较专属字段 -->
            <template v-if="a.type === 'numeric_compare'">
              <el-input v-model="a.unit" placeholder="单位(GB/W/°C)" style="width:80px;flex-shrink:0" size="small" />
              <el-input v-model="a.extract" placeholder="提取字段(如MemTotal_GB)" style="width:150px;flex-shrink:0" size="small" />
            </template>
            <el-input v-model="a.description" placeholder="说明（可选）" style="flex:1;min-width:80px" size="small" />
            <el-button link type="danger" size="small" @click="caseForm.assertions.splice(idx, 1)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </div>
          <el-button size="small" text type="primary" @click="caseForm.assertions.push({ type:'stdout_contains', operator:'contains', expected:'', description:'', step_index: null })">
            <el-icon><Plus /></el-icon> 添加预期结果
          </el-button>
        </div>
      </el-form>

      <template #footer>
        <el-button size="small" @click="showCaseDialog = false">取消</el-button>
        <el-button type="primary" size="small" @click="submitCase" :loading="savingCase">保存测例</el-button>
      </template>
    </el-dialog>

    <!-- 新建/编辑测试套弹窗 -->
    <el-dialog
      v-model="showSuiteDialog"
      :title="editingSuite?.id ? '编辑测试套' : '新建测试套'"
      width="680px"
      destroy-on-close
    >
      <el-form :model="suiteForm" label-width="90px" size="small" ref="suiteFormRef" :rules="suiteRules">
        <el-form-item label="名称" prop="name">
          <el-input v-model="suiteForm.name" placeholder="测试套名称，如：M50全量认证套件" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="suiteForm.description" type="textarea" :rows="2" placeholder="测试套描述" />
        </el-form-item>
        <el-form-item label="是否发布">
          <el-switch v-model="suiteForm.is_published" active-text="已发布" inactive-text="草稿" />
        </el-form-item>

        <!-- 软件包链接（全局参数） -->
        <div class="form-section-title">
          <span class="sec-num">P</span>软件包链接
          <span class="sec-hint">（可选）认证执行时自动使用这些链接</span>
        </div>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="驱动包 URL" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.driver_url" placeholder=".run 安装包" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="固件包 URL" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.firmware_url" placeholder=".bin 固件" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="Runtime URL" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.runtime_url" placeholder=".tar.gz" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="Docker 镜像" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.docker_img_url" placeholder=".tar 镜像包" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="示例包 URL" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.dadao_example_url" placeholder="大道示例包路径（可选）" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="揽月包 URL" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.lanyue_url" placeholder=".tar.gz" clearable />
            </el-form-item>
          </el-col>


          <el-col :span="12">
            <el-form-item label="LLM模型URL" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.llm_model_url" placeholder="如 Qwen3-8B-Q4.gguf" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="多模态模型" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.vl_model_url" placeholder="VL模型 .gguf" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="VL投影层" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.mmproj_url" placeholder="mmproj-*.gguf" clearable />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="Embedding" label-width="88px">
              <el-input v-model="suiteForm.pkg_links.embedding_url" placeholder="gte_Qwen2-*.gguf" clearable />
            </el-form-item>
          </el-col>

        </el-row>
      </el-form>
      <template #footer>
        <el-button size="small" @click="showSuiteDialog = false">取消</el-button>
        <el-button type="primary" size="small" @click="submitSuite" :loading="savingSuite">保存</el-button>
      </template>
    </el-dialog>

    <!-- 复制测试套弹窗（只复制配置，不含测例） -->
    <el-dialog
      v-model="showCloneSuiteDialog"
      title="复制测试套（仅复制配置）"
      width="440px"
      destroy-on-close
    >
      <el-form :model="cloneSuiteForm" label-width="80px" size="small">
        <el-form-item label="源套件">
          <span class="clone-src-name">{{ cloningSuite?.name }}</span>
          <el-tag type="info" size="small" style="margin-left:8px">测例不会复制</el-tag>
        </el-form-item>
        <el-form-item label="新套件名" required>
          <el-input
            v-model="cloneSuiteForm.name"
            placeholder="请输入新测试套名称"
            clearable
            @keyup.enter="submitCloneSuite"
          />
        </el-form-item>
        <el-form-item label="描述">
          <el-input
            v-model="cloneSuiteForm.description"
            type="textarea"
            :rows="2"
            placeholder="留空则继承源套件描述"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button size="small" @click="showCloneSuiteDialog = false">取消</el-button>
        <el-button type="primary" size="small" @click="submitCloneSuite" :loading="cloningsuiteLoading">
          确认复制
        </el-button>
      </template>
    </el-dialog>



    <!-- 复制测例到测试套弹窗（复制关系，每套独立副本） -->
    <el-dialog v-model="showAddCasesDialog" title="复制测例到本测试套（独立副本）" width="580px" destroy-on-close>
      <div class="clone-hint">
        <el-icon style="color:#6366f1;margin-right:4px"><InfoFilled /></el-icon>
        选择模板测例后，将复制为本测试套的独立副本。副本ID格式：<code>{{suitePrefix}}-TC001</code>，修改互不影响。
      </div>
      <el-input
        v-model="addCasesSearch"
        placeholder="搜索测例"
        size="small"
        clearable
        style="margin-bottom:10px"
      />
      <div class="add-cases-list">
        <el-checkbox-group v-model="addCasesSelected">
          <el-checkbox
            v-for="c in filteredTemplateCases"
            :key="c.case_id"
            :value="c.case_id"
            class="add-case-item"
          >
            <span class="tc-id-badge">{{ c.case_id }}</span>
            <span style="margin-left:6px">{{ c.name }}</span>
            <el-tag v-if="c.category" size="small" :type="catType(c.category)" style="margin-left:6px">{{ c.category }}</el-tag>
          </el-checkbox>
        </el-checkbox-group>
      </div>
      <template #footer>
        <el-button size="small" @click="showAddCasesDialog = false">取消</el-button>
        <el-button type="primary" size="small" @click="confirmCloneCases" :loading="savingSuite">
          <el-icon><CopyDocument /></el-icon> 复制到本套
        </el-button>
      </template>
    </el-dialog>



    <el-dialog v-model="showRecycleDialog" title="测例回收站" width="760px" destroy-on-close>
      <div class="recycle-toolbar">
        <el-button size="small" @click="loadRecycleCases" :loading="recycleLoading">刷新</el-button>
        <el-button size="small" type="warning" plain @click="cleanupExpiredRecycleCases" :loading="recycleCleaning">清理过期(7天)</el-button>
      </div>
      <el-table :data="recycleCases" size="small" v-loading="recycleLoading" empty-text="回收站暂无测例">
        <el-table-column prop="case_id" label="测例ID" min-width="130" show-overflow-tooltip />
        <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
        <el-table-column label="删除时间" min-width="160">
          <template #default="{ row }">{{ row.deleted_at ? fmtTime(row.deleted_at) : '-' }}</template>
        </el-table-column>
        <el-table-column label="剩余天数" width="90" align="center">
          <template #default="{ row }">{{ row.days_left ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="restoreRecycleCase(row)">恢复</el-button>
            <el-button link type="danger" size="small" @click="hardDeleteRecycleCase(row)">彻删</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="recycle-pagination">
        <el-pagination
          background
          layout="total, prev, pager, next"
          :total="recycleTotal"
          :page-size="recyclePageSize"
          :current-page="recyclePage"
          @current-change="onRecyclePageChange"
        />
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as XLSX from 'xlsx'
import {
  Files, FolderAdd, DocumentAdd, Search, Folder, Document,
  EditPen, Delete, FolderOpened, Plus, ArrowDown, InfoFilled, CopyDocument,
  Monitor, MagicStick, Check, List, DCaret,
} from '@element-plus/icons-vue'
import api from '@/api'

// ── 数据 ──────────────────────────────────────────────────────────────────────
const allSuites = ref([])   // TestSuite 列表
const allCases = ref([])    // TestCase 列表（全量）
const loadingTree = ref(false)
const treeSearch = ref('')

// 测试套折叠状态（key=suite.id, value=true 表示已折叠），持久化到 localStorage
const SUITE_COLLAPSE_KEY = 'tc_suite_collapsed'
const _loadCollapsed = () => {
  try {
    const arr = JSON.parse(localStorage.getItem(SUITE_COLLAPSE_KEY) || '[]')
    return new Set(Array.isArray(arr) ? arr : [])
  } catch { return new Set() }
}
const collapsedSuites = ref(_loadCollapsed())

// 套排序（用 localStorage 持久化，存 suite.id 数组）
const SUITE_ORDER_KEY = 'tc_suite_order'
const suiteOrderIds = ref((() => {
  try { return JSON.parse(localStorage.getItem(SUITE_ORDER_KEY) || '[]') } catch { return [] }
})())

// 拖拽状态
const draggingSuiteId = ref(null)
const dragOverSuiteId = ref(null)

// 当前选中节点
const selectedNode = ref(null)         // { type: 'suite'|'case', id?, case_id? }
const selectedSuiteData = ref(null)    // 选中的测试套完整数据
const selectedCaseData = ref(null)     // 选中的测例完整数据
const caseTab = ref('info')

// ── 新建/编辑弹窗 ─────────────────────────────────────────────────────────────
const showCaseDialog = ref(false)
const editingCase = ref(null)
const savingCase = ref(false)
const caseFormRef = ref(null)
const caseForm = reactive({
  case_id: '',
  name: '',
  description: '',
  category: '',
  timeout_sec: 60,
  retry_count: 0,
  applicable_platforms: [],
  variables: [],   // 变量定义：[{ name, default, description }]
  commands: [],
  assertions: [{ type: 'exit_code', operator: '==', expected: '0' }],
  suite_id: null,   // 归属测试套ID（新建时可选绑定）
  exec_mode: 'shell',        // shell / ai_judge
  nl_preconditions: '',      // 前置条件
  nl_steps: '',              // 操作步骤
  nl_expected: '',           // 预期结果
})
const caseRules = {
  case_id: [{ required: true, message: '请输入测例ID', trigger: 'blur' }],
  name: [{ required: true, message: '请输入测例名称', trigger: 'blur' }],
}

const showSuiteDialog = ref(false)
const editingSuite = ref(null)
const savingSuite = ref(false)
const suiteFormRef = ref(null)
const _emptyPkgLinks = () => ({
  driver_url: '', firmware_url: '', runtime_url: '', docker_img_url: '',
  dadao_example_url: '',
  lanyue_url: '', llm_model_url: '', vl_model_url: '', mmproj_url: '',
  embedding_url: '', algorithm_desc: '', stability_duration_min: 5,
})
const suiteForm = reactive({
  name: '', description: '', is_published: false,
  pkg_links: _emptyPkgLinks(),
})
const suiteRules = {
  name: [{ required: true, message: '请输入测试套名称', trigger: 'blur' }],
}

const showAddCasesDialog = ref(false)
const addCasesSearch = ref('')
const addCasesSelected = ref([])

const categories = ['硬件', '软件', '驱动', '固件', '功能', '性能', '稳定性']

// 导出 + 回收站
const showRecycleDialog = ref(false)

const recycleCases = ref([])
const recycleLoading = ref(false)
const recycleCleaning = ref(false)
const recycleTotal = ref(0)
const recyclePage = ref(1)
const recyclePageSize = ref(20)

// ── 计算属性 ──────────────────────────────────────────────────────────────────
const filteredSuites = computed(() => {
  if (!treeSearch.value) return allSuites.value
  const kw = treeSearch.value.toLowerCase()
  return allSuites.value.filter(s =>
    s.name.toLowerCase().includes(kw) ||
    (s.cases || []).some(c =>
      c.case_id.toLowerCase().includes(kw) ||
      c.name.toLowerCase().includes(kw)
    )
  )
})

// 按 suiteOrderIds 排序（拖拽后更新）
const orderedSuites = computed(() => {
  const suites = filteredSuites.value
  if (!suiteOrderIds.value.length) return suites
  const orderMap = {}
  suiteOrderIds.value.forEach((id, idx) => { orderMap[id] = idx })
  return [...suites].sort((a, b) => {
    const ia = orderMap[a.id] ?? 9999
    const ib = orderMap[b.id] ?? 9999
    return ia - ib
  })
})

// 当前选中套的名称前缀（用于复制时的ID拼接）
const suitePrefix = computed(() => {
  const name = selectedSuiteData.value?.name || ''
  return name.replace(/[^\w]/g, '').slice(0, 8) || `S${selectedSuiteData.value?.id || ''}`
})

// 已在测试套中的 case_id 集合
const assignedCaseIds = computed(() => {
  const set = new Set()
  allSuites.value.forEach(s => (s.case_ids || []).forEach(id => set.add(id)))
  return set
})

const unassignedCases = computed(() => {
  if (!treeSearch.value) {
    return allCases.value.filter(c => !assignedCaseIds.value.has(c.case_id))
  }
  const kw = treeSearch.value.toLowerCase()
  return allCases.value.filter(c =>
    !assignedCaseIds.value.has(c.case_id) &&
    (c.case_id.toLowerCase().includes(kw) || c.name.toLowerCase().includes(kw))
  )
})

const filteredAllCases = computed(() => {
  if (!addCasesSearch.value) return allCases.value
  const kw = addCasesSearch.value.toLowerCase()
  return allCases.value.filter(c =>
    c.case_id.toLowerCase().includes(kw) || c.name.toLowerCase().includes(kw)
  )
})

// 可作为模板的测例（排除本套自身的副本，通过前缀判断）
const filteredTemplateCases = computed(() => {
  const prefix = suitePrefix.value + '-'
  const base = allCases.value.filter(c => !c.case_id.startsWith(prefix))
  if (!addCasesSearch.value) return base
  const kw = addCasesSearch.value.toLowerCase()
  return base.filter(c =>
    c.case_id.toLowerCase().includes(kw) || c.name.toLowerCase().includes(kw)
  )
})

// ── 工具函数 ──────────────────────────────────────────────────────────────────
const pkgLinkLabels = {
  driver_url: '驱动包 URL',
  firmware_url: '固件包 URL',
  runtime_url: 'Runtime URL',
  docker_img_url: 'Docker 镜像',
  dadao_example_url: '大道示例包',
  lanyue_url: '揽月包 URL',
  llm_model_url: 'LLM 模型 URL',
  vl_model_url: '多模态模型',
  mmproj_url: 'VL 投影层',
  embedding_url: 'Embedding',
  algorithm_desc: '算法说明',
  stability_duration_min: '长稳时长(分)',
}

function hasPkgLinks(pkgLinks) {
  if (!pkgLinks) return false
  return Object.entries(pkgLinks).some(([k, v]) => k !== 'stability_duration_min' && v !== '' && v !== null && v !== undefined)
}

function catType(cat) {
  const map = { 硬件: 'info', 软件: '', 驱动: 'warning', 固件: 'warning', 功能: 'success', 性能: 'danger', 稳定性: '' }
  return map[cat] || ''
}

function fmtTime(t) {
  if (!t) return ''
  return new Date(t + (t.endsWith('Z') ? '' : 'Z')).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
  })
}

function unwrapApiData(data) {
  if (data && typeof data === 'object' && data.data && typeof data.data === 'object') {
    return data.data
  }
  return data
}

function getSuiteCases(suite) {
  const caseMap = Object.fromEntries(allCases.value.map(c => [c.case_id, c]))
  return (suite.case_ids || []).map(id => caseMap[id]).filter(Boolean)
}

function filterTree() {} // 响应式自动触发

// ── 数据加载 ──────────────────────────────────────────────────────────────────
async function loadData() {
  loadingTree.value = true
  try {
    const [sRes, cRes] = await Promise.all([
      api.get('/testcases/suites'),
      api.get('/testcases/cases'),
    ])
    const suitesData = unwrapApiData(sRes.data)
    const casesData = unwrapApiData(cRes.data)
    allSuites.value = (suitesData?.items || suitesData || [])
    allCases.value = (casesData?.items || casesData || [])
  } catch (e) {
    ElMessage.error('加载测例数据失败')
  } finally {
    loadingTree.value = false
  }
}


// ── 选中节点 ──────────────────────────────────────────────────────────────────
async function selectSuite(suite) {
  selectedNode.value = { type: 'suite', id: suite.id }
  caseTab.value = 'info'
  try {
    const res = await api.get(`/testcases/suites/${suite.id}`)
    selectedSuiteData.value = res.data
    selectedCaseData.value = null
  } catch {
    selectedSuiteData.value = suite
  }
}

function selectCase(c) {
  selectedNode.value = { type: 'case', case_id: c.case_id }
  selectedCaseData.value = c
  selectedSuiteData.value = null
  caseTab.value = 'info'
}

// ── 测例 CRUD ──────────────────────────────────────────────────────────────────
function _nextTcId() {
  // 从已有测例中找最大 TC_ 编号，生成下一个
  let max = 0
  allCases.value.forEach(c => {
    const m = c.case_id.match(/^TC[_-]?(\d+)$/i)
    if (m) max = Math.max(max, parseInt(m[1], 10))
  })
  return `TC_${String(max + 1).padStart(3, '0')}`
}

function openCaseDialog(c) {
  editingCase.value = c || null
  if (c) {
    // 编辑：找出该测例归属的测试套
    const belongSuite = allSuites.value.find(s => (s.case_ids || []).includes(c.case_id))
    Object.assign(caseForm, {
      case_id: c.case_id,
      name: c.name,
      description: c.description || '',
      category: c.category || '',
      timeout_sec: c.timeout_sec || 60,
      retry_count: c.retry_count || 0,
      applicable_platforms: [...(c.applicable_platforms || [])],
      variables: JSON.parse(JSON.stringify(c.variables || [])),
      commands: JSON.parse(JSON.stringify(c.commands || [])),
      assertions: JSON.parse(JSON.stringify(c.assertions || [{ type: 'exit_code', operator: '==', expected: '0' }])),
      suite_id: belongSuite?.id ?? null,
      exec_mode: c.exec_mode || 'shell',
      nl_preconditions: c.nl_preconditions || '',
      nl_steps: c.nl_steps || '',
      nl_expected: c.nl_expected || '',
    })
  } else {
    // 新建：若当前右侧选中了某测试套，默认归属到该套
    const defaultSuiteId = selectedNode.value?.type === 'suite' ? selectedNode.value.id : null
    Object.assign(caseForm, {
      case_id: _nextTcId(), name: '', description: '', category: '',
      timeout_sec: 60, retry_count: 0,
      applicable_platforms: [],
      variables: [],
      commands: [],
      assertions: [{ type: 'stdout_contains', operator: 'contains', expected: '', description: '' }],
      suite_id: defaultSuiteId,
      exec_mode: 'shell',
      nl_preconditions: '',
      nl_steps: '',
      nl_expected: '',
    })
  }
  showCaseDialog.value = true
}

// 当 type 改变时自动重置 operator 为合适的默认值
function onAssertTypeChange(a) {
  if (a.type === 'numeric_compare') {
    a.operator = '>='
    a.unit = a.unit || ''
    a.extract = a.extract || ''
  } else if (a.type === 'stdout_contains') {
    a.operator = 'contains'
  } else if (a.type === 'exit_code') {
    if (!a.operator || !['==', '!=', '>', '>=', '<', '<='].includes(a.operator)) {
      a.operator = '=='
    }
    if (a.expected === '' || a.expected === undefined || a.expected === null) {
      a.expected = '0'
    }
  }
}



async function submitCase() {
  await caseFormRef.value.validate()
  savingCase.value = true
  try {
    // 过滤掉空命令行；步骤超时留空表示不限时，不写入 timeout 字段
    const cleanCommands = caseForm.commands
      .filter(c => c.cmd?.trim())
      .map(c => {
        const item = { ...c, name: c.name || '', cmd: c.cmd.trim() }
        // 保留 parallel_group（去掉空字符串）
        if (!item.parallel_group || !item.parallel_group.trim()) {
          delete item.parallel_group
        } else {
          item.parallel_group = item.parallel_group.trim()
        }
        const timeoutText = String(c.timeout ?? '').trim()
        if (timeoutText) {
          const timeout = Number(timeoutText)
          if (Number.isFinite(timeout) && timeout > 0) {
            item.timeout = Math.floor(timeout)
          } else {
            delete item.timeout
          }
        } else {
          delete item.timeout
        }
        if (item.reboot) {
          item.reboot = true
          const delay = Number(item.reboot_delay_sec || 15)
          const wait = Number(item.reboot_wait_sec || 300)
          item.reboot_delay_sec = Number.isFinite(delay) && delay > 0 ? Math.floor(delay) : 15
          item.reboot_wait_sec = Number.isFinite(wait) && wait > 0 ? Math.floor(wait) : 300
        } else {
          delete item.reboot
          delete item.reboot_delay_sec
          delete item.reboot_wait_sec
        }
        return item
      })
    // 过滤掉空断言（expected 为空的条目）
    const cleanAssertions = caseForm.assertions.filter(a => a.expected?.trim() || a.type === 'exit_code')
    const payload = {
      case_id: caseForm.case_id,
      name: caseForm.name,
      description: caseForm.description || null,
      category: caseForm.category || null,
      timeout_sec: caseForm.timeout_sec,
      retry_count: caseForm.retry_count,
      applicable_platforms: caseForm.applicable_platforms,
      variables: caseForm.variables,
      commands: cleanCommands,
      assertions: cleanAssertions,
      exec_mode: 'shell',
      nl_preconditions: null,
      nl_steps: null,
      nl_expected: null,
    }
    // ── 处理测试套关联（必须在 rename/update 之前确定旧归属，否则 rename 后 allSuites 缓存已变）
    const targetSuiteId = caseForm.suite_id  // 目标测试套（可能为 null）
    let idBeforeRename = editingCase.value?.case_id || null  // 修改前的 case_id
    const oldSuite = idBeforeRename
      ? allSuites.value.find(s => (s.case_ids || []).includes(idBeforeRename))
      : null
    const oldSuiteId = oldSuite?.id ?? null

    if (editingCase.value?.case_id) {
      // 若 case_id 被修改，先执行 rename（含唯一性校验）
      // rename 接口会自动更新所有测试套中的引用，无需前端再操作"旧套件"
      const oldId = editingCase.value.case_id
      const idChanged = caseForm.case_id !== oldId
      if (idChanged) {
        try {
          await api.post(`/testcases/cases/${oldId}/rename`, { new_case_id: caseForm.case_id })
        } catch (e) {
          const msg = e?.response?.data?.detail || '测例ID冲突，请换一个ID'
          ElMessage.error(msg)
          savingCase.value = false
          return
        }
      }
      await api.put(`/testcases/cases/${caseForm.case_id}`, payload)
      ElMessage.success('测例已更新')
    } else {
      await api.post('/testcases/cases', payload)
      ElMessage.success('测例已创建')
    }

    // ── 套件关联变更（仅处理"切换套件"的情况）──────────────
    // 注意：rename 接口已自动同步旧套件中的 ID，这里只需处理跨套件移动
    const caseId = caseForm.case_id  // rename 后的最终 ID

    if (targetSuiteId !== oldSuiteId) {
      // 从旧测试套移除（rename 后 suite 里已是新 ID，用新 ID 过滤）
      if (oldSuiteId) {
        // 重新拉一次旧套件最新数据，避免用过时缓存
        const freshOld = await api.get(`/testcases/suites/${oldSuiteId}`)
        const newIds = (freshOld.data.case_ids || []).filter(id => id !== caseId)
        await api.put(`/testcases/suites/${oldSuiteId}`, { case_ids: newIds })
      }
      // 添加到新测试套
      if (targetSuiteId) {
        const freshNew = await api.get(`/testcases/suites/${targetSuiteId}`)
        const newIds = [...new Set([...(freshNew.data.case_ids || []), caseId])]
        await api.put(`/testcases/suites/${targetSuiteId}`, { case_ids: newIds })
      }
    }
    // ────────────────────────────────────────────────────

    showCaseDialog.value = false
    await loadData()
    // 选中保存后的测例
    const updated = allCases.value.find(c => c.case_id === caseId)
    if (updated) selectCase(updated)
    // 若目标测试套存在则刷新右侧详情
    if (targetSuiteId) {
      const updatedSuite = allSuites.value.find(s => s.id === targetSuiteId)
      if (updatedSuite) await selectSuite(updatedSuite)
    }
  } catch (e) {
    const msg = e?.response?.data?.detail || e?.message || '保存失败，请重试'
    ElMessage.error(msg)
  } finally {
    savingCase.value = false
  }
}

async function deleteCaseConfirm(c) {
  await ElMessageBox.confirm(`确认删除测例 "${c.case_id} ${c.name}"？删除后将进入回收站，7天后自动清理。`, '删除确认', { type: 'warning' })
  await api.delete(`/testcases/cases/${c.case_id}`)
  ElMessage.success('已移入回收站')
  selectedNode.value = null
  selectedCaseData.value = null
  await loadData()
}

// ── 测试套 CRUD ───────────────────────────────────────────────────────────────
function openSuiteDialog(s) {
  editingSuite.value = s || null
  if (s) {
    Object.assign(suiteForm, {
      name: s.name,
      description: s.description || '',
      is_published: s.is_published || false,
    })
    Object.assign(suiteForm.pkg_links, _emptyPkgLinks(), s.pkg_links || {})
  } else {
    Object.assign(suiteForm, { name: '', description: '', is_published: false })
    Object.assign(suiteForm.pkg_links, _emptyPkgLinks())
  }
  showSuiteDialog.value = true
}

async function submitSuite() {
  await suiteFormRef.value.validate()
  savingSuite.value = true
  try {
    const payload = {
      name: suiteForm.name,
      description: suiteForm.description,
      is_published: suiteForm.is_published,
      pkg_links: { ...suiteForm.pkg_links },
    }
    if (editingSuite.value?.id) {
      await api.put(`/testcases/suites/${editingSuite.value.id}`, payload)
      ElMessage.success('测试套已更新')
    } else {
      await api.post('/testcases/suites', { ...payload, case_ids: [] })
      ElMessage.success('测试套已创建')
    }
    showSuiteDialog.value = false
    await loadData()
    if (editingSuite.value) {
      const updated = allSuites.value.find(s => s.id === editingSuite.value.id)
      if (updated) await selectSuite(updated)
    }
  } finally {
    savingSuite.value = false
  }
}

async function deleteSuite(s) {
  await ElMessageBox.confirm(`确认删除测试套 "${s.name}"？`, '删除确认', { type: 'warning' })
  await api.delete(`/testcases/suites/${s.id}`)
  ElMessage.success('删除成功')
  if (selectedNode.value?.type === 'suite' && selectedNode.value.id === s.id) {
    selectedNode.value = null
    selectedSuiteData.value = null
  }
  await loadData()
}

// ── 复制测试套（仅配置，不含测例）─────────────────────────────────────────────
const showCloneSuiteDialog = ref(false)
const cloningSuite = ref(null)
const cloningsuiteLoading = ref(false)
const cloneSuiteForm = reactive({ name: '', description: '' })

function openCloneSuiteDialog(s) {
  cloningSuite.value = s
  cloneSuiteForm.name = `${s.name}-副本`
  cloneSuiteForm.description = s.description || ''
  showCloneSuiteDialog.value = true
}

async function submitCloneSuite() {
  if (!cloneSuiteForm.name.trim()) {
    ElMessage.warning('请输入新测试套名称')
    return
  }
  cloningsuiteLoading.value = true
  try {
    const res = await api.post(`/testcases/suites/${cloningSuite.value.id}/clone`, {
      name: cloneSuiteForm.name.trim(),
      description: cloneSuiteForm.description || cloningSuite.value.description || '',
    })
    ElMessage.success(`已复制为"${res.data.name}"`)
    showCloneSuiteDialog.value = false
    await loadData()
    // 自动选中新套件
    const newSuite = allSuites.value.find(s => s.id === res.data.id)
    if (newSuite) await selectSuite(newSuite)
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '复制失败')
  } finally {
    cloningsuiteLoading.value = false
  }
}



// ── 测试套添加/移除测例（复制模式）────────────────────────────────────────────
function openAddCasesToSuite() {
  if (!selectedSuiteData.value) return
  addCasesSearch.value = ''
  addCasesSelected.value = []   // 复制模式下不预选，让用户明确选择要复制的模板测例
  showAddCasesDialog.value = true
}

async function confirmCloneCases() {
  if (!selectedSuiteData.value || !addCasesSelected.value.length) {
    ElMessage.warning('请选择至少一个要复制的测例')
    return
  }
  savingSuite.value = true
  try {
    const res = await api.post(`/testcases/suites/${selectedSuiteData.value.id}/clone-cases`, {
      source_case_ids: addCasesSelected.value,
    })
    const addedIds = res.data?.added_case_ids || []
    ElMessage.success(`已复制 ${addedIds.length} 个测例到本测试套`)
    showAddCasesDialog.value = false
    await loadData()
    const updated = allSuites.value.find(s => s.id === selectedSuiteData.value.id)
    if (updated) await selectSuite(updated)
  } finally {
    savingSuite.value = false
  }
}

async function removeCaseFromSuite(c) {
  if (!selectedSuiteData.value) return
  const newIds = (selectedSuiteData.value.case_ids || []).filter(id => id !== c.case_id)
  await api.put(`/testcases/suites/${selectedSuiteData.value.id}`, { case_ids: newIds })
  ElMessage.success('已移除测例')
  await loadData()
  const updated = allSuites.value.find(s => s.id === selectedSuiteData.value.id)
  if (updated) await selectSuite(updated)
}

// ── 测试套拖拽排序 ────────────────────────────────────────────────────────────
// 测例拖拽排序（树形左侧）
const caseDragging = ref(null)   // { suiteId, caseId }
const caseDragOver = ref(null)   // { suiteId, caseId }

function onCaseDragStart(event, suite, c) {
  caseDragging.value = { suiteId: suite.id, caseId: c.case_id }
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', c.case_id)
  // 阻止触发测试套拖拽
  event.stopPropagation()
}

function onCaseDragOver(event, suite, c) {
  if (!caseDragging.value || caseDragging.value.suiteId !== suite.id) return
  if (c.case_id === caseDragging.value.caseId) return
  caseDragOver.value = { suiteId: suite.id, caseId: c.case_id }
  event.stopPropagation()
}

function onCaseDragLeave(event) {
  caseDragOver.value = null
}

async function onCaseDrop(event, suite, targetCase) {
  event.stopPropagation()
  const src = caseDragging.value
  if (!src || src.suiteId !== suite.id || src.caseId === targetCase.case_id) {
    caseDragging.value = null
    caseDragOver.value = null
    return
  }
  // 重排 case_ids
  const ids = [...(suite.case_ids || [])]
  const fromIdx = ids.indexOf(src.caseId)
  const toIdx = ids.indexOf(targetCase.case_id)
  if (fromIdx < 0 || toIdx < 0) return
  ids.splice(fromIdx, 1)
  ids.splice(toIdx, 0, src.caseId)
  caseDragging.value = null
  caseDragOver.value = null
  // 保存到后端
  try {
    await api.put(`/testcases/suites/${suite.id}`, { case_ids: ids })
    await loadData()
    // 若正在查看该测试套，刷新
    if (selectedSuiteData.value?.id === suite.id) {
      const updated = allSuites.value.find(s => s.id === suite.id)
      if (updated) await selectSuite(updated)
    }
  } catch (e) {
    ElMessage.error('排序保存失败')
  }
}

// 测例拖拽排序（右侧表格）
const tableDragFromIndex = ref(null)
const tableDragOverIndex = ref(null)

function onTableCaseDragStart(event, index) {
  tableDragFromIndex.value = index
  event.dataTransfer.effectAllowed = 'move'
  event.stopPropagation()
}

function onTableCaseDragOver(event, index) {
  if (tableDragFromIndex.value === null || tableDragFromIndex.value === index) return
  tableDragOverIndex.value = index
  event.stopPropagation()
}

async function onTableCaseDrop(event, toIndex) {
  event.stopPropagation()
  const fromIndex = tableDragFromIndex.value
  if (fromIndex === null || fromIndex === toIndex || !selectedSuiteData.value) {
    tableDragFromIndex.value = null
    tableDragOverIndex.value = null
    return
  }
  const ids = [...(selectedSuiteData.value.case_ids || [])]
  const [moved] = ids.splice(fromIndex, 1)
  ids.splice(toIndex, 0, moved)
  tableDragFromIndex.value = null
  tableDragOverIndex.value = null
  try {
    await api.put(`/testcases/suites/${selectedSuiteData.value.id}`, { case_ids: ids })
    await loadData()
    const updated = allSuites.value.find(s => s.id === selectedSuiteData.value.id)
    if (updated) await selectSuite(updated)
  } catch (e) {
    ElMessage.error('排序保存失败')
  }
}

// ── 命令步骤拖拽排序 ──────────────────────────────────────────────────────────
const cmdDraggingIndex = ref(null)
const cmdDragOverIndex = ref(null)

function onCmdStepDragStart(event, idx) {
  cmdDraggingIndex.value = idx
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', String(idx))
}

function onCmdStepDragOver(event, idx) {
  if (idx === cmdDraggingIndex.value) return
  cmdDragOverIndex.value = idx
}

function onCmdStepDrop(event, toIdx) {
  const fromIdx = cmdDraggingIndex.value
  cmdDraggingIndex.value = null
  cmdDragOverIndex.value = null
  if (fromIdx === null || fromIdx === toIdx) return
  const cmds = caseForm.commands
  const [moved] = cmds.splice(fromIdx, 1)
  cmds.splice(toIdx, 0, moved)
}

function onSuiteDragStart(event, suite) {
  draggingSuiteId.value = suite.id
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', String(suite.id))
}

function onSuiteDragOver(event, suite) {
  if (suite.id === draggingSuiteId.value) return
  dragOverSuiteId.value = suite.id
}

function onSuiteDragLeave(event) {
  dragOverSuiteId.value = null
}

function onSuiteDrop(event, targetSuite) {
  const srcId = draggingSuiteId.value
  const dstId = targetSuite.id
  if (!srcId || srcId === dstId) {
    draggingSuiteId.value = null
    dragOverSuiteId.value = null
    return
  }
  // 获取当前顺序（orderedSuites 是计算属性，需要基于已显示的套来更新）
  const current = orderedSuites.value.map(s => s.id)
  const fromIdx = current.indexOf(srcId)
  const toIdx = current.indexOf(dstId)
  if (fromIdx < 0 || toIdx < 0) return
  current.splice(fromIdx, 1)
  current.splice(toIdx, 0, srcId)
  suiteOrderIds.value = current
  try { localStorage.setItem(SUITE_ORDER_KEY, JSON.stringify(current)) } catch {}
  draggingSuiteId.value = null
  dragOverSuiteId.value = null
}

// ── 测试套折叠 ────────────────────────────────────────────────────────────────
function toggleSuiteCollapse(e, suiteId) {
  e.stopPropagation()
  const s = collapsedSuites.value
  if (s.has(suiteId)) {
    s.delete(suiteId)
  } else {
    s.add(suiteId)
  }
  // 触发响应式更新
  collapsedSuites.value = new Set(s)
  // 持久化到 localStorage
  try { localStorage.setItem(SUITE_COLLAPSE_KEY, JSON.stringify([...s])) } catch {}
}

function normalizeExportPayload(payload) {
  return {
    format: payload?.format || 'testcases_bundle_v1',
    test_suites: Array.isArray(payload?.test_suites) ? payload.test_suites : [],
    test_cases: Array.isArray(payload?.test_cases) ? payload.test_cases : [],
  }
}

function serializeForCell(v) {
  if (v === null || v === undefined) return ''
  if (Array.isArray(v) || typeof v === 'object') return JSON.stringify(v)
  return v
}

function parseJsonCell(v, fallback) {
  if (v === null || v === undefined || v === '') return fallback
  if (typeof v === 'string') {
    try {
      return JSON.parse(v)
    } catch {
      return fallback
    }
  }
  return v
}

function exportBundleToExcel(payload) {
  const wb = XLSX.utils.book_new()
  const suitesSheetRows = payload.test_suites.map((s) => ({
    name: s.name || '',
    description: s.description || '',
    is_published: !!s.is_published,
    platform_filters: serializeForCell(s.platform_filters || []),
    global_variables: serializeForCell(s.global_variables || []),
    pkg_links: serializeForCell(s.pkg_links || {}),
    case_ids: serializeForCell(s.case_ids || []),
    created_by: s.created_by || '',
  }))
  const casesSheetRows = payload.test_cases.map((c) => ({
    case_id: c.case_id || '',
    name: c.name || '',
    description: c.description || '',
    timeout_sec: c.timeout_sec ?? 60,
    retry_count: c.retry_count ?? 0,
    category: c.category || '',
    applicable_platforms: serializeForCell(c.applicable_platforms || []),
    variables: serializeForCell(c.variables || []),
    commands: serializeForCell(c.commands || []),
    assertions: serializeForCell(c.assertions || []),
    exec_mode: c.exec_mode || 'shell',
    nl_preconditions: c.nl_preconditions || '',
    nl_steps: c.nl_steps || '',
    nl_expected: c.nl_expected || '',
    created_by: c.created_by || '',
  }))

  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(suitesSheetRows), 'test_suites')
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(casesSheetRows), 'test_cases')
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet([{ format: payload.format, note: '请勿删除sheet名；JSON字段保持标准JSON字符串' }]), 'meta')
  return wb
}



async function exportTestcasesBundle() {
  try {
    const res = await api.get('/testcases/export')
    const raw = unwrapApiData(res.data)
    const payload = normalizeExportPayload(raw)
    const wb = exportBundleToExcel(payload)

    const now = new Date()
    const pad = (n) => String(n).padStart(2, '0')
    const filename = `testcases_bundle_${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.xlsx`
    XLSX.writeFile(wb, filename)
    ElMessage.success('导出成功（Excel）')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '导出失败')
  }
}

function triggerImportTestcasesBundle() {
  if (!importFileRef.value) {
    ElMessage.warning('导入控件未就绪，请刷新页面后重试')
    return
  }
  importFileRef.value.value = ''
  importFileRef.value.click()
}

async function onImportFileChange(event) {
  const file = event?.target?.files?.[0]
  if (!file) return
  try {
    let payload
    const lowerName = (file.name || '').toLowerCase()
    if (lowerName.endsWith('.xlsx') || lowerName.endsWith('.xls')) {
      const buf = await file.arrayBuffer()
      payload = parseExcelImportPayload(buf)
    } else {
      const text = await file.text()
      payload = JSON.parse(text)
      if (!payload?.format) payload.format = 'testcases_bundle_v1'
    }

    const res = await api.post('/testcases/import', payload)
    const data = res.data?.data || {}
    ElMessage.success(`导入完成：测试套 ${data.imported_suites ?? 0} 个，测例 ${data.imported_cases ?? 0} 个`)
    await loadData()
    if (showRecycleDialog.value) await loadRecycleCases()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '导入失败，请检查Excel/JSON格式')
  } finally {
    if (event?.target) event.target.value = ''
  }
}

async function openRecycleBinDialog() {
  showRecycleDialog.value = true
  recyclePage.value = 1
  await loadRecycleCases()
}

async function loadRecycleCases() {
  recycleLoading.value = true
  try {
    const res = await api.get('/testcases/recycle-bin/cases', {
      params: { page: recyclePage.value, page_size: recyclePageSize.value }
    })
    const data = unwrapApiData(res.data)
    recycleCases.value = data?.items || []
    recycleTotal.value = data?.total || 0
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '加载回收站失败')
  } finally {
    recycleLoading.value = false
  }
}


async function onRecyclePageChange(page) {
  recyclePage.value = page
  await loadRecycleCases()
}

async function restoreRecycleCase(row) {
  await api.post(`/testcases/recycle-bin/cases/${row.case_id}/restore`)
  ElMessage.success('恢复成功')
  await loadRecycleCases()
  await loadData()
}

async function hardDeleteRecycleCase(row) {
  await ElMessageBox.confirm(`确认彻底删除测例 "${row.case_id} ${row.name}"？此操作不可恢复。`, '彻底删除确认', { type: 'warning' })
  await api.delete(`/testcases/recycle-bin/cases/${row.case_id}`)
  ElMessage.success('已彻底删除')
  await loadRecycleCases()
  await loadData()
}

async function cleanupExpiredRecycleCases() {
  recycleCleaning.value = true
  try {
    const res = await api.post('/testcases/recycle-bin/cleanup')
    const removed = res.data?.data?.removed ?? 0
    ElMessage.success(`清理完成，已删除 ${removed} 条过期测例`)
    await loadRecycleCases()
    await loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '清理失败')
  } finally {
    recycleCleaning.value = false
  }
}

// ── 生命周期 ──────────────────────────────────────────────────────────────────
onMounted(loadData)
</script>

<style scoped>
/* ── 整体布局 ── */
.tc-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  overflow: hidden;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-radius: 12px;
  padding: 14px 20px;
  box-shadow: 0 1px 4px rgba(0,0,0,.06);
  border: 1px solid #e8edf3;
  flex-shrink: 0;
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
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  box-shadow: 0 4px 12px rgba(99,102,241,.35);
}

.page-title {
  font-size: 17px;
  font-weight: 700;
  color: #1e293b;
  margin: 0;
}

.page-sub {
  font-size: 12px;
  color: #94a3b8;
  margin: 2px 0 0;
}

.header-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.import-file-input {
  display: none;
}

.recycle-toolbar {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-bottom: 10px;
}

.recycle-pagination {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}

/* ── 三栏主体 ── */
.tc-body {
  flex: 1;
  display: flex;
  gap: 12px;
  overflow: hidden;
}

/* ── 左侧树 ── */
.tc-tree-panel {
  width: 280px;
  min-width: 220px;
  flex-shrink: 0;
  background: #fff;
  border-radius: 10px;
  border: 1px solid #e8edf3;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 1px 4px rgba(0,0,0,.05);
}

.tree-header {
  padding: 10px 12px;
  border-bottom: 1px solid #f0f4f8;
}

.tree-body {
  flex: 1;
  overflow-y: auto;
  padding: 6px 0;
}

.tree-group {
  margin-bottom: 2px;
  cursor: grab;
  transition: box-shadow 0.15s;
}

.tree-group.drag-over {
  box-shadow: 0 -2px 0 0 #6366f1;
  background: #f0f4ff;
  border-radius: 6px;
}

.tree-group:active { cursor: grabbing; }

/* 测例拖拽样式 */
.tree-case-node.case-drag-over {
  box-shadow: 0 -2px 0 0 #6366f1;
  background: #eef2ff;
  border-radius: 4px;
}
.drag-handle {
  opacity: 0.4;
  cursor: grab !important;
  flex-shrink: 0;
}
.tree-case-node:hover .drag-handle {
  opacity: 0.8;
}

/* 右侧表格拖拽 */
.table-drag-handle {
  cursor: grab;
  font-size: 14px;
  color: #94a3b8;
  user-select: none;
  display: inline-block;
  padding: 0 4px;
}
.table-drag-handle:hover { color: #6366f1; }
.table-drag-handle.table-drag-over {
  border-top: 2px solid #6366f1;
}

.tree-suite-node {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  cursor: pointer;
  border-radius: 6px;
  margin: 1px 6px;
  transition: background 0.15s;
  position: relative;
}

.tree-suite-node:hover { background: #f0f4f8; }
.tree-suite-node.active { background: #ede9fe; }
.tree-suite-node.unassigned-header { cursor: default; opacity: 0.7; }

.tree-case-node {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px 5px 28px;
  cursor: pointer;
  border-radius: 6px;
  margin: 1px 6px;
  transition: background 0.15s;
}

.tree-case-node:hover { background: #f8fafc; }
.tree-case-node.active { background: #e0f2fe; }

.node-icon { font-size: 14px; flex-shrink: 0; }
.folder-icon { color: #8b5cf6; }
.case-icon { color: #3b82f6; }

/* 折叠箭头 */
.collapse-arrow {
  font-size: 12px !important;
  color: #94a3b8;
  transition: transform 0.2s ease;
  cursor: pointer;
  padding: 2px;
  border-radius: 3px;
}
.collapse-arrow:hover { color: #4f8ef7; background: #eff6ff; }
.collapse-arrow.collapsed { transform: rotate(-90deg); }

.node-label {
  font-size: 12px;
  color: #374151;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.case-id-label {
  font-size: 11px;
  font-weight: 700;
  color: #3b82f6;
  background: #eff6ff;
  border-radius: 3px;
  padding: 1px 4px;
  flex-shrink: 0;
  font-family: monospace;
}

.node-count {
  font-size: 10px;
  background: #e0e7ff;
  color: #4f46e5;
  border-radius: 10px;
  padding: 1px 6px;
  font-weight: 600;
  flex-shrink: 0;
}

.cat-tag { flex-shrink: 0; font-size: 10px; }

.node-actions {
  display: none;
  gap: 4px;
  align-items: center;
}

.tree-suite-node:hover .node-actions { display: flex; }

.act-icon {
  font-size: 13px;
  color: #94a3b8;
  cursor: pointer;
  padding: 2px;
  border-radius: 3px;
  transition: color 0.15s;
}

.act-icon:hover { color: #4f8ef7; background: #eff6ff; }
.danger-icon:hover { color: #ef4444; background: #fef2f2; }

.clone-src-name { font-weight: 600; color: #1a1a2e; }

.tree-empty {
  text-align: center;
  padding: 40px 20px;
  color: #94a3b8;
  font-size: 12px;
}

/* ── 右侧详情 ── */
.tc-detail-panel {
  flex: 1;
  background: #fff;
  border-radius: 10px;
  border: 1px solid #e8edf3;
  overflow-y: auto;
  box-shadow: 0 1px 4px rgba(0,0,0,.05);
}

.detail-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #94a3b8;
  font-size: 13px;
  gap: 12px;
}

.detail-content {
  padding: 20px 24px;
}

.detail-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid #f1f5f9;
}

.dh-left {
  display: flex;
  align-items: center;
  gap: 14px;
}

.dh-icon {
  font-size: 28px;
}

.folder-color { color: #8b5cf6; }
.case-color { color: #3b82f6; }

.dh-left h3 {
  font-size: 15px;
  font-weight: 700;
  color: #1e293b;
  margin: 0 0 4px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.dh-sub {
  font-size: 12px;
  color: #94a3b8;
  margin: 0;
}

.dh-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

/* 测试套测例列表 */
.suite-cases-section {
  margin-top: 4px;
}

/* 软件包链接区 */
.suite-pkg-section {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid #f0f2f5;
}

.pkg-hint-bar {
  font-size: 11px;
  color: #8c8c8c;
  margin-bottom: 8px;
  line-height: 1.6;
}

.pkg-hint-bar code {
  background: #f0f0f0;
  border-radius: 3px;
  padding: 0 3px;
  font-family: 'Consolas', 'Monaco', monospace;
  color: #6366f1;
  font-size: 11px;
}

.pkg-grid {
  display: grid;
  grid-template-columns: 130px 1fr;
  gap: 6px 12px;
  background: #f8fafc;
  border: 1px solid #e8edf3;
  border-radius: 8px;
  padding: 10px 14px;
  font-size: 12px;
}

.pkg-label {
  color: #888;
  white-space: nowrap;
  line-height: 1.6;
}

.pkg-label-wrap {
  display: flex;
  flex-direction: column;
  gap: 1px;
  justify-content: center;
}

.pkg-param-name {
  display: inline-block;
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 10px;
  color: #6366f1;
  background: #f0f0ff;
  border: 1px solid #d9d8ff;
  border-radius: 3px;
  padding: 0 4px;
  line-height: 1.6;
  white-space: nowrap;
  width: fit-content;
}

.pkg-val {
  color: #1e293b;
  word-break: break-all;
  line-height: 1.6;
}

/* 弹窗分区标题 */
.form-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin: 16px 0 10px;
  padding-bottom: 6px;
  border-bottom: 1px solid #f0f2f5;
}

.sec-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  background: #6366f1;
  color: #fff;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
}

.sec-hint {
  font-size: 12px;
  color: #94a3b8;
  font-weight: 400;
}

.sc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.sc-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
}

/* 测例详情 Tabs */
.case-tabs {
  margin-top: 0;
}

.tab-badge {
  margin-left: 4px;
}

/* 基本信息网格 */
.info-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}

.info-item {
  background: #f8fafc;
  border: 1px solid #e8edf3;
  border-radius: 8px;
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.info-item.span-2 { grid-column: span 2; }

.info-item label {
  font-size: 10px;
  color: #94a3b8;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.info-item span {
  font-size: 12px;
  color: #1e293b;
  font-weight: 500;
}

.platform-tags { display: flex; flex-wrap: wrap; }
.empty-val { color: #c0c4cc; font-size: 12px; }
.mono { font-family: monospace; }
.time-em { color: #94a3b8; font-style: normal; margin-left: 6px; font-size: 11px; }

/* 命令步骤 */
.cmd-list { display: flex; flex-direction: column; gap: 8px; }

.cmd-card {
  background: #fafbff;
  border: 1px solid #e8edf3;
  border-radius: 8px;
  overflow: hidden;
}

.cmd-card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  background: #f0f4f8;
  font-size: 12px;
}

.cmd-step {
  background: #4f8ef7;
  color: #fff;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
}

.cmd-name { color: #374151; font-weight: 500; }

.cmd-parallel-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  background: #ede9fe;
  color: #6d28d9;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-weight: 600;
  flex-shrink: 0;
}

.cmd-code {
  margin: 0;
  padding: 8px 12px;
  font-size: 12px;
  font-family: 'Consolas', monospace;
  color: #1e293b;
  background: transparent;
  white-space: pre-wrap;
  word-break: break-all;
}

.cmd-note { padding: 4px 12px; font-size: 11px; color: #94a3b8; border-top: 1px dashed #e8edf3; }

/* 断言 */
.assert-list { display: flex; flex-direction: column; gap: 6px; }

.assert-card {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 5px 8px;
  background: #fafbff;
  border-radius: 6px;
  border: 1px solid #ede9fe;
  font-size: 12px;
}

.assert-step-badge {
  display: inline-block;
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #bae6fd;
  border-radius: 3px;
  padding: 0 5px;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.assert-step-global {
  background: #f1f5f9;
  color: #94a3b8;
  border-color: #e2e8f0;
}

.assert-type {
  background: #ede9fe;
  color: #6d28d9;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-weight: 600;
  flex-shrink: 0;
}

.assert-type.numeric-type {
  background: #dcfce7;
  color: #15803d;
}

.assert-op {
  background: #f3f4f6;
  color: #374151;
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 11px;
  font-family: monospace;
  flex-shrink: 0;
}

.assert-val { color: #1e293b; font-weight: 600; font-family: monospace; }
.assert-extract { color: #6366f1; font-size: 11px; font-family: monospace; }
.assert-desc { color: #94a3b8; font-size: 11px; }

.empty-hint { color: #c0c4cc; font-size: 12px; text-align: center; padding: 20px; }

/* 表格ID徽章 */
.tc-id-badge {
  display: inline-block;
  background: #eff6ff;
  color: #2563eb;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  padding: 1px 6px;
  font-family: monospace;
  border: 1px solid #dbeafe;
}

.tc-id-badge.large { font-size: 13px; }

/* ── 弹窗内编辑器 ── */
.form-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  font-weight: 700;
  color: #1a1a2e;
  padding: 10px 0 6px;
  border-bottom: 2px solid #f0f5ff;
  margin-bottom: 10px;
  margin-top: 4px;
}

.sec-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  background: #6366f1;
  color: #fff;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
}

.cmd-editor, .assert-editor, .var-editor {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 4px;
}

.cmd-edit-row, .assert-edit-row, .var-edit-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.drag-handle {
  cursor: grab;
  user-select: none;
  color: #94a3b8;
  font-size: 13px;
  letter-spacing: 1px;
}
.drag-handle:active { cursor: grabbing; }

.cmd-row-dragging {
  opacity: 0.4;
}

.cmd-row-drag-over {
  border: 2px dashed #6366f1 !important;
  background: #eef2ff !important;
  border-radius: 6px;
}

.var-empty-hint {
  font-size: 12px;
  color: #b0b8c8;
  padding: 4px 0;
}

.sec-hint {
  font-size: 11px;
  font-weight: normal;
  color: #94a3b8;
  margin-left: 6px;
}
.sec-hint code {
  background: #f0f4ff;
  color: #4f8ef7;
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 11px;
}

.step-num {
  font-size: 11px;
  font-weight: 700;
  color: #fff;
  background: #4f8ef7;
  border-radius: 50%;
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

/* 复制测例弹窗 */
.clone-hint {
  display: flex;
  align-items: center;
  background: #f0f4ff;
  border: 1px solid #c7d2fe;
  border-radius: 6px;
  padding: 8px 12px;
  margin-bottom: 12px;
  font-size: 12px;
  color: #374151;
  line-height: 1.5;
}

.clone-hint code {
  background: #e0e7ff;
  padding: 0 4px;
  border-radius: 3px;
  font-family: monospace;
  color: #4338ca;
}

/* 添加测例弹窗 */
.add-cases-list {
  max-height: 360px;
  overflow-y: auto;
  border: 1px solid #e8edf3;
  border-radius: 6px;
  padding: 8px;
}

.add-case-item {
  display: flex;
  align-items: center;
  width: 100%;
  padding: 6px 4px;
  border-bottom: 1px solid #f5f7fa;
}

.add-case-item:last-child { border-bottom: none; }

:deep(.el-tabs__header) { margin-bottom: 12px; }

/* AI 判题自然语言描述面板 */
.nl-desc-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 4px 0;
}
.nl-section {
  background: #fafbff;
  border: 1px solid #e8edf8;
  border-radius: 8px;
  padding: 14px 16px;
}
.nl-section-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #333;
  margin-bottom: 8px;
}
.nl-section-title .ai-hint {
  font-size: 11px;
  font-weight: 400;
  color: #6366f1;
  margin-left: 4px;
}
.nl-content {
  font-size: 13px;
  color: #444;
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
}
.nl-steps-content {
  background: #f0f7ff;
  border-radius: 4px;
  padding: 8px 12px;
}
.nl-expected-content {
  background: #f0f0ff;
  border-radius: 4px;
  padding: 8px 12px;
  color: #3730a3;
}
</style>
