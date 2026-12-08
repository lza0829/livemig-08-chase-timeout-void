from __future__ import annotations

import os
from pathlib import Path

from app.db import connect, data_dir


DDL = """
CREATE TABLE IF NOT EXISTS 元(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS 客机档(
  机号 TEXT PRIMARY KEY, 名文 TEXT, 内存页估 INTEGER, 态 TEXT
);
CREATE TABLE IF NOT EXISTS 迁程条(
  程号 TEXT PRIMARY KEY, 机号 TEXT, 源宿 TEXT, 对端宿 TEXT, 世代 INTEGER, 态 TEXT,
  寿期世代 INTEGER DEFAULT 0, 截止戳 REAL
);
CREATE TABLE IF NOT EXISTS 预拷流水(
  流水号 TEXT PRIMARY KEY, 程号 TEXT, 轮次 INTEGER, 页数 INTEGER, 字节估 INTEGER
);
CREATE TABLE IF NOT EXISTS 脏页环(
  环号 TEXT PRIMARY KEY, 程号 TEXT, 迭代 INTEGER, 脏页数 INTEGER, 收敛 TEXT,
  态 TEXT DEFAULT '追中'
);
CREATE TABLE IF NOT EXISTS 切轨窗(
  窗号 TEXT PRIMARY KEY, 程号 TEXT, 停机毫秒 INTEGER, 态 TEXT,
  超时灯 TEXT DEFAULT '灭'
);
CREATE TABLE IF NOT EXISTS 认领席(
  席号 TEXT PRIMARY KEY, 程号 TEXT, 对端卷号 TEXT, 态 TEXT,
  让出 TEXT DEFAULT '否'
);
CREATE TABLE IF NOT EXISTS 页差帘(
  帘号 TEXT PRIMARY KEY, 程号 TEXT, 源页账 INTEGER, 对端页账 INTEGER, 差数 INTEGER
);
CREATE TABLE IF NOT EXISTS 废证(
  废证号 TEXT PRIMARY KEY,
  程号 TEXT NOT NULL,
  寿期世代 INTEGER,
  截止戳 REAL,
  落戳 REAL,
  完整 TEXT NOT NULL DEFAULT '整'
);
CREATE UNIQUE INDEX IF NOT EXISTS 废证_程号唯一 ON 废证(程号);
CREATE TABLE IF NOT EXISTS 空桩名录(名 TEXT PRIMARY KEY);
"""

寿期毫秒默认 = "900000"

空桩名目 = [
    "预拷半截回滚", "同机幂等开迁", "双程争机互斥", "对端离线拒切", "跨宿架构禁迁",
    "迁程世代钉", "脏页顶格拒追", "追赶超时作废", "页账哈希核", "只读迁程禁改",
    "序轮空洞搁置", "忙点停机拒切", "邻机禁借页", "预拷半截收口", "维护冻迁写",
    "内存页容量钉", "封印拒开迁", "机迁卷位", "悬空对端收口", "预拷切轨热切",
    "入口宿钉闸", "同票迁核",
]


def 预置目录() -> Path:
    return Path(os.environ.get("预置目录", str(Path(__file__).resolve().parents[2] / "fixtures")))


def _有列(con, 表: str, 列: str) -> bool:
    return any(dict(r)["name"] == 列 for r in con.execute(f"PRAGMA table_info({表})"))


def _补列(con, 表: str, 列: str, 声明: str) -> None:
    """老库补列：CREATE TABLE IF NOT EXISTS 不会改既有表，只能 ALTER 补。"""
    if not _有列(con, 表, 列):
        con.execute(f"ALTER TABLE {表} ADD COLUMN {列} {声明}")


def _读元(con, 键: str, 默认: str) -> str:
    got = con.execute("SELECT 值 FROM 元 WHERE 键=?", (键,)).fetchone()
    return str(got["值"]) if got else 默认


def _写元(con, 键: str, 值: str) -> None:
    con.execute(
        "INSERT INTO 元(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (键, 值),
    )


def 初始化库() -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    con = connect()
    con.executescript(DDL)

    # 老库迁移：补齐寿期列与超时列
    _补列(con, "迁程条", "寿期世代", "INTEGER DEFAULT 0")
    _补列(con, "迁程条", "截止戳", "REAL")
    _补列(con, "脏页环", "态", "TEXT DEFAULT '追中'")
    _补列(con, "切轨窗", "超时灯", "TEXT DEFAULT '灭'")
    _补列(con, "认领席", "让出", "TEXT DEFAULT '否'")

    for name in 空桩名目:
        con.execute("INSERT OR IGNORE INTO 空桩名录(名) VALUES (?)", (name,))

    _写元(con, "迁面世代", _读元(con, "迁面世代", "0"))
    _写元(con, "寿期毫秒", _读元(con, "寿期毫秒", 寿期毫秒默认))
    _写元(con, "寿期世代", _读元(con, "寿期世代", "1"))
    _写元(con, "超时世代", _读元(con, "超时世代", "0"))
    _写元(con, "废证序", _读元(con, "废证序", "0"))

    # 程号序单调不回退：废掉的程号不得被邻程复用
    最大程号 = con.execute(
        "SELECT COALESCE(MAX(CAST(SUBSTR(程号,2) AS INTEGER)),0) FROM 迁程条"
    ).fetchone()[0]
    程序 = max(int(_读元(con, "程序", "0")), int(最大程号))
    _写元(con, "程序", str(程序))

    con.commit()
    con.close()
