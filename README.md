# 青禾社区放映字幕值班服务

青禾社区活动室用它校样、签发和逐片显示放映字幕。值班端保存可编辑修订、冻结件、操作首执和交班件。屏端有独立的库，保存实际装载、出画和勘误裁决。两个 JSON HTTP 服务都监听本机环回地址。

## 运行

需要 Python 3.11 标准库。平台物化时提供原回归入口，演示使用临时目录，在同一进程启动两台独立 HTTP 服务。

```sh
python3 -B check_project.py
python3 -B -m desk.service demo
```

也可在两个终端各启动一台服务，以当前项目目录下的库保存班次。

```sh
python3 -B -m screen.service --db screen.sqlite --port 8091
python3 -B -m desk.service serve --db desk.sqlite --screen http://127.0.0.1:8091 --port 8090
```

用相同库路径重开会保留班次事实。首次 `POST /sample` 用样例登记稿件并签发片单，返回发行包，值班员随后显式装载。初始化保留同名的已有修订，再次初始化复领该场原发行包。演示按实际响应展示稿号、实显内容、勘误裁决和签存交班件。

## 值班接口

POST 请求体为 JSON 对象。GET 参数写在查询串中。ID 使用非空字符串。片序使用 JSON 整数，允许间隔，校样按数值升序。原文保留空格，同文异片使用不同片标识。

| 方法与路径 | 输入 | 成功结果 |
| --- | --- | --- |
| POST `/sample` | `{}` | `matinee` 样例发行包 |
| POST `/draft` | `cue`、`revision`、`fragments`，每片有 `fragment`、`order`、`text` | 保存修订并返回逐片校样 |
| GET `/proof` | `cue`、`revision` | 指定修订的校样 |
| POST `/release` | `session`、按节目次序给出的 `entries`，每项有 `cue`、`revision` | `manifest` 和完整 `revisions` |
| GET `/release` | `issue` | 按原发行号查冻结装载包 |
| POST `/load` | `session`、`issue` | 核回的实收号、装载次序号和有序条目 |
| GET `/installed` | `session` | 值班端最后核回的实收 |
| POST `/next` | `session`、`cue`、`operation` | 原实显首执、实际片和序号，或待查 |
| POST `/correction` | `session`、`cue`、`operation`、`frozen`、`text` | 原裁决首执和裁决时已显序号，或待查 |
| GET `/status` | `session`、`operation` | 待查、原已办结果或已核实的拒绝结果 |
| POST `/seal` | `session`、`operation` | 原交班件号、实显账和原签存首执 |
| GET `/closeout` | `number` | 已保存的原交班件及首执 |

例如，保存一条两片的校样使用 `{"cue":"L","revision":"R0","fragments":[{"fragment":"B","order":10,"text":"入场"},{"fragment":"A","order":2,"text":"请"}]}`。签发请求使用 `{"session":"evening","entries":[{"cue":"L","revision":"R0"}]}`。装载取 `manifest.issue`。冻结勘误稿可再签发同场、同条的新修订，从该包的 `manifest.entries` 取 `frozen`。签发本身只保存冻结件。

装载包用有序条目和稿快照摘要检查完整性。坏稿、坏装载件或错场操作保留上一合法状态。重复装载当前发行件复领原实收。一次不同发行件的实收获新的装载次序号，既有场内实显仍可按序核对。

实显序号每场从 1 起。一条字幕的勘误以屏端生效时已出画的普通片为准，逐位比较片标识和文字。`splice` 从已显前缀之后续新稿，新稿恰好用尽时结束该条。`supplement` 保留原尾，随后出画一次勘误短句。勘误首执中的 `sequence` 为空，`prefix_sequences` 列出当时用于裁决的实显序号。一次装载中的每条字幕可办一次勘误。

结果未核实时返回 HTTP 202 和 `status: pending`。查单会到屏端核回；同号同参数的 POST 也可续办或复领。勘误待查时本条的新逐片请求会返回 `correction_pending`，其余条可继续。已有正式结果可原样复领。无记录为 HTTP 404，非法输入为 400，原号异参及错序等业务冲突为 409。装载或收场尚无法联系屏端时返回 503，可重试。

## 屏端接口和交班

观众用 GET `/audience?session=matinee` 读当前字幕，附 `sequence` 可取指定实显。GET `/installed` 读装载版本，GET `/session` 读取同一快照内的结束状态与实际顺序账，均传 `session`。GET `/receipt` 以 `session` 和 `operation` 核回屏端原结果。屏端 POST `/load` 接收 `session` 和 `package`，`/present` 接收值班端生成的场次、实收、条、冻结稿、片次及片标识，`/correct` 接收该条冻结稿快照、勘误原号和原文。值班客户端经值班接口发起写操作，由值班服务维护原号与首执。

收场先确认该场的实收、结束状态和必要结果。普通片按实显行上的冻结稿和片标识逐项核对；短句对照关联勘误的原裁决。签存后的件号可在重开后复领。交班账保留实际出画顺序和各片各自的稿号。

原回归通过真实环回 HTTP 调用验证校样、冻结、坏件留用、正常出画、两种勘误、失答重开以及收场。夹具可在屏端处理前暂扣一笔真实请求，或在处理提交后弃掉该笔回包。
