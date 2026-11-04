"""Validated public inputs. Engine-space coordinates are metres, Y up."""
import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class ModuleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    asset_id: str = Field(default="floor_4m_brick", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    kind: Literal["wall", "window", "door", "corner", "floor", "stairs"] = "floor"
    width: float = Field(default=4, ge=2, le=8)
    height: float = Field(default=3, ge=2.5, le=4)
    thickness: float = Field(default=.24, ge=.12, le=.5)
    opening: float = Field(default=1.6, ge=.7, le=3)
    material: Literal["concrete", "brick", "wood"] = "brick"
    triangle_budget: int = Field(default=6000, ge=12, le=100000)

    @model_validator(mode="after")
    def module_rules(self):
        if abs(self.width / .5 - round(self.width / .5)) > 1e-6:
            raise ValueError("模块跨度必须对齐 0.5 m 网格")
        if self.kind in ("door", "window"):
            if (self.width - self.opening) / 2 < .2 - 1e-6:
                raise ValueError("开口两侧至少保留 0.20 m 结构")
            if self.kind == "door" and self.opening < .9 - 1e-6:
                raise ValueError("门洞净宽至少为 0.90 m")
        if self.kind == "stairs" and self.width / math.ceil(self.height / .18) < .24 - 1e-6:
            raise ValueError("楼梯踏面至少为 0.24 m，请增大水平跨度")
        return self

class BuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spec: ModuleSpec
    force: bool = False
