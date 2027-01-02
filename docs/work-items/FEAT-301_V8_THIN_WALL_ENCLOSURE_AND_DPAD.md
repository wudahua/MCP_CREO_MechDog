# FEAT-301: PS5 DualSense V8 可拆 2.0 mm 薄壁结构、内构与尖头方向键重设计

- **状态**：已完成 Creo 10 实机闭环验收（本地分支 `codex/feat-301-ps5-v8-enclosure`，未合入 `main`、未发版）
- **基线提交**：`5b67e8da`（`codex/feat-300-ps5-v7`）
- **受控范围**：纯 Python 可复用助手、配方文档、V8 生成器、单元测试与文档（未改动 C++ 原生源码、常驻回调 DLL、`v6_parts.py` / `v61_parts.py` / `v62_parts.py` / `v7_parts.py`、`version.py`）

## 1. 目标与核心交付

1. **通用薄壁分壳与方向键助手**（[enclosure_helpers.py](../../src/creo_mechdog/enclosure_helpers.py)）：
   - `screw_boss_ops`：支持上下双向螺柱圆柱、可选同轴导向孔与径向加强筋，零硬编码拓扑 ID；
   - `directional_arrow_outline_2d` / `directional_arrow_pocket_entities` / `directional_arrow_key_ops` / `directional_arrow_finish_op`：生成纤细尖头五边形方向键（长 `7.2 mm` × 宽 `5.1 mm`，`1.41:1`，向心内凹弧面 + 浅刻外指三角 `▲ ▼ ◄ ►` + C2 双色材质）及精确 `+0.30 mm` 偏移的同形异形孔位；
   - `exploded_assembly_ops`：按 Z 层级无损生成爆炸装配位姿，保留全部旋转标架与 C2 双色零件顺序。
   - 同步补充 [thin_wall_housing.md](../../src/creo_mechdog/recipes/thin_wall_housing.md) 第 4 节工程配方。
2. **PS5 DualSense V8 26 件可拆工程装配**（[v8_parts.py](../../examples/ps5_dualsense/v8_parts.py)）：
   - **可拆上下壳（`upper_shell` / `lower_shell`）**：复用 V7 主外形与 `variable_radii (9.5→8.2→7.0)` 对称圆角，沿 YZ 阶梯分型面切出精确 `0.30 mm` 名义分型缝，并内置 4 对同轴螺柱（`(±41.5, 22.0)` 与 `(±41.5, -6.5)`）和 2 条电池限位筋。
   - **内部工程模块**：`1.6 mm` 深绿 PCB 板（`main_pcb`，`Z ∈ [+0.2, +1.8]`，含 4 颗 `Ø3.0 mm` 安装孔、双摇杆电位器块与 USB-C 插座）与圆角锂电软包（`battery_pack`，`46 × 18 × 5.8 mm`，`Z ∈ [-6.6, -0.8]`）。
   - **真机前脸与方向键重设计**：珠光白缎面 `touchpad` + 冰蓝灯条；`black_chin`（`Z ≥ +2.2 mm`）的 **2×5 扬声器微孔上移至 `btn_ps` 上方**；左侧十字键换为 4 枚纤细尖头方向键（珠光白本体 + 深灰 C2 三角标识）与精确同形异形孔位。

## 2. 抽壳实测与 2.0 mm 内腔减去回退证据

按红线先尝试原生 `PRO_FEAT_SHELL`（先移除 3 张活动 `SPLIT_CUT` 平面分型面，最多 2 次假设），均因自由曲面 `p2c→p3` 握把尖端与变半径圆角交界而触发 `[shell: unregenerated]`：

| 尝试 | 模型 | 厚度 | Job ID | 结论 |
| --- | --- | ---: | --- | --- |
| 1 | `upper_shell`（初版） | `2.0 mm` | `9d8f940266b94de7a9b797820725431b` | 失败：`[shell: unregenerated]` |
| 1 | `lower_shell`（初版） | `2.0 mm` | `57a0b9ed172847078e8193d6fa92ef3c` | 失败：`[shell: unregenerated]` |
| 2 | `upper_shell`（初版诊断） | `1.0 mm` | `04339650cf8d49bc902625651f790a7a` | 失败：`[shell: unregenerated]` |

据此切换至实测包络驱动的 **3 区造型 `2.0 mm` 内腔减去法**（`v8_upper_cavity_cut_ops` / `v8_lower_cavity_cut_ops`）：基于 `creo_inspect_surface_quality` 实测的外壁坐标（翼侧与握把管 X 边界）构造严格内缩内腔，经首轮目视消除翼侧破面后重建洁净 v2 上下壳并实测 `creo_probe_points`：

| 壳体 | 终版模型 ID | 掏空后体积（开孔前） | 内腔探点 | 关键实测壁厚区间 |
| --- | --- | ---: | --- | --- |
| `upper_shell` | `33a93f30f7714f149a1a62d021153dfb`（rev 6） | `80,170.9 mm³`（`job=76d92e4d`） | **10/10** `inside_solid=false`（`job=e09c7749`） | 顶冠 `(±10, 10)` `2.20 mm`；中翼 `(±28, 4)` `2.84 mm`；螺柱锚点 `(±41.5, 22)` `5.02 mm` / `(±41.5, -6.5)` `6.40 mm` |
| `lower_shell` | `6cfa5ba8fbdb4076abc5e9afbfb1af03`（rev 5） | `101,983.5 mm³`（`job=961883c7`） | **10/10** `inside_solid=false`（`job=73434d6f`） | 中心 `(±10, 10)` `5.40 mm`；翼腹 `(±28, 4)` `3.14 mm`；螺柱锚点 `(±41.5, 22)` `4.85 mm` / `(±41.5, -6.5)` `6.21 mm` |

> 注：两壳均保持 `single_material_solid=true`、`healthy=true`，外观无破面。

## 3. 全量拔模 DFM 分析（`creo_inspect_surface_quality`）

分批（每批 ≤8 面）对上下壳全部实体面采样（`draft_tolerance_deg=1.0`，`wall_thickness_mm=2.0`，数据落盘 `build/ps5_v8/v8_dfm.json` 与 `v8_dfm_summary.json`）：

| 壳体 | 脱模方向 | 评估面数 / 总面数 | 完整面数 | 有效样点 | 最小角 / 最大角 | 负角样点 | `<1°` 样点 | 最差点 (mm) | 局部加厚风险统计 |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| `upper_shell` | `[0, 0, 1]` | `159 / 159` | `158` | `15,799` | `-90.0° / +88.98°` | `3,879` (`24.6%`) | `10,322` (`65.3%`) | `[-40.96, 26.04, 1.15]` | `pass: 146, hard_fail: 12, unknown: 1` |
| `lower_shell` | `[0, 0, -1]` | `112 / 112` | `108` | `11,202` | `-90.0° / +90.00°` | `2,006` (`17.9%`) | `8,526` (`76.1%`) | `[-68.43, -7.55, 0.85]` | `pass: 96, warning: 2, hard_fail: 10, unknown: 4` |

> **诚实边界说明**：负角样点与 `<1°` 样点主要来自水平分型面、内腔阶梯壁以及流线型握把悬垂倒扣区；**当前几何不代表可直接单向直开模量产**，实际注塑需配合斜顶/滑块侧抽芯及拔模角优化。

## 4. 总装、干涉/间隙与爆炸视图验收（Creo 10.0.0.0）

- **标准装配 `ps5_v8_asm`**：`eef9e687147b4488a513f15de4461b57`（rev 3，Stage 1 装 17 件 `78e58273` → Stage 2 着色 `7568cd57` → Stage 3 装 9 枚 C2 双色件 `65ce6c0f`）：
  - **`ProFit` 精确干涉**：**0 对（`0.0 mm³`）**（`job=5672b3ec`）
  - **配对间隙**：**30/30 `clear/ok`**（含外控键帽、肩键/扳机、上下壳分型缝、`main_pcb` 与上下壳/`black_chin`/`battery_pack`、`battery_pack` 与 `lower_shell`）
  - **STEP 导出**：`2,577,788 B`（`build/ps5_v8/ps5_v8_asm.stp`，`job=df0cfb8f`）
- **爆炸装配 `ps5_v8_exploded`**：`e98bc1017a02437995082b3c5a5eadc5`（rev 3，`b77badbb` / `cc25383a` / `4a05b896`）。
- **关键零件模型 ID**：`upper_shell` `33a93f30`、`lower_shell` `6cfa5ba8`、`black_chin` `3b08e10f`、`main_pcb` `f37defa6`、`battery_pack` `6af4cc41`、`dpad_up/down/left/right` `3a55b829`/`5b2ab70e`/`48d9a90b`/`31fd6079`（各 `107.6961 mm³`）。

### 8 视角 1920×1080 目视核验（`build/ps5_v8/`）

| 视图 | Job ID | 核验结论 |
| --- | --- | --- |
| `iso.jpg` | `25bfe568` | 外壳流线光滑无破面，黑白分色与白色触摸板层次清晰 |
| `front.jpg` | `e9f3db69` | 2×5 扬声器微孔位于 PS 键上方，方向键与动作键对称协调 |
| `right.jpg` | `d9408d84` | 0.30 mm 阶梯分型缝清晰平直，肩键与扳机贴合自然 |
| `grip_shoulder.jpg` | `d7f7d794` | 握把根部变半径圆角顺滑，无任何内腔外露破洞 |
| `icons.jpg` | `e7cb3d89` | 右侧四动作键与高密 `○` 图标对比清晰 |
| `dpad_closeup.jpg` | `99ad6184` | 4 枚纤细尖头五边形方向键、内凹弧面、深灰 `▲ ▼ ◄ ►` 标识与同形异形孔贴合度显著优于 V7 |
| `exploded_iso.jpg` | `73b63d4f` | 上下掏空壳体、内构螺柱/限位筋、深绿 PCB（电位器块/USB-C）、银色电池包与 C2 按键层级分明 |
| `exploded_side.jpg` | `80bdbaca` | 各 Z 层级爆炸间距单调不重叠，下壳底部接口开孔清晰 |

## 5. 离线单测与未测范围

- 定向单测：`tests/unit/test_enclosure_helpers.py`、`test_feat301.py`、`test_feat300.py`、`test_parting_helpers.py`（结果见提交汇报）。
- 未测范围：未执行 Creo 9/12.4 跨版本复验、未做实际紧固螺丝/卡扣/弹簧柱、未做模流分析或消除握把倒扣的滑块分模设计；本地分支尚未合入 `main`、未推送远端、未发版。
