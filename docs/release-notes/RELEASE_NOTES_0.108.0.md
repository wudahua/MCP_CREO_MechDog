# 版本说明 v0.108.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（已重编 `creo_worker.exe`）。上一版本：0.107.0（`v0.107.0`，提交 `aa625399b891c5577ab01db58601068abdf29dc4`）。

## 交付内容

基于差速器齿轮箱（8 零件 + 7 组件总装）与运动太阳镜（3 实体自由曲面件）两份 `0.107.0` 实机建模反馈，本版交付 **4** 项改进（`BUG-348`、`BUG-349`、`BUG-350`、`FEAT-243`）：

- **`BUG-348` CrossCAD C1 多体映射、IR 信封/样条兼容与大批量圆角容错**：
  - 修复 `extrude`/`revolve`/`thicken` 节点 `merge_result: false` 未映射为 `new_body: true` 导致与下游 `combine` 体标签自相矛盾的缺陷，并新增编译后静态体标签一致性告警 `CROSSCAD_BODY_LABEL_NOT_INDEPENDENT`；
  - `load_ir_document` 兼容 `ir.graph`/`out2_recipe.graph` 信封，并将 `.analysis.json` 中的 `"0.8.0-draft"` 自动归一化为 `"0.8.0-mechdog-draft"`；
  - `spline` 兼容扁平 `control_points` + `order`（自动折算 `degree = order - 1`）以及显式周期 `periodic=true`（Boehm 精确转夹持），重复首末点 `points` 发出 `SPLINE_CLOSED_POINTS_CLAMPED` 提示；
  - >10 边大批量 `fillet` 自动启用 `reference_mode="sequential"` + `on_reference_failure="skip_failed"`，避免跨软件多边圆角因单条相切边或集合冲突整批回滚。
- **`BUG-349` `surface_trim` 草图帘面预展开统一与 `creo_capabilities` 跨类回退**：
  - 将 `surface_trim.tool={"kind":"sketch",...}` 预展开统一接入 `schema.validate_operations`，并在 `SurfaceTrimOp` 字段描述中明确 `target`/`tool` 支持范围；
  - `creo_capabilities(category=..., keyword=...)` 当指定分类下未命中时按精确 op 名跨全分类回退（返回 `category_fallback` 注明真实分类，如 `category="feature", keyword="mirror"` 自动命中 `solid` 下的 `mirror`）；
  - 更新内置 recipe `surface_trim_merge.md` 为原生 `creo_execute_plan` 示例（去除弃用的 `creo-ir/1.0` 示例）。
- **`BUG-350` 原生 `datum_plane.name`、样条边兜底、`sweep.trajectory_start` 诊断与 JPEG 隐藏草图曲线**：
  - `native/generic_refs.cpp` 支持 `datum_plane.name`（`FRONT`/`TOP`/`RIGHT`），消除静默落到默认 Z 轴导致 `datum_axis` `unregenerated`；
  - `native/geometry_selectors.cpp` 为超预算曲线/样条边补充 3 点折线兜底测距并更新报错提示；
  - `native/mirror_draft_sweep.cpp` 在 `requested_frame_not_in_section_plane` 报错中直出 `trajectory_start` 未钉住起扫端的提示；
  - `native/preview.h` 在 JPEG 截图期递归隐藏装配子组件可见 `PRO_AXIS` 与独立草图曲线 `PRO_CURVE` 并按原可见性精确恢复。
- **`FEAT-243` 同源 Skill 分发、安全启动自动同步器与 `creo-modeling` 手册升级至 `0.108.0`**：
  - 新增 `src/creo_mechdog/skill_sync.py` 与 `creo_get_recipe(topic="skill:...")` 同源手册读取通道；
  - MCP 服务启动时自动同步 `.agents/skills/creo-modeling/` 至用户已安装副本（跳过软链接/Junction、保留 `_user_meta.json` 与 `references/local_lessons.md`、修改过的受管文件自动备份后再更新，`creo_server_info` 回执 `skill_sync` 状态）；
  - 全面同步 `.agents/skills/creo-modeling/` 手册至 `0.108.0`（含 `YZ` 平面映射与免回调锥齿轮布尔减法、外部自由曲面 IR 混合桥接法、`on_reference_failure="skip_failed"` 澄清等）。

## 已知边界与未测范围

- 自由曲面 IR 中的多段轨迹 `surface_sweep`、`trim_surface` 同图下游链（`BUG-115`）及原生 `mirror(kind="body")` 仍保持现有边界，建议按手册采用混合桥接法或坐标镜像重建；
- 本机 Creo 10.0.0.0 已完成定向实机验证，Creo 12.4/9/13 实机与全部 `tools/blackbox` 场景未在本版重跑。升级后请重启 MCP 服务并重连 Creo 以加载新 `creo_worker.exe`。

## 相关文档

- [功能能力地图](../CAPABILITY_MATRIX.md)
- [主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md)
- [发布记录](../validation/RELEASE-0.108.0.md) · [上一版版本说明](RELEASE_NOTES_0.107.0.md)
