# 复核说明

## 不运行综合工具的复算

在解压后的数据包根目录执行。需要 Python 3.10 或更新版本，使用标准库，无需联网。请保留断言，不使用 `python -O`。

```bash
sha256sum --quiet -c SHA256SUMS
python3 -B experiments/recompute.py
```

脚本从新旧结果和各次消融的测量记录中复算，在临时目录生成五个文件，与包内的 `quality.csv`、`summary.csv`、`ablation.csv`、`quartiles.csv` 和 `audit.json` 逐字节核对。它也检查 SAT 与 ABC 记录覆盖的样例、结果状态和网表哈希。形式验证本身需要另行执行。

V3 归档的 `old` 来自独立 Yosys 运行，`new` 为当时的 V3。当前 V4 从 RTL 重新生成网表，没有读取归档或扫描表来选解。复核时才将 V4 内部基线与独立 Yosys 的结果配对，在相同的输入、工艺库与映射参数下检查。对每个第四路发生变化的设计，要求 V3 的完整共享和部分共享在 RTL、门级网表和所用指标上相同。对其他设计，检查保留的第四路与 V3 的部分共享一致。跨编译器比较 Yosys 输出时，只将首行版本说明统一为 `experiments/banner.txt` 所示文本，保留其余每一个字节。

## 统计口径

每个场景各自等权平均 5,000 个设计，分组行是全量的子集。每一行只取一张最终网表。面积取组合面积，TNS 为有符号的总负裕量，最差裕量越大越好。用 A₀、T₀ 表示基线，用 A₁、T₁ 表示待比较版本。

- 面积降幅为 100 × (1 − A₁/A₀)，TNS 绝对值降幅为 100 × (1 − |T₁|/|T₀|)。本次所有有约束基线和 V3 的 TNS 都小于零。
- 在本次 1 ns 虚拟时钟条件下，沿用原实验的 FAQ 计分换算，面积分等于 100 加面积降幅的百分数值，TNS 分为 100 × (10 − T₀)/(10 − T₁)。V3 和 V4 的有约束 TNS 平均分分别为 136.52 和 138.15。降幅和分数是两套数值，不做加权总分。
- `v3_*` 和 `v4_*` 的降幅相对独立基线。`vs_v3_*` 的分母换成 V3。`new_candidate` 表示第四路尝试了新结构，`improved` 表示它实际取代了 V3 解。无约束场景的时序列空白，表示不适用。
- 约束场景的新方案必须同时满足面积不增加、TNS 与最差裕量不降低，且面积或 TNS 至少一项严格改善。无约束只接受面积严格下降。候选生成失败、缺失记录、向量失败或检查不一致都不能计为保留原结果。
- 试验采用 232 的双路 CPU，每组四个不同物理核，两个插槽各取 13 组轮换，同时最多 25 个任务。先跑全部变更、先乘后加及部分对照，共 2,729 次，再以相同程序补齐 7,271 次。两阶段重新选择空闲核，不改服务器频率。执行前后校验代码和主要二进制。此轮不提供可与此前锁频测试比较的时间。

## 数据目录

| 文件 | 可核对的内容 |
|---|---|
| [逐例表](reports/quality.csv) | 面积、TNS、最差裕量、降幅、选择、向量数、网表哈希 |
| [分组表](reports/summary.csv) | 分电路类型及全量的改善、退化、保留基线、平均值和仍有时序违例的数量 |
| [按规模分组](reports/quartiles.csv) | 每个场景按基线面积独立分成四等份，给出面积范围和相对 V3 的直接收益 |
| [消融表](reports/ablation.csv) | 分开使用两项变换与按场景组合的效果 |
| [审计摘要](reports/audit.json) | 覆盖数、两场景交集和并集、实际采用的路线 |
| `reports/raw/pairs.jsonl.gz` | V3 对独立 Yosys 的历史配对记录，含时长。不可作为 V4 的计时 |
| `reports/raw/fresh.jsonl.gz` | 新跑的 10,000 条 V4 记录，含 40,000 路测量与最终输出校验信息。未归档四万份网表正文 |
| `reports/raw/{demand,early,compact,wide}.jsonl.gz` | 开发阶段按不同结构单独重做的候选测量，共 5,370 路。每行按有约束和无约束顺序保存两张网表的结果 |
| `reports/scan*.csv` | 三种前端策略的结构和候选 RTL 检查。短乘积生成在后端发生，即便中间 RTL 相同，网表也可能不同 |
| `reports/selection-*.csv` | 开发阶段选取实验子集的清单。以各候选测量记录内的实际路线为准 |
| `reports/raw/confirm.sha256` | 服务器运行的源码与二进制哈希。源码可和 V4 代码包核对，另行编译的二进制受路径与编译环境影响 |
| `reports/raw/quads*.json` 与日志 | 两批运行的核分组与完成状态 |
| `reports/{structural,end_to_end,short_formal,public_cec}.csv` | 定向测试与公开样例的直接等价检查结果 |
| [分段检查](reports/proof_1551.json) | 两张最终网表的哈希、两条加减表达式的系数和五段等价检查结果 |

## 从源码重跑

先按源码包 README 编译并校验题库。要重跑实际入口，可在代码包执行 `python3 -B benchmark.py --out all-results`。需要保留四张网表时，用单例的 `bash run.sh`，不要重用已有输出目录。若要按本包的记录结构重跑，在数据包解压后的副本内操作。假设旁边是已构建的 `MutexShare-V4` 目录。以下命令使用 Bash。

```bash
ln -s ../MutexShare-V4 engine
mkdir -p tmp
source engine/env.sh
export TMPDIR=$PWD/tmp
g++ -std=c++17 -O2 -Iengine/src experiments/predicates.cc -o tmp/predicates
tmp/predicates
python3 -B experiments/no_comments.py
python3 -B experiments/structural.py
python3 -B experiments/end_to_end.py
python3 -B engine/tests/short_formal.py -j 4
python3 -B experiments/public_cec.py reports/quality.csv tmp/cec.csv \
  case_2383/sdc case_0432/sdc case_2971/sdc case_3092/sdc case_0921/sdc \
  case_2383/free case_1551/free case_1551/sdc
python3 -B experiments/prove_1551.py reports tmp/proof_1551.json
```

上面两项结构测试会覆盖副本内对应 CSV。验证时间上限可能使不同机器返回不同的超时状态。若需复测全量，在 `tmp/cores.json` 中填入当前主机可用的同插槽四物理核分组，例如 `{"groups":[[0,1,2,3]]}`。该例仅作格式说明，需按本机拓扑选核。以下程序核对每份结果与前端扫描表，扫描表不会传进求解器。

```bash
python3 -B experiments/confirm.py tmp/cores.json tmp/retest --full -j 1
python3 -B experiments/compare.py --full --delta --v3 reports/raw/pairs.jsonl.gz \
  --data reports --fresh tmp/retest --out tmp/recomputed
```

## 等价检查的范围

直接检查样本选取有约束改进中基线面积最小的五例、其中 `case_2383` 的无约束场景，以及展示共享与时序取舍的 `case_1551` 两个场景。样本有明确的选择偏好，不外推证明覆盖率。ABC 对照按端口名称匹配。

在 `case_1551` 直接门级检查超时后，额外运行 `prove_1551.py`。先核对选中的中间 RTL 和最终门级网表哈希。比较原始 RTL 和选中 RTL。将选中 RTL 与列压缩前的两张逻辑图中的 w43、w44 分别替换成两组独立的 8 位符号输入，同时暴露所有对应乘积。检查乘法器输入不依赖切断点，再由 ABC 比较所有乘积和所有输出。两组加减树按模 256 展成对应乘积的线性组合，逐项核对位宽、符号和系数。这样可以把两个切断点的值接回。随后分别验证直接列压缩前后、列压缩到 ABC 之前、ABC 之前到最终网表，确保每段连接到同一份设计。各段在 Yosys 二值组合语义和相同库函数下通过。直接验证的超时仍保留在原始记录中。

抽样仿真、定向 SAT 测试和上述分段检查适用范围不同。这里没有声称全部 10,000 张最终网表都已通过形式等价证明。
