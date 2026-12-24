"""P0 experiment: one immutable test request per operation ID."""
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt


class State(TypedDict, total=False):
    operation: str
    status: str


def build_graph(db, saver, submit: Callable[[str], None]):
    # A committed claim survives a lost response, even before the next checkpoint.
    if not db.autocommit:
        raise ValueError("Claims must be committed before submission")

    def review(state: State):
        accepted = interrupt({"operation": state["operation"], "action": "submit_test"})
        return {"status": "approved" if accepted is True else "denied"}

    def deliver(state: State):
        key = state["operation"]
        claimed = db.execute(
            "INSERT INTO claims VALUES (%s) ON CONFLICT DO NOTHING RETURNING operation",
            (key,),
        ).fetchone()
        if claimed:
            submit(key)

        # No second write if the remote outcome cannot be determined.
        receipt = db.execute(
            "SELECT operation FROM fake_receipts WHERE operation = %s", (key,)
        ).fetchone()
        return {"status": "confirmed" if receipt else "manual_review"}

    graph = StateGraph(State)
    graph.add_node("review", review)
    graph.add_node("deliver", deliver)
    graph.add_edge(START, "review")
    graph.add_conditional_edges(
        "review", lambda s: "deliver" if s["status"] == "approved" else END
    )
    graph.add_edge("deliver", END)
    return graph.compile(checkpointer=saver)
