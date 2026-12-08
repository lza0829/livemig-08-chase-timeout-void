from __future__ import annotations

import json
from pathlib import Path

from app.db import connect, rows
from app.seed import 预置目录, 初始化库
from app.modules.追赶超时作废 import chase_timeout_gate as 闸
from app.modules.追赶超时作废 import timeout_col_void as 作废栏
from app.modules.追赶超时作废 import gap_void_scan as 补扫栏


def _next(con, prefix: str, table: str, col: str) -> str:
    n = con.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"] + 1
    return f"{prefix}{n:03d}"


def _取程号(con) -> str:
    """程号单调：废掉的程号不得被邻程复用，故用存序而不是 COUNT。"""
    序 = int(闸.读元(con, "程序", "0")) + 1
    闸.写元(con, "程序", str(序))
    return f"程{序:03d}"


def _落寿期(con, 程号: str) -> dict:
    """开程写截止戳与寿期世代：截止 = 现在 + 寿期毫秒。"""
    寿 = 闸.读寿期毫秒(con)
    截 = 闸.时钟() + 寿 / 1000.0
    代 = int(闸.读元(con, "寿期世代", "1"))
    con.execute(
        "UPDATE 迁程条 SET 截止戳=?, 寿期世代=? WHERE 程号=?",
        (截, 代, 程号),
    )
    return {"截止戳": 截, "寿期世代": 代, "寿期毫秒": 寿}


def 总览() -> dict:
    con = connect()
    闸.核时(con)
    out = {
        "客机": rows(con, "SELECT * FROM 客机档 ORDER BY 机号"),
        "迁程": rows(con, "SELECT * FROM 迁程条 ORDER BY 程号"),
        "预拷": rows(con, "SELECT * FROM 预拷流水 ORDER BY 流水号"),
        "脏页": rows(con, "SELECT * FROM 脏页环 ORDER BY 环号"),
        "切轨": rows(con, "SELECT * FROM 切轨窗 ORDER BY 窗号"),
        "认领": rows(con, "SELECT * FROM 认领席 ORDER BY 席号"),
        "页差": rows(con, "SELECT * FROM 页差帘 ORDER BY 帘号"),
        "废证": 闸.导出废证(con),
        "截止": 闸.导出截止戳(con),
        "体检": 闸.体检(con),
        "缺口": 补扫栏.缺口清单(con),
        "空桩": [r["名"] for r in rows(con, "SELECT 名 FROM 空桩名录 ORDER BY 名")],
        "迁成核": 迁成核(con),
    }
    con.close()
    return out


def 迁成核(con=None) -> dict:
    own = con is None
    if own:
        con = connect()
    程 = rows(con, "SELECT * FROM 迁程条 WHERE 态 IN ('成','认领','切轨','追赶','预拷') ORDER BY 程号 DESC LIMIT 1")
    if not 程:
        程 = rows(con, "SELECT * FROM 迁程条 ORDER BY 程号 DESC LIMIT 1")
    if not 程:
        out = {"通过": False, "原因": "无迁程", "预拷已入": False, "追赶收敛": False, "切轨已合": False, "对端已起": False}
        if own:
            con.close()
        return out
    程号 = 程[0]["程号"]
    预拷已入 = bool(rows(con, "SELECT 1 FROM 预拷流水 WHERE 程号=?", (程号,)))
    环 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? ORDER BY 迭代 DESC LIMIT 1", (程号,))
    追赶收敛 = bool(环 and 环[0]["收敛"] == "是" and 环[0]["态"] != "超期")
    窗 = rows(con, "SELECT * FROM 切轨窗 WHERE 程号=? ORDER BY 窗号 DESC LIMIT 1", (程号,))
    切轨已合 = bool(窗 and 窗[0]["态"] == "合" and 窗[0]["超时灯"] != "亮")
    席 = rows(con, "SELECT * FROM 认领席 WHERE 程号=? ORDER BY 席号 DESC LIMIT 1", (程号,))
    对端已起 = bool(席 and 席[0]["态"] == "起")
    通过 = 预拷已入 and 追赶收敛 and 切轨已合 and 对端已起 and 程[0]["态"] != "废"
    out = {
        "通过": 通过,
        "程号": 程号,
        "态": 程[0]["态"],
        "预拷已入": 预拷已入,
        "追赶收敛": 追赶收敛,
        "切轨已合": 切轨已合,
        "对端已起": 对端已起,
        "原因": "" if 通过 else "迁程未齐：需预拷→收敛→切轨合→对端起（作废程不计）",
    }
    if own:
        con.close()
    return out


def 迁面卸净() -> dict:
    con = connect()
    for t in ("废证", "页差帘", "认领席", "切轨窗", "脏页环", "预拷流水", "迁程条", "客机档"):
        con.execute(f"DELETE FROM {t}")
    gen = int(con.execute("SELECT 值 FROM 元 WHERE 键='迁面世代'").fetchone()["值"]) + 1
    con.execute("UPDATE 元 SET 值=? WHERE 键='迁面世代'", (str(gen),))
    # 程号存序不回退：废程号即便卸净也不给邻程复用
    con.commit()
    con.close()
    return {"ok": True, "迁面世代": gen}


def 纳入客机() -> dict:
    con = connect()
    if rows(con, "SELECT 1 FROM 客机档 LIMIT 1"):
        con.close()
        return {"ok": True, "msg": "客机已在档"}
    path = 预置目录() / "预置客机.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for g in data:
        con.execute(
            "INSERT INTO 客机档(机号,名文,内存页估,态) VALUES (?,?,?,?)",
            (g["机号"], g["名文"], int(g["内存页估"]), "闲"),
        )
    con.commit()
    con.close()
    return {"ok": True, "纳入": len(data)}


def 开迁程(机号: str = "机甲", 源宿: str = "宿甲", 对端宿: str = "宿乙") -> dict:
    con = connect()
    g = rows(con, "SELECT * FROM 客机档 WHERE 机号=?", (机号,))
    if not g:
        con.close()
        return {"ok": False, "err": "无此客机"}
    if g[0]["态"] == "迁中":
        con.close()
        return {"ok": False, "err": "客机已在迁中"}
    活 = rows(con, "SELECT * FROM 迁程条 WHERE 机号=? AND 态 NOT IN ('成','废')", (机号,))
    if 活:
        con.close()
        return {"ok": False, "err": "同机已有未完迁程"}
    程号 = _取程号(con)
    页 = int(g[0]["内存页估"])
    寿 = _落寿期(con, 程号)
    con.execute(
        "INSERT INTO 迁程条(程号,机号,源宿,对端宿,世代,态,寿期世代,截止戳) VALUES (?,?,?,?,?,?,?,?)",
        (程号, 机号, 源宿, 对端宿, 1, "预拷", 寿["寿期世代"], 寿["截止戳"]),
    )
    con.execute("UPDATE 客机档 SET 态='迁中' WHERE 机号=?", (机号,))
    流水号 = _next(con, "流", "预拷流水", "流水号")
    con.execute(
        "INSERT INTO 预拷流水(流水号,程号,轮次,页数,字节估) VALUES (?,?,?,?,?)",
        (流水号, 程号, 1, 页, 页 * 4096),
    )
    con.commit()
    con.close()
    return {"ok": True, "程号": 程号, "流水号": 流水号, "寿期": 寿}


def 追赶一轮(程号: str | None = None) -> dict:
    con = connect()
    if not 程号:
        活 = rows(con, "SELECT * FROM 迁程条 WHERE 态 IN ('预拷','追赶') ORDER BY 程号 DESC LIMIT 1")
        if not 活:
            con.close()
            return {"ok": False, "err": "无追赶中的迁程"}
        程号 = 活[0]["程号"]
    程, 拒 = 闸.守卫可追(con, 程号)
    if 拒:
        con.close()
        return 拒
    预 = rows(con, "SELECT * FROM 预拷流水 WHERE 程号=? ORDER BY 轮次 DESC LIMIT 1", (程号,))
    if not 预:
        con.close()
        return {"ok": False, "err": "无预拷不可追赶"}
    既有 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? ORDER BY 迭代 DESC LIMIT 1", (程号,))
    迭代 = (既有[0]["迭代"] + 1) if 既有 else 1
    # 收敛：第二轮起脏页压到阈值阈值的 5% 以下（模拟）
    基 = max(1, int(预[0]["页数"]))
    脏 = max(0, 基 // (8 * 迭代))
    收敛 = "是" if 脏 <= max(1, 基 // 64) or 迭代 >= 3 else "否"
    环号 = _next(con, "环", "脏页环", "环号")
    con.execute(
        "INSERT INTO 脏页环(环号,程号,迭代,脏页数,收敛,态) VALUES (?,?,?,?,?,?)",
        (环号, 程号, 迭代, 脏, 收敛, "追中"),
    )
    con.execute("UPDATE 迁程条 SET 态='追赶' WHERE 程号=?", (程号,))
    con.commit()
    con.close()
    return {"ok": True, "环号": 环号, "迭代": 迭代, "脏页数": 脏, "收敛": 收敛}


def 开窗切轨(程号: str | None = None) -> dict:
    con = connect()
    if not 程号:
        活 = rows(con, "SELECT * FROM 迁程条 WHERE 态='追赶' ORDER BY 程号 DESC LIMIT 1")
        if not 活:
            con.close()
            return {"ok": False, "err": "无追赶中迁程"}
        程号 = 活[0]["程号"]
    程, 拒 = 闸.守卫可切(con, 程号)
    if 拒:
        # 超时未废：拒绝切轨，并把可见面校准到"到期"
        闸.看寿期(con, 程号)
        con.close()
        return 拒
    环 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? AND 收敛='是' AND 态!='超期' ORDER BY 迭代 DESC LIMIT 1", (程号,))
    if not 环:
        con.close()
        return {"ok": False, "err": "脏页未收敛，拒切轨"}
    窗号 = _next(con, "窗", "切轨窗", "窗号")
    con.execute(
        "INSERT INTO 切轨窗(窗号,程号,停机毫秒,态,超时灯) VALUES (?,?,?,?,?)",
        (窗号, 程号, 180, "合", "灭"),
    )
    con.execute("UPDATE 迁程条 SET 态='切轨' WHERE 程号=?", (程号,))
    con.execute("UPDATE 客机档 SET 态='已切' WHERE 机号=(SELECT 机号 FROM 迁程条 WHERE 程号=?)", (程号,))
    con.commit()
    con.close()
    return {"ok": True, "窗号": 窗号, "停机毫秒": 180}


def 对端认领起卷(程号: str | None = None) -> dict:
    con = connect()
    if not 程号:
        活 = rows(con, "SELECT * FROM 迁程条 WHERE 态='切轨' ORDER BY 程号 DESC LIMIT 1")
        if not 活:
            con.close()
            return {"ok": False, "err": "无已切轨迁程"}
        程号 = 活[0]["程号"]
    程, 拒 = 闸.守卫可认领(con, 程号)
    if 拒:
        闸.看寿期(con, 程号)
        con.close()
        return 拒
    窗 = rows(con, "SELECT * FROM 切轨窗 WHERE 程号=? AND 态='合' AND 超时灯!='亮'", (程号,))
    if not 窗:
        con.close()
        return {"ok": False, "err": "切轨窗未合或已超时"}
    预 = rows(con, "SELECT * FROM 预拷流水 WHERE 程号=? ORDER BY 轮次 DESC LIMIT 1", (程号,))[0]
    环 = rows(con, "SELECT * FROM 脏页环 WHERE 程号=? ORDER BY 迭代 DESC LIMIT 1", (程号,))[0]
    源页 = int(预["页数"])
    对端页 = 源页 - int(环["脏页数"])  # 追赶后对端已齐主体；差数记脏页
    席号 = _next(con, "席", "认领席", "席号")
    卷号 = f"卷-{程['对端宿']}-{程号}"
    con.execute(
        "INSERT INTO 认领席(席号,程号,对端卷号,态,让出) VALUES (?,?,?,?,?)",
        (席号, 程号, 卷号, "起", "否"),
    )
    帘号 = _next(con, "帘", "页差帘", "帘号")
    con.execute(
        "INSERT INTO 页差帘(帘号,程号,源页账,对端页账,差数) VALUES (?,?,?,?,?)",
        (帘号, 程号, 源页, 对端页, abs(源页 - 对端页)),
    )
    con.execute("UPDATE 迁程条 SET 态='成' WHERE 程号=?", (程号,))
    con.commit()
    核 = 迁成核(con)
    con.close()
    return {"ok": True, "席号": 席号, "对端卷号": 卷号, "帘号": 帘号, "迁成核": 核}


def 清废扫(程号: str | None = None) -> dict:
    """清废扫跟超时列直接废。"""
    return 作废栏.清废扫超时列()


def 补废扫() -> dict:
    """跟缺口废单补扫。"""
    return 补扫栏.补扫()


def 看寿期(程号: str | None = None) -> dict:
    con = connect()
    try:
        # 到点即校准可见面：灯亮、环离追中、席让出。读之前先对一次表。
        闸.核时(con)
        if 程号:
            return 闸.看寿期(con, 程号)
        return {"到期": 闸.列超期(con)}
    finally:
        con.close()


def 导出废证() -> dict:
    con = connect()
    try:
        return {"废证": 闸.导出废证(con), "截止": 闸.导出截止戳(con)}
    finally:
        con.close()


def 体检() -> dict:
    con = connect()
    try:
        return 闸.体检(con)
    finally:
        con.close()


def 零一主链() -> dict:
    迁面卸净()
    纳入客机()
    a = 开迁程()
    if not a.get("ok"):
        return a
    b = 追赶一轮(a["程号"])
    while b.get("ok") and b.get("收敛") != "是":
        b = 追赶一轮(a["程号"])
    c = 开窗切轨(a["程号"])
    if not c.get("ok"):
        return c
    d = 对端认领起卷(a["程号"])
    return {"ok": True, "开迁": a, "追赶": b, "切轨": c, "认领": d, "迁成核": d.get("迁成核")}
