import sqlite3, json, sys
sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect('machine_platform.db')
cur = conn.cursor()

# 1. cert_task 加 suite_id / suite_name 字段（若不存在）
cols = [c[1] for c in cur.execute("PRAGMA table_info(cert_task)").fetchall()]
if 'suite_id' not in cols:
    cur.execute("ALTER TABLE cert_task ADD COLUMN suite_id INTEGER")
    print("Added cert_task.suite_id")
if 'suite_name' not in cols:
    cur.execute("ALTER TABLE cert_task ADD COLUMN suite_name TEXT")
    print("Added cert_task.suite_name")

# 2. 修复龙芯脏测例 case_id
#    id=17: M50龙芯机器认-TestCase_001 -> 改为 TestCase_L001
#    id=18: M50龙芯机器认-TestCase_002 -> 改为 TestCase_L002
cur.execute("UPDATE test_case SET case_id='TestCase_L001' WHERE id=17")
cur.execute("UPDATE test_case SET case_id='TestCase_L002' WHERE id=18")
print("Fixed test_case id=17 -> TestCase_L001")
print("Fixed test_case id=18 -> TestCase_L002")

# 3. 同步更新 suite4 的 case_ids 引用新的 case_id
cur.execute("UPDATE test_suite SET case_ids=? WHERE id=4",
            (json.dumps(["TestCase_L001", "TestCase_L002"], ensure_ascii=False),))
print("Updated suite4 case_ids -> TestCase_L001, TestCase_L002")

# 4. 更新 cert_case_result 中旧 case_id 引用（如有）
rows = cur.execute("SELECT id, case_id FROM cert_case_result WHERE case_id LIKE '%M50%'").fetchall()
for r in rows:
    import re
    m = re.search(r'(\d+)$', r[1])
    if m:
        num = int(m.group(1))
        new_id = f"TestCase_L{num:03d}"
        cur.execute("UPDATE cert_case_result SET case_id=? WHERE id=?", (new_id, r[0]))
        print(f"  cert_case_result id={r[0]}: {r[1]} -> {new_id}")

conn.commit()
conn.close()
print("Done.")
