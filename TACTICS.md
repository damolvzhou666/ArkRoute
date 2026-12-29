# 战术优化与实时决策

这两个模块共用一份[路线与干员策略](examples/strategy.json)。命令行只观察并输出建议，未连接设备。下面的合成演示只需要 Python 3.10+。

~~~sh
python -m recovery_lab tactics examples/diagnostic-plan.json --strategy examples/strategy.json
python -m recovery_lab direct --strategy examples/strategy.json --events examples/strategy-stream.ndjson --warnings
~~~

预期先看到术师丁开技能，再看到先锋甲在 [1,0] 接防。术师在没有敌人和下一波会错过技能的阶段都保留技能。重装乙处于冷却，另一格有炮击预警。第一帧紧急信号只写入标准错误流。标准输出和可选 --out 文件逐行记录确认后的建议。

## P2　结合上一局复盘

~~~sh
python -m recovery_lab tactics private/plan.json --strategy private/strategy.json --board private/map.json --battle-data private/battle_data.json --diagnosis private/run/diagnose.json --decisions private/run/direct.ndjson --out private/run/tactics.json
~~~

- --board 传单个 MAA Tile-Pos 文件，核对关卡和地形。--battle-data 传本地 MAA battle_data.json，按单位姓名和 phase 读取基础射程。phase 从 0 起。用 range_right 显式覆盖技能、模组或形态带来的变化。
- --diagnosis 读取 [P1 报告](DIAGNOSTICS.md)。--decisions 可选，需使用同局原始截图目录回放生成的记录，日志与截图应同一时钟。以文件名计算建议与首次确认扣耐久间的现实时间差。时间差不包含动作耗时。运行中的单调时间流不用于跨局对比。每局保留独立输入与输出。
- routes 每条路径按敌人前进方向排列，末格为出口。暂不接受同一路线重复坐标。只填离散路标时，步数按路标数计算。spots 仅列允许的候选位置，terrain 为 1 地面、2 高台、3 两者均可。可用 faces 限定朝向、allow 限定姓名。
- objectives 中 block 比较接防，damage 比较配置射程覆盖的路径格数。zones 是已核实的危险区。只在当前假设下比较，炮击改锁、特殊地块与实际占格仍要复核。角色的部署候选互相独立。调整建议不会修改原作业。

## P3　两种输入

### 逐帧数据流

传 --events - 可从标准输入持续读取 UTF-8 JSON，每行一帧，输出即时刷新。也可回放[合成示例](examples/strategy-stream.ndjson)。

- 必填 stage、递增秒数 t、status、life、dp、slots、progress，以及 active、cards、enemies、vacant、zones。正常状态为 ok，result 或耐久归零终止本局。未知字段不要冒充空数组。暂停、遮挡、倒序、长间隔和不完整画面都会切断连续确认。
- active 按姓名给出 cell、face、ready。可选 block 为实际当前阻挡，disabled、casting、under_attack、hp_ratio、holding、next_wave_in_s、reserve、activated 和 ammo 用于相应技能。cards 提供 state、price、score、可选 slot。仅使用连续可见且 score 至少 0.88 的 ready 卡片。vacant 为已确认空位，zones 为已激活危险区名称。若有 lock_block，暂不下阻挡数达到该值的干员，避免改变锁定。
- enemies 每项提供 route 和 cell。可选 count、weight、air、unblockable、confidence。weight 为单个敌人要求的阻挡数。按最前目标位置筛去已走过的格子，按入口压力、可用阻挡、火力覆盖和费用排序。只考虑标为 backup 的干员。平时保留 reserve_dp，距出口不超过 critical_steps 时允许动用。每次最多一条建议。
- skill.kind 支持 burst、ammo、defense、dp、warmup。burst 要求敌人在射程内，满足 min_targets 或已逼近出口。若下一波在持续时间 duration_s 之后、再次就绪 cycle_s 之前到达，则保留爆发，紧急威胁可覆盖该限制。ammo 要求有目标和可用弹药，defense 检查受击与血线，或已声明能抵御的危险区。dp 检查费用及开技停挡，warmup 只在尚未暖机时触发。每局需按实装技能配置。

### 国服 1280×720 截图

先按 [P1 说明](DIAGNOSTICS.md) 校准数字模板。每局准备一个目录，文件名按 HHMMSS_微秒.jpg 编排。省略 --follow 时从头回放。启用后忽略已有文件，只读启动后新增的最新截图，默认 30 秒没有新文件即退出。截图由现有采集器提供。

~~~sh
python -m recovery_lab direct --strategy private/strategy.json --profile private/hud.npz --frames private/frames --follow --warnings --out private/run/direct.ndjson
~~~

策略还需填写 total 和 sensors。下列坐标仅说明格式。参考图按策略文件的相对路径查找，使用与当局不同的校准素材。

~~~json
{
  "total":32,
  "sensors":{
    "cards":[{"name":"先锋甲","image":"card.jpg","slot":3}],
    "empty":[{"cell":[1,0],"rect":[666,455,38,18],"image":"empty.jpg","max_error":8}],
    "operators":[{"name":"术师丁","cell":[2,1],"face":"Up","image":"caster.jpg","rect":[412,354,26,28],"ready":{"rect":[410,308,34,30],"color":"yellow","fraction":0.18}}],
    "threat":[{"route":"下路","cell":[2,0],"rect":[720,400,50,52],"color":"red","fraction":0.12}],
    "danger":[{"zone":"炮击","rect":[0,0,80,90],"color":"warning","fraction":0.01}]
  }
}
~~~

rect 为像素 x、y、宽、高，slot 从最右卡片开始按 0 计数。可提供 cooling 为 true 的冷却卡样本，配合 vacated_by 数组中的 name 与 cell 推断原格可能已空。该推断无法排除新干员已补位。颜色区域只能提示威胁，多个区域可能重复命中同一敌人，特效也可能误报。新地图需重新配置。截图通道全部输出 shadow，不能直接交给设备执行器。

## 接入已有控制器

Python 接口位于 [director.py](recovery_lab/director.py)。Director.step 每次接受一帧，返回一条建议或 None。warning 只有首帧提示，没有 action。相同动作经过两次连续观察才输出。再次释放前要求连续两帧看到技能未就绪或退场。部署确认也要重新观察。

SingleWriter(field, send) 提供已有控制器的串行提交接口。send 是宿主提供的回调，接收带 id 的意图。只有宿主真实持有独占设备控制权、确认当前战斗和观测有效后才能传入 exclusive=True、source 为 controller、verified 为 true。禁止仅修改截图字段来伪造确认。使用同一单调时钟调用 observe(frame, now, exclusive=True)。默认拒绝超过 0.75 秒的观测。宿主复核站位和结果后调用 confirm(id, success, now)。等待确认时不再发送，超时、失败、控制权丢失或回调异常会停止本局。不得与其他正在执行作业的控制器同时写入。

本版不包含 MaaPilot 实机点击适配器。接口测试使用模拟回调。场上阻挡、敌人类型和技能就绪需要宿主可靠确认。完成演习验证前，接防时间只能表示可检查的机会，不能当作通关保证。
