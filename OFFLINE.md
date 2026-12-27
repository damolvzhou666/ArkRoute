# 离线回放与校准

首次使用请先跑 `python -m recovery_lab demo`。下面的可选流程需要自行准备截图、对应作业和 MAA 地图，适用于熟悉作业坐标的开发者。

## 输入

在自己的 Python 3.10+ 虚拟环境中安装视觉依赖。

~~~sh
python -m pip install -r recovery_lab/requirements.txt
~~~

建议使用以下结构，避免私人素材进入版本管理。

~~~text
private/
  config.json
  source/
    sample.json
    runsample1/
      0000.jpg
      0001.jpg
      ...
  maps/
    demo_01-example.json
~~~

1. 每个录像目录只包含同一局的国服 1280×720 JPG 截图。文件名按字典序排列，序号从零开始。录像名用英文字母、数字、下划线或短横线，例中的 sample 对应 runsample1 及 source/sample.json。
2. 复制 [配置模板](examples/config.json) 到 private/config.json，替换所有样例值。source/sample.json 使用该局真实 MAA 作业，根目录的 sample.json 仅供作业筛选演示。地图来自本地 MAA 的 Arknights-Tile-Pos 资源，文件名采用关卡 ID 加横线和后缀，stageId 须与作业 stage_name 及配置 id 一致。
3. numbers 每一行依次为帧号、费用、空位和右侧进度。尽量让三个数字字段分别覆盖 0 至 9。portraits 从最右边的卡片向左列出姓名，允许用 null 跳过。选择稳定且没有弹窗遮挡的帧，最多十个标准间距卡位。
4. rules 中的 loss 是发生退场的角色，use 是补位人选。priority 越大越优先。terrain 的 1 和 2 分别为地面和高台。可用 cell 和 face 指定备选位置和朝向，省略时使用作业原位。每个候选都须存在于作业。此版模拟仅支持每名干员一个计划位置，静态检查可处理重复部署。
5. 只读取可信的本地配置。模板中的数字和帧号是格式示例，不能直接套到其他录像。

## 运行与核验

~~~sh
python -m recovery_lab replay --source private/source --maps private/maps --config private/config.json --out private/results
~~~

打开 private/results/report.html 查看结果。HTML 会引用本地原图，移动文件夹后链接可能失效。summary.json 包含退场事件、风险提示和建议窗口，每关的 JSONL 文件保留逐帧观察。

可选的 `--audit private/audit.json` 使用未参与校准的标注帧。例如下面一行依次代表帧号、费用、空位、右侧进度、实际击杀、耐久和卡片标注。

~~~json
{"sample":[[42,68,2,183,182,9,{"重装乙":24,"医疗丙":"cooling"}]]}
~~~

卡片数字代表部署费，cooling 表示正在冷却，dim 表示卡片变暗或价格无法确认。核验失败会返回非零退出码并保留报告。右侧进度可包含漏掉的敌人，不能与击杀数混用。

## 如何解读建议

冷却连续两帧出现才记为退场证据。有同名撤退动作的角色会被保守排除。补位需要连续两帧读到一致的价格和可用卡片，还会核对费用、空位、静态地形及计划中的占格冲突。遮挡会切断建议窗口。退出冷却不代表原格安全，建议也不等于真实通关结果。
