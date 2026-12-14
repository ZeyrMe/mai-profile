# 麦设（麦麦人设扩展）

更灵活的麦麦角色人设与资料管理插件：支持分栏档案与纯文本双模式，按话题按需读取不占聊天上下文；未填写细节自动引导回复不瞎编，保密设定支持追问后逐步公开。支持 QQ 群聊/私聊白名单与 WebUI 配置。

![Version](https://img.shields.io/badge/version-0.4.2-brightgreen)
![MaiBot](https://img.shields.io/badge/MaiBot-1.4.8%2B-2f81f7)
![SDK](https://img.shields.io/badge/SDK-2.23.0-0e8a16)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776ab)
![Standalone](https://img.shields.io/badge/独立运行-支持-blue)
![License](https://img.shields.io/badge/License-MIT-lightgrey)

| 项目 | 说明 |
|---|---|
| 当前版本 | `0.4.2` |
| 兼容范围 | MaiBot `1.4.8+` / SDK `2.23.0` |
| 额外依赖 | 无额外第三方依赖 |
| 问题反馈 | [GitHub Issues](https://github.com/ZeyrMe/mai-profile/issues) |

## 功能介绍

- **按需加载设定**：人设条目不会整段常驻上下文，只有在聊到相关关键词、作息习惯（如“几点睡”）或模型主动查询时才会读取；无论是分栏档案还是纯文本模式，遇到未填写的细节都不会胡编乱造。
- **未设定保护**：被问到档案里未填写的内容时，会提醒模型不要现场编造具体细节，而是自然带过。
- **分级公开与记住已坦白**：支持 `public`（直接可答）、`shy`（按真实追问进度分阶段松口）与 `private`（绝不传给模型）三种公开方式；真正说出口后会在对应群聊或私聊里记下“已坦白”，平时不占上下文，下次再提能自然接茬，换新群依然保持克制。
- **双模式编辑**：支持分栏填写（`structured`）和整段文本（`freeform`）两种模式；作息习惯字段可被 `mai-day` 读取。

## 效果示例

- **普通设定**：群友问“你在哪上学”或“平时几点睡”时自动匹配对应条目与作息习惯，正常按设定回答。
- **未设定条目**：被问到档案里没写过的具体细节（例如“你养什么宠物”），返回 `unset` 与回复引导，让模型自然带过而不是编造答案。
- **追问松口（`shy`）与记住已坦白**：被问起感情状况时，初次绕开或装傻，连续追问后透出一条预设线索，松口说出后会维持一小段羞涩口吻，之后转入后台记忆，同一会话再次聊起时能自然接话，不用重新再追问一遍。

## 如何使用

1. **安装插件**（无额外第三方依赖，二选一即可）：
   - 从 MaiBot WebUI 插件市场搜索 **麦设** 一键安装，或直接克隆到宿主 `plugins/` 目录并重启：
     ```bash
     cd /path/to/MaiBot/plugins
     git clone https://github.com/ZeyrMe/mai-profile.git
     ```
2. 在 WebUI 打开 **麦设** 配置页，在 **基础设定** 中添加公开设定（如城市、专业），并填写 **作息习惯** 与 **喜好雷区**。
3. 在 **保密设定** 中添加内容。新条目默认 `private`，希望逐步透露时才改为 `shy`。升级保留原来明确保存的 `public`，请检查已有条目的公开方式。

## 使用前注意

- **与人设正文共存**：`freeform` 模式下的正文默认可被模型查询；不想直接说破或绝对保密的事实，统一放进 **保密设定**（`private` 条目在代码层不会传给模型）。
- 自由正文优先匹配具体关键词，再尝试常见问法、量词及 `trigger_rules`。正文写“我家养了一只猫”，问“你养猫吗？”也可命中。长句会在剩余字数内截取命中附近的内容。匹配依赖本地词表，遗漏的说法可以加入触发词。空话题或明确查询“档案”“人设”“profile”会返回全部公开正文。
- 追问进度按会话、用户和设定分开保存在数据目录的 `disclosure.json`，重启期间继续冷却。到期或设定值变更后重置对应进度。群内没有明确操作者或同会话回复目标时，不读取任何人的个人追问进度。已确认说出口的设定按听众群聊或私聊单独保留。
- 使用 `mai-panel` 时，MaiBot 1.4.8 须安装套件的宿主联动补丁，才能读取面板快照或重置进度。面板隐藏 `private` 的值与线索，编辑请前往麦设配置页。
- **验证加载成功**：启动日志出现 `麦设已加载`，且 WebUI 顶部状态面板能显示公开/保密条目计数即生效。

<details>
<summary>config.toml 配置示例</summary>

```toml
enabled = true
mode = "structured"                                 # structured 分栏 | freeform 纯文本
routine_note = "平时一点前睡，上午没课会多睡一会"     # 可供 mai-day 读取
likes_and_dislikes = "喜欢喝冰美式，不吃香菜"

[[basic_fields]]
key = "城市"
value = "某南方城市"
disclosure = "public"
topics = ["哪里人", "住哪"]

[[guarded_entries]]
key = "感情状况"
value = "暂时没有对象"
disclosure = "shy"
resistance = "medium"                               # low / medium / high
teaser = "有在意的人，但还不想直说"
topics = ["对象", "恋爱", "男朋友", "女朋友"]

[[trigger_rules]]
topic = "哪里人"
words = ["老家", "哪里人", "在哪个城市"]
```

</details>

## 配置说明

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `enabled` | `true` | 插件总开关，关闭后停止注入提示并禁用查询工具 |
| `mode` | `"structured"` | 选择 `structured`（分栏填表）或 `freeform`（整段正文） |
| `basic_fields` | `[]` | 基础公开设定，支持按条目单独配置公开方式与关联话题 |
| `routine_note` | `""` | 日常作息描述，与 `mai-day` 联动时用于每日日程参考 |
| `guarded_entries` | `[]` | 省略 `disclosure` 默认 `private`，设为 `shy` 可逐步松口，设为 `public` 会直接公开 |
| `half_life_minutes` | `30` | 高级设置：无人继续追问时，已累积追问进度的半衰期（分钟） |
| `clarity_ttl_minutes` | `1440` | 自最后一次有效追问起保留进度的分钟数，范围 1 至 43200 |
| `private_multiplier` | `1.2` | 高级设置：私聊追问相对于群聊的进度倍率 |
| `unset_policy` | 内置中文提示 | 高级设置：遇到未设定话题时给模型的回复引导 |

## 命令与工具

| 类别 | 名称 | 说明 |
|---|---|---|
| 对话工具 | `query_self_profile(topic="")` | 让模型按话题查询人设档案、喜好和作息（仅读取，不推进追问进度） |
| 联动 API | `get_snapshot(topic, stream_id, user_id)` | 供其他插件读取公开设定与作息，命中 `private` 时只给出名称、状态和回复策略 |
| WebUI 面板 | `运行状态与生效范围` | 显示公开/保密条目数量以及各会话当前的追问进度阶段 |
| WebUI 按钮 | `重置追问进度与已公开记录` | 同时清除所有会话的 `shy` 进度和已记录的坦白记忆 |
| WebUI 按钮 | `刷新公共集合缓存` | 重新读取公共集合的生效范围 |

<details>
<summary>开发与自检</summary>

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r .github/requirements-ci.txt
.venv/bin/python scripts/check.py
```

</details>

## 联动与同系列插件

本插件可单独使用；与同系列插件一起安装时会自动联动：

- **搭配 `mai-circle`**：生效范围支持 `@set:` / `@tag:` 引用；追问 `shy` 保密设定时，会根据对方的关系标签和好感度适当放宽松口速度。
- **搭配 `mai-day`**：每日生成作息日程前会自动读取本插件的 `routine_note`（作息习惯）作为参考。

同系列插件：

- [麦设（麦麦人设扩展）](https://github.com/ZeyrMe/mai-profile) — 分栏/正文双模式人设与追问松口控制
- [群关系（麦麦人物标识与好感度）](https://github.com/ZeyrMe/mai-circle) — 人物标签、动态好感度与公共集合
- [麦记（麦麦日历与待办提醒）](https://github.com/ZeyrMe/mai-calendar) — 节假日调休自动同步、农历节气与待办提醒
- [更好的麦麦联网搜索](https://github.com/ZeyrMe/better-search) — 免配置开箱可用的多源联网搜索与正文抓取
- [麦麦见闻（资讯订阅与群聊总结）](https://github.com/ZeyrMe/mai-insights) — RSS 与观察群订阅、空闲分享与客观总结
- [麦的一天（麦麦生活日程）](https://github.com/ZeyrMe/mai-day) — 日常作息模板、夜间安静与睡醒消息回顾
