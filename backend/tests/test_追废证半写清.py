from __future__ import annotations

from conftest import _开追赶中, _拨过寿期, 闸
from app.db import connect
from app.modules.追赶超时作废 import timeout_col_void as 作废


def test_半写不得把程留在追中(c):
    """零点盖章，章只盖了单角就杀掉进程：证半写，态不得停在追中。"""
    程号, _ = _开追赶中(c)
    _拨过寿期()

    con = connect()
    作废.作废一程(con, 程号, 完整="半")
    con.close()

    # 半写后先看现状：证只半张；但安全前缀已生效——席让出、环不离追中
    con = connect()
    证 = 闸.读废证(con, 程号)
    assert 证["完整"] == "半"
    assert 闸.席占用(con, 程号) is False
    assert 闸.环追中(con, 程号) is False
    assert 程号  # 程态仍须由补扫推到废
    con.close()

    补 = c.post("/api/补废扫").json()
    assert 补["ok"] is True
    assert any(r["程号"] == 程号 for r in 补["补"])

    总 = c.get("/api/总览").json()
    程 = next(r for r in 总["迁程"] if r["程号"] == 程号)
    assert 程["态"] == "废"
    环 = [r for r in 总["脏页"] if r["程号"] == 程号]
    assert all(r["态"] != "追中" for r in 环), "半写不得把程留在追中"
    体 = c.get("/api/体检").json()
    assert 体["净"] is True, 体["违规"]

    追 = c.post("/api/追赶一轮", json={"程号": 程号}).json()
    assert 追["ok"] is False and 追["错码"] == "追废-已废"


def test_清残与半写交错_认领席仍让出(c):
    程号, _ = _开追赶中(c)
    # 走到席上有人
    for _ in range(3):
        c.post("/api/追赶一轮", json={"程号": 程号})
    c.post("/api/开窗切轨", json={"程号": 程号})
    c.post("/api/对端认领起卷", json={"程号": 程号})

    闸.拨钟(10**6)
    con = connect()
    作废.作废一程(con, 程号, 完整="半")
    con.close()

    补 = c.post("/api/补废扫").json()
    assert 补["ok"] is True

    总 = c.get("/api/总览").json()
    席 = [r for r in 总["认领"] if r["程号"] == 程号]
    assert 席 and 席[-1]["态"] == "空"
    assert 席[-1]["让出"] == "是", "清残与半写交错时认领席仍要让出"
    assert 总["体检"]["净"] is True, 总["体检"]["违规"]
