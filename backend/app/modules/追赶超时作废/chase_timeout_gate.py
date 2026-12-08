"""追赶寿期闸 · chase_timeout_gate.py

寿期闸只做一件事：读寿期。给出某迁程的截止戳、寿期世代、是否过期，
并把"到期"这件事同步到三处可见面：脏页环不再标追中、切轨窗超时灯点亮、
认领席对过期的人不再放行。闸本身不落废证，落证归 timeout_col_void。
"""

from __future__ import annotations

import time

from app.db import rows

# 测试与脚本可拨钟；生产不带偏移。
_钟偏 = 0.0


def 拨钟(秒: float) -> None:
    global _钟偏
    _钟偏 = float(秒)


def 复原钟() -> None:
    global _钟偏
    _钟偏 = 0.0


def 时钟() -> float:
    return time.time() + _钟偏


def 读寿期毫秒(con) -> int:
    got = con.execute("SELECT 值 FROM 元 WHERE 键='寿期毫秒'").fetchone()
    return int(got["值"]) if got else 900000


def 读元(con, 键: str, 默认: str = "") -> str:
    got = con.execute("SELECT 值 FROM 元 WHERE 键=?", (键,)).fetchone()
    return str(got["值"]) if got else 默认


def 写元(con, 键: str, 值: str) -> None:
    con.execute(
        "INSERT INTO 元(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (键, 值),
    )


def 读程(con, 程号: str) -> dict | None:
    got = rows(con, "SELECT * FROM 迁程条 WHERE 程号=?", (程号,))
    return got[0] if got else None


def 读废证(con, 程号: str) -> dict | None:
    got = rows(con, "SELECT * FROM 废证 WHERE 程号=? ORDER BY 废证号 DESC LIMIT 1", (程号,))
    return got[0] if got else None


def 导出截止戳(con, 程号: str | None = None) -> list[dict]:
    """截止戳可导出：按程号给出寿期世代、截止戳、剩余毫秒。"""
    if 程号:
        条 = rows(con, "SELECT * FROM 迁程条 WHERE 程号=?", (程号,))
    else:
        条 = rows(con, "SELECT * FROM 迁程条 ORDER BY 程号")
    现 = 时钟()
    out = []
    for r in 条:
        截 = r.get("截止戳")
        out.append(
            {
                "程号": r["程号"],
                "机号": r["机号"],
                "态": r["态"],
                "寿期世代": r.get("寿期世代") or 0,
                "截止戳": 截,
                "剩余毫秒": (None if 截 is None else max(0, int((float(截) - 现) * 1000))),
                "过期": bool(截 is not None and 现 >= float(截)),
            }
        )
    return out


def 看寿期(con, 程号: str) -> dict:
    """看寿期：读一个迁程的寿期面。

    过期即同步可见面（灯亮、环离追中、席让出），不落废证。
    """
    程 = 读程(con, 程号)
    if not 程:
        return {"程号": 程号, "在": False, "过期": False, "寿期世代": 0, "截止戳": None}
    截 = 程.get("截止戳")
    现 = 时钟()
    过期 = bool(截 is not None and 现 >= float(截))
    证 = 读废证(con, 程号)
    果 = {
        "程号": 程号,
        "在": True,
        "态": 程["态"],
        "寿期世代": int(程.get("寿期世代") or 0),
        "截止戳": 截,
        "现在": 现,
        "剩余毫秒": (None if 截 is None else max(0, int((float(截) - 现) * 1000))),
        "过期": 过期,
        "有废证": bool(证),
        "废证完整": (证.get("完整") if 证 else None),
    }
    果["超时灯"] = "亮" if 灯亮(con, 程号) else "灭"
    return 果


def 列超期(con) -> list[dict]:
    return [r for r in 导出截止戳(con) if r["过期"]]


def 核时(con) -> dict:
    """把所有到期未废的迁程的可见面统一校准到"到期"。"""
    到期 = []
    for r in 列超期(con):
        if r["态"] == "废":
            continue
        到期.append(r)
        con.execute("UPDATE 切轨窗 SET 超时灯='亮' WHERE 程号=?", (r["程号"],))
        con.execute("UPDATE 脏页环 SET 态='超期' WHERE 程号=? AND 态='追中'", (r["程号"],))
        con.execute(
            "UPDATE 认领席 SET 态='空', 让出='是' WHERE 程号=? AND 态='起'",
            (r["程号"],),
        )
    if 到期:
        con.commit()
    return {"到期未废": [r["程号"] for r in 到期], "灯亮": len(到期)}


def 席占用(con, 程号: str) -> bool:
    got = con.execute(
        "SELECT COUNT(*) AS c FROM 认领席 WHERE 程号=? AND 态='起'", (程号,)
    ).fetchone()
    return bool(got["c"])


def 环追中(con, 程号: str) -> bool:
    got = con.execute(
        "SELECT COUNT(*) AS c FROM 脏页环 WHERE 程号=? AND 态='追中'", (程号,)
    ).fetchone()
    return bool(got["c"])


def 灯亮(con, 程号: str) -> bool:
    got = con.execute(
        "SELECT COUNT(*) AS c FROM 切轨窗 WHERE 程号=? AND 超时灯='亮'", (程号,)
    ).fetchone()
    return bool(got["c"])


def 有窗(con, 程号: str) -> bool:
    got = con.execute("SELECT COUNT(*) AS c FROM 切轨窗 WHERE 程号=?", (程号,)).fetchone()
    return bool(got["c"])


def _拒(错码: str, 详: str = "") -> tuple[None, dict]:
    return None, {"ok": False, "错码": 错码, "err": 错码 + (f" · {详}" if 详 else "")}


def 守卫可追(con, 程号: str) -> tuple[dict | None, dict | None]:
    """可追守卫：废了的程、有证的程、过了点的程都不许再追。

    无证却还标废，是最坏的一种拧花，直接以"无废证"闭门。
    """
    程 = 读程(con, 程号)
    if not 程:
        return _拒("追废-无此程")
    证 = 读废证(con, 程号)
    if 程["态"] == "废":
        if not 证:
            return _拒("追废-无废证", "程已废而废单未落")
        return _拒("追废-已废", 证["废证号"])
    if 证:
        return _拒("追废-有证未废", 证["废证号"])
    寿 = 看寿期(con, 程号)
    if 寿["过期"]:
        return _拒("追废-超时未废", "寿期已到，应先作废")
    return 程, None


def 守卫可切(con, 程号: str) -> tuple[dict | None, dict | None]:
    """超时后迁程必须作废且不可再切。"""
    程, 拒 = 守卫可追(con, 程号)
    if 拒:
        return None, 拒
    if 程["态"] not in ("追赶", "预拷"):
        return _拒("追废-态不可切", 程["态"])
    return 程, None


def 守卫可认领(con, 程号: str) -> tuple[dict | None, dict | None]:
    """无废证时认领席禁占；有证即已废，同样禁占。"""
    程, 拒 = 守卫可追(con, 程号)
    if 拒:
        return None, 拒
    if 程["态"] not in ("切轨",):
        return _拒("追废-态不可认领", 程["态"])
    return 程, None


def 废程面(con, 程号: str) -> dict:
    """废程的四面对拍：证在不在、席空不空、环是否还追中、灯亮不亮。"""
    证 = 读废证(con, 程号)
    return {
        "程号": 程号,
        "废证号": 证["废证号"] if 证 else None,
        "寿期世代": (int(证["寿期世代"]) if 证 and 证.get("寿期世代") is not None else None),
        "截止戳": (证.get("截止戳") if 证 else None),
        "证完整": (证.get("完整") if 证 else None),
        "席空": not 席占用(con, 程号),
        "环非追中": not 环追中(con, 程号),
        "灯亮": 灯亮(con, 程号),
    }


def 体检(con) -> dict:
    """整笔对拍：列已废而废单未落、程态与席态拧花，即错。"""
    违规: list[dict] = []
    现 = 时钟()
    for 程 in rows(con, "SELECT * FROM 迁程条 ORDER BY 程号"):
        程号 = 程["程号"]
        证 = 读废证(con, 程号)
        截 = 程.get("截止戳")
        过期 = bool(截 is not None and 现 >= float(截))
        if 程["态"] == "废" and not 证:
            违规.append({"程号": 程号, "错码": "追废-废程无证", "详": "列已废、废单未落"})
        if 程["态"] == "废" and 席占用(con, 程号):
            违规.append({"程号": 程号, "错码": "追废-废了列却留着席", "详": "作废后席必须空"})
        if 程["态"] == "废" and 环追中(con, 程号):
            违规.append({"程号": 程号, "错码": "追废-废了环仍追中", "详": "脏页环仍标追中"})
        if 程["态"] == "废" and 过期 and 有窗(con, 程号) and not 灯亮(con, 程号):
            违规.append({"程号": 程号, "错码": "追废-超时灯灭", "详": "切轨窗超时灯灭着"})
        if 过期 and 程["态"] not in ("废", "成"):
            违规.append({"程号": 程号, "错码": "追废-超时未废", "详": f"态={程['态']}"})
        if 证 and 证.get("完整") != "整":
            违规.append({"程号": 程号, "错码": "追废-废证半写", "详": str(证.get("废证号"))})
        if 证 and 程["态"] != "废":
            违规.append({"程号": 程号, "错码": "追废-有证未废", "详": "程态与废证拧花"})
    return {"净": not 违规, "违规": 违规, "条数": len(违规)}


def 导出废证(con) -> list[dict]:
    """按废证号、寿期世代、程号导出。"""
    return rows(
        con,
        "SELECT 废证号, 寿期世代, 程号, 截止戳, 落戳, 完整 "
        "FROM 废证 ORDER BY 废证号, 寿期世代, 程号",
    )


def chase_void_ok(con, 程号: str) -> dict:
    """chase_void_ok：寿期未到，程可继续追、席可占，一切照常。"""
    寿 = 看寿期(con, 程号)
    return {
        "场景": "chase_void_ok",
        "通过": bool(寿.get("在") and not 寿.get("过期") and 寿.get("态") != "废"),
        "寿期未到": not 寿.get("过期", False),
        "过期": 寿.get("过期"),
        "态": 寿.get("态"),
        "有废证": 寿.get("有废证"),
        "寿期": 寿,
    }


def chase_void_torn(con, 程号: str) -> dict:
    """chase_void_torn：过期仍占席——脏面，灯须亮、环须离追中、席须让出。"""
    寿 = 看寿期(con, 程号)
    占 = 席占用(con, 程号)
    return {
        "场景": "chase_void_torn",
        "过期": 寿.get("过期"),
        "仍占席": 占,
        "灯亮": 灯亮(con, 程号),
        "环追中": 环追中(con, 程号),
        # 过期又占席就是拧花，需要通过作废/补扫收口
        "需收口": bool(寿.get("过期") and 占),
    }


def seed_截止与超时世代(con, 程号: str, 截止戳: float | None = None) -> dict:
    """seed 写截止戳和超时世代：给定程落截止戳，并把超时世代抬一档。"""
    寿 = 读寿期毫秒(con) if 截止戳 is None else None
    截 = 截止戳 if 截止戳 is not None else 时钟() + 寿 / 1000.0
    代 = int(读元(con, "超时世代", "0")) + 1
    写元(con, "超时世代", str(代))
    con.execute(
        "UPDATE 迁程条 SET 截止戳=?, 寿期世代=COALESCE(寿期世代,0)+1 WHERE 程号=?",
        (截, 程号),
    )
    con.commit()
    return {"程号": 程号, "截止戳": 截, "超时世代": 代}

