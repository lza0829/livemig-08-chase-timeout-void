from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import service

api = APIRouter(prefix="/api")


class 开迁体(BaseModel):
    机号: str = "机甲"
    源宿: str = "宿甲"
    对端宿: str = "宿乙"


class 程号体(BaseModel):
    程号: str | None = None


@api.get("/健康")
def 健康():
    return {"ok": True, "名": "活迁"}


@api.get("/总览")
def 总览():
    return service.总览()


@api.get("/迁成核")
def 迁成核():
    return service.迁成核()


@api.post("/迁面卸净")
def 迁面卸净():
    return service.迁面卸净()


@api.post("/纳入客机")
def 纳入客机():
    return service.纳入客机()


@api.post("/开迁程")
def 开迁程(body: 开迁体):
    return service.开迁程(body.机号, body.源宿, body.对端宿)


@api.post("/追赶一轮")
def 追赶一轮(body: 程号体 = 程号体()):
    return service.追赶一轮(body.程号)


@api.post("/开窗切轨")
def 开窗切轨(body: 程号体 = 程号体()):
    return service.开窗切轨(body.程号)


@api.post("/对端认领起卷")
def 对端认领起卷(body: 程号体 = 程号体()):
    return service.对端认领起卷(body.程号)


@api.post("/零一主链")
def 零一主链():
    return service.零一主链()


class 拨钟体(BaseModel):
    秒: float = 0.0
    复原: bool = False


@api.post("/拨钟")
def 拨钟(body: 拨钟体):
    from app.modules.追赶超时作废 import chase_timeout_gate as 闸

    if body.复原:
        闸.复原钟()
    else:
        闸.拨钟(body.秒)
    return {"ok": True, "钟偏": body.秒 if not body.复原 else 0.0}


@api.get("/看寿期")
def 看寿期(程号: str | None = None):
    return service.看寿期(程号)


@api.post("/清废扫超时列")
def 清废扫超时列():
    return service.清废扫()


@api.post("/补废扫")
def 补废扫():
    return service.补废扫()


@api.get("/废证")
def 废证():
    return service.导出废证()


@api.get("/体检")
def 体检():
    return service.体检()


@api.get("/残景")
def 残景(程号: str | None = None):
    """chase_void_ok / chase_void_torn 两景，供前端与脚本取。"""
    from app.db import connect
    from app.modules.追赶超时作废 import chase_timeout_gate as 闸

    con = connect()
    try:
        if not 程号:
            条 = con.execute(
                "SELECT 程号 FROM 迁程条 ORDER BY 程号 DESC LIMIT 1"
            ).fetchone()
            if not 条:
                return {"ok": False, "err": "无迁程"}
            程号 = 条["程号"]
        return {
            "ok": True,
            "chase_void_ok": 闸.chase_void_ok(con, 程号),
            "chase_void_torn": 闸.chase_void_torn(con, 程号),
        }
    finally:
        con.close()

