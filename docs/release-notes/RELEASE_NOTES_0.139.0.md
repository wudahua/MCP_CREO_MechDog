# MCP_CREO_MechDog 0.139.0

上一版本：0.138.0（提交 `e6275a4c869768ff2a18a02440fc212de3543dc6`）。本版 **0.139.0**（2026-12-30 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚，内置工程配方 15 篇）。**含 C++ 原生变更，升级后须重编 `creo_worker.exe`（无需重编常驻回调 DLL）**。部分交付 `FEAT-271` Task 1.1C（合并面组中缝只读 G1/G2 连续性测量）。

## FEAT-271 Task 1.1C：合并面组中缝只读 G1/G2 连续性测量

- **共享内部边模式（`shared_edge`）**：`creo_inspect_surface_quality` 新增 `shared_edge={"kind": "edge", "id": N}`，通过 `ProEdgeNeighborsGet` 直接取双邻面沿内部共享边向两侧曲面内探并复用 G1/G2 法曲率张量核，解决 `quilt_merge(join)` 后双面共享内部边无法测量的限制；开放边误传 `shared_edge` 明确拒收。
- **对称面/剖切面跨缝只读采样模式（`seam_plane`）**：新增 `seam_plane` + `seam_faces` / `seam_quilt`（支持持久 Quilt 别名）在纯只读内存中定位平面与目标面组的截线站点并做双侧微偏移采样，解决两半光滑面合并融合为单面、中缝边消失后无法验证连续性的缺口。
- **严格 Fail-Closed 与逐维度统计**：明确拆分返回 `position_samples`、`angle_samples`、`curvature_samples` 与双侧有效站数，缺测（平面无交线、仅单侧有面等）严格保持 `incomplete` 并保留 `compact` 摘要关键判定字段；全模式严格只读，不推进模型 `revision`。

## 升级注意与未开放/未测范围

- **原生执行器重编**：本版新增 `native/merged_seam_core.h` 并修改 `native/surface_quality.cpp`，升级后**须重编 `creo_worker.exe`**；未修改常驻回调 DLL 协议，**无需重编常驻回调 DLL**。
- **未开放与未测范围**：`FEAT-271` 仍为部分交付，保留在开放台账不归档；阶段 5（PS5 DualSense V1–V3）待续跑；单面跨缝当前支持唯一开放截线、双面跨缝支持唯一共享边，闭合截线/多分支交线/跨多内部边连续链与 Creo 9/12.4 实机尚未验收。详细验证口径与边界见[发布记录](../validation/RELEASE-0.139.0.md)。
