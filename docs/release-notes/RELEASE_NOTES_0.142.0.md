# MCP_CREO_MechDog 0.142.0

上一版本：0.141.1（提交 `5b9a5ac2b56f8005e65823a0e5814f518aafa0fa`）。本版 **0.142.0**（2026-12-31 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 16 篇）。含 C++ 原生变更（surface_loft 曲线引用核验与工艺预检、曲线连续性采样报告、预览曲线导入特征临时隐藏、quilt_merge 闭合回执），已重编 creo_worker.exe（无需重编常驻回调 DLL）。交付 `BUG-415`、`FEAT-277`、`FEAT-278`、`FEAT-279`、`BUG-416`。

- 修复 surface_loft 将特征 ID 误当 PRO_CURVE 几何 ID 导致 CompleteFeature=-1 且诊断为空：现核验真实曲线类型，唯一单曲线 PRO_FEATURE 自动解引用并披露映射，非曲线/多曲线特征提前拒绝并给 candidate_curve_ids
- surface_loft 新增 craft_precheck（面积骤降>20%/增长>25%、弯半径比<1、主导瓣相位步进>0.30 非阻断告警），相邻非点截面几何重合提前硬拒绝 SURFACE_LOFT_PRECHECK_REJECTED，公开 32 截面硬上限（含收敛点）
- curve_from_points 新增 include_continuity=True 连续性报告：180/360/720/1440 多分辨率切向跳变收敛比区分 G1 光滑与 G0 折角，附 g0_degenerated、min_curvature_radius_mm 与 G2 采样偏差（非固定 5° 阈值）
- creo_inspect_model(detail='full', section='features') 支持 include_geometry_ids=True 直出 geometry_ids 与 curve_geometry_ids；自定义 view_matrix 非正交报错明确 ProMatrix 行向量约定
- creo_capabilities 新增 fail_closed_capabilities 显式目录与 conic/style/trajpar 关键词消歧（草绘 Conic 截面、原生 Style、VSS trajpar 保持 Fail-Closed 并给替代路线）；creo_callback_status 写明 enable_autostart 仅对未来启动生效
- 预览自动临时隐藏并恢复无曲面的曲线导入特征（hidden_curve_import_feature_count），消除 curve_from_points 辅助曲线遮挡截图；新增 fluted_l_handle 配方（第 16 个独立文件/第 17 个 topic）并升级 creo-modeling Skill 护栏
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.142.0.md)。
