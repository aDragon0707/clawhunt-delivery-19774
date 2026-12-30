# 装配线质检抽样 | Go 微服务需求变更

[工程验收与复核](ACCEPTANCE_REVIEW.md) · [来源和客户使用许可](RIGHTS.md) · [材料清单](SOURCES.csv)

单题，两轮需求。先读 [任务](task/brief.md)、[接口](task/contract.md)、[用户轨迹](task/trajectory.md) 与 [验收矩阵](task/acceptance.md)。训练或评测使用前请先查 [RIGHTS.md](RIGHTS.md)。

## 目录与隔离

- workspace 为可运行旧版，保留误放行缺陷。向答题者单独提供 workspace、task、fixtures 和 tools 中的 demo.py、runtime.py、lab.py、env.py、requirements.lock，以及下面的启动步骤。只开放 workspace 编辑。
- solution 是完整参考工程。alternatives/rules.go 是另一份可替换的业务实现。verifier/check.py 仅调用被测工程的公开接口及下游契约，不读参考工程。tools/calibrate.py 属于出题方的校准脚本，依赖两份实现。评分时将 verifier、校准脚本、参考文件与 reports 隔离在答题目录之外。
- 各次启动只监听回环动态端口，服务与实验室各一个。服务进程独占数据目录。无外部数据库、凭据、前端 CDN 和 Go 第三方模块。校验会编译并运行代码，只在可信或隔离环境运行。

## 环境与启动

实测 Windows amd64，Go 1.27.5，Python 3.12.10，Chrome 159.0.8154.113。版本和许可见 tools/requirements.lock、SOURCES.csv 和 licenses。Go 模块声明 1.23 语言级别，标准库随编译器，无需 go.sum。使用已有 Python 环境，缺少浏览器测试依赖时可在自有虚拟环境运行 python -m pip install -r tools/requirements.lock。已有依赖可离线复跑。浏览器由本机提供，可用环境变量 CHROME 指向 Chrome/Chromium 可执行文件。仅启动服务需要 Python 标准库与 Go。

从解压根目录运行。可先用 python -B -X utf8 tools/env.py 核对工具。首次 Go 编译可能需要几分钟。

~~~text
python -B -X utf8 tools/demo.py reset workspace
python -B -X utf8 tools/demo.py serve workspace
~~~

打开打印的本地地址。演练后 Ctrl+C 结束。把 workspace 换为 solution 启动参考工程。serve 在首次自动初始化，此后保留 .local/对应工程 下的 lots.json 和 events.json。reset 只用于停止后的演示目录，会将该目录数据恢复种子。smoke 替代 serve 可启动、查询后自动结束。

## 验收

~~~text
python -B -X utf8 verifier/check.py workspace legacy old_ui
python -B -X utf8 verifier/check.py workspace
python -B -X utf8 verifier/check.py solution
python -B -X utf8 tools/calibrate.py replay-1
python -B -X utf8 tools/calibrate.py replay-2
~~~

第一条退出 0，第二条应在 R1 提前放行处退出 1，第三条完整通过退出 0。后两条都应退出 0，各输出到全新目录。每组均从独立种子启动，夹具不受 demo 数据影响。校准检查四种特定业务断言失败和两种完整实现通过，编译失败、启动失败或浏览器异常不算成功拒绝。

评分时将第三条中的 solution 换为提交目录，省略用例名运行全部新版测试。单独复现可在目录参数后附 orders、history 等名称。设置 QA_SEED 为日志首行整数可复用同一调用的动态样例序列。操作系统调度与页面随机单号独立变化，判据允许合法赢家。详见 [实测](reports/README.md) 和 [演进及回退](reports/operations.md)。
