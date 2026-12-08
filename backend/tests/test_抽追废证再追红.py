from __future__ import annotations

from conftest import _开追赶中, _拨过寿期, 闸


def _作废一程(c, 程号):
    _拨过寿期()
    扫 = c.post("/api/清废扫超时列").json()
    assert 扫["ok"] is True
    assert [r["程号"] for r in 扫["废"]] == [程号]
    return 扫["废"][0]


def test_抽废证再追为红(c):
    程号, _ = _开追赶中(c)
    证 = _作废一程(c, 程号)

    # 证在、程已废：再追必须红
    追 = c.post("/api/追赶一轮", json={"程号": 程号}).json()
    assert 追["ok"] is False, "有废证仍可追，整笔错"
    assert 追["错码"] == "追废-已废"
    assert 证["废证号"] in 追["err"]

    # 再切同样红
    切 = c.post("/api/开窗切轨", json={"程号": 程号}).json()
    assert 切["ok"] is False
    assert 切["错码"] == "追废-已废"


def test_无证却仍标废_整笔错(c):
    """程已废而废单未落，是最坏的一种拧花：它不许被当成可追。"""
    from app.db import connect

    程号, _ = _开追赶中(c)
    con = connect()
    con.execute("UPDATE 迁程条 SET 态='废' WHERE 程号=?", (程号,))
    con.commit()
    con.close()

    追 = c.post("/api/追赶一轮", json={"程号": 程号}).json()
    assert 追["ok"] is False
    assert 追["错码"] == "追废-无废证"

    体 = c.get("/api/体检").json()
    assert 体["净"] is False
    assert any(v["错码"] == "追废-废程无证" for v in 体["违规"])

    # 补扫补上废证后，再追才是"已废"
    补 = c.post("/api/补废扫").json()
    assert 补["ok"] is True
    assert any(r["补"] == "废无证" for r in 补["补"])
    追2 = c.post("/api/追赶一轮", json={"程号": 程号}).json()
    assert 追2["错码"] == "追废-已废"


def test_废后认领席禁占(c):
    程号, _ = _开追赶中(c)
    _作废一程(c, 程号)
    起 = c.post("/api/对端认领起卷", json={"程号": 程号}).json()
    assert 起["ok"] is False

    总 = c.get("/api/总览").json()
    席 = [r for r in 总["认领"] if r["程号"] == 程号]
    assert all(r["态"] != "起" for r in 席)
