# MutexShare V5 · 四路独立优化实验版

V5 在 Yosys 0.52 内改写组合电路，完成标准单元映射并验证最终输出。单例入口只生成四个优化候选，不运行或读取原版 Yosys 对照，也不读取得分库。原版对照入口和批量比较器单独提供。

[设计与选解方法](DESIGN.md) · [题目](https://www.chaspark.com/#/questions/1333114076334157824?sub=1333120801193652224) · [定版公开集](https://github.com/tianchen5246/MutexShare-Case-Set/tree/6a75068034c4ce3b7b8b01d86b9361babff54ca2)

## 构建

在新的无空格目录解压，保留相对路径。推荐 Linux x86-64、Ubuntu 26.04、Python 3.10 以上、GNU make、G++、Git、Bash、GNU coreutils、util-linux 与 dpkg。以下命令在源码包顶层执行。勿在有其他工程依赖的目录就地构建。

```bash
sha256sum --quiet -c SHA256SUMS
JOBS=4 bash build.sh
bash fetch-cases.sh
```

构建在工程内解包依赖并安装，不需要管理员权限。锁定版本和散列保存在 `lock/`，如系统镜像不再提供指定版本，可事先将匹配的 deb 放入 `deps/pkgs/`。缺少公开集时将从上面的仓库下载指定版本。已有输入可将 `cases` 指向该目录，执行 `bash fetch-cases.sh` 校验。移动已构建的目录后应重新编译。

`vendor/` 内含 Yosys 源码和许可，提交为 `fee39a3284c90249e1d9684cf6944ffbbcbb8f90`，内含的 cxxopts 提交为 `4bf61f08697b110d9e3991864650a405b3dd515d`。

## 单例运行

每次给出新的输出目录。有时序约束时提供 SDC。无约束时不要传入该选项。

```bash
bash run.sh --rtl cases/case/case_1533/tc.v --lib cases/lib/gscl45nm.lib \
  --sdc cases/case/case_1533/tc.sdc --out v5-sdc
bash run.sh --rtl cases/case/case_1533/tc.v --lib cases/lib/gscl45nm.lib --out v5-free
```

`net.v` 是验证通过的最终门级网表。`candidate.v` 是中间 RTL，后端的列压缩、FA/HA 映射等还没有在这里发生。`decision.json` 包含四路测量值、帕累托前沿、选中路线、测试向量数、网表散列。`work/` 保留各路的脚本、综合日志和映射网表。测量同时包含四个优化候选，没有内部原版，单例程序不报告相对原版的改善率。失败时请检查退出码和日志，未写出决策文件的目录不能用作结果。

## 独立比较与测试

```bash
bash tools/paired/old.sh --rtl cases/case/case_1533/tc.v --lib cases/lib/gscl45nm.lib \
  --sdc cases/case/case_1533/tc.sdc --out original-sdc
python3 -B benchmark.py --ids 26 69 1271 1533 2150 2255 --out new-pairs
source env.sh
python3 -B tests/short_formal.py -j 3
python3 -B tests/route_formal.py
```

独立原版不加载自定义插件。`benchmark.py` 以相同的四个物理核依次执行两个独立命令，按用例顺序和场景交换先后。省略 `--ids` 时包含 5,000 个电路、两个场景、新旧程序各运行一次，共 20,000 次。默认串行处理电路，`-j N` 同时处理 N 组。耗时包含选解、功能验证和导出，脚本不设置频率。批处理只保留逐例记录和汇总表，复查完整网表请运行单例。

## 适用边界

仅支持可信的二值组合电路及有效的独热或全零并行选择条件。各优化 pass 作用于 RTLIL。运行入口与检查器采用公开集的 `tc` 顶层、`sel_*` 控制信号、`gscl45nm.lib` 及 SDC 格式。V5 读取公开语法的输入延迟，完整 SDC 由 OpenSTA 解析。公开集之外的时序文件、任意 Verilog、含状态或四态逻辑需要另行适配。选解器不读取设计编号或注释，目录名只用于记录和仿真种子。

没有可供回退的原版网表。即使公开集的某些指标逐例达标，也无法保证所有新电路都不退化。抽样二值仿真不能代替所有输入上的形式等价证明。本次结果、计时限制和可复算记录见单独的数据包。
