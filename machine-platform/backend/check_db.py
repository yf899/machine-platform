import sqlite3
conn = sqlite3.connect('machine_platform.db')
c = conn.cursor()

# 查看cert_task_log表
c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%log%'")
log_tables = c.fetchall()
print('日志表:', [t[0] for t in log_tables])

# 查看test_case表
c.execute('PRAGMA table_info(test_case)')
columns = c.fetchall()
print('\ntest_case columns:', [c[1] for c in columns])

# 查看TC_022的测例配置
c.execute("SELECT * FROM test_case WHERE case_id='TC_022'")
row = c.fetchone()
if row:
    print('\n=== TC_022测例配置 ===')
    for i, col in enumerate(columns):
        if row[i] is not None and row[i] != '':
            print(f'{col[1]}: {row[i]}')
else:
    print('TC_022测例不存在')

conn.close()
