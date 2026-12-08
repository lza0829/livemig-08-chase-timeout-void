"""补废单 · gap_void_scan.py

跟缺口废单补扫：列已废而废单未落，或废证只写了半张，就按缺口补。
补的是"缺的那半"：证补整、态置废、席让出、环离追中、灯点亮。
清残与半写交错时，认领席仍要让出。
"""

from __future__ import annotations

from app.db import connect, rows
from app.modules.追赶超时作废 import chase_timeout_gate as 闸
from app.modules.追赶超时作废 import timeout_col_void as 作废


def _缺口(con, 程: dict) -> str | None:
    """判定一程的缺口类型；无缺口返回 None。"""
    证 = 闸.读废证(con, 程["程号"])
    if 程["态"] == "废":
        if not 证:
            return "废无证"
        if 证.get("完整") != "整":
            return "证半写"
        if 闸.席占用(con, 程["程号"]):
            return "废留席"
        return None
    if 证:
        if 证.get("完整") != "整":
            return "证半写未废"
        return "有证未废"
    # 无证、未废，但已过期：由超时列作废路径负责；这里不越权
    return None


def _补齐(con, 程: dict, 缺口: str) -> dict:
    程号 = 程["程号"]
    证 = 闸.读废证(con, 程号)
    现 = 闸.时钟()
    if 缺口 == "废无证":
        废证号 = 作废.落废证(con, 程, 程.get("截止戳"), 现, 完整="整")
        作废.让席离环亮灯(con, 程号)
        con.commit()
        return {"ok": True, "程号": 程号, "补": "废无证", "废证号": 废证号}
    if 缺口 in ("证半写", "证半写未废", "有证未废"):
        # 把半张写成整张，并把态与席一并收口；同一条废证号保留
        整证号 = 证["废证号"] if 证 else 作废.落废证(con, 程, 程.get("截止戳"), 现, 完整="半")
        con.execute("UPDATE 废证 SET 完整='整' WHERE 废证号=?", (整证号,))
        con.execute("UPDATE 迁程条 SET 态='废' WHERE 程号=?", (程号,))
        作废.让席离环亮灯(con, 程号)
        con.commit()
        return {"ok": True, "程号": 程号, "补": 缺口, "废证号": 整证号}
    if 缺口 == "废留席":
        作废.让席离环亮灯(con, 程号)
        con.commit()
        return {"ok": True, "程号": 程号, "补": "废留席", "废证号": (证["废证号"] if 证 else None)}
    return {"ok": False, "程号": 程号, "补": "无缺口"}


def 补扫(con=None) -> dict:
    own = con is None
    if own:
        con = connect()
    补 = []
    漏 = []
    try:
        for 程 in rows(con, "SELECT * FROM 迁程条 ORDER BY 程号"):
            缺口 = _缺口(con, 程)
            if 缺口:
                补.append(_补齐(con, 程, 缺口))
        # 补完再体检：任何残留都是漏补
        体 = 闸.体检(con)
        漏 = 体["违规"]
    finally:
        if own:
            con.close()
    return {
        "ok": bool(补) or (not 漏),
        "补": 补,
        "补数": len(补),
        "残留": 漏,
    }


def 缺口清单(con) -> list[dict]:
    out = []
    for 程 in rows(con, "SELECT * FROM 迁程条 ORDER BY 程号"):
        缺 = _缺口(con, 程)
        if 缺:
            out.append({"程号": 程["程号"], "态": 程["态"], "缺口": 缺})
    return out
