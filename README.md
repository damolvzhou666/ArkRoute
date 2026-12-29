# ArkRoute

**明日方舟作业检查、战术复盘与实时决策工具** · `v0.2.6-dev`

ArkRoute helps review MAA Copilot plans and simulate recovery decisions from recorded battles. The demo runs offline with Python 3.10+.

当干员已经可以重新部署，作业却还在等 90 费时，防线是否有机会提前恢复？ArkRoute 会指出可能阻塞部署的动作，并按预设规则检查录像里出现过的补位机会。所有建议都需要结合实际地形和敌人复核。

已有 MaaPilot 和 MAA 数据时，可用 [prepare 战前报告](PREPARE.md) 一次核对地图、出敌路线、干员技能与历史风险。支持仅有地形的情况，报告会标出推测内容。

## 一分钟试跑

解压源码，在项目根目录运行以下命令。演示只用 Python 标准库，无需账号、模拟器、独立显卡或大模型密钥。

~~~sh
python -m recovery_lab demo
python -m recovery_lab lint examples/plan.json
python -m unittest -v
~~~

演示将六帧合成战况交给实际的补位规则引擎。两名干员先后结束冷却，部署费分别是 24 和 27。程序要求连续两帧都确认卡片可用。

| 右侧进度 | 候选组合 | 68 费预算下的余费 |
| --- | --- | --- |
| 178–180 | 等待确认 | 68 |
| 181–182 | 重装乙 | 44 |
| 183 | 重装乙、医疗丙 | 17 |

每行独立模拟，不能逐行累计执行。静态检查示例会提示 90 费门槛可能延迟部署，以及进入挂机前没有同名干员再部署。

## 可以做什么

- **战术优化**　`python -m recovery_lab tactics examples/diagnostic-plan.json --strategy examples/strategy.json` 比较路线、接防、技能和危险区。可关联单局诊断与建议时间。
- **实时决策**　`python -m recovery_lab direct --events examples/strategy-stream.ndjson --strategy examples/strategy.json --warnings` 验证蓄力、放技能与绕过冷却中的首选。支持标准输入、实时截图目录和单控制器回调。见[战术与实时决策](TACTICS.md)。
- **战前诊断**　`python -m recovery_lab preflight examples/diagnostic-plan.json --slots 1` 按执行顺序核对部署位、资源释放、击杀门槛和技能等待。
- **战后归因**　`python -m recovery_lab diagnose examples/diagnostic-plan.json --slots 1 --log examples/diagnostic-log.txt --events examples/diagnostic-frames.ndjson --out private/demo` 生成带证据的 HTML 与 JSON 报告。见[实战使用和校准](DIAGNOSTICS.md)。
- **检查已有作业**　用 `python -m recovery_lab lint 文件.json` 检查同格冲突、费用或技能等待、重复部署及挂机后不可达动作。提示只说明值得复查。
- **分析本地截图序列**　用 NumPy 和 Pillow 识别费用、部署位、击杀、进度、耐久和卡片状态。按关卡配置生成 HTML 报告。见[录像校准说明](OFFLINE.md)。
- **记录推图进度**　用 `python arkroute.py find --file sample.json` 演示作业筛选，运行 `python arkroute.py status` 查看进度。只有不传 `--file` 的 `find` 会调用另行安装的 MaaPilot 查询作业。样例编号为虚构数据，勿执行预览里的战斗命令。

## 当前限制

本版不会连接模拟器、执行部署或自动修改作业。`replay` 面向国服 1280×720 剿灭，`diagnose` 可读其逐帧记录，也可直接分析同分辨率的主线截图序列。换界面后需要重新校准。仓库不含游戏截图、地图、真实账号或现成数字模板。归因是供复核的候选解释，具体伤害来源和改稿后的胜负需另行验证。

## 参与开发

修改作业检查、录像识别或补位规则前，请阅读[开发准则与 10-16 回归用例](DEVELOPMENT.md)。其中列出了诊断所需证据、误报反例和验收方法。

从 [demo.py](recovery_lab/demo.py) 和 [测试用例](test_recovery_lab.py) 入手。欢迎提供可复现的误报、合成战况和规则改进。提交前请移除账号标识、登录信息、原始截图和私人路径。请仅使用有权处理或分享的素材。

项目为独立社区工具，与游戏官方无隶属关系。接口设计参考 [MAA 战斗协议](https://docs.maa.plus/zh-cn/protocol/copilot-schema.html) 和 [MaaPilot](https://github.com/mansicer/MaaPilot)。另参考了 [MAA Copilot Skill](https://github.com/PFMartist/maa-copilot-skill)、[Arknights MCP](https://github.com/Yum0Rin/arknights-mcp) 和 [Agent Bridge](https://github.com/mc-dl/arknights-agent-bridge) 的公开设计思路。

## 许可

ArkRoute 源码采用 [GNU AGPL v3.0 only](LICENSE)。第三方项目、游戏名称和素材的权利归各自权利人所有。
