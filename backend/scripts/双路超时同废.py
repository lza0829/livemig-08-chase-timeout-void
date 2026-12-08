"""双路超时同废 · 两条线程对同一超时程同时作废，只接受失败闭。

运行：  python scripts/双路超时同废.py
用法不在 pytest 里，靠真实并发线程抢同一把 sqlite 写锁。
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]   # backend/
ROOT = HERE.parent                            # repo root
BACKEND = HERE
sys.path.insert(0, str(BACKEND))


def _准备(tmp: Path) -> str:
    os.environ["数据目录"] = str(tmp / "data")
    os.environ["预置目录"] = str(ROOT / "fixtures")

    from app.db import connect
    from app.seed import 初始化库

    初始化库()
    con = connect()
    con.execute("INSERT OR IGNORE INTO 客机档(机号,名文,内存页估,态) VALUES ('机甲','账库客机',4096,'闲')")
    con.execute(
        "INSERT INTO 迁程条(程号,机号,源宿,对端宿,世代,态,寿期世代,截止戳) "
        "VALUES ('程001','机甲','宿甲','宿乙',1,'追赶',1,1.0)"
    )
    con.execute(
        "INSERT INTO 脏页环(环号,程号,迭代,脏页数,收敛,态) VALUES ('环001','程001',1,10,'否','追中')"
    )
    con.execute(
        "INSERT INTO 认领席(席号,程号,对端卷号,态,让出) VALUES ('席001','程001','卷-宿乙-程001','起','否')"
    )
    con.commit()
    con.close()
    return "程001"


def _一路(结果: list, 序: int, 程号: str) -> None:
    from app.db import connect
    from app.modules.追赶超时作废 import chase_timeout_gate as 闸
    from app.modules.追赶超时作废 import timeout_col_void as 作废

    con = connect()
    try:
        闸.拨钟(10**6)
        闸.核时(con)
        果 = 作废.清废扫超时列(con)
    except Exception as e:  # 任何异常都算"这路失败"
        结果.append({"路": 序, "闭": "失", "因": repr(e)})
        return
    finally:
        con.close()
    结果.append({"路": 序, "闭": "成", "果": 果})


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        程号 = _准备(Path(td))
        结果: list = []
        ts = [threading.Thread(target=_一路, args=(结果, i, 程号)) for i in (1, 2)]
        [t.start() for t in ts]
        [t.join() for t in ts]

        from app.db import connect
        from app.modules.追赶超时作废 import chase_timeout_gate as 闸

        con = connect()
        体 = 闸.体检(con)
        证 = 闸.导出废证(con)
        席 = con.execute("SELECT 态,让出 FROM 认领席 WHERE 程号=?", (程号,)).fetchall()
        con.close()

        # 只接受失败闭：两路至多一路落证成，另一路必须失败闭；任何一路异常也算失败闭。
        成 = [r for r in 结果 if r["闭"] == "成"]
        print(f"两路结果: {结果}")
        print(f"废证: {证}")
        print(f"席: {[dict(r) for r in 席]}")
        print(f"体检净: {体['净']} 违规: {体['违规']}")

        落证路 = [r for r in 成 if r["果"]["废数"] == 1]
        失败闭路 = [r for r in 成 if r["果"]["废数"] == 0 and r["果"]["失败闭"]]
        ok = (
            1 <= len(成) <= 2
            and len(证) == 1
            and len(落证路) == 1
            and (len(成) == 1 or len(失败闭路) == 1)
            and 体["净"] is True
            and all(dict(r)["态"] == "空" and dict(r)["让出"] == "是" for r in 席)
        )
        print("双路超时同废:", "通过" if ok else "失败")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
