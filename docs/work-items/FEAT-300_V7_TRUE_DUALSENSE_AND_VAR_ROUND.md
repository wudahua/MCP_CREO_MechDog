# FEAT-300 多边独立变半径圆角、分壳雕塑助手与 DualSense V7

类型：功能
优先级：P1
状态：本地验证完成，独立本地分支（未合入 main、未发版）
目标版本：未排期
来源与关联：[FEAT-284](FEAT-284_SURFACE_DETAIL_AND_PS5_V61.md) · [能力地图](../CAPABILITY_MATRIX.md) · [V7 生成器](../../examples/ps5_dualsense/v7_parts.py) · [分壳辅助](../../src/creo_mechdog/parting_helpers.py)

## 问题与范围

1. **V7-M1（多边独立 `variable_radii`）**：此前 `native/generic_round.cpp` 仅在第一条匹配边上求值 `ratio` 变半径控制点并复用到其余集合，导致对称双边变半径圆角在第 2 条边因控制点离边失败。现改为 `vr_point_ids_by_edge`（`std::map<int, std::vector<int>>`），为每条解析边独立计算并绑定 `PRO_E_STD_POINT_COLLECTION_APPL`。
2. **V7-M2（曲面分壳与共形雕塑助手 + 配方）**：新增离线辅助 [parting_helpers.py](../../src/creo_mechdog/parting_helpers.py)（`symmetric_arc_parting_points`、`curved_parting_loop_entities`、`conformal_dish_cut_ops`、`high_density_circle_ring_entities`）与单测 [test_parting_helpers.py](../../tests/unit/test_parting_helpers.py)，同步更新 [消费电子外观装配配方](../../src/creo_mechdog/recipes/consumer_electronics_product_assembly.md) 第 4 节。
3. **PS5 DualSense V7「真机流线分色版」**：保留 `v6/v61/v62` 不变，新增 [v7_parts.py](../../examples/ps5_dualsense/v7_parts.py) 并从零经 `resident_panel` 完成 23 件重建：引入 `p2c` 圆润握把收口环、弧绕双摇杆的标志性 V/U 弯曲黑白分界线、肩侧 `R=8.0` + 根部 `variable_radii (9.5 → 8.2 → 7.0 mm)` 原生相切链、齐平流线 `L1/R1` 与外翘弧唇 `L2/R2`、收短内藏式触摸板与双冰蓝光条、向心球面内凹分体十字键、C2 金属银双色 `PS` 徽标与 48 边正圆 `○` 图标。

## 实机验收（Creo 10.0.0.0，`v0.154.0` 基线 `8fa3bf97`）

### V7-M1 原生变半径验证

- **对称直边试件**：`model_id = f92042d9849748fea5441e4dd0e677a9`，单特征 `round(variable_radii=[2.0→6.0])` 配合 `edge_filter(expected_count=2)` 一次通过（`job = 66a6dc3fb36b4631a10371a04e368fab`），实测体积 `47703.358 mm³`（解析参考 `48000 - 297.6 ≈ 47702.4 mm³`），`saved_file_reloaded_and_verified=true`。
- **V7 白壳自由曲面链**：改用顶层 `"propagate": "chain"`（Creo 原生 `PRO_CURVCOLL_TAN_INSTR`）后，双侧握把根部 `variable_radii (9.5 → 8.2 → 7.0 mm)` 一次通过（`job = 0fcc48b17a9240ce883e7a48eb448e7b`）。（注：改用 `edge_filter.propagate_tangent_chain=true` 会拆成 16 个边集并混入两条 `0.033 mm` 碎边，导致内核失败；已固化在配方与 `v7_parts.py` 中。）

### 23 件终态（全部 `healthy=true`、`single_material_solid=true`、`saved_file_reloaded_and_verified=true`）

| 组件 | `model_id` | 修订 | 体积 mm³ |
| --- | --- | ---: | ---: |
| white_shell | `a986323c27cd458380e07c45b6033007` | 7 | 136144.015 |
| black_core | `244e588fac0d431983b721dc893c0541` | 6 | 82351.641 |
| l1_bumper | `1c266411afae4252ac451b1b97d8340d` | 1 | 1949.979 |
| r1_bumper | `b5eaaaf5e2524be8899f905765580cd5` | 1 | 1949.979 |
| l2_trigger | `f796dddd15234455987b549df9960296` | 1 | 3757.228 |
| r2_trigger | `5a334a0199af4525b4d6054fcc1ff88a` | 1 | 3757.228 |
| touchpad | `0cdb1236ea4b4f529fb239bc1dbb6c99` | 1 | 6991.026 |
| lightbar_l | `082cd2313c4a4a6c9caaa97462100339` | 1 | 76.032 |
| lightbar_r | `36d0ba924ce84978bcb33e74d3821de9` | 1 | 76.032 |
| stick_l | `61540389d9de4562b7eaa3719b6aafa1` | 1 | 2812.151 |
| stick_r | `3e9ad486247b4265abafc5baf4c2d0d5` | 1 | 2812.151 |
| btn_tri | `c40796cf61234048bd332a0375e41736` | 2 | 171.563 |
| btn_cir | `01b5053978b14ec3b62781c2573e7115` | 2 | 170.907 |
| btn_crs | `d2712fc159dc4bd883629e145ba24c4f` | 2 | 171.373 |
| btn_sqr | `ae8de34696f44f5fb37b63baf3c09d22` | 2 | 170.939 |
| dpad_up | `96cb52c73e8d483bb2e7a8c44b96229e` | 1 | 56.168 |
| dpad_down | `01c5246a3d1c43de8043d6ea365ac955` | 1 | 56.168 |
| dpad_left | `79cc11b7f113417e90c5aa1d5f26792c` | 1 | 56.168 |
| dpad_right | `5f0370dd7f714f1d8cfb20336742f0fa` | 1 | 56.168 |
| btn_create | `4c9a86f3809b409eae73bafc46289209` | 1 | 39.804 |
| btn_options | `78ab973b2a2a43b3a0eb622380749c6d` | 1 | 39.804 |
| btn_ps | `fea5f6d11ddf4d84b6bad30f8bd55a04` | 2 | 140.395 |
| btn_mute | `1e5ba56e3ebc4d4ebc247b168ae73d77` | 1 | 33.963 |

### 关键作业与总装核验

- 白壳：`s0` `a11c5e86fb8c4658ab4fde1e3b0682f0` → `s1` `6160314ef6d84ad7b727c542d06c7600` → `s2` `1005b52eb21b45539195409d36ca5cff` → 肩侧 `R=8.0` `506fd98fe7774e4086e7035f463ae356` → 根部 `variable_radii` `0fcc48b17a9240ce883e7a48eb448e7b` → 弯曲 U/V 雕刻 `376d4646f67d493d88c296275f96471c` → A1 10/10 `2d160f2ed354444c8cb91768f3c2400e` → 贴面沉孔 `40faf6412269455eb291ab57cfbbdee2`。
- 黑芯：`s0` `c77d0f829461488582699b1de38e0ee7` → `s1` `5e0ee52b3e8b4274885fa7c1bd9b7dc2` → `s2` `991a8c07485b4de480aaf2093c9ba8bd` → `s3` `19e8a643825e43c0a23c9db3aa5090fe` → 月牙让位 `cbb0eafee95f422eb07b783c0c3f58d8` → 上肩让位 `9b29b0cda6a740faa295a185e45f1728`。
- 总装：`f595c8d82dd24c65b5a52845c7aa63d6`（修订 3；18 件基座 `ea10adbb4af7495da4c593e469074757` → `v7_*` 族表着色 `1a642d94224343bc9f53a5c67494f9e9` → 装入 5 枚 C2 双色件 `dc3fbc6c48314191b0501af0ade11646`）。
- **A2 精确干涉与间隙（`da69839e0b7845988327f828381e20d2`）**：**ProFit 精确干涉 0 对（0.0 mm³），24/24 配对间隙全 `clear/ok`**（前 10 键 `0.3000 mm`、L1/R1 `0.4000`、L2/R2 `0.5000`、触摸板 `1.4938`、灯带对壳 `0.3329`、灯带对触摸板 `0.3123`、双摇杆对黑芯 `0.9000`、PS/Mute 对黑芯 `0.3000`、黑芯对白壳 `0.4340 mm`）。
- **STEP 导出（`e2d7de7fc1a5456297cbbd9f692a5d0f`）**：`2,178,429 B`。

### 六视角 1920×1080 `shaded_with_reflection` 目视核验（`build/ps5_v7/`，不入 Git）

| 文件 | 作业 | 目视结论 |
| --- | --- | --- |
| iso.jpg | `0d206bf486bb4e9e8cf4e490ce27ee1b` | 标志性弯曲 U/V 黑白分色包裹双摇杆，握把根部变半径过渡连贯顺滑，无破面或浮空。 |
| front.jpg | `1740f7f867024996a360ea9aa3318e61` | 正面轮廓极接近 DualSense，双侧对称，齐平肩键与金属银 PS 徽标清晰醒目。 |
| right.jpg | `5135e97831874527a3b240a7f7aee28c` | `p2c` 握把末端圆润无折面，肩侧大过渡柔滑，`L1/R1` 齐平、`L2/R2` 下缘外翘自然。 |
| grip_shoulder.jpg | `369fc97b859949da91cd01dbd14123df` | 根部与肩部连续高光，按键贴面无穿模或缝隙异常。 |
| icons.jpg | `d2bcf7e8ac7d44f68367b9610ca4ea11` | `○` 图标呈正圆无多边形感，`btn_sqr` 左侧原黑边彻底消除，弯曲阴影缝匀称锐利。 |
| dpad_chin.jpg | `971e66345d0e4d2396eeff0f55678c1d` | 4 枚十字键呈现向心球面内凹窝，金属银双色 PS 徽标与 2×5 扬声器孔排布清晰。 |

## 门禁与未测范围

- 仅提交于本地分支 `codex/feat-300-ps5-v7`（未合入 `main`、未改 `version.py`、未发版）。
- 未跑全量单测、跨 Creo 版本复测或薄壁抽壳/模具可制造性验证；右视图中蓝光条尾部仍保留约 1–2 mm 可见高光边，后续如需完全隐藏可进一步下移触摸板倾斜原点 Z。
