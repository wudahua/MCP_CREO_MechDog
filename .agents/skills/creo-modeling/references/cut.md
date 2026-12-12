# 切除方向与镜像

基线 0.69.0。字段以 `creo_extrude` schema 和 `docs/REFERENCE_SYNTAX.md` 为准。

## 切除语义

| 参数 | 含义 |
|---|---|
| `mode="cut"` | 切除；切不到材料（草图不相交、方向反、区域已空）会失败并回滚 |
| `depth_type="through_all"` | **仅切除可用**，忽略 depth；两侧贯穿配 `direction="symmetric"` |
| `depth_type="to_next"` | 切除、长料都可用 |
| `into_material=true` | 仅切除：沿草图法向测量现有实体，自动把方向翻到有料一侧；回执 `cut_direction`。“在面上画草图往里切”就用它。与 `symmetric`、`both_sides` 互斥 |
| `both_sides=true` | 两侧对称切，等价 symmetric（depth 为总跨度），direction 保持默认 |
| `cut_side="inside"`（默认） | 去掉闭合轮廓**内部**的材料 |
| `cut_side="outside"` | 去掉轮廓**外部**、保留内部，用于裁外形 |
| `keep` | 语义别名，与 cut_side **相反**：`keep="inside"` 等于 `cut_side="outside"` |

- 成功的切除回执里有 `material_removed_mm3`，可直接对锚点表。
- 只切多实体中的一个：`scope={kind:"bodies", body_ids:[N]}`。

## 镜像

- **同一 plan 内**：`mirror` op 引用同 plan 的坐标拉伸（`references=[{"kind":"feature","label":"<extrude>"}]`），或在拉伸上写 `mirror_plane`，会自动展开成“镜像草图 + 拉伸”，支持跨 XY/XZ/YZ 和链式两次镜像。**对称的坑/孔把原特征和镜像放在同一 plan 里**，省一次提交。
- **已保存的实体特征不能做特征级镜像**（Creo 限制）。替代：整件镜像 `{kind:"part"}`、按对称坐标重建草图再切，或面组镜像后实体化。
- 展开或重建得到的是几何等价，特征树里**没有镜像特征**；规格书要求树结构时须在交付中声明。
