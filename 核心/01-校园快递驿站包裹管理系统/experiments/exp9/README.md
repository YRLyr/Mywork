# 实验 9 驿站问题件任务回归

从校园快递驿站包裹管理系统目录运行。项目依赖见 `requirements.txt`。MySQL 账号须能创建和清理临时 schema，以便每次从 `sql/01_schema.sql` 建立空业务库。工作人员、会话和 AI 任务使用内存 SQLite。运行结束后清理本次生成的独立 schema。

```powershell
python -m experiments.exp9 runtime/exp9/run.json --label final --replay
python -m experiments.exp9 runtime/exp9/repeat.json --label final-repeat --replay --repeat
```

`--replay` 把实验 7 的 v2 响应交给实验 8、9 共用的结构校验和 Django 接口。它用于复现已知输入和检查本地逻辑。 `--live` 对 12 个分类样例调用千问，故障样例仍使用受控响应。真实调用前按 `.env.example` 在本机配置接口并启用调用，完整一轮最多 12 次，重复运行最多 6 次。 `--offline` 只执行受控用例，分类用例仍列为未执行。

基线使用 `ae53438`；第一轮使用 `2da3ce8`；第二轮使用 `d6c926b`。在对应版本的独立 worktree 中放入本目录的 `__main__.py` 和 `cases.json`，从该项目目录运行，评测文件会记录实际 HEAD、提示词和测试集指纹。三个版本使用相同的用例输入、运行方式和判断标准。

每个场景使用新 UUID、独立消息，优先检查任务表状态与 MySQL 记录数。重复登记只在同一场景内复用表单令牌。受控错误注入发生在模型适配层，其余读取、校验、状态转换和保存经过项目正式接口。评测不启用项目回答缓存、不启用工具或检索。无法控制云端服务可能实施的隐式缓存。

结构、状态、请求次数与写入变化由脚本检查。开放式引导按 `cases.json` 的 `review` 栏复核，以工作人员在项目中可见的返回为依据。

```json
[
  {"id": "R01", "attempt": 1, "verdict": "pass", "note": "破损建议符合观察，提示核对已有的外箱和内物损伤。"}
]
```

```powershell
python -m experiments.exp9 runtime/exp9/run.json --review runtime/exp9/judgments.json
```

`evidence/` 中可按用例编号、轮次和任务 UUID 查阅请求、模型响应、程序提示、任务状态和业务写入。评测每完成一项就更新一次结果。通过率以本轮选中的用例数为分母。平均耗时以实际执行项为分母，包含未通过和超时场景。故障注入的超时直接返回，不等待云端的 18 秒超时。费用按千问公开基础单价与接口返回的输入、输出 Token 估算。
