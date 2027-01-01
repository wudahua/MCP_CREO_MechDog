# MCP_CREO_MechDog 0.148.1

上一版本：0.148.0（提交 `e039e8a08647d7d846d4a916b508f6509e6530a0`）。本版 **0.148.1**（2027-01-01 PATCH，公开工具 131 / 默认 compact 24，内置种子 12 枚，内置工程配方 16 篇）。纯 Python 变更，无需重编 creo_worker.exe 或常驻回调 DLL。交付 `FEAT-289`。

- 合入 PR #40（FEAT-289 / MD02 第四批）：新增离线只读入口 creo_mechdog.hole_edit_check.check_native_hole_edit 与 20 项回归单测，比对原生孔或单组轴阵列改参前后的相邻 final_reload 修订，核验带保护 set_dimensions、特征身份/父项、成员继承尺寸、基体未指定尺寸及重载后几何响应。（`FEAT-289`）。
- 已知边界与验证口径见[发布记录](../validation/RELEASE-0.148.1.md)。
