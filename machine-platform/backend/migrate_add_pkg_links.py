"""
迁移脚本：为 test_suite 表添加 pkg_links 列（JSON 类型）
若列已存在则跳过，安全可重复执行。
"""
import sqlite3
import sys
import os

sys.stdout.reconfigure(encoding='utf-8')

# 定位数据库文件
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, 'machine_platform.db')

if not os.path.exists(DB_PATH):
    print(f"数据库文件不存在: {DB_PATH}")
    sys.exit(1)

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# 检查 test_suite 表是否存在
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
if 'test_suite' not in tables:
    print("test_suite 表不存在，请先启动应用初始化数据库")
    conn.close()
    sys.exit(1)

# 检查 pkg_links 列是否已存在
cols = [c[1] for c in cur.execute("PRAGMA table_info(test_suite)").fetchall()]
print(f"test_suite 现有列: {cols}")

if 'pkg_links' not in cols:
    cur.execute("ALTER TABLE test_suite ADD COLUMN pkg_links TEXT")
    conn.commit()
    print("✓ 已添加 test_suite.pkg_links 列")
else:
    print("✓ test_suite.pkg_links 列已存在，无需迁移")

conn.close()
print("迁移完成。")
