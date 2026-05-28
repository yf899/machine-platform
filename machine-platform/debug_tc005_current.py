import sqlite3, json, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
conn = sqlite3.connect(r'c:\Users\fei.yang\CodeBuddy\20260320175629\machine-platform\backend\machine_platform.db')
cur = conn.cursor()
print('--- TC_005 cases ---')
for r in cur.execute("SELECT id, case_id, name, variables, commands, assertions FROM test_case WHERE case_id LIKE '%TC_005%' OR name LIKE '%Runtime%' ORDER BY id"):
    tc_id, case_id, name, variables, commands_raw, assertions_raw = r
    print(f'\nid={tc_id} case_id={case_id} name={name}')
    print('variables=', variables)
    commands = json.loads(commands_raw) if commands_raw else []
    for i, c in enumerate(commands, 1):
        print(f' step{i}: {c.get("name")} => {c.get("cmd") or c.get("command")}')
    assertions = json.loads(assertions_raw) if assertions_raw else []
    for i, a in enumerate(assertions):
        print(f' assert{i}: {json.dumps(a, ensure_ascii=False)}')
print('\n--- recent TC_005 results ---')
rows = cur.execute("""
SELECT r.task_id, r.case_id, r.case_name, r.raw_output, t.selected_cases
FROM cert_case_result r JOIN cert_task t ON t.id=r.task_id
WHERE r.case_id LIKE '%TC_005%' OR r.case_name LIKE '%Runtime%'
ORDER BY r.task_id DESC LIMIT 8
""").fetchall()
for task_id, case_id, case_name, raw, selected in rows:
    print(f'\nTASK {task_id} case_id={case_id} case_name={case_name} selected={selected}')
    raw = raw or ''
    idx = raw.find('basename')
    if idx < 0: idx = raw.find('Version:')
    print(raw[max(0, idx-250): idx+550] if idx >= 0 else raw[:550])
conn.close()
