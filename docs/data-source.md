# 数据源与自定义接入

## 1. 离线数据包结构（`app/data/`）

| 文件 | 说明 |
| --- | --- |
| `champions.json` | 173 条：`id / alias / name / title / tags / rangeType / attackRange / tier / rank / wr / pr / n / profile` |
| `augments.json` | 235 条：`id / name / rarity(prismatic·gold·silver) / desc / wr / delta / n / tier / stages{1..4} / icon`；已含 26.24 新银色海克斯「闪光弹」(1187) 与「闪闪现现」(1348) |
| `hero_details.json` | 英雄维度明细：`all{augId:{wr,pr,n,rank,tier}}`、`stages{1..4}`、`pairs[]`、`itemLinks[]` |
| `items.json` | 装备：`name / total / tags / boots / starter` |
| `balance.json` | 大乱斗专属平衡：`entries{champId:[{stat,value}]}` + `source/verified` |
| `aug_icons/*.png` | 海克斯图标（96×96，随包分发） |
| `meta.json` | 版本、统计日、来源、声明 |

重新生成：

```bash
python app/tools/build_dataset.py
```

脚本会读取 Data Dragon 最新版本与统计源当前指针，输出到 `app/data/`。

## 2. 自定义统计源（设置 → 数据源 → 自定义接口）

程序只做一件事：`GET <你的地址>`，期望返回与 `augments.json` 同构的数组，或

```json
{
  "patch": "16.23",
  "dataDate": "2026-11-29",
  "augments": [ { "id": 1, "name": "…", "wr": 0.53, "delta": 0.02, "rarity": "gold" } ],
  "champions": [ { "id": 157, "name": "亚索", "wr": 0.58, "pr": 0.11, "tier": "S", "rank": 1 } ]
}
```

字段缺失时程序会退回到内置快照，不会崩溃。

## 3. 隐藏分接入

`app/services/history.py::RatingService.third_party_query(base_url, token, name, tag)`
约定：

```
GET {base_url}/query?name=xxx&tag=12345
Authorization: Bearer {token}
→ {"rating": 1234, "tier": "钻石", "recent": [...]}
```

未配置时不会发起任何请求。

## 4. 大乱斗平衡数据

官方与第三方均未提供可机器读取的接口。`balance.json` 目前的条目来自需求描述中的
示例（努努），字段 `verified=false`，界面上会显示「来源：…」。

接入真实数据只需写入：

```json
{
  "source": "你的来源",
  "verified": true,
  "entries": {
    "20": [{"stat": "造成伤害", "value": 10}, {"stat": "承受伤害", "value": -10}]
  }
}
```
