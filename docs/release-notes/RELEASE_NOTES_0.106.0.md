# 版本说明 v0.106.0

2026-12-24 MINOR，公开工具 130（默认 `compact` 暴露 20），内置种子 12 枚，有 C++ 原生变更（已重编 `creo_worker.exe`）。上一版本：0.105.0（`v0.105.0`，提交 `9458110cf9ab360a0e1f0ef65de3ee5b7b8ff331`）。

## 交付内容

本版基于外部工作站太阳镜（贴合式太阳眼镜多体镜片/镜框曲面建模）在 MCP `0.104.0` / Creo `12.4.0.0` 上的实机反馈文档（2026-12-24）修复并交付 **8** 项：`BUG-341`、`BUG-342`、`FEAT-240`、`BUG-343`、`FEAT-241`、`FEAT-242`、`BUG-344`、`BUG-345`（另交付 `creo-modeling` 建模手册同步修订，不单独占号）。

- **`BUG-341` `thicken(new_body=true)` 独立体真实生效**：原实现把 `new_body` 写进元素树 `PRO_E_BODY`（`ProThicken.h` 未将 `PRO_E_BODY` 列为可靠可见分支，`ProBodyOpts.h` 说明曲面特征不应显示该分支），Creo 10 与 12.4 均静默忽略并入激活体。现改为 `mode='add'` 下先 `ProSolidBodyCreate` + `ProSolidDefaultBodySet` 新建并激活目标体，树中不写 `body_options`；创建后核对加厚特征所在体属于新建体、表面积非空（写入 `source_area_mm2`/`area_before_mm2`/`area_after_mm2`/`area_after_basis`/`body_id`/`body_label`/`new_body_verified`/`thickness_semantics`），并尽力删除非 construction 的 `NO_CONTR_FEAT`/`NO_GEOMETRY` 空默认体；任一核验失败立即抛错回滚，绝不静默合并。`ThickenOp` 拒绝 `new_body=True` 搭配非 `add` `mode`，schema 与手册写明 `side="symmetric"` 的 `thickness` 为**总壁厚**（CrossCAD `side="both"` 自动传 `2T`）。`redefine_solidify_body` 识别 thin/thicken 元素时提前报 `FEAT070_THICKEN_NOT_REDEFINABLE` 并指引改用 `thicken(new_body=true)` 重建（不再报难懂的 `PRO_E_BODY` -1）。
- **`BUG-342` `mirror` 边界、纯 `id` 引用与失败上下文**：`MirrorOp` 拒绝 `kind='body'` 时说明 body 无直接原生镜像路由及替代方案；`mirror` 的 `feature` 引用只给 `id` 时原生侧从 `aliases` 反查 label 使命中既有特征回放路径（本机实测按 id 镜像拉伸成功，`mirror_expanded_count=1`）；失败回执 `failed_operation` 新增 `input_echo`（回显 `references`/`plane`/`tool`/`reference` 等输入）与 `operations_scope_note`（点明 `result.operations` 仅含失败前已完成的 op，失败详情看 `failed_operation` 与顶层 `message`，消除反馈中 `operations_failed_count=0` 的误读）。`capabilities` mirror 条目写清 `kind='body'` 不支持及 12.4 quilt 镜像失败边界。
- **`FEAT-240` 周期闭合 `b_spline` 与实体关键字查询**：新增 `bspline_periodic.py`，`BSpline` 接受 `periodic=true`（或 `closed=true`）+ N 个不重复周期 `control_points` + N+1 个区间断点 `knots`（省略时均匀 `[0,1]`，兼容长度 `N+2p+1` 扩展节点串），以 Boehm 节点插入在首末各插 `p` 次后精确截取夹持段（支持 `weights` 齐次坐标），输出标准夹持 `control_points`/`knots`（`periodic`/`closed` 字段 `exclude=True` 保证二次校验幂等）。`creo_capabilities(category='sketch', keyword='b_spline')` 现返回 `matching_sketch_entities`（含 snake_case 字段名 `control_points`、周期/非周期 knots 长度规则与转换说明），不再返回 0 命中。
- **`BUG-343` 草图面积假漂移、端点自配噪声与 runtime 指纹页预算**：原生与 Python B 样条弦采样分别加密至 `max(512, n*64)` 与 `max(256, n*64)`，使两侧面积一致到浮点噪声级（本机实测 `409.1219781204169` vs `409.1219781204171` mm²），消除约 `0.167%` 的假 `SKETCH_AREA_DRIFT_WARNING`；`sketch_shifted` 噪声下限设为 `1e-6 mm`（1 nm）；`open_end_samples` 增加 `same_entity` 与 `nearest_point_role`，单条开放曲线两端互配明确标为 `same_entity=true` 并将 `<1e-12` 的浮点残余坐标归零。另修复 `capability_pages.py`：`runtime` 节页预算提升至 4×32 KiB（与 `references` 同规则），避免源码文件数增长使 `source_fingerprints_at_startup`（~31 KiB）超过单条目 30 KiB 预算变成无 `value` 的 `oversize` 标记（曾连带 3 个单测与 `test_update_check` 失败）。
- **`FEAT-241` `surface_trim` 草图帘面工具**：`tool` 支持 `{"kind":"sketch","label":"..."}`（必须配 `keep_near_point`，不支持 `offset_mm`；`tool` 内可选 `depth` 默认 200、`direction` 默认 `symmetric`）。计划提交前自动展开 `<trim_label>_curtain` 曲面拉伸 `extrude(mode="surface")` 并改写 tool 为该 quilt 引用，无需调用方手工建帘面。
- **`FEAT-242` `sweep` 起点参数契约与 recipe 修正**：`SweepOp` 接受 `trajectory_start="start"|"end"` 与 `flip_trajectory`（未给 `trajectory_start` 时 `true` 等价 `"end"`），原生按链端点连通性向目标端重排曲线引用并实测截面原点；`sweep_geometry`（及 compact op 顶层）输出 `trajectory_start_verified`，不可钉住时快速失败报 `SWEEP_TRAJECTORY_START_NOT_ACHIEVED` 并给出实测 origin/normal 供一次改参。修正 `variable_section_sweep.md`（`thicken` 用 `reference`、`sweep` 用 `profile`）与 `surface_trim_merge.md`（`solidify` 用 `reference` 与 `side`，`surface_trim` 补 sketch tool 说明）示例；文档说明 `profile` 相对 `section_frame.origin_mm`、`profile_frame` 只旋转 u/v 不平移原点、标准 XZ 法向为 `-Y`（传 `normal=[0,1,0]` 会同时翻转 normal 与 v 轴）。
- **`BUG-344` JPEG 导出与预览隐藏基准轴**：`PreviewDatumDisplayGuard` 除 config 隐藏外，用 `ProFeatureGeomitemVisit(PRO_AXIS)` + `ProModelitemHide` 隐藏本次可见基准轴，栅格化后 `ProModelitemUnhide` 并恢复原 config，修复 `creo_export_model(format='jpeg')` 图上混入青色轴线的问题。
- **`BUG-345` compact 字段、包络口径、IBL 边界与手册同步**：`area_before_mm2`/`area_after_mm2`/`retained_area_mm2`/`source_area_mm2`、`body_label`/`new_body_verified`、`trajectory_start_verified` 进入 `essential` 层并在 `job_projection` 保留；`bodies[].bbox` 附 `conservative_bbox_mm`/`bbox_basis`；`outline_vs_tessellation` 容差下限按 `max(0.05, 2*弦高, 0.001*包络长)` 放宽避免正常三角化弦高误报；`AGENTS.md` 改为以实测 `code_root` 为准；`curve_from_points` 文档补充临时 `.ibl` 导入（`ProDatumcurveFromfileCreate`）与严格禁导入场景的草图实体替代（含 `mirror` 回放 `curve_from_points` 类轨迹也会触发导入）。

## 实机验收证据（本机 Creo 10.0.0.0）

环境：Windows x64 / Python 3.12.10 / **Creo 10.0.0.0**（`creo_release_numeric=42`），重编 MSVC `creo_worker.exe`（SHA256 `404524cd179fd14915e38acaef2585e8ba12cfed2e55f7ee947ac3b19cf02938`）。

| 验证项 | 本机实测结果 |
| --- | --- |
| `thicken(new_body=true)` 两片不相交曲面加厚 | 任务成功，`body_counts`：`objects=2, with_material=2, without_material=0, connected_lumps=2, disconnected_lump_detected=false`；`th_a`/`th_b` 各自独立体（如 `body_id=129/164` 类），`new_body_verified=true`，体积各 `440 mm³`（20×10×2.2），`side='symmetric', thickness=2.2` 包络 Z∈`[-1.1,1.1]`，`area_before_mm2=200.0`、`area_after_mm2=532.0`，空默认体自动清理 |
| `redefine_solidify_body` 改加厚体 | 任务失败并按设计拒绝：`message` 与 `failed_operation.message` 含 `FEAT070_THICKEN_NOT_REDEFINABLE`，`rollback_succeeded=true` |
| 周期 `b_spline` 闭环与开放样条面积 | 7 点 `periodic=true`（8 断点 knots）生成 1 个闭合轮廓 `open_contour_count=0`，转换曲线 vs 原周期曲线 200 采样点最大差 `8.88e-15 mm`；开放 10 点 `through_points` + 闭合线原生/Python 面积差 `2e-13 mm²`，`sketch_shifted.detected=false`、`warnings=null`，`open_end_samples` 带 `same_entity=true` |
| `surface_trim` 草图工具与 compact 面积 | 自动展开 `trim_sk_curtain` 成功裁剪，`area_before_mm2=3600.0`、`area_after_mm2=1200.0`，`compact_operation` 保留面积字段且无截断 |
| `mirror` 按 id 回放与曲面 quilt | 按 `id` 引用 `feature` 的镜像回放成功（`mirror_expanded_count=1`）；普通曲面 `extrude` quilt 原生镜像成功（`feature_id=78`） |
| `sweep` 起点核验两分支 | `trajectory_start="end"` 成功且 `sweep_geometry.trajectory_start_verified=true`；同 L 轨迹 `trajectory_start="start"` 快速失败并报 `SWEEP_TRAJECTORY_START_NOT_ACHIEVED`（消息给出实测 `origin=[20.0,0.0,25.0], normal=[0.0,0.0,-1.0]`）；另测草图段顺序调换与线段 start/end 反转均不改变 Creo 10 对该 L 轨迹的内核起扫点 |
| JPEG 导出基准轴 | 模型显式创建 2 个 `datum_axis` 且会话 `AXIS_DISPLAY` 原值为 `YES` 时，`export(format="jpeg")` 成功：图像目检无基准面/轴线/坐标系标记，`datum_display.hide_status='hidden'`、`restore_status='restored'`、13 项 config 全部 `restored=true` |

## 已知边界与未测范围

- **Creo 12.4.0.0 未实机复测**：反馈单环境为 Creo `12.4.0.0` + `E:\Projects\MCP_CREO_MechDog`，本机只有 Creo `10.0.0.0`，所有原生修复均在本机 Creo 10 实机验证 + Toolkit SDK 头文件核对。按 DEV-140 不设跨版本验收门槛；请反馈方升级到 `0.106.0` 后以其 `creo_server_info` 实测 `code_root` 为准复测（不要凭文档路径判断加载目录）。
- **Creo 12.4 裁剪 quilt 镜像 `ProFeatureWithoptionsCreate=-1` 未复现**：本机 Creo 10 普通曲面 quilt 镜像成功，未能复现反馈中 L 形裁剪 quilt 在 12.4 上的 `PRO_TK_GENERAL_ERROR`（原生 `feature_errors` 为空时 MCP 也无法凭空生成不存在的特征错误详情，已补齐 `failed_operation` 的入参回显与 `message` 指引）。12.4 若仍失败，建议先 `solidify` 或镜像坐标重建/`ExtrudeOp.mirror_plane` 替代，不盲目重试；`kind='body'` 依然明确不支持。
- **`trajectory_start` 不是万能翻转器**：实测 Creo 内核会对部分草图轨迹固定起扫端（不受实体顺序、线段方向、`ProCollection` FROM_TO/翻转指令控制）。本版采用“请求核验 + 不可达快速失败并附实测标架”的诚实契约，而非声称总能翻转起扫端；平面/平滑空间轨迹的成功域以回执 `trajectory_start_verified` 为准。
- **其余既有边界**：`creo_execute_plan` 工具级无 `dry_run`（仅 `round`/`chamfer`/`sheetmetal_bend` op 级支持）；`creo-ir/1.0` 按 D19 保留；Creo 9/13 与全部 `tools/blackbox` 56 场景未在本版逐一重跑（发布门禁实跑全量离线单测、解压 golden/clean-tree 冒烟及 DEV-075 独立解压全量单测结果见[发布记录](../validation/RELEASE-0.106.0.md)）。

## 相关文档

- [功能能力地图](../CAPABILITY_MATRIX.md)
- [主台账](../BACKLOG.md) · [完成档案](../BACKLOG_COMPLETED.md)
- [发布记录](../validation/RELEASE-0.106.0.md) · [上一版版本说明](RELEASE_NOTES_0.105.0.md)
