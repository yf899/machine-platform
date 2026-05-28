import sqlite3, json, os, sys

conn = sqlite3.connect('machine_platform.db')
cur = conn.cursor()

cur.execute("""
    SELECT raw_output FROM cert_case_result
    WHERE case_id='TC012' ORDER BY task_id DESC LIMIT 1
""")
row = cur.fetchone()
raw = row[0]

# 找 llm_perf 输出段的末尾部分
idx = raw.rfind('[llm_perf')
content = raw[idx:] if idx != -1 else raw

# 输出末尾 4000 字节
print("=== llm_perf输出末尾 ===")
print(content[-4000:])
