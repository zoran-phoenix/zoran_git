"""Official StateGraph agent → tools → agent loop, explicitly bounded by rounds."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class State(TypedDict):
    rounds: int
    calls: list
    stopped: bool


def build(model_node, tools_node):
    graph = StateGraph(State)
    graph.add_node("model", model_node)
    graph.add_node("tools", tools_node)
    graph.add_edge(START, "model")
    graph.add_conditional_edges(
        "model",
        lambda state: "tools" if state["calls"] and not state["stopped"] else END,
    )
    graph.add_conditional_edges(
        "tools",
        lambda state: END if state["rounds"] >= 6 or state["stopped"] else "model",
    )
    return graph.compile()
