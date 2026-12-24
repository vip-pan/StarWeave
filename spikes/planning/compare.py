"""Compare two orchestrators. Use an offline replay unless a model is injected."""
import json
from pathlib import Path
from time import perf_counter

from deepagents import create_deep_agent
from langchain.agents.middleware import wrap_model_call, wrap_tool_call
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from pydantic import PrivateAttr

from contracts import Plan, Rule, context, load_skill
from pilot import TASKS, replay_tasks, validate_pilot

CHECK_IN = {
    "dev-01": "同一活动日重复签到只增加一次奖励。",
    "dev-02": "同日满足两类奖励条件，能否叠加待产品确认。",
    "dev-03": "补签改以服务器收到时间为准，过期请求拒绝。",
    "dev-04": "扣道具失败不发奖。",
    "dev-05": "重复补发同一权益仅到账一次。",
}
RULES = {**CHECK_IN, **TASKS}
SKILLS = {name: Path(__file__).parent / "skills" / name / "SKILL.md"
          for name in ("check-in", "development")}


class Replay(BaseChatModel):
    case: str
    _calls: int = PrivateAttr(default=0)

    @property
    def _llm_type(self):
        return "offline-replay"

    def bind_tools(self, tools, **kwargs):
        names = {getattr(t, "name", "") for t in tools}
        if names != {"read_rule"}:
            raise ValueError(f"unexpected tool set {names}")
        return self

    def _generate(self, messages, **kwargs):
        self._calls += 1
        if self._calls == 1:
            msg = AIMessage(content="", tool_calls=[
                {"name": "read_rule", "args": {"case": self.case}, "id": "read-1"}
            ])
        elif self._calls == 2 and isinstance(messages[-1], ToolMessage):
            rule = messages[-1].content
            if rule != RULES[self.case]:
                raise ValueError("unexpected rule")
            if self.case in TASKS:
                tasks = replay_tasks(self.case)
            else:
                tasks = [{"id": "check", "owner": "qa", "depends_on": [],
                          "deliverable": "测试用例", "acceptance": rule}]
            plan = {"case": self.case, "tasks": tasks}
            if self.case == "dev-02":
                plan["tasks"][0]["depends_on"] = ["clarify"]
                plan["tasks"].insert(0, {
                    "id": "clarify", "owner": "product", "depends_on": [],
                    "deliverable": "叠加规则", "acceptance": "产品确认能否叠加后才能判定",
                })
            msg = AIMessage(content=json.dumps(plan, ensure_ascii=False))
        else:
            raise RuntimeError("replay exhausted")
        return ChatResult(generations=[ChatGeneration(message=msg)])


def custom(model, read):
    graph = StateGraph(MessagesState)
    bound = model.bind_tools([read])

    def ask(state):
        message = bound.invoke(state["messages"])
        if any(call["name"] != read.name for call in message.tool_calls):
            raise PermissionError("tool disabled")
        return {"messages": [message]}

    graph.add_node("model", ask)
    graph.add_node("tool", ToolNode([read]))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", lambda s: "tool" if s["messages"][-1].tool_calls else END)
    graph.add_edge("tool", "model")
    return graph.compile()


@wrap_model_call
def restrict_tools(request, handler):
    allowed = [t for t in request.tools if getattr(t, "name", None) == "read_rule"]
    return handler(request.override(tools=allowed))


@wrap_tool_call
def reject_other_tools(request, handler):
    if request.tool_call["name"] != "read_rule":
        raise PermissionError("tool disabled")
    return handler(request)


def deep(model, read):
    return create_deep_agent(model=model, tools=[read], subagents=[],
                             middleware=[restrict_tools, reject_other_tools])


def validate_result(case, messages, reads):
    if [m.type for m in messages] != ["human", "ai", "tool", "ai"] or reads != [case]:
        raise ValueError("expected one authorized read and two model responses")
    _, request, result, answer = messages
    calls = request.tool_calls
    if (len(calls) != 1 or calls[0]["name"] != "read_rule"
            or calls[0]["args"] != {"case": case} or calls[0]["id"] != result.tool_call_id
            or result.content != RULES[case] or request.invalid_tool_calls
            or answer.tool_calls or answer.invalid_tool_calls):
        raise ValueError("unmatched read receipt")
    plan = Plan.model_validate_json(answer.content)
    qa = [t for t in plan.tasks if t.owner == "qa"]
    if plan.case != case or not qa:
        raise ValueError("wrong case or missing QA")
    if case == "dev-02":
        product = {t.id for t in plan.tasks if t.owner == "product"}
        if any(not product.intersection(t.depends_on) for t in qa):
            raise ValueError("QA must depend on product clarification")
    if case in TASKS:
        validate_pilot(plan)
    return plan


def run(builder, case, *, model: BaseChatModel | None = None):
    if case not in RULES:
        raise ValueError("unknown public case")
    reads = []

    @tool
    def read_rule(case: str) -> str:
        """Read one assigned public task."""
        if reads or case != assigned:
            raise PermissionError("read outside assigned task")
        reads.append(case)
        project = "starweave" if case in TASKS else "demo"
        return context(project, Rule(project, "v1", RULES[case]), [])["rule"]

    assigned = case
    if model is None:
        model = Replay(case=case)
    skill = "development" if case in TASKS else "check-in"
    prompt = (
        load_skill(SKILLS, {skill}, skill) + "\n案例 " + case
        + "。只调用一次 read_rule，参数为当前案例号。"
        + "第二轮只输出符合以下 JSON Schema 的计划，不加代码围栏。\n"
        + json.dumps(Plan.model_json_schema(), ensure_ascii=False)
    )
    start = perf_counter()
    app = builder(model, read_rule)
    state = app.invoke({"messages": [("user", prompt)]}, {"recursion_limit": 24})
    elapsed = (perf_counter() - start) * 1000
    messages = state["messages"]
    plan = validate_result(case, messages, reads)
    trace = [m.type for m in messages]
    return plan, trace, round(elapsed, 2)


if __name__ == "__main__":
    for builder in (custom, deep):
        for case in TASKS:
            plan, trace, elapsed = run(builder, case)
            print(builder.__name__, case, trace, elapsed, "ms")
