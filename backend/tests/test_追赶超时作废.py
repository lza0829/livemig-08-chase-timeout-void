from __future__ import annotations

from conftest import _开追赶中, _拨过寿期, 闸


def test_收取一程_到点即废(c):
    程号, b = _开追赶中(c)
    _拨过寿期()

    寿 = c.get(f"/api/看寿期?程号={程号}").json()
    assert 寿["过期"] is True
    # 尚无切轨窗则无灯可亮；灯属于窗，属"一起看"的一面对拍
    总 = c.get("/api/总览").json()
    窗 = [r for r in 总["切轨"] if r["程号"] == 程号]
    assert all(r["超时灯"] == "亮" for r in 窗)

    扫 = c.post("/api/清废扫超时列").json()
    assert 扫["ok"] is True
    assert [r["程号"] for r in 扫["废"]] == [程号]
    证 = 扫["废"][0]
    assert 证["废证号"].startswith("废")
    assert 证["寿期世代"] == 1
    assert 证["截止戳"] is not None

    总 = c.get("/api/总览").json()
    程 = next(r for r in 总["迁程"] if r["程号"] == 程号)
    assert 程["态"] == "废"
    assert 总["体检"]["净"] is True, 总["体检"]["违规"]


def test_废了列必须落证_导出三件齐(c):
    程号, _ = _开追赶中(c)
    _拨过寿期()
    c.post("/api/清废扫超时列")

    废 = c.get("/api/废证").json()
    assert len(废["废证"]) == 1
    证 = 废["废证"][0]
    assert 证["程号"] == 程号
    assert 证["寿期世代"] >= 1
    assert 证["废证号"]
    assert 证["完整"] == "整"


def test_废了列不许留席_环离追中_灯亮(c):
    程号, _ = _开追赶中(c)
    # 先走到认领席，让席上有"人"
    for _ in range(3):
        c.post("/api/追赶一轮", json={"程号": 程号})
    c.post("/api/开窗切轨", json={"程号": 程号})
    c.post("/api/对端认领起卷", json={"程号": 程号})

    闸.拨钟(10**6)  # 远超寿期
    c.post("/api/清废扫超时列")

    总 = c.get("/api/总览").json()
    席 = [r for r in 总["认领"] if r["程号"] == 程号]
    assert 席 and 席[-1]["态"] == "空"
    assert 席[-1]["让出"] == "是"
    环 = [r for r in 总["脏页"] if r["程号"] == 程号]
    assert all(r["态"] != "追中" for r in 环)
    窗 = [r for r in 总["切轨"] if r["程号"] == 程号]
    assert all(r["超时灯"] == "亮" for r in 窗)


def test_未到点不许废(c):
    程号, _ = _开追赶中(c)
    寿 = c.get(f"/api/看寿期?程号={程号}").json()
    assert 寿["过期"] is False
    扫 = c.post("/api/清废扫超时列").json()
    assert 扫["废数"] == 0
    assert c.get("/api/体检").json()["净"] is True


def test_超时后不许再追_不许再切(c):
    程号, _ = _开追赶中(c)
    _拨过寿期()

    追 = c.post("/api/追赶一轮", json={"程号": 程号}).json()
    assert 追["ok"] is False and 追["错码"] == "追废-超时未废"
    切 = c.post("/api/开窗切轨", json={"程号": 程号}).json()
    assert 切["ok"] is False and 切["错码"] == "追废-超时未废"

    c.post("/api/清废扫超时列")
    追2 = c.post("/api/追赶一轮", json={"程号": 程号}).json()
    assert 追2["ok"] is False and 追2["错码"] == "追废-已废"


def test_截止戳可导出(c):
    程号, _ = _开追赶中(c)
    导 = c.get("/api/废证").json()["截止"]
    row = next(r for r in 导 if r["程号"] == 程号)
    assert row["截止戳"] is not None
    assert row["寿期世代"] == 1
    assert row["剩余毫秒"] > 0


def test_chase_void_ok_寿期未到(c):
    程号, _ = _开追赶中(c)
    景 = c.get(f"/api/残景?程号={程号}").json()
    assert 景["chase_void_ok"]["通过"] is True
    assert 景["chase_void_ok"]["寿期未到"] is True
    assert 景["chase_void_torn"]["需收口"] is False


def test_chase_void_torn_过期仍占席(c):
    程号, _ = _开追赶中(c)
    for _ in range(3):
        c.post("/api/追赶一轮", json={"程号": 程号})
    c.post("/api/开窗切轨", json={"程号": 程号})
    c.post("/api/对端认领起卷", json={"程号": 程号})
    _拨过寿期()

    c.get("/api/总览")  # 看面：核时后灯亮、环离追中，但席未让出前仍是 torn
    景 = c.get(f"/api/残景?程号={程号}").json()
    assert 景["chase_void_torn"]["过期"] is True
    assert 景["chase_void_torn"]["灯亮"] is True

    # 作废后收口：过期不再占席
    扫 = c.post("/api/清废扫超时列").json()
    assert 扫["ok"] is True
    景2 = c.get(f"/api/残景?程号={程号}").json()
    assert 景2["chase_void_torn"]["仍占席"] is False
    assert 景2["chase_void_torn"]["需收口"] is False


def test_seed_写截止戳与超时世代(c):
    from app.db import connect
    from app.modules.追赶超时作废 import seed_截止与超时世代

    程号, _ = _开追赶中(c)
    con = connect()
    前 = con.execute("SELECT 值 FROM 元 WHERE 键='超时世代'").fetchone()["值"]
    写 = seed_截止与超时世代(con, 程号)
    con.close()
    assert 写["超时世代"] == int(前) + 1
    assert 写["截止戳"] is not None
    寿 = c.get(f"/api/看寿期?程号={程号}").json()
    assert 寿["寿期世代"] >= 2
    assert 寿["截止戳"] == 写["截止戳"]

