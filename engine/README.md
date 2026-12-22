# MutexShare V4 · 算术与选择逻辑的互斥共享

本研究版基于 Yosys 0.52，面向二值组合电路。新增乘法器跨输出共享与短乘积直接列压缩。每个电路生成 4 份完整门级网表，在当前运行内重建 V3 的选择，再检查新方案能否替换。无需历史测量数据。

[算法和边界](DESIGN.md) · [题面](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [公开输入](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2)

## 从源码构建

建议使用不含空格的路径、Linux x86-64、Ubuntu 26.04、Python 3.10 以上、GNU make、G++、Git、Bash、GNU coreutils、util-linux 和 dpkg。构建脚本使用普通用户权限，在工程内解包依赖。在线构建需要与锁定版本相符的 Ubuntu 软件源。也可预先将经过校验的 deb 放入 `deps/pkgs/`。安装后移动工程需重新编译。

```bash
sha256sum --quiet -c SHA256SUMS
JOBS=4 bash build.sh
bash fetch-cases.sh
python3 -B benchmark.py --ids 1 7 11 4789 --out check
```

`vendor/` 内含 Yosys 快照及许可，提交为 `fee39a3284c90249e1d9684cf6944ffbbcbb8f90`，cxxopts 提交为 `4bf61f08697b110d9e3991864650a405b3dd515d`。`lock/` 保存软件包版本、哈希、5,000 份 RTL、5,000 份 SDC 和工艺库的哈希。已有题库时可把 `cases` 指向该目录，再执行 `bash fetch-cases.sh` 检查。

## 复现一次选解

```bash
bash run.sh --rtl cases/case/case_1551/tc.v --lib cases/lib/gscl45nm.lib \
  --sdc cases/case/case_1551/tc.sdc --out trial-sdc
bash run.sh --rtl cases/case/case_1551/tc.v --lib cases/lib/gscl45nm.lib --out trial-free
bash tools/paired/old.sh --rtl cases/case/case_1551/tc.v \
  --lib cases/lib/gscl45nm.lib --out baseline-free
```

每次指定新目录。`net.v` 是选择并仿真通过的门级网表，`candidate.v` 是对应的中间 RTL。`work/` 保留各路线的脚本、网表与日志。独立基线 `old.sh` 不加载自定义插件。没有 `--sdc` 时采用无约束综合，不读取 SDC，不计算 TNS。命令失败时应检查日志。

`decision.json` 保存四路测量值、选择和验证信息。`prior_mode` 是当前运行复现的 V3 解，`chosen` 是导出的实现，`changed_vs_v3` 标识是否采用新方案。`flex.route` 在 `measurements` 下说明第四路的具体变换。`saved` 计数的是这一候选在 RTLIL 绑定时减少的乘法操作，不能当成门级单元数。`short` 为走直接部分积路径的乘积数。

## 批量与验证

```bash
python3 -B benchmark.py --cases cases --out all-results
source env.sh
python3 -B tests/short_formal.py -j 4
```

全量批处理共执行 10,000 次入口。默认逐个设计，每次最多用 4 个物理核。可用 `taskset` 限定核，或在资源足够时用 `benchmark.py -j N` 同时处理 N 个设计。批处理保存逐例 JSON、`decisions.csv` 和 `summary.json`，清理临时网表。批量耗时从外部调用到进程退出，脚本不设置主机频率。研究版尚未完成独立的锁频计时。

优化插件工作在 RTLIL 上。配套命令行的输入与功能验证器支持公开题库的 `tc` 顶层、`sel_*` 等端口及选择表达式、`gscl45nm.lib`。选择语句由代码识别，可以去掉生成器的分段注释。目录名只用作测试向量的种子及记录标识。只处理可信的 RTL、SDC 与库文件。企业格式、任意 Verilog、状态逻辑和四态语义都需要另行适配或核验。

代码和公开集质量复核数据分包提供。本包不含机器账号、调频程序、其他项目文件或历史评测成绩。
