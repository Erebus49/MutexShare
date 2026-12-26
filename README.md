# MutexShare

在 Yosys 0.52 的 RTLIL 上优化多扇出算术表达式和选择逻辑。一个算术结果可能被多个选择器使用，只有覆盖了所有使用点，删除原运算才能节省面积。MutexShare 用最大权闭包联合选择共享资源，再将备选方案综合、映射到标准单元，依据实际面积和时序选择输出网表。

[华为 EDA 第五期第 3 题](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [公开题库](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2) · [Yosys 0.52](https://github.com/YosysHQ/yosys/tree/fee39a3284c90249e1d9684cf6944ffbbcbb8f90)

[汇报 PPT](docs/MutexShare_工作总结与技术汇报.pptx) · [技术报告 TXT](docs/MutexShare-V5-Technical-Report.txt) · [设计与实现](engine/DESIGN.md) · [构建说明](engine/README.md) · [全量结果](results/v5-paired/README.md) · [工作簿](results/v5-paired/MutexShare-V5.xlsx) · [逐例数据](results/v5-paired/pairs.csv)

## V6 离线交付

[离线源码包](releases/v6/01-MutexShare-V5-Paired-Source.zip) · [逻辑综合中运算与选择逻辑互斥共享优化技术研究方案](releases/v6/逻辑综合中运算与选择逻辑互斥共享优化技术研究方案.txt)

解压后进入 `MutexShare-V5/`，执行 `JOBS=4 bash build.sh` 和 `bash fetch-cases.sh`。包内含 17 个依赖、5,000 个公开电路及工艺库。Ubuntu 24.04 x86-64 需系统提供 `libtcl8.6`。

## V5 公开集结果

对 5,000 个电路分别进行有约束和无约束综合。每例每个场景在同一组四个物理核上先后执行独立的原版 Yosys 和 V5，两种先后顺序各占一半，共 10,000 对、20,000 次运行。平台为双路 AMD EPYC 9755，24 组并发，组内共享 L3、组间分属不同 L3，频率目标 3.0 GHz。

| 场景 | 面积平均降幅 | TNS 绝对值平均降幅 | 原版平均用时 | V5 平均用时 | 面积或适用的 TNS 退化 |
|---|---:|---:|---:|---:|---:|
| 有 SDC | 37.72% | 48.39% | 4.161 s | 2.030 s | 0 / 5,000 |
| 无 SDC | 49.25% | 不适用 | 3.527 s | 1.644 s | 0 / 5,000 |

面积与 TNS 先逐例计算相对降幅，再等权平均。另有 [30 例 WNS 下降](results/v5-paired/exceptions.csv)，4,999 例仍有负裕量。两套程序的最终网表均通过二值向量仿真。全量形式等价、行业工具对照、企业盲测和官方评分仍待验证。有约束原版计时含额外 JSON 导出。详见[计时口径和复核记录](results/v5-paired/README.md)。

## 从仓库中的 V5 源码复现

使用无空格路径，推荐 Ubuntu 26.04 x86-64。Ubuntu 24.04 默认软件源缺少锁定版本时，可先将与 [校验清单](engine/lock/packages.sha256) 一致的 17 个 deb 放入 `engine/deps/pkgs/`。公开输入和工艺库由脚本按固定版本下载并校验。

```bash
cd engine
sha256sum --quiet -c SHA256SUMS
JOBS=4 bash build.sh
bash fetch-cases.sh
python3 -B benchmark.py --ids 648 1533 2255 --out build/sample-pairs
```

省略 `--ids` 可跑全量，输出目录需尚未存在。通用驱动默认一次处理一组，不设置频率。正式复测的调度方式见[配对实验说明](engine/REPLAY.md)。

只复算归档数据时，在仓库根目录执行以下命令。复算会重写派生表，因此使用临时副本。

```bash
work=$(mktemp -d)
cp -R results/v5-paired "$work/"
(cd "$work/v5-paired" && sha256sum --quiet -c SHA256SUMS &&
  python3 -B recompute.py && sha256sum --quiet -c SHA256SUMS)
```

## 实现入口

[单例程序](engine/tools/submission/solve.py)并行生成四份候选。共享预算考虑信号到达时间，另三路分别做控制重排、最大权闭包共享、部分共享或跨输出绑定。[算术后端](engine/src/large_arith.cc)处理乘法树与列压缩。[选解器](engine/tools/large_policy.py)在有约束时从帕累托前沿中择优，无约束时取最小面积。原版只在[独立对照](engine/tools/paired/old.sh)中运行。

## 版本记录

| 标签 | 主要工作 | 资料 |
|---|---|---|
| [v1](https://github.com/Erebus49/MutexShare/tree/v1) | 用最大权闭包联合规划多扇出算术共享 | [源码](https://github.com/Erebus49/MutexShare/tree/v1/engine) |
| [v2](https://github.com/Erebus49/MutexShare/tree/v2) | 按到达时间重排选择树并用 HiGHS 组合各输出 | [源码](https://github.com/Erebus49/MutexShare/tree/v2/engine) |
| [v3-large](https://github.com/Erebus49/MutexShare/tree/v3-large) | 平衡乘法树并按列压缩大电路的部分积 | [源码](https://github.com/Erebus49/MutexShare/tree/v3-large/engine) |
| [v3-locked](https://github.com/Erebus49/MutexShare/tree/v3-locked) | 归档首轮全量锁频复测与回退分析 | [实验记录](results/v3-locked/README.md) |
| [v3](https://github.com/Erebus49/MutexShare/tree/v3) | 发布双场景同核独立对照结果 | [实验记录](results/v3-paired/README.md) |
| [v4](https://github.com/Erebus49/MutexShare/tree/v4) | 归档公开集质量对照和结构消融 | [实验记录](results/v4/README.md) |
| [v5-quality](https://github.com/Erebus49/MutexShare/tree/v5-quality) | 量化取消内部基线的影响和最差裕量变化 | [实验记录](results/v5-quality/README.md) |
| [v5-paired](https://github.com/Erebus49/MutexShare/tree/v5-paired) | 归档 10,000 对独立实测与逐例审计 | [实验记录](results/v5-paired/README.md) |
| [v5](https://github.com/Erebus49/MutexShare/tree/v5) | 汇总精简结果清单和各版本复现入口 | [精简清单](results/v5-paired/SHA256SUMS.slim) |
| [v6](https://github.com/Erebus49/MutexShare/tree/v6) | 打包离线构建环境、公开输入与研究方案 | [源码包和方案原文](releases/v6/) |

历史由交付归档重建。各提交的作者时间和提交时间均取相应归档的文件修改时间，精确到秒。早期版本将相同的上游代码归并为一个源码包，并移除了文档中的本机绝对路径。

[交付文件时间和 SHA-256](docs/archives.tsv)记录原件信息。精简版与完整结果复用相同文件，在 `results/v5-paired/` 运行 `sha256sum -c SHA256SUMS.slim` 可核对七项结果。V4 与 V5 的研究实验按各自版本检出，数据包说明中的源码路径对应同一标签下的 `engine/`。

## 许可

本项目原创代码采用 [MIT](LICENSE) 许可。随附的 [Yosys](engine/vendor/Yosys-COPYING)、[cxxopts](engine/vendor/cxxopts-LICENSE) 及其所含第三方文件保留各自许可。离线包内的第三方软件、公开题库与工艺库保留各自的许可条件。
