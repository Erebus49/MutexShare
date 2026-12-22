# 多扇出互斥共享优化 · 同核独立对照

建议先读[两页结论](summary.pdf)与[测试方法、得分和局限](SELFTEST.md)，再用[工作簿](measurements.xlsx)按场景、电路类型或先后顺序筛选。本包仅包含本轮独立新旧对照的结果，不混入此前的计时。

## 数据文件

| 文件 | 内容 |
|---|---|
| [逐例配对](pairs.csv) | 10,000 行，每个电路每个场景一行。并排给出原版与新版面积、TNS、最差裕量、计时、选择、得分和哈希 |
| [按场景、类型和顺序分组](summary.csv) | 30 行。取 kind 和 first 都为 all 的两行得到全量结论。其他行是子集，不能再与全量相加 |
| [阶段用时](stages.csv) | 从程序内部入口到完成映射及选解、功能验证、其余开销和总用时的分阶段均值 |
| [全部映射结果](mapped.csv) | 50,000 行。每对含一条 old 和四条 new 记录。以 app=old 的结果作为独立比较基线 |
| [频率采样汇总](cores.csv) | 104 条硬件线程的频率样本统计。插槽从 0 开始编号 |
| [复核摘要](audit.json) | 覆盖数、基线比对、仿真、并发、负载分配、锁频采样及恢复 |
| [多扇出实例](example-0648/result.json) | 本轮 case_0648 的有约束结果。[原版脚本](example-0648/old/run.ys)与[新版脚本](example-0648/new/run.ys)可逐行对照 |

CSV 采用 UTF-8 编码。以 _s 结尾的耗时为秒，_ns 为纳秒，_pct 为已乘 100 的百分数。面积沿用工艺库单位。TNS 保留负号。无 SDC 空白项表示不适用。delta_wall_s 取新版减原版，负值表示新版总用时短。precheck 时间包含程序内映射和适用时的 STA 与选解，不含功能验证。summary.csv 的 wall_pct_change 以两组均值之比减 1 后乘 100，负值表示节省。面积分和 TNS 分的基准都是 100，分数越高越好。

每组的 order 或 first 反映程序先后顺序。原始 JSON 的 group 从 0 开始，pairs.csv 和工作簿为便于阅读从 1 开始。raw/plan.json 中 scenes 和 first 按位置配对。分组 addsub、mul、muladd、addmul 分别表示加减、乘法、先乘后加、先加后乘。结果中的 guard、native、partial 分别是重排选择、完全共享和部分共享。base 表示原版。

## 复算和检验

在解压目录执行以下命令。仅需要 Python 3.10 以上版本和标准库。建议在副本中操作，复算脚本会重写派生 CSV 和 audit.json。复算不会运行综合工具，也不更改频率。

```bash
sha256sum --quiet -c SHA256SUMS
python3 -B recompute.py
sha256sum --quiet -c SHA256SUMS
```

[复算脚本](recompute.py)直接读取原始记录，并核对计划、输入、基线、同核顺序、时间区间、并发峰值、策略选择、仿真和锁频恢复。若 Python 版本导致末位浮点输出不同，可以结合原始记录和未改写副本比较。

- [逐例原始记录](raw/pairs.jsonl.gz)与[独立校验值](raw/pairs.sha256)包含所有原版及候选的测量值、哈希与时钟。每行是一对独立进程。原始 sharing 数组依次为区域数、已改写区域数、移动表达式数、跨区域表达式数和共享组数。
- [运行信息](raw/run.json)、[顺序计划](raw/plan.json)、[程序清单](raw/manifest.sha256)与[输入清单](raw/inputs.sha256)用于查证版本和核分配。后两份清单中的路径以运行工程为根，源码在配套提交包中。频率控制程序和主机访问配置未打包。
- [锁频记录](raw/limits.jsonl)、[硬件采样](raw/turbostat.tsv.gz)、[线程负载](raw/cpu.csv.gz)、[进度](raw/progress.log)和[归档检查](raw/harvest.log)保留本轮记录。
- 示例目录有[原版网表](example-0648/old/net.v)、[新版网表](example-0648/new/net.v)、[原版综合日志](example-0648/old/synth.log)、[新版综合日志](example-0648/new/synth.log)和[新版时序报告](example-0648/new/sta.log)。综合日志的工程绝对路径以 &lt;PROJECT&gt; 代替。示例配套的 ABC 和 STA 脚本已按本轮哈希核对。其余网表以哈希列入原始数据，可用提交包重建。

[华为原题及 FAQ](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [公开题库](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2)
