# V5 实验的复核方法

## 直接从压缩包里的记录复算

在解压后的数据包顶层执行。需要 Python 3.10 或更新版本及标准库，无需网络或 EDA 软件。请保留 Python 断言。

```bash
sha256sum -c --quiet SHA256SUMS
python3 -B experiments/review.py
```

复算程序重新读取逐例测量，检查每次运行恰有四路，逐项重建帕累托前沿和最终选解，核对各场景的输入、映射脚本和结果散列。随后在临时目录生成八个派生文件，逐字节核对。复算不会再次执行电路综合、仿真或形式证明。

## 实验边界

- V5 质量批次在 232 的两颗 CPU 上执行。启动时抽查 4 秒，选择两个同核线程忙碌率均低于 12% 的物理核，每颗 CPU 各 8 组，每组 4 个不同物理核，最多同时处理 16 个电路场景。每组只使用每个物理核的一个硬件线程。未修改 CPU 频率和其他用户的任务。该批次不用于判断锁频平均耗时。
- V5 每个场景从 RTL 开始，四路各做完整的综合和映射，对选中网表做 RTL 和门级二值仿真。不读取原版或 V4 的网表和指标。整个公开集的质量参照取自已完成的新旧独立对照中不加载插件的原版 Yosys 0.52 结果。原版、V4、V5 的测试输入、单元库、场景和 ABC 脚本保持一致。
- 另将 V4 去掉原版后找不到合格候选的 98 个设计，在两组与全量批次不重叠的四物理核上分别跑两种场景。每一对新旧程序在同一组核上依次执行，每个场景各有 49 对原版先跑、49 对 V5 先跑。原版网表散列对照独立历史记录，V5 网表散列对照全量新测，全部复核。该批次重复结果不计入均值。它是针对已知难例的回归测试，不能代表企业盲测。
- 两种场景各用 5,000 个电路，逐例计算后等权平均。组合面积降幅为 100 × (1 − A新 / A原)。TNS 用 ns，取绝对值降幅 100 × (1 − |T新| / |T原|)。有约束的原版 TNS 均小于零。按此前核对的 1 ns 周期 FAQ 口径，TNS 分为 100 × (10 − T原) / (10 − T新)，与 TNS 绝对值降幅分列。面积分为 100 加面积降幅百分数。未设置跨场景总分。
- `any_worse` 检查相对独立原版的面积增加或适用的 TNS 降低。最差裕量越大越好，另列为 `worst_slack_worse`。无约束时不计算时序。所有比较均用同一张网表，按记录中的精度严格比较。相对 V4 的优劣计数也按面积和适用的 TNS 计算，至少一项严格更好且其余不差才算胜出。
- `V4_three_with_V5_selector` 只保留 V4 的三个自研候选，套用 V5 同一选解器。`drop_*` 从 V5 去掉指定的一路并重选，`drop_none` 保留四路，`only_*` 只保留一路。`no_safe_route` 是不论怎样选都无法通过面积及适用的 TNS 比较的电路场景数。`worst_weight_*` 仅作敏感性分析，给原排序函数乘上 (0.001 + max(0, −最差裕量)) 的相应次幂。这些对照均为已有测量的离线重选，未按它们导出网表或重新计时。
- `reports/final/regressions.csv` 包含面积、TNS 或最差裕量任一项变差的记录。即使两项主要指标均改善，最差裕量降低仍会列出。`distinct_nets` 是四条路线的不同网表文件散列数，不能等同于逻辑功能数。跨编译器比较网表和 RTL 时仅统一首行 Yosys 版本说明，详见 `experiments/banner.txt` 和 `confirm.py`。

## 原始证据

| 数据包文件 | 内容 |
|---|---|
| `reports/raw/pairs.jsonl.gz` | 既有配对实验的 10,000 组记录。本次只取其中的独立原版作为主参照 |
| `reports/raw/fresh.jsonl.gz` | V4 的 10,000 个场景及四路测量 |
| `reports/raw/v4-fallback.csv` | V4 的 134 次原版入选及旧三路可行性。复算脚本逐例独立确认 |
| `reports/raw/v5.jsonl.gz` | V5 的 10,000 次运行和 40,000 路测量。保留每个候选的数值与散列，没有保存四万份网表正文 |
| `reports/raw/paired98.jsonl.gz` | 98 个设计的 196 对额外独立复测，包含未锁频用时 |
| `reports/raw/rebuilt.jsonl.gz` | 单独从源码构建后在本机抽查的 13 个设计、26 次运行 |
| `reports/raw/full-code.sha256`、`full-cores.json`、`full.log` | 本轮执行的源文件与二进制摘要、物理核分组、批次完成记录 |
| `reports/raw/inputs.sha256`、`manifest.sha256` | 原基线使用的输入与代码摘要。可逐项核对原版脚本和单元库 |
| `reports/raw/short_formal.csv`、`routes.csv` | 308 个小算术 SAT 检查，243 个四路映射及到达时间变化 SAT 检查 |
| `reports/raw/public_cec.csv`、`proof2255.json` | 12 个公开场景的 ABC 直接检查和两次超时的独立复核 |

## 从代码复现

按源码包的说明编译、校验 `cases`，随后运行单例入口或 `benchmark.py`。以下命令在源码包目录内执行。第二条命令默认用一个四核组，若要多组并发请确认可用物理核数。修改输出目录避免覆盖已有结果。

```bash
python3 -B benchmark.py --ids 26 69 1271 1533 2150 2255 --out review-small
python3 -B benchmark.py --out review-all
source env.sh
python3 -B tests/short_formal.py -j 3
python3 -B tests/route_formal.py
```

若希望重新生成数据包同格式的 V5 记录，请使用数据包副本，并让同层的源码包已完成构建。物理核编号因机器而异，不能直接套用 232 的分组。

```bash
ln -s ../MutexShare-V5 engine
mkdir -p tmp
python3 -B -c 'import sys,json; sys.path.insert(0,"engine"); from benchmark import quads; print(json.dumps(dict(groups=quads(1))))' > groups.json
python3 -B experiments/confirm.py groups.json reports/full -j 1
source engine/env.sh
python3 -B experiments/public_cec.py
python3 -B experiments/check_2255.py
```

直接检查对原始 RTL 用 Yosys 的普通逻辑展开，再用 ABC 对中间 RTL 和读回的库门级网表分别做 CEC。两个 `case_2255` 直接门级检查超时。独立复核从原始输入分别经不加载自定义插件的 `synth -noabc` 和 `alumacc; maccmap` 构造参考逻辑，逐一与两个最终网表做 ABC CEC，再对照两张网表。检查 1,429 个输入位、224 个输出位、零寄存器和网表散列。五次均通过。复核依赖标准 Yosys 算术展开正确，不代表全量电路均已完成形式等价证明。
