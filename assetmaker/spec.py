"""Validated public inputs. Engine-space coordinates are metres, Y up."""
import math
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class StyleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    preset: Literal["clean", "realistic", "anime"]
    strength: float = Field(default=.85, ge=.1, le=1)


class AssetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    style: StyleSpec | None = None


class ModuleSpec(AssetSpec):
    category: Literal["module"] = "module"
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

class PropSpec(AssetSpec):
    category: Literal["prop"] = "prop"
    kind: Literal["prop"] = "prop"
    asset_id: str = Field(default="image_prop", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    source: Literal["image", "mesh"] = "image"
    input_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    provider: Literal["triposr"] = "triposr"
    target_height: float = Field(default=1.0, ge=.05, le=50)
    rotation_y: float = Field(default=0, ge=-180, le=180)
    triangle_budget: int = Field(default=8000, ge=100, le=200000)
    texture_size: Literal[512, 1024, 2048] = 1024
    lod_count: Literal[1, 2, 3] = 3
    collision: Literal["convex", "box", "none"] = "convex"
    resolution: Literal[128, 192, 256] = 192
    background: Literal["auto", "alpha", "keep"] = "auto"

class VegetationSpec(AssetSpec):
    category: Literal["vegetation"] = "vegetation"
    kind: Literal["tree","shrub","grass","flowers"] = "tree"
    asset_id: str = Field(default="broadleaf_tree",pattern=r"^[a-z][a-z0-9_]{0,63}$")
    input_id: str | None = Field(default=None,pattern=r"^[a-f0-9]{32}$")
    height: float = Field(default=5,ge=.1,le=25)
    crown_ratio: float = Field(default=.7,ge=.2,le=1.8)
    shape: Literal["round","conical","columnar"] = "round"
    branch_density: float = Field(default=1,ge=.3,le=2)
    foliage_density: float = Field(default=1,ge=.2,le=2)
    leaf_size: float = Field(default=.18,ge=.02,le=.8)
    leaf_color: str = Field(default="#638e42",pattern=r"^#[0-9a-fA-F]{6}$")
    bark_color: str = Field(default="#715138",pattern=r"^#[0-9a-fA-F]{6}$")
    flower_color: str = Field(default="#da8bbc",pattern=r"^#[0-9a-fA-F]{6}$")
    seed: int = Field(default=2026,ge=0,le=2147483647)
    variant_count: int = Field(default=3,ge=1,le=5)
    lod_count: Literal[1,2,3] = 3
    triangle_budget: int = Field(default=16000,ge=1000,le=80000)
    wind_strength: float = Field(default=.7,ge=0,le=2)
    wind_speed: float = Field(default=1.2,ge=0,le=4)
    collision: Literal["trunk","none"] = "trunk"

def parse_spec(value):
    if value.get("category")=="vegetation" or value.get("kind") in ("tree","shrub","grass","flowers"):
        return VegetationSpec.model_validate(value)
    return (PropSpec if value.get("category") == "prop" or value.get("kind") == "prop" else ModuleSpec).model_validate(value)

class BuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    spec: ModuleSpec | PropSpec | VegetationSpec
    force: bool = False
    style_source_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

class VegetationReferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    kind: Literal["tree","shrub","grass","flowers"] = "tree"
