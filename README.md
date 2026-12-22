# MutexShare

在 Yosys 0.52 的 RTLIL 上优化多扇出算术表达式和选择逻辑。一个算术结果可能被多个选择器使用，只有覆盖了所有使用点，删除原运算才能节省面积。MutexShare 用最大权闭包联合选择共享资源，再将备选方案综合、映射到标准单元，依据实际面积和时序选择输出网表。

[华为 EDA 第五期第 3 题](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [公开题库](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2) · [Yosys 0.52](https://github.com/YosysHQ/yosys/tree/fee39a3284c90249e1d9684cf6944ffbbcbb8f90)

## V5 · 整理设计、实现和实验结果技术报告

保留原始 UTF-8 文本和公开集的适用边界。

[源码与使用说明](engine/README.md)

[技术报告](docs/MutexShare-V5-Technical-Report.txt)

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

历史由交付归档重建。各提交的作者时间和提交时间均取相应归档的文件修改时间，精确到秒。早期版本将相同的上游代码归并为一个源码包，并移除了文档中的本机绝对路径。

## 许可

本项目原创代码采用 [MIT](LICENSE) 许可。随附的 [Yosys](engine/vendor/Yosys-COPYING)、[cxxopts](engine/vendor/cxxopts-LICENSE) 及其所含第三方文件保留各自许可。公开题库和工艺库由构建流程单独获取。
