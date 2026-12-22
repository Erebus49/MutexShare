# 独立对照复现

[构建与新版本入口](README.md) · [实测结果及判定](SELFTEST.md) · [算法与映射](DESIGN.md)

## 一个电路的同核对照

构建完成并准备公开用例后，从本包根目录执行。选用同一插槽的四个物理核。以下代码自动从当前允许使用的 CPU 中选取一组。运行前可通过作业调度系统或 taskset 将进程限制在分配的 CPU 范围内。

```bash
set -eu
quad=$(python3 -B -c 'from benchmark import quads; print(",".join(map(str,quads(1)[0])))')
d=cases/case/case_0648
lib=cases/lib/gscl45nm.lib
taskset -c "$quad" bash run.sh --rtl "$d/tc.v" --lib "$lib" --sdc "$d/tc.sdc" --out new-sdc
taskset -c "$quad" bash tools/paired/old.sh --rtl "$d/tc.v" --lib "$lib" --sdc "$d/tc.sdc" --out old-sdc
cmp old-sdc/net.v new-sdc/work/base/net.v
taskset -c "$quad" bash tools/paired/old.sh --rtl "$d/tc.v" --lib "$lib" --out old-free
taskset -c "$quad" bash run.sh --rtl "$d/tc.v" --lib "$lib" --out new-free
cmp old-free/net.v new-free/work/base/net.v
```

每次运行使用新输出目录。两条 cmp 命令比较原版独立输出与新版内部基线。新版最终选中的网表在 new-sdc/net.v 和 new-free/net.v。要比较面积和时序，取原版 decision.json 的 measurements.base，并与新版 decision.json 的 measurements 中由 chosen 指定的那一行比较。

原版入口 [old.sh](tools/paired/old.sh) 调用 [old.py](tools/paired/old.py) 和 [oldflow.py](tools/paired/oldflow.py)，Yosys 不加载插件。新版入口 [run.sh](run.sh) 通过 [mapflow.py](tools/submission/mapflow.py) 在 Yosys 进程中加载两个插件，显式执行后续综合和 ABC 映射。两边共用验证器、工艺库及相同场景的 ABC 与 OpenSTA 设置。

## 全量两种方式

主目录的 benchmark.py 用于便捷地逐例验证新版及其内部基线。它只计时新版。独立原版与新版测量使用下面的配对脚本。

1. [plan.py](tools/paired/plan.py) 按公开电路运算类型及 RTL 大小分块，固定随机种子生成顺序。每组四个同类电路包含场景先后和程序先后的四种组合。
2. [run_pairs.py](tools/paired/run_pairs.py) 为每个程序建新目录，顺序启动两个独立进程。该脚本按既有实测环境设计，正式模式要求 Linux 双插槽、26 组四物理核、每核两个硬件线程，频率策略已由测试环境设置为 3.0 GHz。脚本只读核拓扑及频率，不会写频率。运行账号为普通用户。其他机器可使用上面的单例对照或下面的抽查模式，不把未锁频抽查计作正式计时。
3. 结果输出至 build/verify232 下以运行标识命名的目录，保留两个程序的最终网表和日志。全量模式会产生大量文件。执行前准备充足的磁盘空间，并保证输出目录不存在。

已构建且拥有题库时，以下命令可以在普通四核资源上抽查 3 个电路的两个场景。

```bash
mkdir -p build/paired
chmod +x run.sh tools/paired/old.sh
python3 -B tools/paired/plan.py build/paired/plan.json
python3 -B -c 'from benchmark import quads; import json; print(json.dumps({"groups":quads(1)}))' > build/paired/one.json
python3 -B tools/paired/run_pairs.py --plan build/paired/plan.json --quads build/paired/one.json --id sample01 -j 1 --smoke case_0001 case_0648 case_0069
```

正式模式下需提供上述环境对应的 quads.json，其中 groups 为 26 行 CPU 编号，每行四个同插槽的不同物理核，每个插槽 13 组，每核只取一个逻辑线程。CPU 编号须与运行主机实际拓扑匹配。公开集运行使用的核编号见配套报告包 raw/run.json，不应直接跨主机套用。满足条件时运行下列命令。

```bash
python3 -B tools/paired/run_pairs.py --plan build/paired/plan.json --quads quads.json --id full01 -j 25
```

每例从 taskset 命令启动前计时至进程退出。两边均执行同样的功能验证与输出，分别计时。外层复核不计入命令耗时。按完整命令测得的差异包含验证开销，不能视作 Yosys 核心本身的加速。
