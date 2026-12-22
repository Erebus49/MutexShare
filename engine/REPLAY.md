# V5 配对实测说明

[构建与使用](README.md) · [算法说明](DESIGN.md)

本包保留原 V5 的全部程序及依赖版本，并附上这轮复测使用的 [顺序生成器](tools/paired/plan.py) 和 [全量评测驱动](tools/paired/run_pairs.py)。两者都位于独立评测侧。使用单例程序时只需运行 `bash run.sh` 并按 README 提供参数。常规设备可用 `benchmark.py` 复现实测过程，自行设置并发。

复测对每例分别生成新旧网表，旧版执行不加载任何自定义插件的 Yosys 0.52，新版同时运行四条优化路线。两次独立进程结束后才核对二者的结果。参与分数计算的是这两次实际输出，历史记录只用来检查一致性。两种场景内分别安排 2,500 次旧版先行和 2,500 次新版先行。与通用驱动相比，这次复测增加了按运算类别和文本长度分块的交叉顺序、运行期频率监测、额外核验及保存网表。

## 专用评测驱动

构建并获取案例后可在工程根目录生成顺序计划。已存在的同名文件需要另存。

```bash
mkdir -p build/paired24c
python3 -B tools/paired/plan.py build/paired24c/plan.json
```

数据包的 `raw/quads.json` 包含本轮机器的核拓扑和选核快照，仅供核对。若在配置相同且已获授权的测试环境重跑，需要先按当前可用的物理核重新分组，重新核查占用和时钟，再将新生成的同格式快照存入 `build/paired24c/current.json`。要求双路各 12 组，每组 4 个独立物理核并共用一个 L3，组间不共用 L3，96 个计算线程及各自同核线程的频率上下限已设为 3 GHz。环境未满足时可使用 README 的通用流程。

```bash
python3 -uB tools/paired/run_pairs.py --plan build/paired24c/plan.json \
  --quads build/paired24c/current.json --id replay24 -j 24
```

全量驱动会在 `build/verify232/replay24` 下保留网表、综合与时序日志，需准备充足磁盘空间。评测驱动只读频率，未包含服务器管理脚本。各计算进程使用普通用户权限。功能验证覆盖公开集约定的二值输入及选择信号条件。最终得分以评测方的流程为准。
