"""
认证报告生成器 - 生成HTML格式的认证报告
"""
import re as _re
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional


def _result_badge(result: str) -> str:
    colors = {"Pass": "#52c41a", "Fail": "#f5222d", "Skip": "#faad14", "": "#d9d9d9"}
    labels = {"Pass": "通过", "Fail": "失败", "Skip": "跳过", "": "待执行"}
    color = colors.get(result, "#d9d9d9")
    label = labels.get(result, result)
    return f'<span style="background:{color};color:#fff;padding:2px 10px;border-radius:12px;font-size:12px;font-weight:bold">{label}</span>'


def _extract_failure_lines(raw_output: str) -> list:
    """从原始输出中提取失败相关的关键行"""
    if not raw_output:
        return []
    failure_lines = []
    patterns = [
        r'\[断言失败\]',
        r'\[断言汇总\]',
        r'^\[ERROR\]',
        r'^\[错误\]',
        r'(?i)assertion.*fail',
        r'(?i)error:',
        r'(?i)failed:',
        r'(?i)命令执行超时',
        r'(?i)DOWNLOAD_OK.*not found',
        r'(?i)permission denied',
        r'(?i)no such file',
    ]
    for line in raw_output.splitlines():
        for pat in patterns:
            if _re.search(pat, line):
                failure_lines.append(line.strip())
                break
    return failure_lines


_CN_TZ = timezone(timedelta(hours=8), name="CST")


def _fmt_cn_time(dt: Optional[datetime]) -> str:
    if not dt:
        return "-"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_CN_TZ).strftime("%Y-%m-%d %H:%M:%S")


def generate_report_html(
    task_id: int,
    machine_name: str,
    machine_ip: str,
    operator: str,
    started_at: Optional[datetime],
    finished_at: Optional[datetime],
    case_results: List[Dict[str, Any]],
    pkg_links: Optional[Dict] = None,
) -> str:
    """生成HTML格式的认证报告"""


    total = len(case_results)
    passed = sum(1 for c in case_results if c.get("result") == "Pass")
    failed = sum(1 for c in case_results if c.get("result") == "Fail")
    skipped = sum(1 for c in case_results if c.get("result") == "Skip")

    overall = "通过" if failed == 0 and passed > 0 else ("待评估" if failed == 0 else "未通过")
    overall_color = "#52c41a" if overall == "通过" else ("#faad14" if overall == "待评估" else "#f5222d")

    start_str = _fmt_cn_time(started_at)
    end_str = _fmt_cn_time(finished_at)
    gen_time = datetime.now(_CN_TZ).strftime("%Y-%m-%d %H:%M:%S")

    # 构建测试结果表格行
    rows = ""
    for c in case_results:
        result = c.get("result", "")
        metrics = c.get("metrics") or {}
        detail = c.get("detail", "") or ""
        duration = c.get("duration", 0) or 0
        err = c.get("error_msg", "") or ""

        # 硬件配置子项断言展示（TC001 metrics 为 {子项: {result, detail}} 结构）
        hw_checks_html = ""
        is_hw_check = (
            metrics
            and isinstance(list(metrics.values())[0], dict)
            and "result" in list(metrics.values())[0]
        ) if metrics else False

        if is_hw_check:
            check_rows = []
            for sub_name, sub_val in metrics.items():
                sub_result = sub_val.get("result", "")
                sub_detail = sub_val.get("detail", "")
                sub_color = "#52c41a" if sub_result == "Pass" else "#f5222d"
                sub_badge = f'<span style="background:{sub_color};color:#fff;padding:1px 7px;border-radius:10px;font-size:11px;font-weight:bold">{sub_result}</span>'
                check_rows.append(
                    f'<tr style="border-bottom:1px solid #f5f5f5">'
                    f'<td style="padding:3px 8px;color:#555;font-size:12px;white-space:nowrap">{sub_name}</td>'
                    f'<td style="padding:3px 8px;text-align:center">{sub_badge}</td>'
                    f'<td style="padding:3px 8px;font-size:12px;color:#444">{sub_detail}</td>'
                    f'</tr>'
                )
            hw_checks_html = (
                '<table style="margin-top:6px;width:100%;border-collapse:collapse;background:#fafafa;border-radius:4px">'
                + "".join(check_rows)
                + "</table>"
            )

        # 性能指标行（TPS/TTFT/TPOT/温度/功率/驱动，数值类 metrics；AI判题显示置信度）
        metrics_html = ""
        ai_analysis_html = ""
        if metrics and not is_hw_check:
            metric_items = []
            # AI 判题专属指标
            if "ai_confidence" in metrics:
                conf_pct = int(float(metrics["ai_confidence"]) * 100)
                conf_color = "#52c41a" if conf_pct >= 80 else ("#faad14" if conf_pct >= 50 else "#f5222d")
                metric_items.append(
                    f'AI置信度: <b style="color:{conf_color}">{conf_pct}%</b>'
                )
            if "ai_model" in metrics and metrics["ai_model"]:
                metric_items.append(f"评判模型: <b>{metrics['ai_model']}</b>")
            if "cmd_count" in metrics:
                metric_items.append(f"执行命令: <b>{metrics['cmd_count']}</b> 条")
            # AI 判题详情（分析 + 建议）
            if "ai_analysis" in metrics and metrics["ai_analysis"]:
                ai_analysis_html += (
                    f'<div style="margin-top:6px;padding:8px 10px;background:#f8f8ff;border-left:3px solid #6366f1;border-radius:4px;font-size:12px;color:#444;line-height:1.6">'
                    f'<b style="color:#6366f1">AI 结果分析</b><br>{metrics["ai_analysis"]}</div>'
                )
            if "ai_issues" in metrics and metrics["ai_issues"]:
                issues_list = "".join(
                    f'<li style="margin:2px 0">{i}</li>' for i in metrics["ai_issues"]
                )
                ai_analysis_html += (
                    f'<div style="margin-top:4px;padding:6px 10px;background:#fff8f8;border-left:3px solid #f5222d;border-radius:4px;font-size:12px;color:#444">'
                    f'<b style="color:#f5222d">问题点</b><ul style="margin:4px 0 0 14px;padding:0">{issues_list}</ul></div>'
                )
            if "ai_suggestions" in metrics and metrics["ai_suggestions"]:
                sugg_list = "".join(
                    f'<li style="margin:2px 0">{s}</li>' for s in metrics["ai_suggestions"]
                )
                ai_analysis_html += (
                    f'<div style="margin-top:4px;padding:6px 10px;background:#fffbe6;border-left:3px solid #faad14;border-radius:4px;font-size:12px;color:#444">'
                    f'<b style="color:#d46b08">排查建议</b><ul style="margin:4px 0 0 14px;padding:0">{sugg_list}</ul></div>'
                )
            # 性能指标
            if "tps" in metrics and metrics["tps"]:
                metric_items.append(f"TPS: <b>{metrics['tps']:.1f}</b>")
            if "ttft_s" in metrics and metrics["ttft_s"]:
                metric_items.append(f"TTFT: <b>{metrics['ttft_s']*1000:.0f}ms</b>")
            if "tpot_ms" in metrics and metrics["tpot_ms"]:
                metric_items.append(f"TPOT: <b>{metrics['tpot_ms']:.1f}ms</b>")
            if "max_temp_c" in metrics and metrics["max_temp_c"]:
                metric_items.append(f"最高温度: <b>{metrics['max_temp_c']:.1f}°C</b>")
            if "max_power_w" in metrics and metrics["max_power_w"]:
                metric_items.append(f"最大功率: <b>{metrics['max_power_w']:.1f}W</b>")
            if "duration_min" in metrics and metrics["duration_min"]:
                pts = metrics.get("monitor_points", 0)
                crashed = metrics.get("service_crashed", False)
                infer_fail = metrics.get("infer_fail_count", 0)
                status_str = '<span style="color:#f5222d">服务崩溃</span>' if crashed else '<span style="color:#52c41a">稳定运行</span>'
                infer_fail_style = ' style="color:#f5222d"' if infer_fail > 0 else ""
                metric_items.append(
                    f"长稳时长: <b>{metrics['duration_min']} 分钟</b> | "
                    f"采样: <b>{pts}</b> 次 | "
                    f"推理失败: <b{infer_fail_style}>{infer_fail}</b> 次 | "
                    f"服务状态: {status_str}"
                )

            if "driver_version" in metrics and metrics["driver_version"]:
                metric_items.append(f"驱动版本: <b>{metrics['driver_version']}</b>")
            if metric_items:
                metrics_html = f"<br><small style='color:#888'>{' | '.join(metric_items)}</small>"

        detail_text = (detail + ("\n" + err if err else "")).strip()

        # ── 失败原因高亮区块 ──────────────────────────────────────────────
        failure_html = ""
        if result == "Fail":
            fail_lines = _extract_failure_lines(c.get("raw_output", "") or "")
            # 若 error_msg 有内容但未被 raw_output 覆盖，也加入
            if err and not any(err[:30] in fl for fl in fail_lines):
                fail_lines.insert(0, err)
            if fail_lines:
                fail_items = "".join(
                    f'<li style="padding:2px 0;word-break:break-all">{_escape(fl)}</li>'
                    for fl in fail_lines[:20]  # 最多展示20条
                )
                failure_html = (
                    '<div style="margin-top:8px;padding:10px 14px;background:#fff1f0;'
                    'border:1px solid #ffa39e;border-radius:6px">'
                    '<div style="font-weight:bold;color:#cf1322;margin-bottom:6px;font-size:12px">'
                    '&#9888; 失败原因</div>'
                    f'<ul style="margin:0;padding-left:16px;color:#a8071a;font-size:12px;'
                    f'font-family:monospace;line-height:1.7">{fail_items}</ul>'
                    '</div>'
                )
            else:
                # 无法从日志提取具体行时，给出通用提示
                failure_html = (
                    '<div style="margin-top:8px;padding:8px 14px;background:#fff1f0;'
                    'border:1px solid #ffa39e;border-radius:6px;color:#cf1322;font-size:12px">'
                    '&#9888; 用例执行失败，请展开下方原始日志查看详情</div>'
                )

        rows += f"""
        <tr>
            <td style="text-align:center;font-weight:bold;color:#1890ff">{c.get('case_id','')}</td>
            <td>{c.get('case_name','')}</td>
            <td style="text-align:center">{_result_badge(result)}</td>
            <td>{detail_text}{metrics_html}{hw_checks_html}{ai_analysis_html}{failure_html}</td>
            <td style="text-align:center;color:#888">{duration:.1f}s</td>
        </tr>"""

    # 原始日志折叠区（失败用例默认展开）
    log_sections = ""
    for c in case_results:
        raw = c.get("raw_output", "") or ""
        if raw:
            is_fail = c.get("result") == "Fail"
            open_attr = " open" if is_fail else ""
            summary_color = "#fff1f0" if is_fail else "#f0f7ff"
            summary_text_color = "#cf1322" if is_fail else "#1890ff"
            fail_tag = ' <span style="color:#f5222d;font-size:11px">[ 失败 - 已展开 ]</span>' if is_fail else ""
            raw_bytes = len(raw.encode("utf-8"))
            size_label = f"{raw_bytes / 1024:.1f} KB" if raw_bytes < 1024 * 1024 else f"{raw_bytes / 1024 / 1024:.1f} MB"
            log_sections += f"""
            <div style="margin-bottom:16px">
                <details{open_attr}>
                    <summary style="cursor:pointer;font-weight:bold;color:{summary_text_color};padding:8px;background:{summary_color};border-radius:4px">
                        [{c.get('case_id','')}] {c.get('case_name','')} - 原始日志{fail_tag}
                        <span style="font-weight:normal;font-size:11px;color:#888;margin-left:8px">({size_label})</span>
                    </summary>
                    <pre style="background:#1e1e1e;color:#d4d4d4;padding:16px;border-radius:4px;overflow:auto;max-height:600px;font-size:12px;margin-top:4px;white-space:pre-wrap;word-break:break-all">{_escape(raw)}</pre>
                </details>
            </div>"""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>M50芯片认证报告 - {machine_name} - 任务{task_id}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif; background:#f5f7fa; color:#333; }}
  .container {{ max-width:1100px; margin:0 auto; padding:24px; }}
  .header {{ background:linear-gradient(135deg,#1890ff,#096dd9); color:#fff; padding:32px; border-radius:12px; margin-bottom:24px; }}
  .header h1 {{ font-size:24px; margin-bottom:8px; }}
  .header p {{ opacity:0.85; font-size:14px; }}
  .summary-cards {{ display:grid; grid-template-columns:repeat(4,1fr); gap:16px; margin-bottom:24px; }}
  .card {{ background:#fff; border-radius:8px; padding:20px; text-align:center; box-shadow:0 1px 4px rgba(0,0,0,.08); }}
  .card .num {{ font-size:36px; font-weight:bold; }}
  .card .label {{ color:#888; font-size:13px; margin-top:4px; }}
  .section {{ background:#fff; border-radius:8px; padding:24px; margin-bottom:24px; box-shadow:0 1px 4px rgba(0,0,0,.08); }}
  .section h2 {{ font-size:17px; font-weight:bold; margin-bottom:16px; color:#1a1a1a; border-left:4px solid #1890ff; padding-left:12px; }}
  table {{ width:100%; border-collapse:collapse; }}
  th {{ background:#f0f7ff; text-align:left; padding:10px 12px; font-size:13px; color:#555; border-bottom:2px solid #e8f0fe; }}
  td {{ padding:10px 12px; font-size:13px; border-bottom:1px solid #f0f0f0; vertical-align:top; }}
  tr:hover td {{ background:#fafcff; }}
  .info-grid {{ display:grid; grid-template-columns:repeat(2,1fr); gap:12px; }}
  .info-item {{ display:flex; gap:8px; }}
  .info-item .k {{ color:#888; min-width:90px; font-size:13px; }}
  .info-item .v {{ font-size:13px; font-weight:500; }}
  .overall {{ display:inline-block; background:{overall_color}; color:#fff; padding:6px 20px; border-radius:20px; font-size:15px; font-weight:bold; margin-top:12px; }}
  .footer {{ text-align:center; color:#aaa; font-size:12px; margin-top:24px; }}
  @media print {{ body {{ background:#fff; }} .section {{ box-shadow:none; border:1px solid #eee; }} }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>漫界® M50芯片 第三方认证报告</h1>
    <p>认证任务 #{task_id} | 生成时间(北京时间): {gen_time}</p>
    <div class="overall">{overall}</div>
  </div>

  <div class="summary-cards">
    <div class="card"><div class="num" style="color:#1890ff">{total}</div><div class="label">总用例数</div></div>
    <div class="card"><div class="num" style="color:#52c41a">{passed}</div><div class="label">通过</div></div>
    <div class="card"><div class="num" style="color:#f5222d">{failed}</div><div class="label">失败</div></div>
    <div class="card"><div class="num" style="color:#faad14">{skipped}</div><div class="label">跳过</div></div>
  </div>

  <div class="section">
    <h2>测试环境信息</h2>
    <div class="info-grid">
      <div class="info-item"><span class="k">被测设备:</span><span class="v">{machine_name}</span></div>
      <div class="info-item"><span class="k">设备IP:</span><span class="v">{machine_ip}</span></div>
      <div class="info-item"><span class="k">测试人员:</span><span class="v">{operator}</span></div>
      <div class="info-item"><span class="k">芯片型号:</span><span class="v">漫界® M50</span></div>
      <div class="info-item"><span class="k">测试开始:</span><span class="v">{start_str}</span></div>
      <div class="info-item"><span class="k">测试结束:</span><span class="v">{end_str}</span></div>
    </div>
  </div>

  <div class="section">
    <h2>测试结果汇总</h2>
    <table>
      <thead>
        <tr>
          <th style="width:80px">用例编号</th>
          <th style="width:180px">用例名称</th>
          <th style="width:80px;text-align:center">结果</th>
          <th>详情摘要</th>
          <th style="width:70px;text-align:center">耗时</th>
        </tr>
      </thead>
      <tbody>{rows}</tbody>
    </table>
  </div>

  {_failed_cases_section(case_results)}

  <div class="section">
    <h2>原始日志（按用例展开）</h2>
    {log_sections or '<p style="color:#aaa">暂无原始日志</p>'}
  </div>

  <div class="section">
    <h2>总体结论</h2>
    <p style="font-size:14px;line-height:1.8">
      本次认证共执行 <b>{total}</b> 个测试用例，
      通过 <b style="color:#52c41a">{passed}</b> 项，
      失败 <b style="color:#f5222d">{failed}</b> 项，
      跳过 <b style="color:#faad14">{skipped}</b> 项。
      {'所有执行项均通过，芯片符合认证要求。' if failed == 0 and passed > 0 else
       ('部分用例失败，请参见上方详情，修复后重新执行相关用例。' if failed > 0 else '尚有用例未执行，请完善后重新生成报告。')}
    </p>
  </div>

  <div class="footer">
    本报告由后摩智能认证平台自动生成 · 报告编号: CERT-{task_id:06d} · {gen_time}
  </div>
</div>
</body>
</html>"""
    return html


def _escape(text: str) -> str:
    return (text.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;"))


def _failed_cases_section(case_results: List[Dict[str, Any]]) -> str:
    """生成失败用例详情专区 HTML，无失败时返回空字符串"""
    failed = [c for c in case_results if c.get("result") == "Fail"]
    if not failed:
        return ""

    blocks = ""
    for c in failed:
        raw = c.get("raw_output", "") or ""
        err = c.get("error_msg", "") or ""
        detail = c.get("detail", "") or ""
        fail_lines = _extract_failure_lines(raw)
        if err and not any(err[:30] in fl for fl in fail_lines):
            fail_lines.insert(0, err)

        if fail_lines:
            items_html = "".join(
                f'<li style="padding:3px 0;word-break:break-all;font-family:monospace">{_escape(fl)}</li>'
                for fl in fail_lines[:30]
            )
            fail_detail_html = (
                f'<ul style="margin:8px 0 0 0;padding-left:18px;color:#a8071a;font-size:13px;line-height:1.8">'
                f'{items_html}</ul>'
            )
        else:
            fail_detail_html = '<p style="color:#a8071a;font-size:13px;margin-top:8px">请展开原始日志查看详情</p>'

        # 截取 raw_output 后半段（最后2000字符），通常包含最终错误
        tail_log = ""
        if raw and len(raw) > 500:
            tail_raw = raw[-2000:].strip()
            tail_log = (
                '<div style="margin-top:10px">'
                '<div style="font-size:12px;color:#666;margin-bottom:4px">日志末尾片段：</div>'
                f'<pre style="background:#1e1e1e;color:#f8a;padding:12px;border-radius:4px;'
                f'overflow:auto;max-height:300px;font-size:12px;margin:0">{_escape(tail_raw)}</pre>'
                '</div>'
            )

        detail_p = (
            '<p style="font-size:13px;color:#555;margin-bottom:6px">' + _escape(detail) + '</p>'
            if detail else ""
        )
        case_id = c.get("case_id", "")
        case_name = c.get("case_name", "")
        duration_s = c.get("duration", 0) or 0
        blocks += (
            f'<div style="border:1px solid #ffa39e;border-radius:8px;padding:16px;margin-bottom:16px;background:#fffafa">'
            f'<div style="display:flex;align-items:center;gap:12px;margin-bottom:8px">'
            f'<span style="font-weight:bold;font-size:15px;color:#cf1322">{case_id}</span>'
            f'<span style="font-size:14px;color:#333">{case_name}</span>'
            f'<span style="font-size:12px;color:#888">耗时 {duration_s:.1f}s</span>'
            f'</div>'
            f'{detail_p}'
            f'<div style="font-weight:600;color:#cf1322;font-size:13px">&#9888; 失败原因：</div>'
            f'{fail_detail_html}'
            f'{tail_log}'
            f'</div>'
        )

    return (
        '<div class="section" style="border:2px solid #ffa39e">'
        '<h2 style="color:#cf1322">失败用例详情</h2>'
        f'{blocks}'
        '</div>'
    )
