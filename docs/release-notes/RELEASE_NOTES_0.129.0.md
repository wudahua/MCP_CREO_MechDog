# MCP_CREO_MechDog 0.129.0 版本说明

上一版本：0.128.10。2026-12-29 MINOR，公开工具 130 / 默认 compact 21，内置种子 12 枚。

## FEAT-263 · CrossCAD-IR v1.3.0

升级依赖后重启 MCP 服务，检查 `creo_server_info.crosscad` 的包版本为 `1.3.0`，支持 Profile 1.3、1.2、1.1、1.0。服务声明保持 L2。此次无需重编 `creo_worker.exe`。

- Profile 1.3 的 39 种节点中，36 种可在满足前置条件时离线编译。拔模限无偏移基准面、轴向拔模和平面锚点。筋限单直线，外置折边限 90° 外尖角总高。开放偏移仅生成独立 XY 矩形平面，不保留偏移关联。
- 拉伸终止方式请写 `end`。1.3 拒绝 `end_condition`，1.0–1.2 接受合法旧值，双键冲突或枚举非法时拒绝。1.3 旋转曲面须给出二维轴线 `axis`。遇到未定位的几何引用，请在源模型重新采样。
- Windows x64 / Python 3.12，官方 48 项与内置 9 项对拍零差异。官方 L1、L2 各 48/48，均未调用原生程序。Creo 10 五件保存重载沿用[上游 PR #51](https://github.com/wudahua/CrossCAD-IR/pull/51) 的既有证据。本轮未重跑实机，未验收 Creo 9 SDK 编译与运行或 Creo 12.4。
