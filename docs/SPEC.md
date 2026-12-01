# 烘焙保温柜到店提货召回数据与决策约定

业务回执含 `quote-pickup` 的结果、各阶段来源版本及隔离计数。

## 请求与状态

查询由 `POST /api/quote-pickup` 或 CLI 的 `quote-pickup` 命令接收。请求示例位于 `sample_data/request.json`。`at` 是观察时刻，接受带时区 ISO 8601。省略时采用服务器 UTC 当前时间。

每个来源版本为不可变快照。`replace` 全量替换，`delta` 依据 `expected` 指定的上一版本应用记录级修改。`operation=remove` 仅用于增量发布。`effective` 指定生效时间，多次操作同一时点时按提交顺序。撤销将旧版本重新激活，旧的发布活动和回执仍可查询。

`starts`（含）和 `ends`（不含）在版本内部限制单条记录的可见区间。无效区间、错误类型和重复 ID 会隔离。未明确允许部分发布时，存在隔离行会终止整个发布。

请求在同一个 SQLite 读快照内选取所有生效版本。各阶段回执记录直接上游的指纹，指纹由渠道、发布流水、来源内容、上游和当次阶段结果计算。

## 来源与业务规则

| 来源 | 字段（必填，问号为可选） | 使用方式 |
|---|---|---|
| `bakery_intent` | `term` text, `replacement` text, `district` text, `max_party` integer | 解释保温时长、商圈词和大份需求，保持提货时刻和搜索时刻分离。 |
| `pastry_terms` | `sku` text, `district` text, `terms` terms, `servings` integer, `strength` decimal | 按稀有词与别名覆盖召回篮子，避免重复标签堆高分。 |
| `neighborhood_picks` | `sku` text, `district` text, `orders` integer, `availability` flag, `observed` instant | 来源按历史采购量排位，和货架词项用倒数秩合并。 |
| `shelf_availability` | `sku` text, `cabinet` text, `units` integer, `opens` instant, `usable_until` instant, `suspended` flag | 保温失效时点为开区间，过点后禁售；断货和暂停不得被召回分数抵消。 |
| `sku_holds` | `sku` text, `cabinet` text, `units` integer, `released` flag, `hold_until` instant | 在同柜 SKU 下扣除尚未释放的有效预订量。 |
| `pickup_quote` | `cabinet` text, `enabled` flag, `location` text, `grace` integer | 把当前可提货柜的截止时间与剩余量写入限额回单。 |
## 输出

`status=served` 表示已完成裁决。业务空集仍返回一份回执。`result.items` 为按业务顺序选出的对象，`result.reasons` 逐项说明排除或降级。缺失生效版本时返回 `unavailable`，写入遇到过期的 `expected` 返回 HTTP 409。

样例中混入缺字段、空区间和同 ID 上下游冲突。查询使用干净的有效行，隔离内容可通过来源历史回查。

## 可执行取货清单

`servings` 是整桌人数，单件装的 `servings` 是每份点心的人数份量。单份小于人数并不代表不可用：`pickup_quote` 会按整份装拼合，把`份数 × 每份人数`相加达到人数才算完整。

- `result.complete` 为 `false` 表示任何拼法都不够人数；`short_servings` 给出缺口。
- `result.plans` 是互斥候选，每个都够人数：整份装走单柜（少跑柜、可能超过人数），或小份拼桌（更贴人数、会分散取货）。
- 每个批次给出 `pack_servings`、`units` 与 `servings`，`spare_units` 是该柜该批次的剩余份数。
- `collect_before` 既不晚于请求承诺的 `pickup`，也不晚于 `usable_until`。

## 确认与换柜

| 入口 | 作用 |
|---|---|
| `POST /api/parties/{party}/confirm` | 原子地占用某个候选并落库，正文含 `request` 和 `plan` 索引 |
| `POST /api/parties/{party}/switch` | 换到另一个候选；无法执行时保留上一版可执行清单 |
| `GET /api/parties/{party}` | 查看当前清单与被保留的上一版 |

CLI 对应 `confirm <party> --plan N --input`、`switch <party> --plan N`、`party <party>`。

同一批柜存（以 `lot` 标识）在所有已确认清单中只计一次：并发确认同一批次时只有一个成功，另一个得到 409。换柜或换店失败（候选消失、柜存已被占、取货时刻晚于已接受承诺）时不覆盖旧清单，`retained=true` 并给出原因，旧清单仍可执行。
