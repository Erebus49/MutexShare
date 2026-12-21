# V3 大电路的乘法、乘加与互斥共享

**100 个面积最大的公开电路中，平衡策略平均降低面积 55.31%，降低总负裕量绝对值 43.67%。** 全部 100 例的面积、TNS 和最差路径裕量逐例不退化，其中 90 例同时实现两项降幅超过 30%。这些数字是有 SDC 约束的门级测量，适用范围为这批大电路。未在其余 4,900 例上评测 V3。

[题面](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [公开设计版本](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2) · [基线排名](reports/scale/base_all.csv) · [总表](reports/scale/summary.csv) · [逐例选择](reports/scale/decisions.csv) · [原始测量](reports/scale/measurements.csv)

## 怎样选大电路

用同一套 Yosys 0.52、ABC、gscl45nm 工艺库和 OpenSTA 测完 5,000 个原始组合设计。按原始门级面积从大到小选前 100 个，平局按用例名排序。最小入选面积 259,755.67，最大 372,253.92。这 2% 的设计贡献了全部基线面积的 16.27% 和总负裕量绝对值的 13.95%。64 例是乘法，36 例是乘加。

按排序相邻两例配对，分别放入[开发集](lock/scale/train.txt)和[留出集](lock/scale/test.txt)，让前一版见过的设计进入开发集。选取逻辑见[测量脚本](tools/large_scan.py)。每组 50 例，互不重叠。冻结[算法与名单校验值](lock/scale/method.sha256)后才开始留出集的 V3 候选评测。用例编号、生成器注释和运算类型标签均不参与实现选择。

## 最终实测

每个电路先计算相对降幅 `100 × (1 − 新值 / 基线值)`，再等权平均。TNS 取绝对值，本组基线均非零。平均数和按总和计算的比率分列在[结果表](reports/scale/summary.csv)中。每项策略在每例只取一张实测网表的全部指标。

| 方案 | 开发面积降幅 | 开发 TNS 降幅 | 留出面积降幅 | 留出 TNS 降幅 | 留出最差路径退化数 |
|---|---:|---:|---:|---:|---:|
| V2 时序优先 | 27.66% | 12.76% | 22.41% | 11.34% | 1 |
| V2 保护最差路径后按面积选 | 46.44% | 10.52% | 45.95% | 9.68% | 0 |
| V3 单候选 | 41.90% | 44.71% | 42.83% | 43.35% | 0 |
| V3 平衡 | 55.77% | 44.32% | 54.85% | 43.02% | 0 |
| V3 面积优先 | 64.74% | 41.41% | 61.25% | 40.89% | 0 |
| V3 时序优先 | 43.10% | 44.95% | 44.58% | 43.51% | 0 |

V2 重新生成了七种实现和两次 MIP 求解允许产生的混合网表。原始面积、TNS 和最差裕量逐例与全量扫描一致。200 次 HiGHS 求解中 71 次达到模型最优，129 次达到 0.4 秒时限。[求解记录](reports/scale/v2_trials.csv)保留了选择与求解状态。V3 比较固定的三个实现，直接用实测结果选解。两版都可以回退至原设计。

平衡策略在全部 100 例上的面积总和下降 55.36%，TNS 绝对值总和下降 42.58%。按运算类别分开看，纯乘法的两个平均降幅为 60.69% 和 49.53%，乘加为 45.75% 和 33.25%。[运算类型分组](reports/scale/by_kind.csv)显示乘加仍有进一步改善时序的空间。

## 从 RTL 到门级网表

1. 用 [mutex_share](src/mutex_share.cc) 分别生成只重排选择逻辑的 `guard`、完全共享的 `native` 和在选择前预计算部分算术的 `partial`。多扇出结果只有在所有用途都覆盖时才允许删除。
2. [balance_products](src/product_tree.inc) 对四个或更多因子的乘法链分层配对。只跨越单一用途、相同符号语义且中间结果与目标同宽的节点，保留截断和外部使用。对四因子链，可以把三次串联乘法改成两层。
3. [column_products](src/column_heap.inc) 在 Yosys 的 `$macc` 或 `$macc_v2` 上执行自定义基 4 Booth 编码，并让多个乘积、加项和减项进入同一个按位权组织的压缩树。每一位的负项按 `−b = (1−b)−1` 处理，统一结算常数修正。按 Dadda 高度序列逐层压缩到两行，最后做一次进位传播加法。
4. [pack_compressors](src/large_arith.cc) 用 gscl45nm 的 FAX1 和 HAX1 实现压缩层中的全加器和半加器，直接连通可简化的位置。其余逻辑继续走 ABC，使用与基线一致的 600 ps 目标、BUFX2 驱动和零额外负载。OpenSTA 读取每例的 SDC，虚拟时钟周期为 1 ns。
5. [选解代码](tools/large_policy.py) 先拒绝面积、TNS 或最差裕量任何一项变差的实现。`balanced` 最大化面积和 TNS 两个相对降幅中的较小值，平局按 TNS 再按面积。`area` 和 `tns` 分别优先对应指标。`single` 只尝试 `guard` 路线。平衡策略在 100 例中分别用了 40 份 `guard`、15 份 `native` 和 45 份 `partial`，没有回退。

采用二值组合语义，Yosys 的 `$pmux` 需合法零热或独热。自定义压缩树仅处理支持的 2 至 256 位输出和有界输入，跳过不支持的单元。该实现依赖 gscl45nm 的具体单元、引脚和逻辑函数。没有做布局布线、寄生提取、商用工具对照或企业盲测。

### 最大样本 case_0872

| 实际实现 | 面积 | TNS（ns） | 最差裕量（ns） |
|---|---:|---:|---:|
| 基线 | 372,253.92 | −489.599 | −5.182 |
| V3 只改选择逻辑并优化乘法 | 196,043.04 | −262.694 | −2.899 |
| V3 完全共享并优化乘法 | 61,189.68 | −1,397.752 | −26.693 |
| V3 部分共享并优化乘法 | 97,345.49 | −623.464 | −13.721 |

这个例子清楚地说明了逐例筛选的作用。共享程度最高的网表面积最小，但最差路径大幅变慢。平衡策略选择第二行，面积下降 47.34%，TNS 绝对值下降 46.35%。[实测数据](reports/scale/example/measurements.csv) · [实际决策](reports/scale/example/decision.json) · [逐引脚时序](reports/scale/example/sta.log)

## 把算术优化和互斥共享的收益分开

三种最终候选及选择规则固定后，又对全部 100 例做了两组去除互斥共享改写的对照。两个额外候选不参与上面的最终选解。ABC、Liberty、SDC 和统计方式均相同。

| 依次增加的处理 | 面积平均降幅 | TNS 绝对值平均降幅 |
|---|---:|---:|
| 仅自定义乘加压缩树与专用加法器 | 41.62% | 22.83% |
| 再平衡连乘 | 41.25% | 35.28% |
| 再重构选择逻辑 | 42.36% | 44.03% |
| 再允许不同共享程度，按平衡策略选解 | 55.31% | 43.67% |

单独更换算术实现就有较大收益。固定加法器映射和乘法树之后，重构选择逻辑让 TNS 降幅再提高 8.75 个百分点。允许选用完全或部分共享，相对只改选择逻辑的路线又多节约 12.95 个百分点的面积，TNS 降幅减少 0.36 个百分点。这是按上述顺序测得的增量，各改写之间可能互相影响。

[分步测量](reports/scale/attribution.csv) · [两组对照网表核查](reports/scale/control_audit.csv) · [两组对照仿真](reports/scale/bits_controls.csv) · [开发集额外试验](reports/scale/train_ablation.csv)

## 正确性和计量检查

- [154 项小规模 SAT 证明](reports/scale/formal.csv)直接对照原始 Verilog 和映射后的网表，覆盖有符号、无符号、奇偶位宽、负积、减法、四因子乘法和截断。所有样本均实际触发自定义乘加映射。
- 对 300 份主实验网表和 200 份补充对照网表逐门累加 Liberty 面积，对照综合报告，并检查每一位输出的时序覆盖。主实验共 88,512 个输出端点。由各引脚裕量恢复的 TNS 和最差裕量在报告精度范围内吻合。[主实验门级核查](reports/scale/audit.csv)附有网表 SHA256。
- [按位并行仿真](tests/large_bits.py)用 Icarus Verilog 执行原始 RTL 作为参考，也检查每个候选的前端 RTL。逐份读回最终门级 Verilog，从实际连线求值，以整数的每一位表示一组输入。对全部 25 种组合单元的 27 个输出函数用 Icarus 和 Liberty 逐项核对真值表。[单元检查](reports/scale/cell_truth.csv)
- 按设计计一次，共 59,216 组二值输入，包含随机输入、全零全一、定向选择路径。主实验和两组补充对照均通过。另用完整 Icarus 逐事件门级仿真交叉核对了 12 例的 1,270 组输入。在并行检查覆盖全部设计后停止了剩余的重复逐事件作业。大电路的向量仿真不能替代全输入形式证明。[开发集验证](reports/scale/bits_train.csv) · [留出集验证](reports/scale/bits_test.csv) · [逐事件复核](reports/scale/event_crosscheck.csv)

## 本机与服务器使用

在项目根目录运行下列命令。已编译的环境可以直接执行。没有构建产物的新目录先按[构建说明](README.md)执行 `make bootstrap JOBS=4`。

```bash
make large-test JOBS=4
make large-demo LARGE_CASE=0872 LARGE_POLICY=balanced
make large-report
```

每次演示都会生成单独的目录。`net.v` 是最终选中且测过的网表。`candidate.v` 是送入算术技术映射前的 RTL，需经过匹配的技术映射才能重现该结果。`work/` 中保存了所有尝试的网表和脚本。`decision.json` 记录选择和仿真状态，`measurements.csv` 包含每一项实测。`make large-report` 只依赖 Python 标准库和归档 CSV，无需重跑综合。

```bash
# 手工指定新目录，重新生成原始基线和三个候选
source env.sh
python3 tools/large_choose.py 0872 build/example-balanced --policy balanced
# 仅对固定的大电路利用已测基线，校验设计、约束和工艺库的哈希
python3 tools/large_choose.py 0872 build/example-single --policy single --archived-base

# 完整复测包含全部 5000 例基线和前 100 例的 V2、V3 与对照测量
make large-study JOBS=4
```

完整实验会写入同名报告和缓存。改变输入或编译选项时，在新解压的目录复测。参考实验固定 Yosys、ABC、OpenSTA、Icarus 和 HiGHS 版本。服务器为 Ubuntu 24.04 amd64，在服务器上从源码重新编译 Yosys 与两个插件，使用系统 Tcl 8.6 配合已锁定的本地依赖包。原始版本、编译环境要求与依赖缓存见[基础说明](README.md)和[依赖清单](lock/packages.sha256)。只把编译和实验文件写入独立目录，没有改系统安装。

## 四核耗时

在共享的 AMD EPYC 9755 服务器上绑定四个不同物理核心，各取一个逻辑处理器。抽取按面积排名第 5、15、25 直到 95 的十个设计，分别串行启动各设计，在设计内并行生成候选。两轮均用新目录，20 份选中网表的哈希逐份与主实验一致。机器没有独占，未校准到指定 3.0 GHz 等效环境。完整流程的部分计时与另一 CPU 插槽的补充对照任务有重叠。

| 每例墙钟时间 | 选出网表平均 | 中位数 | 最长 | 加上验证与导出平均 |
|---|---:|---:|---:|---:|
| 单候选，复用已测原始基线 | 5.013 s | 5.281 s | 6.584 s | 7.407 s |
| 平衡策略，重跑原始基线和三个候选 | 13.880 s | 13.952 s | 17.035 s | 15.847 s |

两个流程的平均耗时都超过 5 秒，且这里仅覆盖大电路抽样。单候选的时间未计入预先获得原始基线的开销。两轮同时改变了基线计算方式和候选数量，不能将时间差全部归于增加两个候选。

[单候选计时记录](reports/scale/timing_4core.csv) · [完整计时记录](reports/scale/timing_balanced.csv) · [计时脚本](tools/large_time.py)

```bash
# 在测试服务器上的复测命令。其他主机请按 CPU 拓扑调整处理器编号。
source env.sh
taskset -c 104,105,106,107 python3 tools/large_time.py build/repeat-single
taskset -c 104,105,106,107 python3 tools/large_time.py build/repeat-balanced --fresh-balanced
```
