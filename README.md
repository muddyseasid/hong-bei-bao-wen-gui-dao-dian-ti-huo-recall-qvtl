> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 烘焙保温柜到店提货召回

柜台根据词项与邻里常购清单召回商品，再对当班热柜供给作核验。工程接收带提货时间和人数的烘焙柜订单访客，生成附库存占用与领取期限的取货候选清单。

## 启动与演示

```sh
docker compose up -d --build --wait
docker compose exec -T app python -m bakeryhold.cli demo
docker compose exec -T app python -m pytest -q
```

`demo` 顺序展示当前结果、发布变更、更新后的结果、撤销后的恢复以及脏数据退化。演示使用临时库，服务数据留在 Compose 卷。`docker compose down` 后可再次启动并查询已有回执。

## 查询及版本操作

```sh
curl -sS http://127.0.0.1:18422/health
curl -sS http://127.0.0.1:18422/api/quote-pickup -H 'Content-Type: application/json' --data-binary @sample_data/request.json
docker compose exec -T app python -m bakeryhold.cli quote-pickup --input sample_data/degraded.json
docker compose exec -T app python -m bakeryhold.cli history shelf_availability
```

六人份以上的查询会返回互斥的整桌候选：单个足量整盒（少跑柜但占用最后一批），或两份小装拼桌（更贴人数但分散取货）。确认与换柜：

```sh
docker compose exec -T app python -m bakeryhold.cli confirm table-a --plan 0 --input sample_data/request.json
docker compose exec -T app python -m bakeryhold.cli switch table-a --plan 1 --input sample_data/request.json
docker compose exec -T app python -m bakeryhold.cli party table-a
```

并发确认不会把同一柜存计入两份清单；换柜失败时 `retained=true`，上一版可执行清单保持不变。

API 规格在 `/openapi.json`，交互文档在 `/docs`。版本发布和撤销文件位于 `sample_data/`，通过 `publish shelf_availability sample_data/publish.json` 或 `rollback shelf_availability sample_data/rollback.json` 提交。演示文件是固定日期的业务回放，查询换版后的情况要把请求的 `at` 改为相应生效时点。`review shelf_availability sample_data/publish.json` 可在发布前查看实际变更行、隔离记录，以及每个属性的前后分布。`receipt <标识>` 按标识回查审计回执。

服务默认绑定到本机。接入共享环境时由调用方提供身份认证，并限制发布、撤销和回执读取权限。

`POST /api/channels/{channel}/browse` 可按当前有效版本、时间和字段检查来源记录。文本与布尔输入直接按字段名精确检索，数值和时间使用 `_minimum` 或 `_maximum`，列表用 `_has`。可配合 `limit`、`offset` 或上一页返回的 `next_after_id`。该接口面向维护者。

[字段与版本约定](docs/SPEC.md)
