# Yosys 0.52 多扇出互斥共享实验

这里可以直接编译、改动和测试 Yosys 的原生 C++ 优化。上游源码保存在 `yosys/`，研究代码在 `src/`。使用 `./yosys-ms` 会加载自定义 `mutex_share` 命令，使用 `./local/bin/yosys` 可直接运行相同编译版本的上游基线。加载插件后仍需显式调用 `mutex_share` 才会改写电路。

## 大电路版本 V3

[大电路实验与复现说明](LARGE.md)包含全部 5,000 例的基线测量和面积最大的 100 例的优化实验。平衡策略在 50 例留出集上平均降低面积 54.85%、降低 TNS 绝对值 43.02%，同时保护最差路径。V3 使用 gscl45nm 工艺专用单元，收益包含算术结构和映射的贡献。

```bash
make large-test JOBS=4
make large-demo LARGE_CASE=0872 LARGE_POLICY=balanced
make large-report
```

## V2 互斥共享与全局选解

[实验说明和复现方法](V2.md)记录了按到达时间重构选择逻辑、部分算术共享和 HiGHS 全局选解。以每个设计的 TNS 绝对值相对降幅取平均，时序优先在 100 例开发集上为 31.84%，在另 50 例留出集上为 26.58%。两组均使用公开 SDC。完整验收目标尚未达到。

```bash
# 在仓库的 engine 目录运行
make v2-test
make v2-demo CASE=0226 V2_PREFER=tns
make v2-report
```

下文保留第一版五种候选的使用方法和实验数据。V2 的入口为 `make v2-demo`，支持 `tns`、`area` 和 `strict` 三种策略。仅重算已归档的汇总表可直接使用 `make v2-report`。

## 第一版在本机的使用方法

```bash
# 在仓库的 engine 目录运行
./local/bin/yosys -V
./yosys-ms -p 'help mutex_share'
make test
make demo CASE=4115 PREFER=area
```

每次 `make demo` 会生成一个新目录并打印路径。可将 `PREFER` 改成 `tns` 或 `strict`。前两种分别按面积、总负裕量优先选择，始终要求两项逐例不退化。第三种还要求最差裕量不退化，随后按面积选解。任一候选失去优势时都可回退到原始实现。演示的稳定副本在 `build/demo`，包含以下产物。

- `tc.v` 和 `net.v` 分别是被选中的 RTL 和已测量的映射网表。性能指标对应后者。
- `selection.txt`、`measurements.csv` 和 `comparison_summary.csv` 记录选解、五个实现的实际测量和不同策略的比较。
- `case_4115/` 下的五个子目录包含脚本、约束链接、映射日志、时序报告和候选 Verilog。
- `proof.csv` 记录五个实现的导出 RTL、门级网表分别对照原始 RTL 的 SAT 检查。对任意新演示目录，可用 `python3 tests/mapped.py 目录路径` 重新检查。较大电路可能超时，脚本将以失败退出。

开发时只需改动 [src/mutex_share.cc](src/mutex_share.cc) 和 [src/closure.h](src/closure.h)，再运行 `make plugin test`。若要修改 Yosys 内核，请改 `yosys/` 下对应文件，随后执行 `make core` 和 `tools/build-plugin.sh`。上游的对应实现包括 [opt_share.cc](yosys/passes/opt/opt_share.cc) 和 [share.cc](yosys/passes/opt/share.cc)。

## 单独处理自己的组合设计

下例采用 `tests/fixtures.v` 中的双输出示例，输出保存在 `build/dual.v`。换成其他设计时相应修改文件名和顶层名。

```bash
./yosys-ms -p 'read_verilog tests/fixtures.v; hierarchy -check -top dual; proc; opt_clean; mutex_share; opt_clean; check -assert; stat; write_verilog -noattr build/dual.v'
```

- `mutex_share` 对可消除的加减树和乘法树联合选解，处理 `$mux` 和 `$pmux`。
- `mutex_share -private` 限制旧结果只能用于同一个选择区，便于对照。
- `mutex_share -guard` 只将多分支选择树改写为使能与掩码逻辑。
- `mutex_share -late s -late t` 保留由这些信号及其一级相等比较、取反驱动的选择器。该选项按线名匹配。公开集的 `late` 实验将 SDC 中任何一位输入延迟达到 0.30 ns 的 `sel_*` 整条总线列入保护列表。这是可修改的启发式阈值。对自有设计，请显式指定控制信号。`tools/variants.py` 的正则表达式只适用公开用例提供的 SDC 形式。

## 实现边界

插件在 Yosys 的 RTLIL 表示上工作。先以 SigMap 解开连线别名，统计每一位的驱动数和使用次数。仅合并全部用途都落在候选分支中的完整结果。模块直接输出、额外使用的切片、keep 属性及未识别的端口都会阻止不安全的删除。单扇出且同宽的算术子节点允许展开，较窄的中间结果保留截断边界。

加减表达式按正项和负项分组，计算采用模 2^W 的语义。乘法按符号和因子位宽分组。每个选择区生成自己的运算单元，多个输出可以并行要求不同的值。全局最小割同时决定哪些旧结果的所有用途都值得改写。

收益模型按每个 W 位加减位置 5W、输入选择开销 W 估算。乘法使用各对因子位宽乘积之和的 4 倍，输入选择开销按因子总位宽超过输出位宽的部分估算。系数是本原型的启发值。最大权闭包保证给定模型内的最优解。实际面积和 TNS 仍需映射和 STA 测量。该原生版本与先前 Python 原型的分区、成本及发出的运算结构有差异，不能直接沿用原型数据。

使用前提为已完成 `proc` 的完整组合模块、二值输入、合法的 `$pmux` 零热或独热选择。未验证 X/Z、时序电路和任意黑盒模型。保守限制包括单个选择区最多 128 条路径、64 层选择、算术展开最多 64 个叶子和 32 层，受支持单元输出最多 4096 位。超出范围的结构保留原逻辑。对未经验证的设计不要仅依赖面积模型放行。

## 验证与评测

```bash
make test
make verify JOBS=4
make pilot JOBS=4
make stats
```

- [形式验证](reports/formal.csv) 覆盖 16 个用例与选项组合，另用 1,000 个随机模型校验最小割与穷举最优值。双输出用例的加法器数量从 3 降至 2，保护迟到控制信号、保留外部使用或限制为区内共享时仍为 3。
- [公开集差分仿真](reports/simulation_native_full.csv) 逐个读入原始 Verilog，用本地编译的 Yosys 导出改写后的 RTL，交给 Icarus Verilog 仿真对照。共 5,000 例和 556,810 组二值输入，覆盖全零、全一、每例 64 组固定种子的随机输入和选择路径定向激励。4,424 例发生改写，其中 375 例触发跨区搬移。全部输入对照通过。其余三种模式分别在 100 例上通过了 10,940 组输入。仿真结果不能替代全输入形式证明。`tests/vectors.py` 借助公开生成器的格式生成定向激励，插件本身不读取这些注释或标签。
- [单例门级证明](reports/demo_proof.csv) 覆盖 `case_4115` 的 5 份导出 RTL 和 5 份映射网表。默认插件将该例中 33 个 RTL 乘法节点减少至 6 个，映射面积由 3263.98 降至 1172.31，TNS 从 −5.8102 ns 改善至 −4.7425 ns。

### 本机的 100 例有约束对照

| 实现或选解策略 | 组合面积平均降幅 | TNS 绝对值平均降幅 | 面积或 TNS 变差 | 最差裕量变差 |
|---|---:|---:|---:|---:|
| 全部直接使用默认插件 | 32.90% | 12.06% | 31 | 27 |
| 只在默认插件和原始设计之间筛选 | 24.23% | 15.83% | 0 | 0 |
| 全部候选，面积优先 | 25.37% | 20.67% | 0 | 1 |
| 全部候选，TNS 优先 | 10.95% | 27.03% | 0 | 1 |
| 全部候选，额外保护最差裕量，面积优先 | 25.36% | 20.63% | 0 | 0 |

面积优先策略选中 58 份默认插件实现、32 份仅重构选择逻辑的实现、2 份保护迟到信号的实现，另外 8 例退回原始设计。同一策略的面积和 TNS 来自同一份网表。加入 0.30 ns 保护候选前后，面积收益分别是 25.27% 和 25.37%，说明仅凭固定输入延迟阈值带来的增益有限。对照先前 100 个样本的基准记录，原始设计的面积和 TNS 全部逐例吻合。符合逐例双指标要求的策略尚未达到平均改善超过 30% 的目标。

[原始测量](reports/pilot.csv) · [逐例决策](reports/pilot_decisions.csv) · [策略汇总](reports/pilot_summary.csv)

每类按 `sha256("mutex-pilot-v1/" + 用例目录名)` 排序取前 2%，共 100 个设计。五种实现使用相同的前端处理、后端映射和工艺库。流程先执行 `proc; opt_clean`，按需调用候选命令，再运行 `opt_clean; check -assert; synth -top tc -noabc`。ABC 用快速映射序列、统一 600 ps 目标、BUFX2 输入驱动、0.0 额外负载，在缓冲前统一增加 `cleanup`。OpenSTA 对每份网表读取配套 SDC，使用 `gscl45nm.lib` 和 1 ns 虚拟时钟。详细命令见 [tools/bench.py](tools/bench.py)。没有布局布线和线网寄生参数。

面积及 |TNS| 降幅均逐例计算相对变化再取算术均值。基线 TNS 为零的例子仍参加退化判断，只在相对 TNS 均值中排除。`seconds` 是多个任务并发时各个子任务的墙钟时间，不能用于证明题目规定的等效四核平均 5 秒。没有针对原生插件完成 5,000 例双场景面积和时序评测、商用工具对照或企业盲测。

## 从源码包重建

在仓库的 `engine` 目录执行 `make bootstrap JOBS=4`。需要 Ubuntu 26.04 amd64、g++、GNU make、Git、Python 3.11 或更新版本、Bash、dpkg、apt、GNU coreutils 和联网下载公开用例及发行版软件包的条件。使用无空格的路径。`tools/setup.sh` 下载依赖并解包至项目内，`tools/build-yosys.sh` 使用独立构建目录和本地安装前缀，无需系统安装和 sudo。若 Ubuntu 镜像的版本发生变动，可使用原机保留的 `deps/pkgs/`，与 [哈希清单](lock/packages.sha256) 核对。移动目录后需要重新构建，二进制嵌入了本机依赖路径。

`vendor/yosys-0.52.tar.gz` 包含 [Yosys v0.52](https://github.com/YosysHQ/yosys/tree/fee39a3284c90249e1d9684cf6944ffbbcbb8f90)、[cxxopts](https://github.com/jarro2783/cxxopts/tree/4bf61f08697b110d9e3991864650a405b3dd515d)。上游许可在 `yosys/COPYING` 和 `yosys/libs/cxxopts/LICENSE`。构建使用外部 Ubuntu `yosys-abc 0.52-2`，并采用 OpenSTA 2.0.17、Icarus Verilog 12.0、HiGHS 1.12.0 和 [固定版本的公开用例](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2)。二进制、公开用例与工艺库不随源码包分发。
