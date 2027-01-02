# Parametric Curves, Cam Laws & Point-Table Fitting

基线版本：**0.153.1**。本文件沉淀参数映射公式、周期波形曲线、凸轮运动规律、型值点光滑拟合与扭转轨迹的工程范式，并明确 MCP 离线离散采样落地流程与 Fail-Closed 边界。

## 1. MCP 标准落地流水线（替代原生方程曲线 / 基准图形）

> **Fail-Closed 边界**：当前 MCP `0.153.1` **无**原生“方程曲线（Equation Curve）”、“基准图形（Datum Graph / `evalgraph`）”、“Pro/PROGRAM 条件隐含”及“带 `trajpar` 的原生 VSS”工具/op；`set_relations` 仅支持**单行简单算术赋值**（函数白名单：`abs, ceil, floor, sin, cos, tan, asin, acos, atan, atan2, sqrt, exp, ln, log, mod, min, max`，**不支持 `IF...ENDIF`**）。

遇到方程曲线、周期波形、凸轮轮廓或型值点曲线时，统一走以下 3 步闭环：
1. **离线 Python 解析生成点列**：按参数方程/运动规律在 `t ∈ [0, 1]`（弧度制，注意 Creo GUI 方程曲线默认角度制与跨端 CAD 弧度制差异）上均匀或按曲率自适应采样。
2. **离线几何预检**：核对弦高误差、相邻切向转角突变、曲率极值（`min_curvature_radius_mm`）与凸轮加速度连续性（S/V/A/J）；对粗采型值点先做多项式/光滑样条重采样，**切勿直接生硬插值带噪声的稀疏点**。
3. **原生建模落地**：
   - **3D 空间曲线** → `creo_curve_from_points`（内存直建 C2 三次 B 样条；传 `include_continuity=True` 核对 `continuity_report` 与 `max_point_error_mm`；注意取回执的 **`curve_id`** 而非 `feature_id` 给 `surface_loft` 引用）。
   - **2D 草图曲线** → `b_spline` + `through_points`（保持 `dimensioning="auto"` 或 `"coordinates"`，切勿传 `"autodim"`；若用于闭合 `extrude(mode="cut")` 失败，设 `approximation_segments`）。
   - **变截面沿路径成型** → 离线按 `t_i ∈ [0, 1]` 站位生成多组显式截面曲线，再调 `creo_surface_loft(interpolation="smooth")`（≤ 32 站位，详见 [surface_pitfalls.md](surface_pitfalls.md) 与 [sweep.md](sweep.md)）。

## 2. 参数变量 `t ∈ [0, 1]` 映射与周期/精度函数

| 需求 | 通用公式（离线 Python / 参数关系） | 易错点 |
| --- | --- | --- |
| 线性区间映射 `[a, b]` | $S(t) = a + (b - a) \cdot t$ | 跨 `360°` 圆弧（如 `[310°, 45°]`）须先展开为 `[310°, 405°]`（即 `b = a + delta`），严禁直接减出负跨度 |
| 角度制 ↔ 弧度制 | `deg = t * 180`（对应 `[0, π]`） | 避免把弧度区间 `[0, π]` 直接填进角度制三角函数 |
| 周期取余 `mod` | `u = (k * t) % period`（Creo 关系为 `mod(a, b)`） | 用于矩形螺旋、波纹管周期循环；在 `u = 0` 处注意一阶导跳变是否需圆角过渡 |
| 实数小数位向上/向下控制 | `math.ceil(x * 10**n) / 10**n` / `floor` | Creo 原生 `ceil(val, n)` / `floor(val, n)` 支持第二参数控小数位数；**`set_relations` 校验未验证双参数形态，离线先算最稳** |

## 3. 典型工程曲线数学范式

### A. 螺旋线 / 螺旋筋 / 矩形螺旋
- **圆柱/截锥螺旋线**：柱坐标 $r(t) = r_0 + (r_1 - r_0)t$，$\theta(t) = 2\pi N t$，$z(t) = H t$；等径普通螺旋优先用 `helical_sweep(frame_mode="constant_axis")`，需要**自定义截面或螺旋筋阵列**时，先用 `creo_curve_from_points` 生成螺旋引导线再定截面 `sweep` + `axis_pattern(full_circle=true)`。
- **矩形螺旋（带圆角/棱角周期）**：柱坐标 $R(t) = \dfrac{W/2}{\cos\!\left(\tfrac{\pi}{4} - \operatorname{mod}(2\pi N t,\; \tfrac{\pi}{2})\right)}$（角度制：`THK_LM / cos(45 - mod(360*N*t, 90))`），$\theta = 2\pi N t$，$z = H t$；采样时在 `90°` 拐角附近加密或改用 `composite_curve`（直线 + 小圆弧）避免样条过冲。

### B. 周期截面波纹管（正弦波 / 自定义图形波）
- **正弦波纹管**：先测得 3D 中心路径总长 $L$，给定波长 $P_{\text{wave}}$、平衡半径 $R_0$、振幅 $A$，则总周期数 $N_{\text{cyc}} = L / P_{\text{wave}}$，各站位半径 $R(s) = R_0 + A \sin(2\pi \cdot \frac{s}{L} \cdot N_{\text{cyc}})$。
- **自定义单周期波形**：用 `evalgraph("W", mod(s, P_wave))` 等价替换为 Python 查表/分段函数 `profile_func(s % P_wave)`。
- **MCP 落地**：离线沿路径等弧长切站，在每个法向局部坐标系下生成圆环/波形截面 → `surface_loft`（≤ 32 站位；若波纹周期过多，拆成每段 ≤ 30 站位的多段放样再 `creo_quilt_merge`，避免 `phase_aliasing`）。

### C. 盘形凸轮 4 类核心运动规律（无量纲 $T = t / t_h \in [0, 1]$，总升程 $h$）

| 运动规律 | 位移方程 $S(T)$ | 冲击特性 | 适用速度 |
| --- | --- | --- | --- |
| **等加速等减速**（抛物线） | $T \le 0.5:\; 2h T^2$；$T > 0.5:\; h - 2h(1-T)^2$ | 起/中/终点加速度突变（刚性/柔性冲击） | 低速轻载 |
| **余弦加速度（简谐）** | $\dfrac{h}{2}\bigl(1 - \cos(\pi T)\bigr)$ | 速度连续，起/终点加速度突变（柔性冲击） | 中低速 |
| **正弦加速度（摆线）** | $h\left(T - \dfrac{\sin(2\pi T)}{2\pi}\right)$ | 全程无明显冲击（起/终点 $A=0$） | 中高速 |
| **5 次多项式 / 修正正弦 / 修正梯形** | 按分段无量纲 $S/V/A/J$ 系数生成 | 无冲击、动力均衡/振动极小 | 高速/超高速 |

- **盘形凸轮落地校验**：按升程段 / 远休止 / 回程段 / 近休止逐段采样生成极坐标 $(R_b + S(\theta),\; \theta)$ 闭合轮廓，**离线必检**：① 分段连接点处 $V$ 连续（G1）及高速凸轮 $A$ 连续（G2）；② 曲率半径 $\rho > 0$（避免廓线自交/尖点）。单停留修正梯形等终点加速度非零时，如实标注“G0/G1 连续、G2 不连续”。

### D. 螺旋桨 / 翼型粗型值表光滑拟合
- **痛点**：从型谱/型值表读取的离散采样点含测量/舍入噪声且彼此无曲率关联；直接用点列强行插值会让曲面贴合毛刺，出现棱线与曲率振荡。
- **推荐流程**：
  1. 先按弦长、最大厚度位置、叶厚分布矩阵算出各径向站位（如 $0.2R \dots 1.0R$）基准点云；
  2. 在离线 Python 中做**低阶多项式拟合或光顺 B 样条拟合**（强制固定首尾端点，核对最大拟合残差 `max_point_error_mm` 与二阶导变号次数，消除锯齿）；
  3. 再按实际安装角/螺距角对每站做刚体平移旋转，输出给 `creo_curve_from_points` / `surface_loft`（单特征 ≤ 32 站位；对称多桨叶只建单叶再 `axis_pattern(full_circle=true, count=Z)`）。

### E. 双螺旋 / 莫比乌斯环等空间扭转结构
- **双螺旋骨架**：离线直接生成两条相位差 `180°` 的 3D 螺旋线 + 等距横档连线坐标（避免在装配中用可变截面扫描扭转曲面派生参考坐标），以刚体 `fixed` 位姿装入组件。
- **莫比乌斯环（单面 180° 扭转闭环）**：MCP 无原生“扭曲（Warp）+ 环形折弯（Toroidal Bend）”特征；直接用参数方程在离线生成中心圆环上截面随极角 $\theta \in [0, 2\pi]$ 旋转 $\theta/2$（半圈）的 3D 站位截面轮廓，拆成 2 段开弧 `surface_loft` 再 `creo_quilt_merge` / `thicken`（注意接缝处截面绕向反转 180° 需对齐顶点顺序，防止扭转打结）。
