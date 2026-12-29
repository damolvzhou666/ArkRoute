# 单局作业诊断

在仓库根目录运行。合成样例只需要 Python 3.10+ 标准库。这里的命令均为离线分析，不会连接模拟器。建议每局使用独立报告目录，同一目录再次运行会覆盖同名报告。

~~~sh
python -m recovery_lab preflight examples/diagnostic-plan.json --slots 1 --out private/demo
python -m recovery_lab diagnose examples/diagnostic-plan.json --slots 1 --log examples/diagnostic-log.txt --events examples/diagnostic-frames.ndjson --mode practice --out private/demo
~~~

用浏览器打开 private/demo/diagnose.html。样例在进度 23 时第一次扣耐久。检查第 2 步的满位等待和第 4 步的技能面板。用 `--json` 输出完整结构，省略时只打印摘要。报告文件包含原始文件名与本地证据链接，分享前请脱敏。

## 开战前

~~~sh
python -m recovery_lab preflight private/plan.json --slots 8 --board private/map.json --context private/context.json --out private/attempt1
~~~

`--slots` 是该阵容可用的部署总上限，覆盖配置值。未知时省略，程序跳过容量判断。普通部署默认占一位。用 `--board` 指定与关卡对应的单个 MAA Tile-Pos 文件。`--strict` 让高优先级风险返回退出码 2，普通模式只报告。标记为 review 的项目需要复核。按成功执行的顺序推演，不推测某人一定会被击倒。trace 中的 free 是步骤执行前的估计，conditional 表示前序存在未确认条件。

可选的 context.json 样例使用演示角色。所有时间来自已知游戏时间，不从日志秒数换算。

~~~json
{
  "stage":"demo_02", "slots":1, "max_dp":99, "max_kills":32,
  "units":{
    "先锋甲":{"slots":1,"terrain":1,"cost":10,"redeploy_s":60},
    "重装乙":{"warmup_s":22,"range_right":[[0,0],[1,0]]}
  },
  "game_seconds":{"2":35},
  "deadlines":{"4":51},
  "targets":{"2":[[2,0]]}
}
~~~

- 步骤编号从 1 开始。game_seconds 给出部署或撤退时刻，deadlines 是要赶上的技能或再部署时间。warmup_s 是已经核实的首次蓄力时长。缺值时不猜测技力、天赋加成或冷却秒数。
- slots 为 0 可标记不占位的单位。terrain 的 1、2 分别表示地面和高台。range_right 是目标技能朝右时的相对格子，横轴向右、纵轴向下。targets 指定每次部署应能覆盖的地图格。射程提示不含伤害和敌人移动模拟。
- max_kills 应填已知击杀上限。进度可能包含漏怪。镜头移动默认开启新的计数段。复杂位移、同名多召唤物、组内替换、交互点击、动态地形和超时分支需要结合实况复查。
- 执行语义参考 [MAA 战斗流程协议](https://docs.maa.plus/zh-cn/protocol/copilot-schema.html)。本工具独立检查作业，不执行也不改写动作。

## 战后输入

每次传入同一局的作业、MaaPilot Copilot 日志和一组画面记录。日志格式见 [合成示例](examples/diagnostic-log.txt)。演习填写 `--mode practice`，正式填写 `--mode live`。未提供模式时保留未知。

### 已有逐帧记录

~~~sh
python -m recovery_lab diagnose private/plan.json --log private/copilot.log --events private/attempt1.jsonl --images private/frames --out private/attempt1
~~~

兼容 [replay](OFFLINE.md) 输出的 JSONL。也可自行生成[逐帧记录](examples/diagnostic-frames.ndjson)，每行一个 JSON 对象。每帧提供本地 ISO timestamp 或形如 150852_274530.jpg 的 file。可选 index 需要唯一。文件链接只接受本地图片文件名。

- status 可用 ok、overlay、no_hud、unreadable、result。普通帧可给 progress、kills、life、dp、slots。未知字段省略，勿用零代替。overlay 仅在标记 hud_visible 为 true 时读取面板数字，sp 为当前技力和上限。
- result 帧可带 result 字段，取值 failure 或 victory。未捕获有效结算则保留 unknown。不会自动认定三星或解锁。
- 默认把截图时钟与日志本地时间对齐。若截图时钟慢两秒，传 `--offset 2`。默认相邻采样间隔上限 5 秒，可用 `--gap` 修改。跨午夜按日志起点附近的日期解析。每次仅分析一局，切掉超过日志首尾一分钟的无关素材。

### 直接读取 1280×720 国服主线截图

~~~sh
python -m pip install -r recovery_lab/requirements.txt
python -m recovery_lab calibrate private/labels.json --source private/reference --out private/hud.npz
python -m recovery_lab diagnose private/plan.json --log private/copilot.log --frames private/frames --profile private/hud.npz --total 32 --slots 8 --mode live --out private/attempt1
~~~

模板只需在相同界面下校准一次。已有旧版剿灭校准时，可直接把 calibrate 的配置换成 replay 使用的配置，source 换成其原始素材目录。新建主线标注时按下列结构填写。以下只展示格式，需自行补充覆盖全部数字的样本。

~~~json
{
  "total":32,
  "samples":[["120001_000000.jpg",17,4,9],["120012_000000.jpg",32,2,13]],
  "failure":"failure.jpg",
  "victory":"victory.jpg"
}
~~~

每行依次为参考文件名、费用、剩余部署位和画面进度。费用和进度各需要覆盖数字 0 至 9，空位至少两个不同值，尽量覆盖所有常见值。使用清晰无遮挡的战斗帧。failure 可选，提供完整的“任务失败”画面。victory 可选，提供已亮星的“行动结束”画面。程序还会检查第一颗星是否点亮。不提供结算参考时对应结果保留未知。请用独立录像核验模板。

当前仅支持固定布局截图目录，不直接解码视频。主线只读数字与结算，技能面板为固定位置的两位数上限，角色名称取自日志，不识别头像。主线进度与实际击杀分开处理。剿灭请先用 replay 识别头像和候选补位，再传入 JSONL。

## 报告怎么用

优先看首次连续确认的耐久下降及相邻证据。仅有失败画面时，报告会说明没有捕捉到首次扣耐久。按时间追查释放空位、费用门槛、蓄力和断线。单个画面、没有动作确认的日志以及最后结算都不能证明某个战术原因。可能的改法需另行验证。JSON 的 timeline 保留每个日志步骤的现实时间间隔，events 保留退场与耐久证据，findings 给出建议，evidence 指向筛选过的关键帧。
