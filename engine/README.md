# 逻辑综合中算术与选择逻辑的互斥共享优化

华为茶思屋 EDA 第五期第 3 题。版本 V3，基于 Yosys 0.52。

[新旧独立对照与复现](PAIRED.md) · [算法说明](DESIGN.md) · [方案摘要](ABSTRACT.txt) · [公开集自测](SELFTEST.md) · [原题](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [公开用例](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2)

## 构建与运行

建议 Linux x86-64、Ubuntu 26.04、Python 3.10 以上、GNU make、G++、Git、Bash、GNU coreutils、util-linux、dpkg 和可用的 Ubuntu 软件源。解压至不含空格的路径，在本目录运行。构建将依赖解包到项目内，普通用户即可执行。

```bash
sha256sum --quiet -c SHA256SUMS
JOBS=4 bash build.sh
bash fetch-cases.sh
python3 benchmark.py --ids 1 656 --out check
```

`build.sh` 从包内的定版 Yosys 源码构建主程序和两个插件。首次构建通过 `apt-get download` 获取 `lock/ubuntu-26.04-amd64.txt` 中的定版依赖，再按 `lock/packages.sha256` 验证。离线或软件源已更新时，可将与哈希一致的 deb 预放在 `deps/pkgs/`。编译产物使用本地路径，移至其他目录后需重新构建。`fetch-cases.sh` 获取指定提交，核对 5,000 份 RTL、5,000 份 SDC 和工艺库的哈希。已有对应题库时也可直接在 `--cases` 中指定其根目录。

### 单例导出

```bash
bash run.sh --rtl cases/case/case_0001/tc.v --sdc cases/case/case_0001/tc.sdc \
  --lib cases/lib/gscl45nm.lib --out run-sdc
bash run.sh --rtl cases/case/case_0001/tc.v \
  --lib cases/lib/gscl45nm.lib --out run-free
```

每次使用新的输出目录。`net.v` 是最终门级网表，`candidate.v` 是改写后的 RTL，`decision.json` 记录四份面积、适用的时序指标、选择结果、仿真向量数和耗时。`work/` 保留各实现的脚本、网表与日志。`--sdc` 缺省时不读取时序约束，不计算 TNS。命令返回非零退出码时，请保留日志排查，不将中间网表作为结果。

### 新版全量公开集复现

本节运行新版，并在内部重建基线。要独立执行原版和新版并分开计时，参见[同核对照](PAIRED.md)。

```bash
python3 benchmark.py --cases cases --out all-results
```

默认逐个电路执行，每次调用最多占用四个物理核。可用 `taskset -c` 指定同一插槽的四个不同物理核。在有足够空闲资源时，`-j N` 并行处理 N 个独立电路，要求至少 4N 个物理核。批量模式为每个用例分别执行两个场景，输出逐例 JSON、`decisions.csv` 和 `summary.json`。批量模式会清理临时网表，单例导出可保留网表。

每个电路都从原始 RTL 生成基线与候选。计时从调用入口前到进程退出，包含检查和导出。调度、事后复核及汇总在计时区间外。部署脚本不修改主机频率。比较耗时时应记录处理器、频率、核绑定、并行任务数及工具版本。若需与自测对照，可在测试设备上将每核频率上下限设为 3.0 GHz，每个物理核只使用一个硬件线程。

## 输入范围

入口支持公开集格式的二值组合电路，顶层为 `tc`，库为 `gscl45nm.lib`。共享优化作用于 Yosys RTLIL，电路编号和题库注释不参与选择。仿真向量生成器使用题库的端口与选择段格式，目录名参与随机种子。请保留题库中 `// dp expressions` 和 `// selects` 等分段注释。缺少注释可能导致综合后的向量生成步骤失败。企业格式、其他单元库、含状态或四态逻辑的输入需另核验。请只运行可信的 SDC 和 RTL 文件。

## 目录

| 路径 | 内容 |
|---|---|
| `src/` | 互斥共享、闭包求解、乘法树平衡、列压缩及专用单元映射 |
| `tools/paired/` | 独立原版入口、顺序生成与成对计时 |
| `tools/submission/` | 单例实现、公共映射流程和门级仿真检查 |
| `tools/large_policy.py` | 候选筛选与平衡策略 |
| `tests/vectors.py` | 原始 RTL 的定向及随机输入生成 |
| `vendor/` | Yosys 0.52 源码快照和上游许可。Yosys 提交 `fee39a3284c90249e1d9684cf6944ffbbcbb8f90`，cxxopts 提交 `4bf61f08697b110d9e3991864650a405b3dd515d` |
| `lock/` | 构建依赖和公开输入的版本及哈希 |

本包不含评测机器的账号配置、调频脚本、商用工具或企业盲测数据。
