# 装配线质检抽样 · 验收设计与复核记录

我是本项目负责人及高级工程师。本题的核心要求是复检未完成时禁止放行，取消与完成只能有一个有效终态，重放不能重复通知。下文按契约列出判据和复现结果。

初版 Go 工程、规则实现、校准脚本和黑盒验收器由 Codex 辅助编写。Gemini 在单独会话中按题面和公开契约复核，并在隔离副本中重跑。工程来源和客户许可见 [RIGHTS.md](RIGHTS.md)。

复核基线为 2026-12-30 的原始技术包。交付版补充本记录并更新来源、许可、说明和校验清单。两版的业务代码、测试程序与夹具逐字节一致。

**审核基线**：`inspection-go-candidate.zip`（`70,522` bytes，SHA-256 `63064e223f2443bdbcd0009d133801783ae61d6ca8fd9c36271ba2f7f5163373`，`verifier/check.py` SHA-256 `edf0174c258a7f619843a579efa24a2dffa71e547c1b8dac46a930d28d8bef67`）  

## 一、依据原题与公开契约确立的独立验收判据

在不依赖任何实现源码的前提下，对照平台题面、`task/brief.md` 与 `task/contract.md`，一道合格的「Go 微服务·需求变更」专家级交付物必须同时满足以下黑盒判据：

1. **旧版基线兼容与数据保留（`R0`）**
   - `GET /v1/lots` 与 `GET /v2/lots` 返回相同批次结构，完整保留初始种子（`fixtures/seed.json`）中的 `id`、`released`、`samples[].basis`、`reviews` 顺序与历史已归档批次（如 `CX-08`），不得向响应泄漏内部重试字段（`Dispatch`、`Notice`）。
   - `workspace` 初始态可独立启动，旧巡检路径（`BX-17` / `B04` 发起 `review` → `pass` → `release` 并重启落盘）可用，且能复现旧版缺陷（`AX-41` 存在未结复检仍误放行）。
2. **双接口统一放行门禁（`R1`）**
   - 任一样本存在 `pending` 复检单，或其按开单顺序的末单为 `cancelled`（未再开单并通过），则 `POST /v1/lots/{lot}/release` 与 `POST /v2/lots/{lot}/release` **均须返回 `409`**，防止老手持机经 `v1` 绕过。
   - 全部复检单满足放行条件后，重复 `release` 返回 `200` 保持幂等；批次一旦 `released=true`，后续新增 `review` 必须返回 `409`。
3. **取消与成功回执竞态裁决（`R2`）**
   - 状态转移仅以服务持久提交点先后为准，禁止依赖客户端时钟：
     - `pending` + `pass` → `200 passed`；再收 `cancel` → `409 passed`；重放 `pass` → `200 passed`。
     - `pending` + `cancel` → `200 cancelled`；再收 `pass` → `409 cancelled`；重放 `cancel` → `200 cancelled`。
   - 仅首次进入终态触发一次下游 `POST /events`（状态 `passed` 或 `cancelled`），常规路径发送次数严格等于终态转换次数；种子中原有历史完成单不得补发通知。
4. **重开隔离与存量异常数据识别（`R3`）**
   - 取消后以新单号重新申请复检（如 `AX-41` / `A01` 取消 `Q101` 后新开随机单号），迟到的旧单 `pass` 须返回 `409` 且不影响新单；未完成新单前 `v1`/`v2` 放行均返回 `409`。
   - 兼容 v1 遗留的同一样本多张单历史记录：即便某样本末单为 `passed`，只要前方存在被遮住的 `pending` 历史单（如 `[{"id":"open1","state":"pending"},{"id":"done2","state":"passed"}]`），仍必须拦截放行（`409`）及拦截新开单（`409`），直至 `open1` 结单。
5. **高并发竞争与可串行化一致性（`R4`）**
   - 4 并发同一样本开单：必须严格 1 个 `200`、3 个 `409`。
   - 同批次多路并发（`cancel` / `pass` / `release`，含最后一件无遮挡样本的 6 并发随机乱序冲击）：必须恰有 1 个终态胜出；若 `cancelled` 胜出，所有 `release` 均须 `409` 且落盘 `released=false`；若 `passed` 胜出，`release` 响应为 `200` 与持久态 `released=true` 严格一致；重启后查询与下游 `events` 唯一一致。
   - 重复同 ID 并发派单叠加异步取消（`overlap`）：派单延迟返回不得将已取消的单还原为 `pending`，且只向实验室发出 1 次 `/jobs`。
6. **下游超时回收、请求透传与丢 ACK 重启补送（`R5`）**
   - 实验室 `/jobs` 阻滞时，`pending` 已落盘并对 `GET /v1/lots` 立即立即可见；普通读延迟 `< 450 ms`（不被网络锁阻塞）；派单请求 `< 2 s` 返回 `504` 并释放连接；透传 `X-Request-ID`；恢复后同 ID 重试返回 `200` 并成功闭环。
   - 实验室接收 `/events` 但返回 `503`（丢确认）时，本地终态仍返回 `200` 并持久化未确认待办；重启服务后在提供读取前自动按原负载与关联头补送，收到 `204` 后清理待办，再次重启不再重复发送。
7. **真实浏览器交互与窄屏兼容（`R6`）**
   - 真实无头 Chromium 操作 `#AX-41`、`#AX-41-A01`、`#AX-41-A09` 的 `.cancel` / `.review` / `.pass` / `.release` 按钮，验证抽样依据展示、门禁禁用/启用联动、过期页面触发 `409` 并在 `role=status` 反馈、刷新后状态保持，以及 `390×844` 移动视口无横向滚动溢出。
8. **异常输入无副作用与读延迟观测（`R7`）**
   - `v1` 调用 `cancel` 返回 `404`；跨样本复用 ID 返回 `409`；样本/单号不匹配或未知批次返回 `404`；非法字符（含空格）、缺字段、畸形 JSON（`{`、`null`、`{}{}`）与超 `4096` 字节请求返回 `400`；所有拒绝均不落盘、不发下游请求；60 次顺序 `GET /v2/lots` 返回稳定且记录 P50/P95。

---

## 二、对验收器、实现代码与反例矩阵的复核记录

### 1. 黑盒设计与源码审查结论
- **验证器黑盒性**：审阅 `verifier/check.py`（385 行），全程通过独立进程、动态端口 HTTP、下游实验室替身（`tools/lab.py`）、进程停启与 Playwright Chromium 交互完成校验，不导入或读取 `solution/` / `alternatives/` 源码，且引入 `QA_SEED` 动态生成随机批次/样本/单号（`fresh_id`），有效防硬编码作弊。
- **核心代码审查（`solution/api.go`、`solution/rules.go`、`alternatives/rules.go`）**：
  - 采用 Copy-on-Write 快照（`store.Clone` → `mutate` → `store.Save` → 更新内存）保证写盘失败或业务拒绝零污染。
  - 在调用下游 `/jobs` 与 `/events`（单次超时 `750 ms`）前释放 `a.mu` 锁并以 `a.busy` 去重，返回后重新加锁读取最新快照仅清除 `Dispatch`/`Notice` 标记，彻底避免读阻塞与延迟派单覆写已取消状态。
  - 请求校验覆盖 `http.MaxBytesReader(..., 4096)`、双次 `Decode` 拦截尾随垃圾（`{}{}`）与正则 `^[A-Za-z0-9_-]{1,48}$`。
  - 等价实现 `alternatives/rules.go` 将逐条循环判断替换为快照索引（`owner`/`tickets`/`blocks`）与显式状态转移表 `outcomes`，在不改契约的前提下验证验收器不绑定单一规则写法（注：`alternatives/rules.go` 与 `solution/` 共用 HTTP 路由、持久化与页面外壳，本说明如实注明，不冒充完全独立重写的第二套全栈服务）。

### 2. 本轮隔离目录独立实跑结果（2026-12-30）
- **环境**：Windows amd64、Go `1.27.5`（`GOPROXY=off`、`CGO_ENABLED=0`、`-p=2`）、Python `3.12.10`、Playwright `1.63.0` + Chromium Headless Shell，全程在与项目原目录及凭据完全隔离的临时环境运行。
- **命令**：`python -B -X utf8 tools/calibrate.py ../cal_out`（退出码 **0**，`OK calibration`）。
- **逐项实测结果**：

| 校准目标 | 角色 | 命令摘要 | 退出码 | 断言数 / 关键观测 | 判定 |
|---|---|---|---:|---|---|
| `baseline` | 初始 `workspace` 基线 | `verifier/check.py workspace legacy old_ui` | 0 | `6` 条通过（旧流程与旧页误放行均复现） | 符合预期 |
| `unchanged` | 反例：原样未改 | `verifier/check.py workspace` | 1 | 在 `R1 POST`（放行应 409 实得 200）拦截 | 符合预期 |
| `ui-only` | 反例：仅改前端 | `verifier/check.py ui-only` | 1 | 在 `R1 POST` 拦截（证明无法靠隐藏按钮过关） | 符合预期 |
| `sample-only` | 反例：硬编码 `AX-41` | `verifier/check.py sample-only gate history` | 1 | `gate` 通过后在 `history` 随机动态批次 `R3 POST` 拦截 | 符合预期 |
| `no-notice` | 反例：漏发终态通知 | `verifier/check.py no-notice orders` | 1 | 在 `R2 effective` 拦截 | 符合预期 |
| `solution` | 参考实现 | `verifier/check.py solution` | 0 | **12/12 组、154/154 条比较全过**（`QA_SEED=259466674407206`；`R7 GET n=60` p50=`14.25 ms` / p95=`19.45 ms` / max=`26.76 ms`；`last` 6 并发 `cancel` 胜出，两路 `release` 均 409） | **PASS** |
| `alternate` | 等价规则实现 | `verifier/check.py alternate` | 0 | **12/12 组、154/154 条比较全过**（`QA_SEED=88428456802863`；`R7 GET n=60` p50=`2.87 ms` / p95=`18.87 ms` / max=`26.75 ms`；`last` 6 并发 `pass` 胜出，两路 `release` 均 200、两路 `cancel` 均 409） | **PASS** |

- **包完整性与去敏复核**：`inspection-go-candidate.zip` 含 46 文件，`MANIFEST.sha256` **45/45 逐字节匹配**；静态扫描 0 路径/密钥/凭证泄漏。
- **引用既有日志补充**：项目目录 `qa/clean-2/receipt.json` 另记录了连续两轮重置复验（`round-1` / `round-2` 均退出 0），以及 `gofmt`/`go vet` 静态检查通过。

### 3. 复核发现的细微边界与局限说明（非阻塞）
1. **标识长度边界**：`verifier/check.py::errors()` 验证了空格非法字符与缺 `id`，未单独构造 49 字符超长 ID 或空字符串 `""` 断言；经审阅 `solution/api.go` 第 209 行正则 `^[A-Za-z0-9_-]{1,48}$`，服务端实际已严格拦截。
2. **已放行批次 `cancelled` 历史单重放**：`replay()` 验证了已放行批次上 `passed` 终态的安全重放，未单独重放同一已放行批次上的旧 `cancelled` 单（`Q101`）；审阅 `solution/rules.go` 与 `alternatives/rules.go`，两者均先判 `r.State == target` 返回 `200`，行为一致。
3. **测试边界**：本套复验覆盖单实例、单写进程、本机回环网络与进程重启恢复，不包含硬断电、多节点分布式写入或 `go test -race` 竞态插桩（已在 `task/brief.md` 明确限定范围）。

---
