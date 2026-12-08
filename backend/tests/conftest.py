from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
os.environ["数据目录"] = str(ROOT / "data-smoke")
os.environ["预置目录"] = str(ROOT / "fixtures")

from app.main import app  # noqa: E402
from app.seed import 初始化库  # noqa: E402
from app.modules.追赶超时作废 import chase_timeout_gate as 闸  # noqa: E402


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("数据目录", str(d))
    monkeypatch.setenv("预置目录", str(ROOT / "fixtures"))
    初始化库()
    闸.复原钟()
    yield
    闸.复原钟()


@pytest.fixture
def c():
    return TestClient(app)


def _开追赶中(c, 轮=1):
    c.post("/api/纳入客机")
    开 = c.post("/api/开迁程", json={"机号": "机甲"}).json()
    assert 开["ok"], 开
    b = None
    for _ in range(轮):
        b = c.post("/api/追赶一轮", json={"程号": 开["程号"]}).json()
        assert b["ok"], b
    return 开["程号"], b


def _拨过寿期(秒=None):
    闸.拨钟(秒 if 秒 is not None else 900000 / 1000.0 + 5)
