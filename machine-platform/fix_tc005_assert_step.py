import sqlite3, json, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
conn = sqlite3.connect(r'c:\Users\fei.yang\CodeBuddy\20260320175629\machine-platform\backend\machine_platform.db')
cur = conn.cursor()
row = cur.execute("SELECT id, assertions FROM test_case WHERE case_id='M50龙芯认证TC_005'").fetchone()
if row:
    tc_id, assertions_raw = row
    assertions = json.loads(assertions_raw) if assertions_raw else []
    for a in assertions:
        if isinstance(a, dict) and a.get('type') == 'stdout_contains' and 'Version' in str(a.get('expected', '')):
            a['step_index'] = 2  # 绑定到第3步“获取安装包版本号”
    cur.execute('UPDATE test_case SET assertions=? WHERE id=?', (json.dumps(assertions, ensure_ascii=False), tc_id))
    conn.commit()
    print(json.dumps(assertions, ensure_ascii=False))
    print('[PASS] TC_005 version assertion bound to step3')
conn.close()
