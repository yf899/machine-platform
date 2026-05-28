<template>
  <div class="cert-platform">
    <!-- 顶部标题区 -->
    <div class="page-header">
      <div class="page-title">
        <div class="title-icon-wrap">
          <el-icon class="title-icon"><CircleCheck /></el-icon>
        </div>
        <div>
          <h1>IDH 认证平台</h1>
          <p>漫界® M50芯片第三方认证测试管理</p>
        </div>
      </div>
      <div class="header-right">
        <div class="stat-badges">
          <span class="stat-badge stat-total">共 {{ total }} 条</span>
          <span class="stat-badge stat-running" v-if="totalRunning > 0">
            {{ totalRunning }} 执行中
          </span>
          <span class="stat-badge stat-pass" v-if="totalPassed > 0">
            {{ totalPassed }} 已通过
          </span>
        </div>
        <!-- AI 设置按钮已隐藏 -->
        <el-button type="primary" @click="openCreateDialog" class="create-btn">
          <el-icon><Plus /></el-icon>新建认证任务
        </el-button>
      </div>
    </div>

    <!-- 任务列表 -->
    <el-card class="task-card" shadow="never">
      <template #header>
        <div class="card-header">
          <div class="card-header-left">
            <span class="card-title">认证任务列表</span>
          </div>
          <div class="header-filters">
            <el-input
              v-model="filterKeyword"
              placeholder="搜索机器名 / IP"
              clearable
              size="small"
              style="width:170px"
              @clear="filterKeyword=''"
            >
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-select
              v-model="filterCertResult"
              placeholder="全部状态"
              clearable
              size="small"
              style="width:110px"
            >
              <el-option label="通过认证" value="pass" />
              <el-option label="未通过" value="fail" />
              <el-option label="待评估" value="pending_eval" />
              <el-option label="进行中" value="running" />
              <el-option label="已取消" value="cancelled" />
            </el-select>
            <el-button size="small" circle @click="loadTasks" :loading="loadingTasks" title="刷新">
              <el-icon><Refresh /></el-icon>
            </el-button>
          </div>
        </div>
      </template>

      <el-table
        :data="filteredTasks"
        v-loading="loadingTasks"
        empty-text="暂无认证任务"
        row-key="id"
        size="small"
        border
        :row-class-name="tableRowClass"
        :header-cell-style="{ background:'#f0f4ff', color:'#1a1a2e', fontWeight:600, fontSize:'12px', padding:'10px 0' }"
        :cell-style="{ padding:'9px 0', fontSize:'12px' }"
        style="width:100%"
        @header-dragend="onColResize"
      >
        <el-table-column prop="id" label="ID" :width="colWidths.id" align="center" fixed="left" resizable>
          <template #default="{ row }">
            <span class="id-badge">#{{ row.id }}</span>
          </template>
        </el-table-column>
        <el-table-column label="被测机器" :width="colWidths.machine" fixed="left" resizable>
          <template #default="{ row }">
            <div class="machine-cell">
              <span class="machine-name">{{ row.machine_name }}</span>
              <span class="machine-ip">{{ row.machine_ip }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="CPU" :width="colWidths.cpu" show-overflow-tooltip resizable>
          <template #default="{ row }">
            <span class="info-text">{{ row.machine_cpu || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作系统" :width="colWidths.os" show-overflow-tooltip resizable>
          <template #default="{ row }">
            <span class="info-text">{{ row.machine_os || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="内核版本" :width="colWidths.kernel" show-overflow-tooltip resizable>
          <template #default="{ row }">
            <span class="info-text mono">{{ row.machine_kernel || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="AI卡型号" :width="colWidths.gpu" show-overflow-tooltip resizable>
          <template #default="{ row }">
            <span class="info-text">{{ row.machine_gpu || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="测试算法" :width="colWidths.algo" show-overflow-tooltip resizable>
          <template #default="{ row }">
            <span class="algo-text">{{ getAlgorithmLabel(row.pkg_links) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" :width="colWidths.status" align="center" resizable>
          <template #default="{ row }">
            <span :class="['status-dot', `status-${row.status}`]"></span>
            <span class="status-label">{{ statusLabel(row.status) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="认证测例" :width="colWidths.cases" align="center" show-overflow-tooltip resizable>
          <template #default="{ row }">
            <template v-if="row.suite_name">
              <el-tag size="small" type="primary" style="max-width:160px;overflow:hidden;text-overflow:ellipsis">
                {{ row.suite_name }}
              </el-tag>
              <span class="cases-count"> {{ (row.selected_cases || []).length }} 项</span>
            </template>
            <span v-else class="cases-text">{{ (row.selected_cases || []).length ? (row.selected_cases || []).join(' ') : '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="进度 / 结果" :width="colWidths.progress" resizable>
          <template #default="{ row }">
            <div v-if="row.status === 'running'" class="progress-cell">
              <el-progress
                :percentage="row.progress"
                :stroke-width="5"
                status="active"
                :show-text="false"
                style="flex:1;min-width:80px"
              />
              <span class="progress-pct">{{ row.progress }}%</span>
              <span class="current-case">{{ row.current_case }}</span>
            </div>
            <div v-else class="result-summary">
              <span class="rs-pass"><i class="dot dot-pass"></i>{{ row.passed_cases }}</span>
              <span class="rs-fail"><i class="dot dot-fail"></i>{{ row.failed_cases }}</span>
              <span class="rs-skip"><i class="dot dot-skip"></i>{{ row.skipped_cases }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="认证结果" :width="colWidths.certResult" align="center" resizable>
          <template #default="{ row }">
            <template v-if="row.status === 'completed'">
              <span v-if="row.failed_cases === 0 && row.passed_cases > 0" class="cert-badge cert-pass">✓ 通过</span>
              <span v-else-if="row.failed_cases > 0" class="cert-badge cert-fail">✗ 未通过</span>
              <span v-else class="cert-badge cert-warn">待评估</span>
            </template>
            <span v-else-if="row.status === 'running'" class="cert-badge cert-running">进行中</span>
            <span v-else-if="row.status === 'cancelled'" class="cert-badge cert-cancel">已取消</span>
            <span v-else class="cert-badge cert-pending">—</span>
          </template>
        </el-table-column>
        <el-table-column prop="operator" label="操作人" :width="colWidths.operator" align="center" resizable>
          <template #default="{ row }">
            <span class="operator-tag">{{ row.operator || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" :width="colWidths.createdAt" resizable>
          <template #default="{ row }">
            <span class="time-text">{{ fmtTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="colWidths.actions" fixed="right" resizable>
          <template #default="{ row }">
            <div class="op-cell">
              <el-button link type="primary" size="small" @click="viewDetail(row)">详情</el-button>
              <el-divider direction="vertical" />
              <el-button link type="success" size="small" @click="viewReport(row)" v-if="row.status === 'completed'">报告</el-button>
              <el-button link size="small" style="color:#909399" @click="downloadReport(row)" v-if="row.status === 'completed'" title="导出HTML文件">导出</el-button>
              <el-button link type="warning" size="small" @click="cancelTask(row)" v-if="['pending','running'].includes(row.status)">取消</el-button>
              <el-button link type="primary" size="small" @click="retryTask(row)" v-if="['completed','failed','cancelled','interrupted'].includes(row.status)">重执行</el-button>
              <el-divider direction="vertical" />
              <el-button link type="danger" size="small" @click="deleteTask(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next"
          @current-change="loadTasks"
          @size-change="() => { page = 1; loadTasks() }"
          small
        />
      </div>
    </el-card>

    <!-- 新建任务弹窗 -->
    <el-dialog v-model="showCreateDialog" title="新建认证任务" width="720px" destroy-on-close>
      <el-form :model="createForm" label-width="100px" ref="createFormRef" :rules="createRules" size="small">

        <!-- 第一组：基本信息 -->
        <div class="form-section-title"><span class="sec-num">1</span>基本信息</div>
        <el-form-item label="被测机器" prop="machine_id">
          <el-select
            v-model="createForm.machine_id"
            filterable
            placeholder="请选择被测机器"
            style="width:100%"
            :loading="loadingMachines"
            no-data-text="暂无可用机器，请先在机器管理页添加机器"
          >
            <el-option
              v-for="m in machines"
              :key="m.id"
              :value="m.id"
              :label="`${m.name}（${m.ip}）`"
            >
              <div class="machine-opt">
                <span class="opt-name">{{ m.name }}</span>
                <span class="opt-sep">{{ m.ip }}</span>
                <span class="opt-cpu">{{ m.cpu_model }}</span>
                <el-tag :type="m.status === 'online' ? 'success' : 'danger'" size="small" effect="plain">
                  {{ m.status === 'online' ? '在线' : '离线' }}
                </el-tag>
              </div>
            </el-option>
          </el-select>
        </el-form-item>

        <!-- 认证测例（测试套下拉选择） -->
        <el-form-item label="认证测例" prop="selected_suite_id">
          <div style="width:100%">
            <el-select
              v-model="createForm.selected_suite_id"
              filterable
              clearable
              placeholder="请选择测试套"
              style="width:100%"
              :loading="loadingSuites"
              no-data-text="暂无测试套，请先在测例管理中创建"
              @change="onSuiteChange"
            >
              <el-option
                v-for="suite in availableSuites"
                :key="suite.id"
                :value="suite.id"
                :label="suite.name"
              >
                <div class="suite-opt">
                  <el-icon class="suite-opt-icon"><Folder /></el-icon>
                  <span class="suite-opt-name">{{ suite.name }}</span>
                  <span class="suite-opt-count">{{ (suite.case_ids || []).length }} 项测例</span>
                  <el-tag v-if="suite.is_published" type="success" size="small" style="margin-left:6px">已发布</el-tag>
                </div>
              </el-option>
            </el-select>
            <!-- 已选测试套的测例预览 -->
            <div v-if="createForm.selected_suite_id && selectedSuiteDetail" class="selected-suite-cases">
              <div class="sc-header-mini" style="display:flex;align-items:center;justify-content:space-between">
                <span><el-icon><Document /></el-icon>
                  选择执行的测例（已选 {{ createForm.selected_cases.length }} / {{ (selectedSuiteDetail.cases || []).length }}）：
                </span>
                <span style="font-size:12px">
                  <el-link type="primary" @click="selectAllCases(true)" style="font-size:12px;margin-right:8px">全选</el-link>
                  <el-link type="info" @click="selectAllCases(false)" style="font-size:12px">取消全选</el-link>
                </span>
              </div>
              <el-checkbox-group v-model="createForm.selected_cases"
                style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px">
                <el-checkbox
                  v-for="c in (selectedSuiteDetail.cases || [])"
                  :key="c.case_id"
                  :value="c.case_id"
                  style="margin:0;background:#f5f7fa;border-radius:4px;padding:2px 8px"
                >
                  <span style="font-size:12px">{{ c.case_id }} {{ c.name }}</span>
                </el-checkbox>
              </el-checkbox-group>
            </div>
            <div v-else-if="loadingCasePreview" class="sc-header-mini" style="margin-top:8px">
              <el-icon class="is-loading"><Refresh /></el-icon> 加载测例中...
            </div>
          </div>
        </el-form-item>

        <!-- 长稳时长覆盖（仅当测试套包含TC013时显示） -->
        <template v-if="createFormHasTC013">
          <div class="form-section-title"><span class="sec-num">2</span>长稳测试配置</div>
          <el-form-item label="运行时长" label-width="100px">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <el-input-number
                v-model="createForm.stability_duration_value"
                :min="1"
                :step="1"
                style="width:140px"
              />
              <el-select v-model="createForm.stability_duration_unit" style="width:90px">
                <el-option label="分钟" value="minute" />
                <el-option label="小时" value="hour" />
                <el-option label="天" value="day" />
              </el-select>
              <span style="color:#888;font-size:12px">
                约 {{ normalizedStabilityMinutes }} 分钟（测试套默认：{{ suiteDefaultDurationText }}）
              </span>
            </div>
          </el-form-item>
        </template>

      </el-form>
      <template #footer>
        <el-button size="small" @click="showCreateDialog = false">取消</el-button>
        <el-button type="primary" size="small" @click="submitCreate" :loading="creating">
          <el-icon><CircleCheck /></el-icon>开始认证
        </el-button>
      </template>
    </el-dialog>

    <!-- 任务详情弹窗 -->
    <el-dialog
      v-model="showDetailDialog"
      :title="`认证任务 #${detailTask?.id} — ${detailTask?.machine_name}`"
      width="900px"
      destroy-on-close
      class="detail-dialog"
      @close="onDetailDialogClose"
    >
      <div v-if="detailTask" class="detail-wrap">
        <!-- 任务概览卡片 -->
        <div class="detail-overview">
          <div class="overview-item">
            <label>被测机器</label>
            <span>{{ detailTask.machine_name }}<em class="ov-ip">{{ detailTask.machine_ip }}</em></span>
          </div>
          <div class="overview-item">
            <label>CPU</label>
            <span>{{ detailTask.machine_cpu || '—' }}</span>
          </div>
          <div class="overview-item">
            <label>操作系统</label>
            <span>{{ detailTask.machine_os || '—' }}</span>
          </div>
          <div class="overview-item">
            <label>内核版本</label>
            <span class="mono">{{ detailTask.machine_kernel || '—' }}</span>
          </div>
          <div class="overview-item">
            <label>AI卡型号</label>
            <span>{{ detailTask.machine_gpu || '—' }}</span>
          </div>
          <div class="overview-item">
            <label>操作人</label>
            <span>{{ detailTask.operator || '—' }}</span>
          </div>
          <div class="overview-item" v-if="detailHasStability && detailTask.pkg_links && detailTask.pkg_links.stability_duration_min">
            <label>长稳时长</label>
            <span><b>{{ formatDurationText(detailTask.pkg_links) }}</b></span>
          </div>
          <div class="overview-item">
            <label>状态</label>
            <span>
              <span :class="['status-dot', `status-${detailTask.status}`]"></span>
              {{ statusLabel(detailTask.status) }}
            </span>
          </div>
        </div>

        <!-- 进度条 -->
        <div v-if="detailTask.status === 'running'" class="detail-running-bar">
          <div class="running-info">
            <el-icon class="spin-icon"><Refresh /></el-icon>
            正在执行：<b>{{ detailTask.current_case }}</b>
          </div>
          <el-progress :percentage="detailTask.progress" status="active" :stroke-width="8" style="margin-top:8px" />
        </div>

        <!-- 结果汇总 -->
        <div class="result-bar" v-if="detailTask.status !== 'pending'">
          <span class="rb-item rb-pass"><b>{{ detailTask.passed_cases }}</b> 通过</span>
          <span class="rb-item rb-fail"><b>{{ detailTask.failed_cases }}</b> 失败</span>
          <span class="rb-item rb-skip"><b>{{ detailTask.skipped_cases }}</b> 跳过</span>
          <span class="rb-cert" v-if="detailTask.status==='completed'">
            <template v-if="detailTask.failed_cases===0 && detailTask.passed_cases>0">
              <span class="cert-badge cert-pass">✓ 通过认证</span>
            </template>
            <template v-else-if="detailTask.failed_cases>0">
              <span class="cert-badge cert-fail">✗ 未通过认证</span>
            </template>
            <template v-else>
              <span class="cert-badge cert-warn">待评估</span>
            </template>
          </span>
        </div>

        <!-- 用例结果表 -->
        <el-table :data="detailCaseResults" size="small" stripe style="margin-top:12px;border-radius:6px;overflow:hidden"
          :header-cell-style="{ background:'#f0f4ff', color:'#1a1a2e', fontWeight:600 }">
          <el-table-column prop="case_id" label="用例ID" width="120" align="center" show-overflow-tooltip />
          <el-table-column prop="case_name" label="用例名称" min-width="130" />
          <el-table-column label="结果" width="80" align="center">
            <template #default="{ row }">
              <span v-if="row.status === 'running'" class="result-pill rp-running" style="white-space:nowrap">
                <el-icon class="spin-icon" style="font-size:9px;margin-right:1px"><Refresh /></el-icon>执行中
              </span>
              <span v-else-if="row.status === 'cancelled' || row.result === 'cancelled'" class="result-pill rp-cancelled">已取消</span>
              <span v-else-if="row.status === 'interrupted' || row.result === 'Interrupted'" class="result-pill rp-interrupted">中断</span>
              <span v-else :class="['result-pill', `rp-${(row.result||'').toLowerCase()}`]">{{ row.result || '待执行' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="执行结果 / 判断依据" min-width="260">
            <template #default="{ row }">
              <!-- AI 判题模式：显示 AI 分析结论 -->
              <template v-if="row.metrics && row.metrics.ai_confidence !== undefined">
                <div class="ai-judge-cell">
                  <div class="ai-judge-summary">
                    <span class="ai-badge">AI判题</span>
                    <span class="ai-conf" :style="{color: row.metrics.ai_confidence>=0.8?'#52c41a':row.metrics.ai_confidence>=0.5?'#faad14':'#f5222d'}">
                      置信度 {{ Math.round(row.metrics.ai_confidence*100) }}%
                    </span>
                  </div>
                  <div class="ai-judge-text" v-if="row.metrics.ai_summary">{{ row.metrics.ai_summary }}</div>
                  <div class="ai-judge-detail" v-if="row.metrics.ai_analysis">{{ row.metrics.ai_analysis }}</div>
                  <div class="ai-judge-issues" v-if="row.metrics.ai_issues && row.metrics.ai_issues.length">
                    <div v-for="(issue, idx) in row.metrics.ai_issues" :key="idx" class="ai-issue-item">⚠ {{ issue }}</div>
                  </div>
                  <div class="ai-judge-suggest" v-if="row.metrics.ai_suggestions && row.metrics.ai_suggestions.length">
                    <div v-for="(s, idx) in row.metrics.ai_suggestions.slice(0,2)" :key="idx" class="ai-suggest-item">💡 {{ s }}</div>
                  </div>
                </div>
              </template>
              <!-- Shell 模式：显示 detail + error_msg -->
              <template v-else>
                <!-- 稳定性测例（category='稳定性'）：额外显示长稳运行时长进度 -->
                <template v-if="(row.category === '稳定性' || row.case_id === 'TC013') && row.metrics && row.metrics.duration_min">
                  <div class="stability-progress">
                    <div class="sp-header">
                      <span class="sp-label">长稳时长</span>
                      <span class="sp-value">
                        <b>{{ row.metrics.duration_min }}</b> 分钟
                        <template v-if="row.status === 'running'">
                          · <span style="color:#d46b08">运行中</span>
                        </template>
                        <template v-else-if="row.metrics.service_crashed">
                          · <span style="color:#cf1322">服务崩溃</span>
                        </template>
                      </span>
                    </div>
                    <div class="sp-metrics" v-if="row.metrics.max_temp_c || row.metrics.infer_fail_count !== undefined">
                      <span v-if="row.metrics.max_temp_c">最高温度 <b>{{ row.metrics.max_temp_c?.toFixed(1) }}°C</b></span>
                      <span v-if="row.metrics.infer_fail_count !== undefined">
                        推理失败 <b :style="{color: row.metrics.infer_fail_count > 0 ? '#cf1322' : '#52c41a'}">{{ row.metrics.infer_fail_count }}</b> 次
                      </span>
                      <span v-if="row.metrics.monitor_points">采样 <b>{{ row.metrics.monitor_points }}</b> 次</span>
                    </div>
                  </div>
                </template>
                <!-- 长稳测例执行中：展示实时步骤日志（raw_output 最后若干行），方便问题定位 -->
                <template v-if="(row.category === '稳定性' || row.case_id === 'TC013') && row.status === 'running' && row.raw_output">
                  <div class="stability-live-log">
                    <div class="slg-header">
                      <span class="slg-label">步骤执行日志</span>
                    </div>
                    <pre class="slg-pre">{{ stabilityLiveLog(row.raw_output) }}</pre>
                  </div>
                </template>
                <span v-if="row.status === 'interrupted' || row.result === 'Interrupted'" class="interrupted-reason-text">
                  {{ row.error_msg || '后端重启，执行中断' }}
                </span>
                <span v-else-if="row.result === 'Fail' && (row.detail || row.error_msg)" class="fail-reason-text">
                  {{ row.detail || row.error_msg }}
                </span>
                <span v-else-if="row.result === 'Fail'" class="fail-reason-text fail-reason-unknown">执行失败（无详情）</span>
                <span v-else-if="row.detail && row.category !== '稳定性' && row.case_id !== 'TC013'" class="pass-detail-text">{{ row.detail }}</span>
                <span v-else-if="row.detail" class="pass-detail-text">{{ row.detail }}</span>
                <span v-else-if="row.category !== '稳定性' && row.case_id !== 'TC013'" class="no-log">—</span>
              </template>
            </template>
          </el-table-column>
          <el-table-column label="耗时" width="72" align="center">
            <template #default="{ row }">
              <span class="mono">{{ row.duration ? row.duration.toFixed(1) + 's' : '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="日志" width="64" align="center">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="viewLog(row)" v-if="row.raw_output || row.raw_output_size > 0">查看</el-button>
              <span v-else class="no-log">—</span>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <template #footer>
        <el-button size="small" @click="showDetailDialog = false">关闭</el-button>
        <el-button size="small" style="color:#909399;border-color:#dcdfe6" @click="downloadReport(detailTask)" v-if="detailTask?.status === 'completed'">
          <el-icon><Download /></el-icon>导出报告
        </el-button>
        <el-button type="success" size="small" @click="viewReport(detailTask)" v-if="detailTask?.status === 'completed'">
          <el-icon><Document /></el-icon>查看完整报告
        </el-button>
      </template>
    </el-dialog>

    <!-- 原始日志弹窗 -->
    <el-dialog v-model="showLogDialog" :title="logTitle" width="860px" destroy-on-close>
      <div class="log-toolbar">
        <span class="log-meta" v-if="logTotalLines > 0">
          共 {{ logTotalLines }} 行
          <template v-if="logTotalBytes > 0">（{{ (logTotalBytes / 1024).toFixed(1) }} KB）</template>
          · 当前显示第 {{ logViewStart + 1 }}–{{ logViewEnd }} 行
        </span>
        <span class="log-meta" v-else-if="!logLoading">{{ logLines.length }} 行</span>
        <div class="log-toolbar-actions">
          <el-button size="small" :disabled="!logHasMoreBefore || logLoading" :loading="logLoading" @click="loadMoreLogBefore">
            ↑ 加载更早日志
          </el-button>
          <el-button size="small" @click="downloadLog">↓ 下载完整日志</el-button>
        </div>
      </div>
      <div class="log-pre-wrap" ref="logPreWrap">
        <div v-if="logLoading && logLines.length === 0" class="log-loading">加载中...</div>
        <pre v-else class="log-pre" ref="logPreEl">{{ logLines.join('\n') }}</pre>
      </div>
    </el-dialog>

    <!-- AI 判题 LLM 配置弹窗已隐藏 -->
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CircleCheck, Plus, Refresh, Document, Search, Folder, Link, Warning, Setting } from '@element-plus/icons-vue'
import api from '@/api'

// ── 列宽持久化 ────────────────────────────────────────────────────────────
const COL_WIDTH_KEY = 'cert_table_col_widths'

const DEFAULT_COL_WIDTHS = {
  id: 50, machine: 150, cpu: 110, os: 100, kernel: 100,
  gpu: 90, algo: 110, status: 76, cases: 85, progress: 190,
  certResult: 80, operator: 65, createdAt: 120, actions: 240,
}

// 列标题到 key 的映射（header-dragend 回调中用列标题匹配）
const COL_LABEL_MAP = {
  'ID': 'id', '被测机器': 'machine', 'CPU': 'cpu', '操作系统': 'os',
  '内核版本': 'kernel', 'AI卡型号': 'gpu', '测试算法': 'algo',
  '状态': 'status', '认证用例': 'cases', '进度 / 结果': 'progress',
  '认证结果': 'certResult', '操作人': 'operator', '创建时间': 'createdAt', '操作': 'actions',
}

function loadColWidths() {
  try {
    const saved = localStorage.getItem(COL_WIDTH_KEY)
    if (saved) {
      const merged = { ...DEFAULT_COL_WIDTHS, ...JSON.parse(saved) }
      // 操作列最小宽度兜底，避免旧缓存导致删除按钮被截断
      if (merged.actions < 240) merged.actions = 240
      return merged
    }
  } catch {}
  return { ...DEFAULT_COL_WIDTHS }
}

const colWidths = reactive(loadColWidths())

function onColResize(newWidth, _oldWidth, column) {
  const key = COL_LABEL_MAP[column.label]
  if (!key) return
  colWidths[key] = Math.round(newWidth)
  try {
    localStorage.setItem(COL_WIDTH_KEY, JSON.stringify({ ...colWidths }))
  } catch {}
}

// ── 状态 ──────────────────────────────────────────────────────────────────
const tasks = ref([])
const loadingTasks = ref(false)
const page = ref(1)
const pageSize = ref(10)
const total = ref(0)
const totalRunning = ref(0)
const totalPassed = ref(0)

// 过滤条件
const filterKeyword = ref('')
const filterCertResult = ref('')

const machines = ref([])
const loadingMachines = ref(false)

const allCases = ref([])

// 测试套（来自测例管理）
const availableSuites = ref([])
const loadingSuites = ref(false)
const selectedSuiteDetail = ref(null)

const showCreateDialog = ref(false)
const creating = ref(false)
const createFormRef = ref(null)

const createForm = reactive({
  machine_id: null,
  selected_suite_id: null,   // 选中的测试套ID
  selected_cases: [],        // 由测试套解析出的测例ID列表（提交给后端）
  stability_duration_value: 5, // 长稳时长数值（任务创建配置）
  stability_duration_unit: 'minute', // minute / hour / day
})

const loadingCasePreview = ref(false)

const createRules = {
  machine_id: [{ required: true, message: '请选择被测机器', trigger: 'change' }],
  selected_suite_id: [{
    required: true,
    message: '请选择认证测例（测试套）',
    trigger: 'change',
  }],
}

const showDetailDialog = ref(false)
const detailTask = ref(null)
const detailCaseResults = ref([])
let detailTimer = null

const showLogDialog = ref(false)
const logTitle = ref('')
const logLines = ref([])            // 分页模式下的行数组
const logLoading = ref(false)
const logTotalLines = ref(0)
const logTotalBytes = ref(0)
const logViewStart = ref(0)         // 当前视图第一行（0-based）
const logViewEnd = ref(0)           // 当前视图最后一行（1-based）
const logHasMoreBefore = ref(false)
const logResultId = ref(null)       // 当前查看的 result_id（分页用）
const logPreWrap = ref(null)

const LOG_PAGE_SIZE = 200           // 每次加载行数

// 软件包链接字段标签映射
const pkgLinkLabels = {
  driver_url: '驱动包 URL', firmware_url: '固件包 URL',
  runtime_url: 'Runtime URL', docker_img_url: 'Docker 镜像',
  dadao_example_url: '大道示例包',
  lanyue_url: '揽月包 URL', llm_model_url: 'LLM 模型 URL',
  vl_model_url: '多模态模型', mmproj_url: 'VL 投影层',
  embedding_url: 'Embedding', algorithm_desc: '算法说明',
  stability_duration_min: '长稳时长(分)',
}

// 当前选中测试套中有值的 pkg_links 条目
const suitePkgLinkEntries = computed(() => {
  const pkg = selectedSuiteDetail.value?.pkg_links || {}
  return Object.entries(pkgLinkLabels)
    .filter(([key]) => {
      const v = pkg[key]
      return key !== 'stability_duration_min' && v !== undefined && v !== null && v !== ''
    })
    .map(([key]) => [key, pkg[key]])
})

// 当前测试套是否包含稳定性测例（category = '稳定性'，不限于TC013）
const createFormHasTC013 = computed(() => {
  const cases = selectedSuiteDetail.value?.cases || []
  // 套件中的测例带 category 字段时直接判断；否则对 TC013 兜底
  return cases.some(c => (c.category === '稳定性') || (!c.category && c.case_id === 'TC013'))
})

// 详情弹窗任务是否包含稳定性测例（控制"长稳时长"行的显示）
const detailHasStability = computed(() =>
  detailCaseResults.value.some(r => r.category === '稳定性' || r.case_id === 'TC013')
)

const DURATION_UNIT_TEXT = { minute: '分钟', hour: '小时', day: '天' }
const DURATION_UNIT_FACTOR = { minute: 1, hour: 60, day: 1440 }

function normalizeDurationMinutes(value, unit) {
  const n = Number(value)
  const safeValue = Number.isFinite(n) && n > 0 ? n : 5
  const factor = DURATION_UNIT_FACTOR[unit] || 1
  return Math.max(1, Math.floor(safeValue * factor))
}

function deriveDurationFromPkg(pkg) {
  const rawUnit = String(pkg?.stability_duration_unit || 'minute').toLowerCase()
  const unit = ['minute', 'hour', 'day'].includes(rawUnit) ? rawUnit : 'minute'
  const rawValue = pkg?.stability_duration_value
  if (rawValue !== undefined && rawValue !== null && rawValue !== '') {
    const val = Number(rawValue)
    if (Number.isFinite(val) && val > 0) {
      return { value: val, unit }
    }
  }
  const m = Number(pkg?.stability_duration_min ?? 5)
  const safeMin = Number.isFinite(m) && m > 0 ? m : 5
  return { value: safeMin, unit: 'minute' }
}

const normalizedStabilityMinutes = computed(() =>
  normalizeDurationMinutes(createForm.stability_duration_value, createForm.stability_duration_unit)
)

const suiteDefaultDurationText = computed(() => {
  const d = deriveDurationFromPkg(selectedSuiteDetail.value?.pkg_links || {})
  return `${d.value} ${DURATION_UNIT_TEXT[d.unit] || '分钟'}`
})

function formatDurationText(pkg) {
  const d = deriveDurationFromPkg(pkg || {})
  const min = normalizeDurationMinutes(d.value, d.unit)
  return `${d.value} ${DURATION_UNIT_TEXT[d.unit] || '分钟'}（约 ${min} 分钟）`
}

// 详情弹窗中稳定性测例的长稳进度信息
const tc013Progress = computed(() => {
  const caseRow = detailCaseResults.value.find(
    r => r.category === '稳定性' || r.case_id === 'TC013'
  )
  if (!caseRow) return null
  const m = caseRow.metrics || {}
  if (!m.duration_min) return null
  const totalMin = m.duration_min
  const done = m.monitor_points || 0
  const total = Math.min(totalMin, done + (caseRow.status === 'running' ? 1 : 0)) // 估算
  const pct = totalMin > 0 ? Math.min(100, Math.round((done / Math.min(totalMin, done + 1)) * 100)) : 0
  return { totalMin, done, pct, crashed: m.service_crashed, maxTemp: m.max_temp_c }
})

/**
 * 从长稳测例的 raw_output 中提取最近的步骤执行日志用于实时展示。
 * 取最后 20 行，并截断到 800 字符以内，避免撑大表格单元格。
 */
function stabilityLiveLog(rawOutput) {
  if (!rawOutput) return ''
  const lines = rawOutput.split('\n')
  const tail = lines.slice(-20).join('\n')
  return tail.length > 800 ? '...\n' + tail.slice(-800) : tail
}

// ── 计算属性 ──────────────────────────────────────────────────────────────

/** 认证结果分类（与列表中的 tag 逻辑一致） */
function getCertResult(row) {
  if (row.status === 'running') return 'running'
  if (row.status === 'cancelled') return 'cancelled'
  if (row.status === 'completed') {
    if (row.failed_cases === 0 && row.passed_cases > 0) return 'pass'
    if (row.failed_cases > 0) return 'fail'
    return 'pending_eval'
  }
  return 'pending_eval'
}

const filteredTasks = computed(() => {
  let list = tasks.value
  const kw = filterKeyword.value.trim().toLowerCase()
  if (kw) {
    list = list.filter(t =>
      (t.machine_name || '').toLowerCase().includes(kw) ||
      (t.machine_ip || '').toLowerCase().includes(kw)
    )
  }
  if (filterCertResult.value) {
    list = list.filter(t => getCertResult(t) === filterCertResult.value)
  }
  return list
})

// ── 辅助函数 ──────────────────────────────────────────────────────────────
function tableRowClass({ row }) {
  if (row.status === 'running') return 'row-running'
  if (row.status === 'completed' && row.failed_cases === 0 && row.passed_cases > 0) return 'row-pass'
  if (row.status === 'completed' && row.failed_cases > 0) return 'row-fail'
  return ''
}

function statusType(status) {
  const map = { pending: 'info', running: 'warning', completed: 'success', failed: 'danger', cancelled: '', interrupted: 'warning' }
  return map[status] || 'info'
}

function statusLabel(status) {
  const map = { pending: '等待中', running: '执行中', completed: '已完成', failed: '失败', cancelled: '已取消', interrupted: '已中断' }
  return map[status] || status
}

function resultType(result) {
  const map = { Pass: 'success', Fail: 'danger', Skip: 'warning', '': 'info' }
  return map[result] || 'info'
}

function catType(cat) {
  const map = { 硬件: 'info', 软件: '', 驱动: 'warning', 固件: 'warning', 功能: 'success', 性能: 'danger', 稳定性: '' }
  return map[cat] || ''
}

function fmtTime(t) {
  if (!t) return '-'
  return new Date(t + (t.endsWith('Z') ? '' : 'Z')).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
  })
}

/** 从pkg_links提取算法描述，pkg_links可能是对象或JSON字符串 */
function getAlgorithmLabel(pkgLinks) {
  if (!pkgLinks) return '-'
  // 兼容字符串（JSON序列化后）
  let links = pkgLinks
  if (typeof links === 'string') {
    try { links = JSON.parse(links) } catch { return '-' }
  }
  if (links.algorithm_desc) return links.algorithm_desc
  const parts = []
  if (links.llm_model_url) {
    const filename = links.llm_model_url.split('/').pop().replace(/\.gguf$/i, '')
    if (filename) parts.push(filename)
  }
  if (links.vl_model_url) parts.push('VL')
  if (links.embedding_url) parts.push('Embedding')
  return parts.length ? parts.join('+') : '-'
}

// ── 数据加载 ──────────────────────────────────────────────────────────────
async function loadTasks() {
  loadingTasks.value = true
  try {
    const res = await api.get('/cert/tasks', { params: { page: page.value, page_size: pageSize.value } })
    // cert接口统一返回 {code, data: {total, items, ...}}
    const d = res.data?.data || res.data || {}
    tasks.value = d.items || []
    total.value = d.total || 0
    totalRunning.value = d.total_running ?? 0
    totalPassed.value = d.total_passed ?? 0
  } finally {
    loadingTasks.value = false
  }
}

async function loadMachines() {
  loadingMachines.value = true
  machines.value = []
  try {
    // 获取全量机器列表（最多1000台），与机器管理页同源
    const res = await api.get('/machines', { params: { page: 1, page_size: 1000 } })
    const d = res.data || {}
    machines.value = d.items || []
  } catch (e) {
    console.error('加载机器列表失败', e)
    ElMessage.error('加载机器列表失败，请刷新重试')
    machines.value = []
  } finally {
    loadingMachines.value = false
  }
}

async function loadCases() {
  try {
    const res = await api.get('/cert/cases')
    allCases.value = res.data?.data || res.data || []
  } catch (e) {
    allCases.value = []
  }
}

async function loadSuites() {
  loadingSuites.value = true
  try {
    const res = await api.get('/testcases/suites')
    availableSuites.value = (res.data?.items || res.data || [])
  } catch (e) {
    availableSuites.value = []
    ElMessage.error('加载测试套失败')
  } finally {
    loadingSuites.value = false
  }
}

async function onSuiteChange(suiteId) {
  selectedSuiteDetail.value = null
  createForm.selected_cases = []
  if (!suiteId) return
  loadingCasePreview.value = true
  try {
    const res = await api.get(`/testcases/suites/${suiteId}`)
    selectedSuiteDetail.value = res.data
    createForm.selected_cases = (res.data.cases || []).map(c => c.case_id)
    // 同步测试套的长稳默认时长（value/unit）
    const _d = deriveDurationFromPkg(res.data.pkg_links || {})
    createForm.stability_duration_value = _d.value
    createForm.stability_duration_unit = _d.unit
  } catch {
    const suite = availableSuites.value.find(s => s.id === suiteId)
    if (suite) {
      selectedSuiteDetail.value = suite
      createForm.selected_cases = suite.case_ids || []
      const _d = deriveDurationFromPkg(suite?.pkg_links || {})
      createForm.stability_duration_value = _d.value
      createForm.stability_duration_unit = _d.unit
    }
  } finally {
    loadingCasePreview.value = false
  }
}

// ── 新建任务 ──────────────────────────────────────────────────────────────
function selectAllCases(select) {
  if (select) {
    createForm.selected_cases = (selectedSuiteDetail.value?.cases || []).map(c => c.case_id)
  } else {
    createForm.selected_cases = []
  }
}

function openCreateDialog() {
  resetCreateForm()
  showCreateDialog.value = true
  // 每次打开对话框都重新拉取最新机器列表，实现与机器管理页数据联动
  loadMachines()
  loadSuites()
}



function resetCreateForm() {
  createForm.machine_id = null
  createForm.selected_suite_id = null
  createForm.selected_cases = []
  createForm.stability_duration_value = 5
  createForm.stability_duration_unit = 'minute'
  selectedSuiteDetail.value = null
}

async function submitCreate() {
  try {
    await createFormRef.value.validate()
  } catch {
    ElMessage.warning('请检查必填项')
    return
  }
  if (!createForm.selected_cases.length) {
    ElMessage.warning('所选测试套中没有测例，请重新选择')
    return
  }
  creating.value = true
  try {
    // 若测试套包含稳定性测例（category='稳定性'），通过pkg_links覆盖长稳时长
    const overridePkg = createFormHasTC013.value
      ? {
          stability_duration_min: normalizedStabilityMinutes.value,
          stability_duration_value: Number(createForm.stability_duration_value),
          stability_duration_unit: createForm.stability_duration_unit,
        }
      : null
    await api.post('/cert/tasks', {
      machine_id: createForm.machine_id,
      selected_cases: createForm.selected_cases,
      suite_id: createForm.selected_suite_id || null,
      suite_name: selectedSuiteDetail.value?.name || null,
      pkg_links: overridePkg,  // 含稳定性测例时传入，覆盖测试套默认时长
    })
    ElMessage.success('认证任务已创建，正在后台执行')
    showCreateDialog.value = false
    resetCreateForm()
    loadTasks()
  } catch (e) {
    const msg = e?.response?.data?.detail || e?.message || '创建失败，请重试'
    ElMessage.error(msg)
  } finally {
    creating.value = false
  }
}

// ── 任务操作 ──────────────────────────────────────────────────────────────
async function viewDetail(row) {
  // 先清除可能残留的旧轮询，避免旧 timer 覆盖当前弹窗内容
  if (detailTimer) {
    clearInterval(detailTimer)
    detailTimer = null
  }

  const res = await api.get(`/cert/tasks/${row.id}`)
  const d = res.data?.data || res.data || {}
  detailTask.value = d
  detailCaseResults.value = d.case_results || []
  showDetailDialog.value = true

  // 记录当前弹窗对应的任务 id，防止异步回调污染
  const currentTaskId = row.id

  if (d.status === 'running') {
    detailTimer = setInterval(async () => {
      // 若弹窗已关闭或切换到其他任务，停止轮询
      if (!showDetailDialog.value || detailTask.value?.id !== currentTaskId) {
        clearInterval(detailTimer)
        detailTimer = null
        return
      }
      const r2 = await api.get(`/cert/tasks/${currentTaskId}`)
      const d2 = r2.data?.data || r2.data || {}
      detailTask.value = d2
      detailCaseResults.value = d2.case_results || []
      loadTasks()
      if (d2.status !== 'running') {
        clearInterval(detailTimer)
        detailTimer = null
      }
    }, 3000)
  }
}

function onDetailDialogClose() {
  // 弹窗关闭时停止轮询，防止后续赋值影响下次打开
  if (detailTimer) {
    clearInterval(detailTimer)
    detailTimer = null
  }
}

function viewReport(row) {
  if (!row) return
  const token = localStorage.getItem('token')
  window.open(`/api/v1/cert/tasks/${row.id}/report?token=${encodeURIComponent(token || '')}`, '_blank')
}

function downloadReport(row) {
  if (!row) return
  const token = localStorage.getItem('token')
  const a = document.createElement('a')
  a.href = `/api/v1/cert/tasks/${row.id}/report?token=${encodeURIComponent(token || '')}&download=1`
  a.download = `cert_report_task${row.id}.html`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
}

async function cancelTask(row) {
  await ElMessageBox.confirm(`确认取消任务 #${row.id}？`, '取消确认', { type: 'warning' })
  await api.post(`/cert/tasks/${row.id}/cancel`)
  ElMessage.success('任务已取消')
  loadTasks()
}

async function deleteTask(row) {
  await ElMessageBox.confirm(`确认删除任务 #${row.id}？删除后无法恢复。`, '删除确认', { type: 'warning' })
  await api.delete(`/cert/tasks/${row.id}`)
  ElMessage.success('删除成功')
  loadTasks()
}

async function retryTask(row) {
  await ElMessageBox.confirm(
    `确认重新执行任务 #${row.id}？将清空原有执行结果并重新开始。`,
    '重新执行确认',
    { type: 'warning' }
  )
  await api.post(`/cert/tasks/${row.id}/retry`)
  ElMessage.success('任务已重新开始执行')
  loadTasks()
}

async function cloneTask(row) {
  await ElMessageBox.confirm(
    `确认复制任务 #${row.id}？将以相同配置新建一个认证任务并立即执行。`,
    '复制任务确认',
    { type: 'info' }
  )
  const res = await api.post(`/cert/tasks/${row.id}/clone`)
  const newId = res.data?.id || res.data?.data?.id || '?'
  ElMessage.success(`复制成功，新任务 #${newId} 已开始执行`)
  loadTasks()
}

async function viewLog(row) {
  logTitle.value = `[${row.case_id}] ${row.case_name} — 原始日志`
  logLines.value = []
  logTotalLines.value = 0
  logTotalBytes.value = 0
  logViewStart.value = 0
  logViewEnd.value = 0
  logHasMoreBefore.value = false
  logResultId.value = row.id

  showLogDialog.value = true

  // 若后端已内联返回（小日志，raw_output 有值）
  if (row.raw_output) {
    const lines = (row.raw_output || '').split('\n')
    logLines.value = lines
    logTotalLines.value = lines.length
    logTotalBytes.value = new Blob([row.raw_output]).size
    logViewStart.value = 0
    logViewEnd.value = lines.length
    logHasMoreBefore.value = false
    return
  }

  // 大日志：通过专用接口分页加载最后 LOG_PAGE_SIZE 行
  await _fetchLogPage(row.id, -LOG_PAGE_SIZE, LOG_PAGE_SIZE, 'init')
}

async function _fetchLogPage(resultId, offset, limit, mode) {
  logLoading.value = true
  try {
    const res = await api.get(`/cert/case-result/${resultId}/log`, {
      params: { offset, limit }
    })
    const d = res.data?.data
    if (!d) return
    logTotalLines.value = d.total_lines
    logTotalBytes.value = d.total_bytes

    if (mode === 'init') {
      logLines.value = d.lines
      logViewStart.value = d.offset
      logViewEnd.value = d.offset + d.lines.length
    } else if (mode === 'prepend') {
      logLines.value = [...d.lines, ...logLines.value]
      logViewStart.value = d.offset
      // logViewEnd 不变
    }
    logHasMoreBefore.value = d.has_more_before

    // 初次加载滚动到底部
    if (mode === 'init') {
      await nextTick()
      if (logPreWrap.value) logPreWrap.value.scrollTop = logPreWrap.value.scrollHeight
    }
  } catch (e) {
    ElMessage.error('加载日志失败')
  } finally {
    logLoading.value = false
  }
}

async function loadMoreLogBefore() {
  if (!logResultId.value || !logHasMoreBefore.value) return
  const newOffset = Math.max(0, logViewStart.value - LOG_PAGE_SIZE)
  const newLimit = logViewStart.value - newOffset
  if (newLimit <= 0) return
  // 记录当前滚动高度，加载完后保持位置
  const wrap = logPreWrap.value
  const prevScrollHeight = wrap ? wrap.scrollHeight : 0
  await _fetchLogPage(logResultId.value, newOffset, newLimit, 'prepend')
  await nextTick()
  if (wrap) wrap.scrollTop = wrap.scrollHeight - prevScrollHeight
}

async function downloadLog() {
  if (!logResultId.value) return
  try {
    const res = await api.get(`/cert/case-result/${logResultId.value}/log`, {
      params: { offset: 0, limit: 999999 }
    })
    const d = res.data?.data
    if (!d) return
    const text = d.lines.join('\n')
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${logTitle.value.replace(/[[\]]/g, '').trim()}.log`
    a.click()
    URL.revokeObjectURL(url)
  } catch {
    ElMessage.error('下载失败')
  }
}

// ── 生命周期 ──────────────────────────────────────────────────────────────
let autoRefreshTimer = null

onMounted(() => {
  loadTasks()
  loadCases()
  autoRefreshTimer = setInterval(() => {
    if (tasks.value.some(t => t.status === 'running')) {
      loadTasks()
    }
  }, 10000)
})

onUnmounted(() => {
  if (autoRefreshTimer) clearInterval(autoRefreshTimer)
  if (detailTimer) clearInterval(detailTimer)
})

// ── LLM 配置 ──────────────────────────────────────────────────────────────
const showLLMDialog = ref(false)
const llmLoading = ref(false)
const llmSaving = ref(false)
const llmForm = reactive({
  LLM_BASE_URL: '',
  LLM_API_KEY: '',
  LLM_MODEL: '',
  LLM_TIMEOUT: 120,
  LLM_MAX_OUTPUT_TOKENS: 1024,
})

async function openLLMSettings() {
  showLLMDialog.value = true
  llmLoading.value = true
  try {
    const res = await api.get('/system/config')
    const cfg = res.data || {}
    llmForm.LLM_BASE_URL = cfg.LLM_BASE_URL?.value || ''
    llmForm.LLM_API_KEY = cfg.LLM_API_KEY?.value || ''
    llmForm.LLM_MODEL = cfg.LLM_MODEL?.value || ''
    llmForm.LLM_TIMEOUT = parseInt(cfg.LLM_TIMEOUT?.value) || 120
    llmForm.LLM_MAX_OUTPUT_TOKENS = parseInt(cfg.LLM_MAX_OUTPUT_TOKENS?.value) || 1024
  } catch (e) {
    ElMessage.error('加载 LLM 配置失败')
  } finally {
    llmLoading.value = false
  }
}

async function saveLLMSettings() {
  llmSaving.value = true
  try {
    await api.patch('/system/config', {
      LLM_BASE_URL: llmForm.LLM_BASE_URL,
      LLM_API_KEY: llmForm.LLM_API_KEY,
      LLM_MODEL: llmForm.LLM_MODEL,
      LLM_TIMEOUT: llmForm.LLM_TIMEOUT,
      LLM_MAX_OUTPUT_TOKENS: llmForm.LLM_MAX_OUTPUT_TOKENS,
    })
    ElMessage.success('LLM 配置已保存，立即生效')
    showLLMDialog.value = false
  } catch (e) {
    const msg = e?.response?.data?.detail || '保存失败'
    ElMessage.error(msg)
  } finally {
    llmSaving.value = false
  }
}
</script>

<style scoped>
/* ═══════════════════════════════════════════════
   布局骨架
═══════════════════════════════════════════════ */
.cert-platform {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow: hidden;
  background: #f5f7fb;
  padding: 16px;
  box-sizing: border-box;
}

/* ═══════════════════════════════════════════════
   顶部标题栏
═══════════════════════════════════════════════ */
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  padding: 14px 20px;
  border-radius: 8px;
  box-shadow: 0 1px 4px rgba(0,0,0,.07);
  flex-shrink: 0;
}

.page-title {
  display: flex;
  align-items: center;
  gap: 12px;
}

.title-icon-wrap {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: linear-gradient(135deg, #1890ff 0%, #096dd9 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.title-icon {
  font-size: 22px;
  color: #fff !important;
}

.page-title h1 {
  font-size: 16px;
  font-weight: 700;
  color: #1a1a1a;
  margin: 0;
  line-height: 1.3;
}

.page-title p {
  font-size: 11px;
  color: #999;
  margin: 2px 0 0;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

/* 统计徽章 */
.stat-badges {
  display: flex;
  gap: 6px;
}

.stat-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 20px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.3px;
}

.stat-total {
  background: #f0f5ff;
  color: #2f54eb;
  border: 1px solid #d6e4ff;
}

.stat-running {
  background: #fff7e6;
  color: #d46b08;
  border: 1px solid #ffe7ba;
  animation: badge-pulse 2s ease-in-out infinite;
}

.stat-pass {
  background: #f2fbee;
  color: #5a9e3a;
  border: 1px solid #c5e3b3;
}

@keyframes badge-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.7; }
}

.create-btn {
  background: linear-gradient(135deg, #1890ff, #096dd9) !important;
  border: none !important;
  border-radius: 6px !important;
  font-weight: 600 !important;
  padding: 8px 16px !important;
  height: 34px !important;
  letter-spacing: 0.3px;
}

/* ═══════════════════════════════════════════════
   任务卡片 / 表格
═══════════════════════════════════════════════ */
.task-card {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  border-radius: 8px !important;
  box-shadow: 0 1px 4px rgba(0,0,0,.07) !important;
}

.task-card :deep(.el-card__header) {
  padding: 10px 16px;
  border-bottom: 1px solid #f0f0f0;
}

.task-card :deep(.el-card__body) {
  flex: 1;
  overflow: auto;
  padding: 0 12px 12px;
}

/* 表格自适应横向滚动 */
.task-card :deep(.el-table) {
  overflow-x: auto;
}

.task-card :deep(.el-table td .cell),
.task-card :deep(.el-table th .cell) {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 行状态背景色 */
.task-card :deep(.row-running) {
  background: #fffbf0 !important;
}
.task-card :deep(.row-running:hover > td) {
  background: #fff3d6 !important;
}
.task-card :deep(.row-pass) {
  background: #f4fbf0 !important;
}
.task-card :deep(.row-pass:hover > td) {
  background: #e8f5e0 !important;
}
.task-card :deep(.row-fail) {
  background: #fdf4f3 !important;
}
.task-card :deep(.row-fail:hover > td) {
  background: #f8e8e6 !important;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  font-size: 13px;
  font-weight: 700;
  color: #1a1a2e;
}

.header-filters {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* ID 徽章 */
.id-badge {
  display: inline-block;
  background: #f0f4ff;
  color: #2f54eb;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  font-family: monospace;
  padding: 1px 6px;
  border: 1px solid #d6e4ff;
}

/* 机器信息单元格 */
.machine-cell {
  display: flex;
  flex-direction: column;
  line-height: 1.4;
  min-width: 0;
}

.machine-name {
  font-size: 12px;
  font-weight: 600;
  color: #1a1a2e;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.machine-ip {
  font-size: 10px;
  color: #999;
  font-family: monospace;
}

.info-text {
  font-size: 12px;
  color: #555;
}

.info-text.mono {
  font-family: monospace;
  font-size: 11px;
}

.algo-text {
  font-size: 11px;
  color: #1890ff;
  font-weight: 500;
}

/* 状态点 */
.status-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-right: 4px;
  vertical-align: middle;
  flex-shrink: 0;
}

.status-pending     { background: #bfbfbf; }
.status-running     { background: #fa8c16; box-shadow: 0 0 0 3px rgba(250,140,22,.2); animation: dot-pulse 1.5s ease-in-out infinite; }
.status-completed   { background: #73b55a; }
.status-failed      { background: #d9736b; }
.status-cancelled   { background: #d9d9d9; }
.status-interrupted { background: #ffa940; }

@keyframes dot-pulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(250,140,22,.4); }
  50%       { box-shadow: 0 0 0 5px rgba(250,140,22,.0); }
}

.status-label {
  font-size: 12px;
  color: #555;
  vertical-align: middle;
}

/* 认证用例 */
.cases-text {
  font-family: monospace;
  font-size: 11px;
  color: #555;
  letter-spacing: 0.5px;
}

.cases-count {
  font-size: 11px;
  color: #94a3b8;
  margin-left: 4px;
}



/* 进度单元格 */
.progress-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  overflow: hidden;
}

.progress-pct {
  font-size: 11px;
  font-weight: 600;
  color: #fa8c16;
  flex-shrink: 0;
  min-width: 30px;
}

.current-case {
  font-size: 10px;
  color: #aaa;
  flex-shrink: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 70px;
}

/* 结果汇总 */
.result-summary {
  display: flex;
  gap: 6px;
  align-items: center;
}

.rs-pass, .rs-fail, .rs-skip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 12px;
  font-weight: 600;
}

.rs-pass { color: #5a9e3a; }
.rs-fail { color: #b85450; }
.rs-skip { color: #8c8c8c; }

.dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.dot-pass { background: #73b55a; }
.dot-fail { background: #d9736b; }
.dot-skip { background: #bfbfbf; }

/* 认证结果徽章 */
.cert-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 20px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
  letter-spacing: 0.3px;
}

.cert-pass    { background: #f2fbee; color: #5a9e3a; border: 1px solid #c5e3b3; }
.cert-fail    { background: #fdf3f2; color: #b85450; border: 1px solid #e8b5b2; }
.cert-warn    { background: #fffbe6; color: #ad6800; border: 1px solid #ffe58f; }
.cert-running { background: #fff7e6; color: #d46b08; border: 1px solid #ffd591; }
.cert-cancel  { background: #f5f5f5; color: #8c8c8c; border: 1px solid #d9d9d9; }
.cert-pending { color: #bfbfbf; }

/* 操作人 */
.operator-tag {
  display: inline-block;
  background: #f0f5ff;
  color: #2f54eb;
  border-radius: 4px;
  font-size: 11px;
  padding: 1px 6px;
}

.time-text {
  font-size: 11px;
  color: #888;
  font-family: monospace;
}

/* 操作列 */
.op-cell {
  display: flex;
  align-items: center;
  gap: 0;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 10px;
  flex-shrink: 0;
}

/* ═══════════════════════════════════════════════
   新建弹窗
═══════════════════════════════════════════════ */
.form-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  font-weight: 700;
  color: #1a1a2e;
  padding: 8px 0 6px;
  border-bottom: 2px solid #f0f5ff;
  margin-bottom: 12px;
}

.sec-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  background: #1890ff;
  color: #fff;
  border-radius: 50%;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
}

.section-hint {
  font-weight: 400;
  color: #aaa;
  font-size: 11px;
}

/* 机器下拉选项 */
.machine-opt {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  font-size: 12px;
}

.opt-name {
  font-weight: 600;
  color: #1a1a2e;
  min-width: 80px;
}

.opt-sep {
  color: #999;
  font-family: monospace;
  min-width: 100px;
}

.opt-cpu {
  color: #aaa;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
}

/* 认证测例（测试套）下拉选项 */
.suite-opt {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
}

.suite-opt-icon {
  color: #8b5cf6;
  flex-shrink: 0;
}

.suite-opt-name {
  font-weight: 600;
  color: #1a1a2e;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.suite-opt-count {
  font-size: 11px;
  color: #64748b;
  background: #f1f5f9;
  border-radius: 10px;
  padding: 1px 7px;
  flex-shrink: 0;
}

.suite-check {
  font-size: 16px;
  color: #4f8ef7;
}

.selected-suite-cases {
  margin-top: 10px;
  padding: 9px 10px;
  background: #f0f5ff;
  border-radius: 6px;
  border: 1px solid #d6e4ff;
}

.sc-header-mini {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: #2f54eb;
  font-weight: 600;
  margin-bottom: 6px;
}

.sc-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
}

/* ═══════════════════════════════════════════════
   详情弹窗
═══════════════════════════════════════════════ */
.detail-dialog :deep(.el-dialog__header) {
  background: linear-gradient(135deg, #f0f5ff 0%, #e6f7ff 100%);
  border-bottom: 1px solid #d6e4ff;
  padding: 14px 20px;
  margin: 0;
}

.detail-dialog :deep(.el-dialog__title) {
  font-weight: 700;
  color: #1a1a2e;
  font-size: 14px;
}

.detail-wrap {
  max-height: 65vh;
  overflow-y: auto;
  padding: 4px 2px;
}

/* 概览卡片网格 */
.detail-overview {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
  margin-bottom: 12px;
}

.overview-item {
  background: #fafbff;
  border: 1px solid #eef0f8;
  border-radius: 8px;
  padding: 9px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.overview-item label {
  font-size: 10px;
  color: #999;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.overview-item span {
  font-size: 12px;
  color: #1a1a2e;
  font-weight: 500;
  word-break: break-all;
}

.ov-ip {
  font-style: normal;
  font-size: 11px;
  color: #999;
  font-family: monospace;
  margin-left: 4px;
}

/* 执行进度条 */
.detail-running-bar {
  background: #fff7e6;
  border: 1px solid #ffe7ba;
  border-radius: 8px;
  padding: 10px 14px;
  margin-bottom: 10px;
}

.running-info {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #d46b08;
  margin-bottom: 6px;
}

.spin-icon {
  animation: spin 1.5s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to   { transform: rotate(360deg); }
}

/* 结果汇总行 */
.result-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  background: #f8f9fc;
  border: 1px solid #e8eaf0;
  border-radius: 8px;
  padding: 10px 16px;
  margin-bottom: 12px;
}

.rb-item {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
}

.rb-pass { color: #389e0d; }
.rb-fail { color: #cf1322; }
.rb-skip { color: #8c8c8c; }

.rb-item b {
  font-size: 18px;
  font-weight: 700;
  line-height: 1;
}

.rb-cert {
  margin-left: auto;
}

/* 用例结果 pill */
.result-pill {
  display: inline-block;
  padding: 1px 6px;
  border-radius: 20px;
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.rp-pass    { background: #f6ffed; color: #389e0d; border: 1px solid #b7eb8f; }
.rp-fail    { background: #fff1f0; color: #cf1322; border: 1px solid #ffa39e; }
.rp-skip    { background: #f5f5f5; color: #8c8c8c; border: 1px solid #d9d9d9; }
.rp-running   { background: #fff7e6; color: #d46b08; border: 1px solid #ffd591; display: inline-flex; align-items: center; gap: 1px; white-space: nowrap; }
.rp-cancelled   { background: #f5f5f5; color: #8c8c8c; border: 1px solid #d9d9d9; }
.rp-interrupted { background: #fffbe6; color: #d46b08; border: 1px solid #ffe58f; }

/* 长稳进度展示 */
.stability-progress { margin-bottom: 4px; }
.sp-header { display: flex; align-items: center; gap: 8px; margin-bottom: 3px; }
.sp-label { font-size: 11px; color: #888; background: #f5f5f5; padding: 1px 6px; border-radius: 10px; white-space: nowrap; }
.sp-value { font-size: 12px; color: #333; }
.sp-metrics { display: flex; flex-wrap: wrap; gap: 8px; font-size: 11px; color: #888; }
.sp-metrics span { white-space: nowrap; }
.sp-metrics b { color: #333; }

/* 长稳执行中的实时步骤日志 */
.stability-live-log { margin-top: 4px; }
.slg-header { margin-bottom: 2px; }
.slg-label { font-size: 11px; color: #d46b08; background: #fff7e6; padding: 1px 6px; border-radius: 10px; border: 1px solid #ffe58f; white-space: nowrap; }
.slg-pre {
  margin: 0;
  padding: 6px 8px;
  background: #1e1e1e;
  color: #d4d4d4;
  font-size: 11px;
  font-family: 'Consolas', 'Monaco', monospace;
  line-height: 1.5;
  border-radius: 4px;
  max-height: 200px;
  overflow-y: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.no-log {
  color: #d9d9d9;
  font-size: 12px;
}

.fail-reason-text {
  font-size: 11px;
  color: #cf1322;
  line-height: 1.4;
}

.fail-reason-unknown {
  color: #8c8c8c;
  font-style: italic;
}

.pass-detail-text {
  font-size: 11px;
  color: #389e0d;
}

/* AI 判题单元格 */
.ai-judge-cell {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 11px;
  line-height: 1.5;
  padding: 2px 0;
}

.ai-judge-summary {
  display: flex;
  align-items: center;
  gap: 6px;
}

.ai-badge {
  display: inline-block;
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  color: #fff;
  font-size: 10px;
  font-weight: 600;
  padding: 1px 5px;
  border-radius: 3px;
  letter-spacing: 0.5px;
}

.ai-conf {
  font-size: 11px;
  font-weight: 600;
}

.ai-judge-text {
  color: #1a1a2e;
  font-weight: 500;
}

.ai-judge-detail {
  color: #555;
  font-size: 11px;
  line-height: 1.5;
  max-height: 60px;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
}

.ai-judge-issues {
  margin-top: 2px;
}

.ai-issue-item {
  color: #cf1322;
  font-size: 11px;
  line-height: 1.4;
}

.ai-judge-suggest {
  margin-top: 2px;
}

.ai-suggest-item {
  color: #d46b08;
  font-size: 11px;
  line-height: 1.4;
}


/* ═══════════════════════════════════════════════
   日志弹窗
═══════════════════════════════════════════════ */
.log-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 0 10px;
  flex-wrap: wrap;
}
.log-meta {
  font-size: 12px;
  color: #909399;
}
.log-toolbar-actions {
  display: flex;
  gap: 6px;
}
.log-pre-wrap {
  max-height: 62vh;
  overflow: auto;
  border-radius: 8px;
  background: #0d1117;
}
.log-pre {
  background: #0d1117;
  color: #c9d1d9;
  padding: 16px;
  margin: 0;
  font-size: 12px;
  font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
  white-space: pre-wrap;
  word-break: break-all;
  line-height: 1.6;
}
.log-loading {
  padding: 40px;
  text-align: center;
  color: #8b949e;
  font-size: 13px;
}

.form-tip {
  font-size: 11px;
  color: #909399;
  margin-top: 3px;
  line-height: 1.4;
}
</style>
