from __future__ import annotations

from conftest import _开追赶中, _拨过寿期, 闸


def test_清废扫净后再开新程为绿(c):
    旧号, _ = _开追赶中(c)
    _拨过寿期()
    扫 = c.post("/api/清废扫超时列").json()
    assert 扫["ok"] is True
    assert c.get("/api/体检").json()["净"] is True

    # 卸净再开，才是干净的绿面
    c.post("/api/迁面卸净")
    c.post("/api/纳入客机")
    开 = c.post("/api/开迁程", json={"机号": "机甲"}).json()
    assert 开["ok"] is True
    新号 = 开["程号"]
    assert 新号 != 旧号, "废掉的程号不得被邻程复用"
    assert 开["寿期"]["截止戳"] is not None
    assert 开["寿期"]["寿期世代"] >= 1

    主 = c.post("/api/零一主链")
    assert 主.status_code == 200
    体 = 主.json()
    assert 体["ok"] is True
    assert 体["迁成核"]["通过"] is True
    assert c.get("/api/体检").json()["净"] is True


def test_新开程的寿期重新盖章_不再追旧证(c):
    _开追赶中(c)
    _拨过寿期()
    c.post("/api/清废扫超时列")
    c.post("/api/迁面卸净")
    c.post("/api/纳入客机")
    开 = c.post("/api/开迁程", json={"机号": "机甲"}).json()
    寿 = c.get(f"/api/看寿期?程号={开['程号']}").json()
    assert 寿["过期"] is False
    assert 寿["有废证"] is False
    assert 寿["剩余毫秒"] > 0
