# 用本地数据准备跨关作业

`prepare` 将关卡、干员快照和历史诊断放在同一份离线报告中。只需 Python 3.10+ 标准库。它不连接游戏，不调用大模型，不改作业，不下载或上传数据。

## 运行

在项目根目录执行。将示例路径换成自己的本地文件，输出目录必须尚未存在。

~~~powershell
python -m recovery_lab prepare private/plan.json --maa D:\game\MAA --levels private/levels --history private/diagnosis --out private/review/first
~~~

- 作业的 `stage_name` 使用 MAA 内部 ID。例如显示名称 10-16 对应 `main_10-14`。地图必须能在 `resource/Arknights-Tile-Pos` 唯一匹配。同一目录树还需要 `resource/battle_data.json`。
- 默认从 MAA 目录下的 `MaaPilot` 读取 `data/character_table.json`、`data/skill_table.json`、`data/stage_table.json` 和 `private/state/box.json`。可使用 `--pilot` 和 `--box` 单独指定。快照需要 `operators` 按干员名索引，每项包含 `id`、`elite`、`level`，可选顶层时间 `at`。
- `--levels` 可省略。使用与本地版本一致的关卡导出，例如 [ArknightsGameData](https://github.com/Kengxxiao/ArknightsGameData) 中的关卡 JSON。按地图 `levelId` 的末段小写命名，直接放在目录下，例如 `level_main_10-14.json`。不要用玩家看到的关卡号猜文件名。程序核对尺寸和每一格地形，相同地形的不同模式仍需自行核对。
- `--history` 可省略。递归查找 [diagnose 生成的单局报告](DIAGNOSTICS.md) `diagnose.json`。原始录像不参与本次计算。
- 本地数据、账号快照和含有编队信息的报告建议留在忽略目录 `private/` 内。公开分发前应自行检查来源授权和隐私信息。

## 阅读与复用

先看 `report.html` 中的关卡机制和出口前两格，再看同关历史中反复出现且当前作业也触发的检查。结构化明细位于 `report.json`。每次换作业都重新生成。

~~~powershell
python -m recovery_lab preflight private/plan.json --context private/review/first/context.json
python -m recovery_lab tactics private/plan.json --strategy private/review/first/strategy.json
~~~

`prepare` 内部执行预检时已传入地图。单独调用 `preflight` 如需相同的地形校验，还要传入 `--board` 指向同一地图。没有可信出口路径时不输出 `strategy.json`。

`strategy.json` 提供路线、地形、基础阻挡与普通射程。默认没有战术目标、预警区和授权补位人选，也没有猜测技能用途。按 [战术与实时决策](TACTICS.md) 在独立副本中配置 `objectives`、`zones`、`backup`、技能类型和观测点。飞行路线由 `air_routes` 标记，即使逐帧数据漏填飞行属性也不推荐地面阻挡。对空能力仍需明确配置。不要将推测路线直接用于无人值守操作。

## 如何判断依据是否够用

| 报告部分 | 可直接核实的依据 | 需要复核的部分 |
| --- | --- | --- |
| 关卡与波次 | 关卡说明、预置装置、初始卡数、波次、片段、敌人 ID 与途经点 | 波次阻塞、分支、变体和动态机关可能改变实际时序 |
| 接防位置 | 出口、可部署格、作业中出现过的接防动作 | 格间按地面最短路或飞行直线估算。不同等长路线、位移及技能可能改变结果 |
| 干员 | 快照等级、精英阶段、技能解锁门槛、基础属性 | 技能等级、模组、潜能、信赖和战斗增益不计。手动技能就绪即开需按用途复核 |
| 历史风险 | 同场信号只计一次，演习与正式分开，胜败同时列出 | 有信号不能证明失败原因。两个不同关卡的同模式失败均有该信号才标记跨关 |

`atlas.route_details` 保存转换到左上原点的关卡途经点，`atlas.routes` 保存供战术模块读取的估计格序列。传送、折返和断点只保留最后连续段。接防热度按经过该格的主波次非条件地面出敌配置数量统计，不是同时在场数。路线配置缺失时使用入口到最近可达出口的地形推测，明确标为 `terrain_only`，不生成假想波次、热度或出口接防结论。

快照里的原干员满足技能条件时保留。缺人或技能尚未解锁时，最多列出三名同职业、同分支、同部署类型的已培养人选。没有验证技能等价性，尤其注意隐匿、位移、回费和特殊阻挡。分组和特殊装置单独标记，未核实的占位仍采用预检默认假设。

历史以关卡与首条时间线时间去重，排除采集故障、结算或模式不明、缺损和相互冲突的记录。只在本关出现过失败信号或已经达到跨关条件、且当次预检也发现同类风险时列出复核步骤。该过程为本地规则统计，不训练模型，也不会自动修改下一次作业。
