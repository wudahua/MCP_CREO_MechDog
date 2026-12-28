# MCP_CREO_MechDog 0.128.5 版本说明

2026-12-28 PATCH，上一版本：0.128.4。纯 Python 变更，无需重编 worker。公开工具 130，默认 compact 20，服务声明 L2。

## BUG-394

修复 CrossCAD-IR 1.2 装配导出。显式写出装配类型、行主序和固定配合，支持按原模型名绑定包内路径，按圆柱轴线定位同轴配合，统一浮点零的符号。

调用 normalize_creo_ir_source 时可传 component_names，将装配临时模型名映射到包内零件名。只有有效的 fix 或默认放置约束才生成 lock。

见[发布记录](../validation/RELEASE-0.128.5.md)。
