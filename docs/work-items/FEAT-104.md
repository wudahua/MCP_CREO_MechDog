# FEAT-104：装配组件按 label 移除

类型：功能

优先级：P2

分类：**已有修复但待验收**。0.54.0 交付装配组件按 `label` 移除；WorkBuddy 黑盒待验。

状态：已有修复但待验收

目标版本：0.54.0（已交付）；WorkBuddy 黑盒待验

来源：0.52.0 反馈 §5，见 [反馈修复计划](BUG-205.md)。

将 `assemble_component` 时使用的业务标签以 `label` 传给 `creo_remove_component` 或同名计划操作。保留现有 `component` 标签/特征 ID 入口，两者必须且只能给一个。验证两种入口生成同一原生操作，空输入、重复输入及不合法标签提交前拒绝。实机用新建装配验证剩余组件、源文件及保存重载。

### 2026-12-01 本机验收

Windows / Creo 10.0.0.0 / release 42，基线 `3175b996`，`dirty=true`，worker 源码 `366647e812fc19acc4525c75022ecfc5a4900abd558bae581c438d50574b7966`。通过 `tools/guarded_live_run.py` 执行 `tools/live_tests/test_feat104_remove_component_label.py --confirm-session-usable`。stdio 提交 `creo_remove_component(label="remove_me")` 的 job `f818264c…` 保存重载通过，两个 occurrence 减为一个，保留件的身份和放置记录完整，源文件字节及 revision 保持原值。证据 `build/feat104_remove_label_f818264c.json`。计划旧形态及新字段归一化由单测核对，WorkBuddy 未复验。
