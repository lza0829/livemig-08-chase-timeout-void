"""按列作废 · timeout_col_void.py

清废扫跟超时列直接废：扫到哪条超时列，就把那条列上的迁程作废。
作废必须落废证（含程号、寿期世代、废证号），并且同一条事务里让席、
离环、亮灯——不许废了列却留着席。
"""

from __future__ import annotations

from app.db import rows
from app.modules.追赶超时作废 import chase_timeout_gate as 闸

废态 = "废"


def _取废证号(con) -> str:
    序 = int(闸.读元(con, "废证序", "0")) + 1
    闸.写元(con, "废证序", str(序))
    return f"废{序:03d}"


def 落废证(con, 程: dict, 截止戳: float | None, 落戳: float, 完整: str = "整") -> str:
    """落一张废证。存在旧证时先删，保证"程号 → 废证"唯一。"""
    废证号 = _取废证号(con)
    con.execute("DELETE FROM 废证 WHERE 程号=?", (程["程号"],))
    con.execute(
        "INSERT INTO 废证(废证号,程号,寿期世代,截止戳,落戳,完整) VALUES (?,?,?,?,?,?)",
        (废证号, 程["程号"], int(程.get("寿期世代") or 0), 截止戳, 落戳, 完整),
    )
    return 废证号


def 让席离环亮灯(con, 程号: str) -> None:
    """作废的可见面收口：席让出、环离追中、超时灯亮。"""
    con.execute(
        "UPDATE 认领席 SET 态='空', 让出='是' WHERE 程号=? AND 态='起'",
        (程号,),
    )
    con.execute("UPDATE 脏页环 SET 态='超期' WHERE 程号=? AND 态='追中'", (程号,))
    con.execute("UPDATE 切轨窗 SET 超时灯='亮' WHERE 程号=?", (程号,))


def 作废一程(con, 程号: str, 完整: str = "整", 落戳: float | None = None) -> dict:
    """单程作废：同一事务里落证、让席、离环、亮灯、置废态。

    完整="半" 时只写到一半（先证后席/态），供清残路径识别并补完。
    """
    程 = 闸.读程(con, 程号)
    if not 程:
        return {"ok": False, "错码": "追废-无此程", "err": "追废-无此程"}
    已证 = 闸.读废证(con, 程号)
    if 程["态"] == 废态 and 已证 and 已证.get("完整") == "整":
        # 双路超时对撞：只接受失败闭。第二路不再落证，也不当作成功。
        con.commit()
        return {
            "ok": False,
            "错码": "追废-双废撞",
            "err": f"追废-双废撞 · {已证['废证号']}",
            "废证号": 已证["废证号"],
            "程号": 程号,
            "寿期世代": int(已证.get("寿期世代") or 0),
        }
    截 = 程.get("截止戳")
    现 = 闸.时钟() if 落戳 is None else 落戳
    if 完整 == "半":
        # 零点盖章：安全前缀先落——席让出、环离追中、灯点亮，最后才落半张证。
        # 进程此刻被砍，"占席让出、半写不得把程留在追中" 两条照样成立，
        # 只是证还差一角，由补扫补成整张并把态推到废。
        让席离环亮灯(con, 程号)
        废证号 = 落废证(con, 程, 截, 现, 完整="半")
        con.commit()
        return {
            "ok": True,
            "半写": True,
            "废证号": 废证号,
            "程号": 程号,
            "寿期世代": int(程.get("寿期世代") or 0),
        }
    废证号 = 落废证(con, 程, 截, 现, 完整="整")
    con.execute("UPDATE 迁程条 SET 态='废' WHERE 程号=?", (程号,))
    让席离环亮灯(con, 程号)
    闸.写元(con, "超时世代", str(int(闸.读元(con, "超时世代", "0")) + 1))
    con.commit()
    return {
        "ok": True,
        "废证号": 废证号,
        "程号": 程号,
        "寿期世代": int(程.get("寿期世代") or 0),
        "截止戳": 截,
    }


def 清废扫超时列(con=None) -> dict:
    """跟超时列直接废：扫所有到期且未废的列，逐条作废。

    同一条列只接受一次成功闭；对撞的第二路以失败闭记，不织进"废"清单。
    """
    own = con is None
    if own:
        from app.db import connect

        con = connect()
    结果 = []
    闭合 = []
    try:
        闸.核时(con)
        for 列 in 闸.列超期(con):
            if 列["态"] == "成":
                # 迁成程即便寿期列到期也不算超时作废对象
                continue
            if 列["态"] == 废态:
                # 另一路已落证：本路一律失败闭，不假装没看见。
                证 = 闸.读废证(con, 列["程号"])
                闭合.append(
                    {
                        "ok": False,
                        "错码": "追废-双废撞",
                        "err": f"追废-双废撞 · {证['废证号'] if 证 else '无证'}",
                        "程号": 列["程号"],
                    }
                )
                continue
            果 = 作废一程(con, 列["程号"])
            if 果.get("ok"):
                结果.append(果)
            else:
                闭合.append(果)
    finally:
        if own:
            con.close()
    return {
        "ok": True,
        "废": 结果,
        "废数": len(结果),
        "失败闭": 闭合,
    }


def 作废清单(con) -> list[dict]:
    return rows(con, "SELECT 废证号,程号,寿期世代,截止戳,落戳,完整 FROM 废证 ORDER BY 废证号")
