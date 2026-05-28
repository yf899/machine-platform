import asyncio, sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent / 'backend'))
from app.cert_engine import _collect_shell_assigned_vars, _normalize_shell_assignment_syntax, _render_cmd, _run_shell_session_steps

class FakeResult:
    def __init__(self, stdout='', stderr='', exit_status=0):
        self.stdout = stdout
        self.stderr = stderr
        self.exit_status = exit_status

class FakeConn:
    async def run(self, cmd, input=None, check=False):
        assert cmd == 'bash -s'
        assert 'ver=$(basename' in input
        assert '$ver=$(basename' not in input
        # 模拟bash执行时捕获ver变量快照
        marker = '__CB_STEP_123_123__'
        return FakeResult(stdout=f'''{marker}_BEGIN_0
Version: 1.3.0
{marker}_VAR_0_ver=1.3.0
{marker}_END_0:0
''')

async def main():
    import app.cert_engine as ce
    old_time = ce.time.time
    old_getpid = ce.os.getpid
    ce.time.time = lambda: 0.123
    ce.os.getpid = lambda: 123
    try:
        raw = '$ver=$(basename "$runtime_url" | grep -oE "[0-9]+\\.[0-9]+\\.[0-9]+"); echo "Version: $ver"'
        commands = [{'cmd': raw}]
        shell_vars = _collect_shell_assigned_vars(commands)
        assert 'ver' in shell_vars
        normalized = _normalize_shell_assignment_syntax(raw)
        rendered = _render_cmd(normalized, {'runtime_url': 'http://host/pkg-1.3.0.tar.gz', 'ver': ''}, skip_bare_keys=shell_vars)
        assert rendered.startswith('ver=$(basename')
        assert 'http://host/pkg-1.3.0.tar.gz' in rendered
        assert 'Version: $ver' in rendered
        rows = await _run_shell_session_steps(FakeConn(), [(0, {}, rendered, '版本')], capture_vars=shell_vars)
    finally:
        ce.time.time = old_time
        ce.os.getpid = old_getpid
    assert rows[0][7]['ver'] == '1.3.0'
    var_ctx = {'ver': rows[0][7]['ver']}
    assert _render_cmd('Version: $ver', var_ctx) == 'Version: 1.3.0'
    print('[PASS] framework handles $var=, shell var preservation, runtime var capture, assertion render')

asyncio.run(main())
