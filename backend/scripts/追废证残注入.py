"""追废证残注入 · 把各种半写/缺证/留席的脏面注进去，验证补扫能收口。

运行：  python scripts/追废证残注入.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]   # backend/
ROOT = HERE.parent                            # repo root
sys.path.insert(0, str(HERE))


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        os.environ["数据目录"] = str(Path(td) / "data")
        os.environ["预置目录"] = str(ROOT / "fixtures")

        from app.db import connect
        from app.seed import 初始化库
        from app.modules.追赶超时作废 import chase_timeout_gate as 闸
        from app.modules.追赶超时作废 import gap_void_scan as 补扫
        from app.modules.追赶超时作废 import timeout_col_void as 作废

        初始化库()
        闸.拨钟(10**6)
        con = connect()

        # 三条到期程，各注一种残：废无证、证半写未废、废留席
        区 = [
            ("程001", "废无证"),
            ("程002", "证半写"),
            ("程003", "废留席"),
        ]
        for 程号, _ in 区:
            con.execute(
                "INSERT INTO 迁程条(程号,机号,源宿,对端宿,世代,态,寿期世代,截止戳) "
                "VALUES (?, '机甲', '宿甲', '宿乙', 1, '追赶', 1, 1.0)",
                (程号,),
            )
            con.execute(
                "INSERT INTO 认领席(席号,程号,对端卷号,态,让出) VALUES (?,?,?,?,?)",
                (f"席-{程号}", 程号, f"卷-宿乙-{程号}", "起", "否"),
            )
            con.execute(
                "INSERT INTO 脏页环(环号,程号,迭代,脏页数,收敛,态) VALUES (?,?,?,?,?,?)",
                (f"环-{程号}", 程号, 1, 10, "否", "追中"),
            )
        con.commit()

        # 残 1：只置废态，不落证
        con.execute("UPDATE 迁程条 SET 态='废' WHERE 程号='程001'")
        # 残 2：只落半张证，态未动
        作废.落废证(con, 闸.读程(con, "程002"), 1.0, 10**6, 完整="半")
        # 残 3：正常作废，然后把席回填成"还占着"
        con.execute("UPDATE 迁程条 SET 态='追赶' WHERE 程号='程003'")
        con.commit()
        作废.作废一程(con, "程003")
        con.execute("UPDATE 认领席 SET 态='起', 让出='否' WHERE 程号='程003'")
        con.commit()

        前 = 闸.体检(con)
        print(f"注残后体检: 净={前['净']} 违规={前['违规']}")
        print(f"缺口清单: {补扫.缺口清单(con)}")
        con.close()

        con = connect()
        果 = 补扫.补扫(con)
        print(f"补扫: {果}")
        后 = 闸.体检(con)
        席 = con.execute("SELECT 程号,态,让出 FROM 认领席 ORDER BY 程号").fetchall()
        con.close()

        ok = 后["净"] is True and all(
            dict(r)["态"] == "空" and dict(r)["让出"] == "是" for r in 席
        )
        print(f"补扫后体检: 净={后['净']} 违规={后['违规']}")
        print(f"席: {[dict(r) for r in 席]}")
        print("追废证残注入:", "通过" if ok else "失败")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
