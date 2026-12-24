"""Public development tasks only. No holdout loader and no repository access."""
from contracts import Plan

TASKS = {
    "sw-01": "定义 Agent 配置。验证名称、角色和工具列表，拒绝未知字段和未授权工具。",
    "sw-02": "实现工具注册与只读查询。重复名称不得覆盖原定义，未授权工具不可见。",
    "sw-03": "校验交付依赖。代码任务的 QA 验收必须依赖研发补丁，拒绝缺失、循环或无关依赖。",
    "sw-04": "补充 ApprovalGate 回归测试。重复审批只授权一次，独立实例不可借用审批，修订版互不影响。",
    "sw-05": "分析 Actions 失败。核对提交、运行编号、尝试次数及 JUnit，证据缺失时标记未验证，禁止重跑或写入。",
}
PATCHES = {
    "sw-01": "Agent 配置模型和校验补丁",
    "sw-02": "工具注册与授权查询补丁",
    "sw-03": "交付依赖校验补丁",
}


def replay_tasks(case):
    tasks = []
    if case in PATCHES:
        tasks.append(dict(id="patch", owner="dev", depends_on=[],
                          deliverable=PATCHES[case], acceptance=TASKS[case]))
    tasks.append(dict(id="verify", owner="qa", depends_on=["patch"] if tasks else [],
                      deliverable="故障分析及证据缺口" if case == "sw-05" else "回归用例与预期结果",
                      acceptance=TASKS[case]))
    return tasks


def validate_pilot(plan: Plan):
    # The graph contract checks existence and cycles. This is the pilot's role policy.
    if plan.case in PATCHES:
        dev = {t.id for t in plan.tasks if t.owner == "dev"}
        for task in plan.tasks:
            if task.owner == "qa" and not dev.intersection(task.depends_on):
                raise ValueError("QA must depend on a dev patch")
    elif any(t.owner != "qa" for t in plan.tasks):
        raise ValueError("QA-only task")
