
from service.agent_node import  AgentState,supervisor_node , mcp_executor_node , final_node
from langgraph.graph import StateGraph, END

graph = StateGraph(AgentState)

graph.add_node("supervisor", supervisor_node)
graph.add_node("mcp_executor", mcp_executor_node)
graph.add_node("final", final_node)

graph.set_entry_point("supervisor")
graph.add_edge("supervisor", "mcp_executor")
graph.add_edge("mcp_executor", "final")
graph.add_edge("final", END)

app = graph.compile()