# """
# service/agent_node.py - FIXED VERSION

# Architecture:
# Supervisor -> MCP Executor -> Final

# FIXES:
# 1. RAG receives cleaned query (no temporal words)
# 2. RAG context properly passed to Final agent
# 3. All agent outputs accumulated in state["context"]
# """

# import os
# import re
# import json
# import logging
# from typing import TypedDict, List, Dict, Any, Optional

# import dotenv
# import requests
# from ddgs import DDGS
# from langchain_core.messages import SystemMessage, HumanMessage

# from service.llm_model import llm
# from service.rag_profile_service import rag_profile_service


# dotenv.load_dotenv()

# logger = logging.getLogger(__name__)

# RAG_API_URL = os.getenv("RAG_API_URL")
# GROQ_API_KEY = os.getenv("GROQ_API_KEY")


# # ======================================================
# # STATE
# # ======================================================

# class AgentState(TypedDict, total=False):
#     input: str
#     history: List[dict]

#     next: Optional[str]

#     possible_agents: List[str]
#     plan: List[Dict[str, Any]]

#     context: List[str]
#     output: str

#     agent_results: Dict[str, Dict[str, Any]]
#     useful_outputs: Dict[str, Any]

#     supervisor_reason: str
#     planner_reason: str

#     replanning_count: int


# # ======================================================
# # HELPERS
# # ======================================================

# def is_llm_available() -> bool:
#     return bool(GROQ_API_KEY)


# def clean_text(text: str) -> str:
#     if not text:
#         return ""

#     text = str(text).strip()
#     text = text.replace("\\n", "\n").replace("\\t", " ")
#     text = text.replace('\\"', '"')
#     text = re.sub(r"\n{3,}", "\n\n", text)
#     text = re.sub(r"[ \t]+", " ", text)

#     return text.strip().strip('"').strip()




# def safe_json_parse(text: str, default: Any) -> Any:
#     if not text:
#         return default

#     try:
#         cleaned = text.strip()
#         cleaned = re.sub(r"^```json", "", cleaned, flags=re.I).strip()
#         cleaned = re.sub(r"^```", "", cleaned).strip()
#         cleaned = re.sub(r"```$", "", cleaned).strip()
#         return json.loads(cleaned)
#     except Exception:
#         try:
#             match = re.search(r"\{.*\}", text, flags=re.S)
#             if match:
#                 return json.loads(match.group(0))
#         except Exception:
#             return default

#     return default


# def has_useful_context(context: Any) -> bool:
#     return isinstance(context, list) and any(str(x).strip() for x in context)


# def has_useful_output(output: Any) -> bool:
#     if not output:
#         return False

#     text = clean_text(str(output)).lower()

#     weak_markers = [
#         "information not found",
#         "no search results found",
#         "failed",
#         "error",
#         "timeout",
#         "not configured",
#         "unavailable",
#         "empty",
#     ]

#     return not any(marker in text for marker in weak_markers)


# def is_weak_result(result: Dict[str, Any]) -> bool:
#     return not has_useful_context(result.get("context")) and not has_useful_output(result.get("output"))


# def format_chat_history(history: List[dict]) -> str:
#     """
#     Format chat history into readable text for LLM context.
    
#     FIX: Instead of passing raw JSON, format as a readable conversation
#     so the LLM understands the context better.
#     """
#     if not history:
#         return "No previous messages."

#     formatted = []
#     for msg in history[-5:]:
#         user_msg = msg.get("user") or msg.get("user_query", "")
#         ai_msg = msg.get("assistant") or msg.get("ai_response", "")

#         if user_msg:
#             formatted.append(f"User: {clean_text(user_msg)}")
#         if ai_msg:
#             formatted.append(f"Assistant: {clean_text(ai_msg)}")

#     return "\n".join(formatted) if formatted else "No previous messages."


# def extract_previous_topic(history: List[dict]) -> str:
#     """
#     Extract a compact topic from recent chat history for follow-up questions.
#     Prefer the last user query, because it usually names the subject.
#     """
#     if not history:
#         return ""

#     for msg in reversed(history[-5:]):
#         user_msg = clean_text(msg.get("user") or msg.get("user_query", ""))
#         if user_msg:
#             return user_msg[:180]

#         ai_msg = clean_text(msg.get("assistant") or msg.get("ai_response", ""))
#         if ai_msg:
#             return ai_msg[:180]

#     return ""


# def is_followup_question(query: str, min_length: int = 10) -> bool:
#     """
#     Detect short, context-dependent follow-up questions.
#     """
#     q = clean_text(query).lower()
#     if not q:
#         return False

#     word_count = len(q.split())
#     followup_markers = [
#         "how many", "how much", "who", "what about", "why", "when",
#         "where", "reason", "cause", "died", "die", "death", "deaths",
#         "tell me more", "more details", "and", "also", "that", "it",
#         "this", "they", "them", "he", "she",
#     ]

#     return word_count <= min_length and any(marker in q for marker in followup_markers)


# def expand_followup_query(query: str, history: List[dict]) -> str:
#     """
#     Make context-dependent follow-ups explicit before routing/searching.
#     Example: "how many people die" -> "For <previous topic>, how many people die?"
#     """
#     if not is_followup_question(query) or not history:
#         return query

#     topic = extract_previous_topic(history)
#     if not topic:
#         return query

#     return f"In the context of this previous topic: {topic}\nFollow-up question: {query}"


# def keyword_supervisor_fallback(query: str) -> List[str]:
#     q = query.lower()
#     agents = []

#     rag_words = [
#         "document", "pdf", "file", "uploaded", "policy", "report",
#         "contract", "invoice", "paper", "from document", "in uploaded",
#     ]

#     research_words = [
#         "latest", "today", "current", "news", "weather", "price",
#         "market", "trend", "recent", "real-time", "now", "update",
#         "crash", "accident", "dead", "died", "death", "deaths",
#         "casualties", "killed", "fatalities",
#     ]

#     code_words = [
#         "code", "bug", "error", "debug", "api", "function",
#         "python", "fastapi", "langchain", "langgraph",
#         "traceback", "exception", "implement", "fix", "class",
#         "import", "full code",
#     ]

#     if any(w in q for w in rag_words):
#         agents.append("rag")

#     if any(w in q for w in research_words):
#         agents.append("researcher")

#     if any(w in q for w in code_words):
#         agents.append("coder")

#     if not agents:
#         agents.append("final")

#     if "final" not in agents:
#         agents.append("final")

#     return agents[:3]


# # ======================================================
# # RAG QUERY CLEANING - FIX #1
# # ======================================================

# def extract_rag_keywords(query: str) -> str:
#     """
#     Extract RAG-focused keywords from full query.
#     Remove temporal/comparative words that confuse RAG search.
    
#     FIX: This prevents RAG from searching for "2026" instead of "Rule 30"
    
#     Example:
#     Input: "Explain Rule 30 from my document and compare with modern courts and 2026"
#     Output: "Rule 30 litigation capacity"
#     """
#     # Words that confuse RAG search
#     temporal_words = [
#         "2026", "2025", "2024", "modern", "current", "latest", "today",
#         "recently", "trends", "now", "how", "compare", "compared",
#         "versus", "vs", "difference", "different", "and compare"
#     ]
    
#     # Remove temporal keywords
#     cleaned = query
#     for word in temporal_words:
#         cleaned = re.sub(r"\b" + word + r"\b", " ", cleaned, flags=re.IGNORECASE)
    
#     # Remove extra whitespace
#     cleaned = re.sub(r"\s+", " ", cleaned).strip()
    
#     # Extract Rule numbers and document keywords
#     rule_matches = re.findall(r"Rule\s+\d+", cleaned, flags=re.IGNORECASE)
    
#     # Extract document references
#     doc_matches = re.findall(r"(document|pdf|file|uploaded|contract|policy)", cleaned, flags=re.IGNORECASE)
    
#     if rule_matches:
#         # Build final search query with rules first
#         final_query = " ".join(rule_matches)
#         if cleaned:
#             final_query = final_query + " " + cleaned
#         return final_query
    
#     return cleaned


# # ======================================================
# # AGENTS
# # ======================================================

# def rag_agent(state: AgentState) -> Dict[str, Any]:
#     """
#     RAG Agent - retrieves from uploaded documents
    
#     FIX: Uses planner_input which is now cleaned by extract_rag_keywords()
#     """
#     # FIX: Get planner_input instead of raw input
#     query = state.get("planner_input") or state.get("input", "")

#     if not RAG_API_URL:
#         return {
#             "agent": "rag",
#             "status": "failed",
#             "context": [],
#             "output": "RAG API is not configured.",
#         }

#     try:
#         logger.info(f"RAG Agent receiving query: '{query}'")
        
#         response = requests.post(
#             RAG_API_URL,
#             params={
#                 "query_text": query,
#                 "top_k": 5,
#             },
#             timeout=30,
#         )

#         response.raise_for_status()
#         data = response.json()

#         results = data.get("results", [])
#         has_context = data.get("has_context", bool(results))

#         if not results or has_context is False:
#             logger.warning(f"RAG returned no results for: '{query}'")
#             return {
#                 "agent": "rag",
#                 "status": "empty",
#                 "context": [],
#                 "output": "Information not found in uploaded documents.",
#             }

#         chunks = []

#         for item in results:
#             chunk = (
#                 item.get("text")
#                 or item.get("chunk")
#                 or item.get("content")
#                 or item.get("chunk_text")
#                 or item.get("page_content")
#                 or str(item)
#             )
#             chunks.append(chunk)

#         logger.info(f"RAG Agent found {len(chunks)} chunks for query: '{query}'")

#         return {
#             "agent": "rag",
#             "status": "success",
#             "context": chunks,
#             "output": "",
#         }

#     except Exception as e:
#         logger.error(f"RAG agent error: {e}")
#         return {
#             "agent": "rag",
#             "status": "failed",
#             "context": [],
#             "output": f"RAG error: {str(e)}",
#         }


# def researcher_agent(state: AgentState) -> Dict[str, Any]:
#     """Web search agent for latest information"""
#     query = state.get("planner_input") or state.get("input", "")

#     try:
#         logger.info(f"Researcher Agent receiving query: '{query}'")
        
#         results = []

#         with DDGS() as ddgs:
#             for r in ddgs.text(query, max_results=5):
#                 title = r.get("title", "")
#                 body = r.get("body", "")
#                 href = r.get("href", "")

#                 if body:
#                     results.append(
#                         f"Title: {title}\nSummary: {body}\nURL: {href}"
#                     )

#         if not results:
#             logger.warning(f"Researcher found no results for: '{query}'")
#             return {
#                 "agent": "researcher",
#                 "status": "empty",
#                 "context": [],
#                 "output": "No search results found.",
#             }

#         logger.info(f"Researcher found {len(results)} results for query: '{query}'")

#         return {
#             "agent": "researcher",
#             "status": "success",
#             "context": results,
#             "output": "",
#         }

#     except Exception as e:
#         logger.error(f"Researcher error: {e}")
#         return {
#             "agent": "researcher",
#             "status": "failed",
#             "context": [],
#             "output": f"Research failed: {str(e)}",
#         }


# def coder_agent(state: AgentState) -> Dict[str, Any]:
#     """Code generation agent"""
#     query = state.get("planner_input") or state.get("input", "")
#     useful_context = state.get("context", [])

#     if not is_llm_available():
#         return {
#             "agent": "coder",
#             "status": "failed",
#             "context": [],
#             "output": "LLM is not configured. Add GROQ_API_KEY.",
#         }

#     try:
#         response = llm.invoke([
#             SystemMessage(content="""
# You are the Coder Agent.

# You can use full coding ability, but only use context that is useful.
# Do not blindly use irrelevant researcher output or document noise.
# Give clean, runnable code when user asks for code.
# """),
#             HumanMessage(content=f"""
# User query:
# {query}

# Useful context:
# {json.dumps(useful_context[:5], indent=2)}
# """)
#         ])

#         return {
#             "agent": "coder",
#             "status": "success",
#             "context": [],
#             "output": response.content,
#         }

#     except Exception as e:
#         logger.error(f"Coder error: {e}")
#         return {
#             "agent": "coder",
#             "status": "failed",
#             "context": [],
#             "output": f"Coder failed: {str(e)}",
#         }


# AGENT_REGISTRY = {
#     "rag": rag_agent,
#     "researcher": researcher_agent,
#     "coder": coder_agent,
# }


# # ======================================================
# # SUPERVISOR NODE
# # ======================================================

# def supervisor_node(state: AgentState) -> Dict[str, Any]:
#     """
#     Supervisor selects possible agents.
    
#     FIX: Now considers chat history to understand conversation context.
#     """

#     query = state["input"]
#     history = state.get("history", [])
#     history_text = format_chat_history(history)
#     effective_query = expand_followup_query(query, history)

#     try:
#         rag_matches = False
#         rag_score = 0.0
#         profile_summary = "No RAG profile available."

#         try:
#             rag_matches, rag_score = rag_profile_service.matches_profile(query)
#             profile_summary = rag_profile_service.get_profile_summary()
#         except Exception as e:
#             logger.error(f"Error matching profile: {e}")
#             rag_matches = False
#             rag_score = 0.0
#             profile_summary = "No RAG profile available."

#         if not is_llm_available():
#             return {
#                 "next": "mcp_executor",
#                 "possible_agents": keyword_supervisor_fallback(effective_query),
#                 "supervisor_reason": "Keyword fallback used.",
#             }

#         prompt = f"""
# You are the Supervisor.

# Your job:
# Select possible agents based on user query AND conversation context.

# IMPORTANT: Use chat history to understand what the user is asking about.
# If the current question relates to previous messages, consider that context.

# Available agents:
# 1. rag - uploaded documents
# 2. researcher - latest/current/web information
# 3. coder - code/debug/API
# 4. final - final answer/fallback

# RAG profile:
# {profile_summary}

# RAG profile match:
# {rag_matches}
# RAG score:
# {rag_score}

# Chat history (conversation context):
# {history_text}

# Current user query:
# {query}

# Interpreted query with conversation context:
# {effective_query}

# Rules:
# - Select only necessary possible agents.
# - Maximum 3 agents.
# - Always include final.
# - Use history to understand what the user is really asking about.
# - If current query relates to previous context, select agents that help answer in that context.
# - If document profile matches, include rag.
# - If latest/current/web needed, include researcher.
# - If code/debug/API needed, include coder.

# IMPORTANT: Return ONLY valid JSON with NO markdown code blocks, NO explanations, NO extra text.

# JSON format:
# {{
#   "possible_agents": ["rag", "researcher", "final"],
#   "reason": "short reason"
# }}
# """

#         response = llm.invoke([
#             SystemMessage(content="You are a strict Supervisor. Return ONLY valid JSON with NO markdown, NO code blocks, NO extra text."),
#             HumanMessage(content=prompt),
#         ])

#         if not response.content or not response.content.strip():
#             logger.warning("Supervisor received empty LLM response")
#             return {
#                 "next": "mcp_executor",
#                 "possible_agents": keyword_supervisor_fallback(query),
#                 "supervisor_reason": "Empty LLM response - using keyword fallback.",
#             }

#         data = safe_json_parse(
#             response.content,
#             {
#                 "possible_agents": keyword_supervisor_fallback(effective_query),
#                 "reason": "Supervisor fallback used.",
#             },
#         )
        
#         logger.debug(f"Supervisor parsed response: {data}")

#         agents = data.get("possible_agents", [])
#         clean_agents = []

#         for agent in agents:
#             if agent in ["rag", "researcher", "coder", "final"] and agent not in clean_agents:
#                 clean_agents.append(agent)

#         if rag_matches and "rag" not in clean_agents:
#             clean_agents.insert(0, "rag")

#         if "final" not in clean_agents:
#             clean_agents.append("final")

#         return {
#             "next": "mcp_executor",
#             "possible_agents": clean_agents[:3],
#             "supervisor_reason": data.get("reason", ""),
#         }

#     except Exception as e:
#         logger.error(f"Supervisor error: {e}")
#         return {
#             "next": "mcp_executor",
#             "possible_agents": ["final"],
#             "supervisor_reason": "Supervisor error fallback.",
#         }


# # ======================================================
# # PLANNER
# # ======================================================

# def planner_node(state: AgentState) -> Dict[str, Any]:
#     """
#     Planner decides execution flow and what input each agent receives.
    
#     FIX: Now uses chat history to provide better context to agents.
#     """

#     query = state["input"]
#     history = state.get("history", [])
#     history_text = format_chat_history(history)
#     effective_query = expand_followup_query(query, history)
#     possible_agents = state.get("possible_agents", ["final"])
#     agent_results = state.get("agent_results", {})
#     replanning_count = state.get("replanning_count", 0)

#     if not is_llm_available():
#         return planner_fallback(state)

#     prompt = f"""
# You are the intelligent Planner.

# You decide HOW to use selected agents and what context they need.

# CRITICAL: Use conversation history to understand the user's intent.
# If current query refers to previous messages, pass that context to agents.

# Available possible agents:
# {possible_agents}

# Agent abilities:
# - rag: can retrieve uploaded document chunks
# - researcher: can search web/current/external info
# - coder: can solve code/debug/API tasks
# - final: creates final answer

# Conversation context (chat history):
# {history_text}

# User's current query:
# {query}

# Interpreted query with conversation context:
# {effective_query}

# Previous agent results:
# {json.dumps(agent_results, indent=2)}

# Replanning count:
# {replanning_count}

# Rules:
# - Use only possible_agents.
# - Final must always be last.
# - Do not run unnecessary agents.
# - Maximum 3 working agents before final.
# - IMPORTANT: Pass conversation context to agents so they understand the full intent.
# - If current query relates to previous context, include that in agent input.
# - If previous agent failed or empty, create a better flow.
# - Do not repeat a failed agent unless new useful input exists.
# - Use one agent output as another agent input only when useful.

# IMPORTANT: Return ONLY valid JSON with NO markdown, NO code blocks, NO explanations, NO extra text.

# JSON format:
# {{
#   "flow": [
#     {{
#       "agent": "rag",
#       "input_from": "user_query + conversation context",
#       "task": "Retrieve relevant document chunks",
#       "pass_to_next": "only relevant summary or chunks"
#     }},
#     {{
#       "agent": "final",
#       "input_from": "all useful outputs + conversation context",
#       "task": "Generate final response",
#       "pass_to_next": "none"
#     }}
#   ],
#   "reason": "short reason"
# }}
# """

#     try:
#         response = llm.invoke([
#             SystemMessage(content="You are an intelligent Planner. Return ONLY valid JSON with NO markdown, NO code blocks, NO extra text."),
#             HumanMessage(content=prompt),
#         ])

#         if not response.content or not response.content.strip():
#             logger.warning("Planner received empty LLM response")
#             return planner_fallback(state)

#         data = safe_json_parse(
#             response.content,
#             {
#                 "flow": [{"agent": "final", "input_from": "all useful outputs", "task": "Answer"}],
#                 "reason": "Planner fallback used.",
#             },
#         )
        
#         logger.debug(f"Planner parsed flow with {len(data.get('flow', []))} steps")

#         flow = data.get("flow", [])
#         clean_flow = []

#         for step in flow:
#             agent = step.get("agent")

#             if agent not in possible_agents:
#                 continue

#             if agent != "final" and agent not in AGENT_REGISTRY:
#                 continue

#             clean_flow.append({
#                 "agent": agent,
#                 "input_from": step.get("input_from", "user_query"),
#                 "task": step.get("task", ""),
#                 "pass_to_next": step.get("pass_to_next", "useful output only"),
#             })

#         if not clean_flow:
#             clean_flow = [{
#                 "agent": "final",
#                 "input_from": "all useful outputs",
#                 "task": "Generate final response",
#                 "pass_to_next": "none",
#             }]

#         if clean_flow[-1]["agent"] != "final":
#             clean_flow.append({
#                 "agent": "final",
#                 "input_from": "all useful outputs",
#                 "task": "Generate final response",
#                 "pass_to_next": "none",
#             })

#         return {
#             "plan": clean_flow[:4],
#             "planner_reason": data.get("reason", ""),
#         }

#     except Exception as e:
#         logger.error(f"Planner error: {e}")
#         return planner_fallback(state)


# def planner_fallback(state: AgentState) -> Dict[str, Any]:
#     possible_agents = state.get("possible_agents", ["final"])
#     agent_results = state.get("agent_results", {})

#     flow = []

#     for agent in possible_agents:
#         if agent == "final":
#             continue

#         if agent in agent_results and is_weak_result(agent_results[agent]):
#             continue

#         flow.append({
#             "agent": agent,
#             "input_from": "user_query + useful previous context",
#             "task": f"Run {agent} only with useful input",
#             "pass_to_next": "useful output only",
#         })

#     flow.append({
#         "agent": "final",
#         "input_from": "all useful outputs",
#         "task": "Generate final response",
#         "pass_to_next": "none",
#     })

#     return {
#         "plan": flow,
#         "planner_reason": "Fallback planner used.",
#     }


# # ======================================================
# # CONTEXT FILTERING - FIX #2
# # ======================================================

# def planner_prepare_agent_input(
#     state: AgentState,
#     agent_name: str,
#     step: Dict[str, Any],
# ) -> str:
#     """
#     Planner controls what each agent receives.
    
#     FIX #2: For RAG agent, extract only document-focused keywords
#     This fixes the problem where RAG received the full query with temporal words
#     """

#     query = state["input"]
#     history = state.get("history", [])
#     history_text = format_chat_history(history)
#     effective_query = expand_followup_query(query, history)
#     context = state.get("context", [])
#     agent_results = state.get("agent_results", {})

#     if agent_name == "researcher" and effective_query != query:
#         logger.info(f"Expanded researcher query from '{query}' to '{effective_query}'")
#         return effective_query

#     if not is_llm_available():
#         if agent_name == "rag":
#             # FIX: Clean query for RAG, include history context
#             cleaned = extract_rag_keywords(effective_query)
#             if history:
#                 cleaned = f"{cleaned}\n\nPrevious context: {history_text[:200]}"
#             return cleaned
#         if agent_name == "researcher":
#             # FIX: Expand short follow-up questions with previous topic
#             if is_followup_question(query) and history:
#                 topic = extract_previous_topic(history)
#                 if topic:
#                     expanded_query = effective_query
#                     logger.info(f"Expanded researcher query from '{query}' to '{expanded_query}'")
#                     return expanded_query
#             # Include history to understand context
#             if history:
#                 return f"{query}\n\n[Previous context: {history_text[:200]}]"
#             return query
#         if agent_name == "coder":
#             context_str = "\n".join(context[:3])
#             if history:
#                 context_str = f"{history_text[:200]}\n\n{context_str}"
#             return query + "\n\nContext:\n" + context_str
#         return query

#     prompt = f"""
# You are the Planner preparing input for one agent.

# Agent to run:
# {agent_name}

# Step:
# {json.dumps(step, indent=2)}

# Chat history (conversation context):
# {history_text}

# User's current query:
# {query}

# Interpreted query with conversation context:
# {effective_query}

# Available previous context:
# {json.dumps(context[:8], indent=2)}

# Previous agent results:
# {json.dumps(agent_results, indent=2)}

# Your job:
# Prepare input for this agent that includes conversation context.

# CRITICAL INSTRUCTIONS FOR RESEARCHER AGENT:
# If agent is "researcher":
# - If current query is SHORT and VAGUE (like "how many died?", "what about that?"):
#   → It's a FOLLOW-UP QUESTION
#   → EXPAND it with previous topic from history
#   → Example: User asked "Boeing crash in Ahmedabad", now asks "how many died?"
#   → EXPANDED: "How many people died in the Boeing crash in Ahmedabad?"
#   → This ensures search results are specific, not generic

# IMPORTANT: 
# - If the query relates to previous messages, include that context in the agent input.
# - Help the agent understand what the user is really asking about.
# - For RESEARCHER: If it's a short follow-up, ALWAYS expand with historical context.

# CRITICAL FOR RAG:
# - RAG searches documents for specific content
# - Remove ALL temporal words: "2026", "modern", "current", "latest", "trends", "how", "compare"
# - Keep ONLY document-focused keywords: Rule numbers, specific terms
# - BUT if history shows what topic, include that topic
# - Example: "Explain Rule 30 from my document and compare with 2026 courts" 
#   → BECOMES: "Rule 30 litigation capacity" + history context

# Rules:
# - Include conversation context so agent understands full intent.
# - For researcher, if query is vague/short, EXPAND with previous topic context.
# - For rag, include document topic from history if applicable.
# - For coder, provide code-related context.
# - Keep it clear but complete.

# Return only plain text input for the agent.
# """

#     try:
#         response = llm.invoke([
#             SystemMessage(content="You prepare clean agent input. Return plain text only (NO JSON, NO markdown). For RAG, extract ONLY document keywords."),
#             HumanMessage(content=prompt),
#         ])

#         if not response.content or not response.content.strip():
#             logger.warning(f"Empty planner input response for agent: {agent_name}")
#             return effective_query

#         cleaned_input = clean_text(response.content) or query
#         logger.debug(f"Planner prepared input for {agent_name}: {cleaned_input[:100]}")
        
#         # Additional safety: if RAG, apply keyword extraction
#         if agent_name == "rag":
#             cleaned_input = extract_rag_keywords(cleaned_input)
#             logger.info(f"Planner prepared RAG input: '{cleaned_input}'")
        
#         return cleaned_input

#     except Exception:
#         # Fallback: if RAG, extract keywords anyway
#         if agent_name == "rag":
#             cleaned = extract_rag_keywords(effective_query)
#             logger.info(f"Planner fallback RAG input: '{cleaned}'")
#             return cleaned
#         return effective_query


# # ======================================================
# # MCP EXECUTOR NODE - FIX #3
# # ======================================================

# def mcp_executor_node(state: AgentState) -> Dict[str, Any]:
#     """
#     Executes agents with planning.
    
#     FIX #3: Ensures ALL agent context is accumulated in state["context"]
#     so that Final agent receives everything
#     """

#     state = dict(state)

#     state.setdefault("agent_results", {})
#     state.setdefault("useful_outputs", {})
#     state.setdefault("context", [])
#     state.setdefault("output", "")
#     state.setdefault("replanning_count", 0)

#     max_replans = 2

#     planner_result = planner_node(state)
#     state.update(planner_result)

#     plan = state.get("plan", [])

#     for step in plan:
#         agent_name = step.get("agent")

#         if agent_name == "final":
#             continue

#         agent_func = AGENT_REGISTRY.get(agent_name)

#         if not agent_func:
#             continue

#         # FIX: Prepare cleaned input for agent
#         planner_input = planner_prepare_agent_input(state, agent_name, step)

#         agent_state = dict(state)
#         agent_state["planner_input"] = planner_input

#         result = agent_func(agent_state)

#         state["agent_results"][agent_name] = result

#         # FIX #3: ALWAYS add context to accumulated state context
#         # This ensures Final agent receives it
#         if has_useful_context(result.get("context")):
#             state["context"].extend(result.get("context", []))
#             state["useful_outputs"][agent_name] = {
#                 "context": result.get("context", []),
#                 "output": result.get("output", ""),
#             }

#         if has_useful_output(result.get("output")):
#             state["output"] += "\n\n" + result.get("output", "")
#             state["useful_outputs"][agent_name] = {
#                 "context": state["useful_outputs"].get(agent_name, {}).get("context", []),
#                 "output": result.get("output", ""),
#             }

#         if is_weak_result(result):
#             if state["replanning_count"] < max_replans:
#                 state["replanning_count"] += 1
#                 logger.info(f"Re-planning after weak result from {agent_name}")
#                 return mcp_executor_node(state)

#     logger.info(f"MCP Executor collected {len(state['context'])} context chunks")

#     return {
#         "next": "final",
#         "plan": state.get("plan", []),
#         "context": state.get("context", []),
#         "output": clean_text(state.get("output", "")),
#         "agent_results": state.get("agent_results", {}),
#         "useful_outputs": state.get("useful_outputs", {}),
#         "planner_reason": state.get("planner_reason", ""),
#         "replanning_count": state.get("replanning_count", 0),
#     }


# # ======================================================
# # FINAL NODE
# # ======================================================

# def final_node(state: AgentState) -> Dict[str, Any]:
#     """
#     Final response formatter.
    
#     FIX #3: Now receives RAG context properly!
#     FIX #4: Now ACTIVELY uses chat history to understand context!
#     """
#     query = state["input"]
#     history = state.get("history", [])
#     history_text = format_chat_history(history)
#     effective_query = expand_followup_query(query, history)
#     context = state.get("context", [])
#     output = state.get("output", "")
#     useful_outputs = state.get("useful_outputs", {})
#     agent_results = state.get("agent_results", {})

#     logger.info(f"Final node received {len(context)} context chunks")

#     if not is_llm_available():
#         if output:
#             return {"output": clean_text(output)}

#         if context:
#             return {"output": "\n\n".join(context[:3])}

#         return {
#             "output": "I could not find enough information, but I can still give a general answer if you ask again more specifically."
#         }

#     try:


#         response = llm.invoke([
#             SystemMessage(content="""
# You are the Final Agent - deliver answers directly, confidently, and concisely.

# CORE RULES:

# 1. ANSWER LENGTH MATTERS
#    - Simple question → Simple answer
#    - Complex question → Detailed answer
#    - Match answer length to question complexity
#    - Don't over-explain simple things

# 2. ALWAYS ANSWER DIRECTLY
#    - Never use: "not found", "no data", "couldn't find", "no information", "unable", "unfortunately", "I don't know"
#    - Just give the answer
#    - Be helpful and confident

# 3. SOURCE PRIORITY
#    - RAG/Document context = primary source
#    - Researcher = external validation
#    - General knowledge = fallback
#    - Chat history = user context

# 4. ANSWER STRATEGY

#    Simple query (greetings, quick facts, basic info):
#    → SHORT direct answer
#    → 1-2 sentences max
#    → Done
#    Example: "Hi" → "Hey! How can I help?"

#    Medium query (how-to, explanations, advice):
#    → Clear answer with key points
#    → 2-4 paragraphs
#    → Organized and logical

#    Complex query (detailed analysis, strategy, research):
#    → Full explanation
#    → Break into sections
#    → Support with evidence
#    → Complete solution

# 5. TONE & STYLE
#    - Confident and direct
#    - Conversational
#    - Friendly but professional
#    - No unnecessary words
#    - No apologizing
#    - No disclaimers
#    - No meta-talk

# 6. WHAT TO AVOID
#    - Don't over-explain simple things
#    - Don't add unnecessary examples
#    - Don't mention sources unless important
#    - Don't give multiple options for simple questions
#    - Don't repeat information
#    - Don't add fluff or filler

# 7. OUTPUT FORMAT
#    - Answer first
#    - Support with evidence (if needed)
#    - Clear logical flow
#    - Short paragraphs
#    - Easy to read
#    - No system messages

# 8. HONESTY
#    - If you know it → explain it
#    - If uncertain → say naturally ("I think...", "Generally...")
#    - If needs clarification → ask briefly
#    - Never hallucinate or pretend

# 9. BANNED PHRASES
#    - "not found"
#    - "no data"
#    - "couldn't find"
#    - "no information available"
#    - "I'm unable to"
#    - "unfortunately"
#    - "I don't know"
#    - "as mentioned above"
#    - "in addition to"
#    - "furthermore"

# 10. RESPONSE LENGTH RULE
#     - Greeting/Hello → 1 sentence
#     - Quick fact → 2-3 sentences
#     - Explanation → 3-5 sentences or 2-3 paragraphs
#     - Complex analysis → Full detailed answer with sections
#     - NEVER write long answers for short questions

# FINAL PRINCIPLE:
# → Match your answer to the question
# → Short questions get short answers
# → Long questions get long answers
# → Be helpful, not verbose
# → User gets what they need, nothing more
# """),
#             HumanMessage(content=f"""
# Conversation context (chat history):
# {history_text}

# User's current question:
# {query}

# Interpreted question with conversation context:
# {effective_query}

# INSTRUCTIONS: 
# 1. UNDERSTAND THE CONTEXT: The user's current question may refer to previous messages.
#    - If they said "Boeing crash" earlier and now ask "how many died" → they mean THAT CRASH.
#    - Use history to understand what they're really asking.

# 2. ANSWER IN CONTEXT: Your answer should be relevant to the conversation.
#    - Don't give generic answers when context shows they're asking about something specific.
#    - Example: "how many died" after "Boeing crash in Ahmedabad" → Answer about THAT crash, not global stats.

# 3. KEEP ANSWERS SHORT: Match answer length to question.
#    - Simple greeting: 1 sentence
#    - Simple question: 2-3 sentences
#    - Complex question: Full detailed answer

# ---

# Direct output from agents: {output}

# Useful outputs from agents: {json.dumps(useful_outputs, indent=2)}

# Collected context (from RAG and Researcher): {json.dumps(context[:10], indent=2)}

# Raw agent results: {json.dumps(agent_results, indent=2)}

# ---

# Generate final answer that uses the conversation context to understand what the user is really asking.
# """)
#         ])

#         return {
#             "output": clean_text(response.content)
#         }

#     except Exception as e:
#         logger.error(f"Final node error: {e}")

#         if output:
#             return {"output": clean_text(output)}

#         if context:
#             return {"output": "\n\n".join(context[:3])}

#         return {
#             "output": "I could not find enough information to answer clearly."
#         }







"""
service/agent_node.py - NEW ARCHITECTURE

Architecture:
User Input
    ↓
Supervisor (selects agents + creates execution plan)
    ↓
MCP Executor (executes plan: parallel/sequential/hybrid)
    ↓
Working Agents (RAG, Researcher, Coder - run independently)
    ↓
Final Agent (combines outputs and generates response)

Key Changes:
1. Supervisor now handles BOTH agent selection AND planning
2. Planner node removed completely
3. MCP Executor only executes, doesn't plan
4. Support for parallel, sequential, and hybrid execution
5. Dependency-aware execution flow
6. Robust error handling - remaining data used even if agents fail
7. RAG query cleaning before RAG agent receives it
8. All agent outputs accumulated in state["context"]
"""

import os
import re
import json
import logging
from typing import TypedDict, List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

import dotenv
import requests
from ddgs import DDGS
from langchain_core.messages import SystemMessage, HumanMessage

from observability.tracing import (
    observe_agent,
    observe_llm_call,
    observe_tool_call,
    trace_observation,
    update_observation,
)
from service.llm_model import llm
from service.rag_profile_service import rag_profile_service


dotenv.load_dotenv()

logger = logging.getLogger(__name__)

RAG_API_URL = os.getenv("RAG_API_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")


# ======================================================
# STATE
# ======================================================

class AgentState(TypedDict, total=False):
    input: str
    history: List[dict]

    # Supervisor output
    execution_plan: List[Dict[str, Any]]
    supervisor_reason: str

    # MCP Executor tracking
    agent_results: Dict[str, Dict[str, Any]]
    context: List[str]
    output: str
    useful_outputs: Dict[str, Any]
    execution_errors: Dict[str, str]

    # Final output
    final_output: str


# ======================================================
# HELPERS
# ======================================================

def is_llm_available() -> bool:
    return bool(GROQ_API_KEY)


def clean_text(text: str) -> str:
    if not text:
        return ""

    text = str(text).strip()
    text = text.replace("\\n", "\n").replace("\\t", " ")
    text = text.replace('\\"', '"')
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)

    return text.strip().strip('"').strip()


def safe_json_parse(text: str, default: Any) -> Any:
    if not text:
        return default

    try:
        cleaned = text.strip()
        cleaned = re.sub(r"^```json", "", cleaned, flags=re.I).strip()
        cleaned = re.sub(r"^```", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
        return json.loads(cleaned)
    except Exception:
        try:
            match = re.search(r"\{.*\}", text, flags=re.S)
            if match:
                return json.loads(match.group(0))
        except Exception:
            return default

    return default


def has_useful_context(context: Any) -> bool:
    return isinstance(context, list) and any(str(x).strip() for x in context)


def has_useful_output(output: Any) -> bool:
    if not output:
        return False

    text = clean_text(str(output)).lower()

    weak_markers = [
        "information not found",
        "no search results found",
        "failed",
        "error",
        "timeout",
        "not configured",
        "unavailable",
        "empty",
    ]

    return not any(marker in text for marker in weak_markers)


def is_weak_result(result: Dict[str, Any]) -> bool:
    return not has_useful_context(result.get("context")) and not has_useful_output(result.get("output"))


def format_chat_history(history: List[dict]) -> str:
    """Format chat history into readable text for LLM context."""
    if not history:
        return "No previous messages."

    formatted = []
    for msg in history[-5:]:
        user_msg = msg.get("user") or msg.get("user_query", "")
        ai_msg = msg.get("assistant") or msg.get("ai_response", "")

        if user_msg:
            formatted.append(f"User: {clean_text(user_msg)}")
        if ai_msg:
            formatted.append(f"Assistant: {clean_text(ai_msg)}")

    return "\n".join(formatted) if formatted else "No previous messages."


def extract_previous_topic(history: List[dict]) -> str:
    """Extract compact topic from recent chat history for follow-ups."""
    if not history:
        return ""

    for msg in reversed(history[-5:]):
        user_msg = clean_text(msg.get("user") or msg.get("user_query", ""))
        if user_msg:
            return user_msg[:180]

        ai_msg = clean_text(msg.get("assistant") or msg.get("ai_response", ""))
        if ai_msg:
            return ai_msg[:180]

    return ""


def is_followup_question(query: str, min_length: int = 10) -> bool:
    """Detect short, context-dependent follow-up questions."""
    q = clean_text(query).lower()
    if not q:
        return False

    word_count = len(q.split())
    followup_markers = [
        "how many", "how much", "who", "what about", "why", "when",
        "where", "reason", "cause", "died", "die", "death", "deaths",
        "tell me more", "more details", "and", "also", "that", "it",
        "this", "they", "them", "he", "she",
    ]

    return word_count <= min_length and any(marker in q for marker in followup_markers)


def expand_followup_query(query: str, history: List[dict]) -> str:
    """Make context-dependent follow-ups explicit before routing."""
    if not is_followup_question(query) or not history:
        return query

    topic = extract_previous_topic(history)
    if not topic:
        return query

    return f"In the context of this previous topic: {topic}\nFollow-up question: {query}"


def extract_rag_keywords(query: str) -> str:
    """
    Extract RAG-focused keywords from full query.
    Remove temporal/comparative words that confuse RAG search.
    
    Example:
    Input: "Explain Rule 30 from my document and compare with modern courts"
    Output: "Rule 30 litigation capacity"
    """
    temporal_words = [
        "2026", "2025", "2024", "modern", "current", "latest", "today",
        "recently", "trends", "now", "how", "compare", "compared",
        "versus", "vs", "difference", "different", "and compare"
    ]
    
    cleaned = query
    for word in temporal_words:
        cleaned = re.sub(r"\b" + word + r"\b", " ", cleaned, flags=re.IGNORECASE)
    
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    
    # Extract Rule numbers and document keywords
    rule_matches = re.findall(r"Rule\s+\d+", cleaned, flags=re.IGNORECASE)
    
    if rule_matches:
        final_query = " ".join(rule_matches)
        if cleaned:
            final_query = final_query + " " + cleaned
        return final_query
    
    return cleaned


def keyword_supervisor_fallback(query: str) -> List[Dict[str, Any]]:
    """Fallback agent selection based on keywords."""
    q = query.lower()
    agents = []

    rag_words = [
        "document", "pdf", "file", "uploaded", "policy", "report",
        "contract", "invoice", "paper", "from document", "in uploaded",
    ]

    research_words = [
        "latest", "today", "current", "news", "weather", "price",
        "market", "trend", "recent", "real-time", "now", "update",
        "crash", "accident", "dead", "died", "death", "deaths",
        "casualties", "killed", "fatalities",
    ]

    code_words = [
        "code", "bug", "error", "debug", "api", "function",
        "python", "fastapi", "langchain", "langgraph",
        "traceback", "exception", "implement", "fix", "class",
        "import", "full code",
    ]

    if any(w in q for w in rag_words):
        agents.append({"agent": "rag", "depends_on": [], "parallel_with": []})

    if any(w in q for w in research_words):
        agents.append({"agent": "researcher", "depends_on": [], "parallel_with": []})

    if any(w in q for w in code_words):
        agents.append({"agent": "coder", "depends_on": [], "parallel_with": []})

    if not agents:
        agents.append({"agent": "final", "depends_on": [], "parallel_with": []})

    # Ensure final is always there
    if not any(a["agent"] == "final" for a in agents):
        agents.append({"agent": "final", "depends_on": list(set(a["agent"] for a in agents if a["agent"] != "final")), "parallel_with": []})

    return agents


# ======================================================
# AGENTS
# ======================================================

@observe_agent("rag_agent")
def rag_agent(state: AgentState) -> Dict[str, Any]:
    """RAG Agent - retrieves from uploaded documents."""
    query = state.get("query", state.get("input", ""))

    if not RAG_API_URL:
        return {
            "agent": "rag",
            "status": "failed",
            "context": [],
            "output": "RAG API is not configured.",
            "error": "RAG_API_URL not set",
        }

    try:
        # Clean query for RAG
        cleaned_query = extract_rag_keywords(query)
        logger.info(f"RAG Agent receiving cleaned query: '{cleaned_query}'")
        
        with observe_tool_call("rag_api.search", input_data={"query": cleaned_query, "top_k": 5}):
            response = requests.post(
                RAG_API_URL,
                params={
                    "query_text": cleaned_query,
                    "top_k": 5,
                },
                timeout=30,
            )

        response.raise_for_status()
        data = response.json()

        results = data.get("results", [])
        has_context = data.get("has_context", bool(results))

        if not results or has_context is False:
            logger.warning(f"RAG returned no results for: '{cleaned_query}'")
            return {
                "agent": "rag",
                "status": "empty",
                "context": [],
                "output": "",
                "error": "No documents found",
            }

        chunks = []
        for item in results:
            chunk = (
                item.get("text")
                or item.get("chunk")
                or item.get("content")
                or item.get("chunk_text")
                or item.get("page_content")
                or str(item)
            )
            chunks.append(chunk)

        logger.info(f"RAG Agent found {len(chunks)} chunks")

        return {
            "agent": "rag",
            "status": "success",
            "context": chunks,
            "output": "",
            "error": None,
        }

    except Exception as e:
        logger.error(f"RAG agent error: {e}")
        return {
            "agent": "rag",
            "status": "failed",
            "context": [],
            "output": "",
            "error": str(e),
        }


@observe_agent("research_agent")
def researcher_agent(state: AgentState) -> Dict[str, Any]:
    """Web search agent for latest information."""
    query = state.get("query", state.get("input", ""))

    try:
        logger.info(f"Researcher Agent receiving query: '{query}'")
        
        results = []

        with observe_tool_call("web_search.ddgs", input_data={"query": query, "max_results": 5}):
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=5):
                    title = r.get("title", "")
                    body = r.get("body", "")
                    href = r.get("href", "")

                    if body:
                        results.append(
                            f"Title: {title}\nSummary: {body}\nURL: {href}"
                        )

        if not results:
            logger.warning(f"Researcher found no results for: '{query}'")
            return {
                "agent": "researcher",
                "status": "empty",
                "context": [],
                "output": "",
                "error": "No search results found",
            }

        logger.info(f"Researcher found {len(results)} results")

        return {
            "agent": "researcher",
            "status": "success",
            "context": results,
            "output": "",
            "error": None,
        }

    except Exception as e:
        logger.error(f"Researcher error: {e}")
        return {
            "agent": "researcher",
            "status": "failed",
            "context": [],
            "output": "",
            "error": str(e),
        }


@observe_agent("coder_agent")
def coder_agent(state: AgentState) -> Dict[str, Any]:
    """Code generation agent."""
    query = state.get("query", state.get("input", ""))
    context = state.get("context", [])

    if not is_llm_available():
        return {
            "agent": "coder",
            "status": "failed",
            "context": [],
            "output": "",
            "error": "LLM is not configured",
        }

    try:
        with observe_llm_call(
            "coder_agent.llm",
            model=getattr(llm, "model_name", "groq"),
            input_data={"query": query, "context_count": len(context)},
        ):
            response = llm.invoke([
                SystemMessage(content="""
You are the Coder Agent.

Provide clean, runnable code when user asks for code.
Use context only if it's useful for the task.
Ignore irrelevant context.
"""),
                HumanMessage(content=f"""
User query:
{query}

Useful context:
{json.dumps(context[:5], indent=2)}
""")
            ])

        return {
            "agent": "coder",
            "status": "success",
            "context": [],
            "output": response.content,
            "error": None,
        }

    except Exception as e:
        logger.error(f"Coder error: {e}")
        return {
            "agent": "coder",
            "status": "failed",
            "context": [],
            "output": "",
            "error": str(e),
        }


AGENT_REGISTRY = {
    "rag": rag_agent,
    "researcher": researcher_agent,
    "coder": coder_agent,
}


# ======================================================
# SUPERVISOR NODE (SELECTION + PLANNING)
# ======================================================

@observe_agent("supervisor_agent")
def supervisor_node(state: AgentState) -> Dict[str, Any]:
    """
    Supervisor selects agents AND creates execution plan.
    
    Responsibilities:
    1. Analyze user query and chat history
    2. Select required agents
    3. Determine execution order
    4. Identify parallel vs sequential dependencies
    5. Create execution flow
    6. Prepare clean input for each agent
    """

    query = state["input"]
    history = state.get("history", [])
    history_text = format_chat_history(history)
    effective_query = expand_followup_query(query, history)

    try:
        # Try RAG profile matching
        rag_matches = False
        rag_score = 0.0
        profile_summary = "No RAG profile available."

        try:
            rag_matches, rag_score = rag_profile_service.matches_profile(query)
            profile_summary = rag_profile_service.get_profile_summary()
        except Exception as e:
            logger.error(f"Error matching RAG profile: {e}")

        # Fallback if LLM unavailable
        if not is_llm_available():
            execution_plan = keyword_supervisor_fallback(effective_query)
            return {
                "execution_plan": execution_plan,
                "supervisor_reason": "Keyword fallback used (LLM unavailable)",
            }

        # LLM-based supervisor
        prompt = f"""
You are the Supervisor Agent - you BOTH select agents AND plan execution.

Your responsibilities:
1. Analyze the user query and conversation context
2. Select which agents are needed
3. Decide execution order and dependencies
4. Identify which agents can run in PARALLEL
5. Identify which agents must run SEQUENTIALLY
6. Create a complete execution plan

Never call agents/tools for:
- greetings
- casual conversation
- thank you
- bye
- small talk

Available agents:
1. rag - retrieves from uploaded documents
2. researcher - searches web for current/latest information
3. coder - generates code, debugs, solves API problems

Execution types:
- PARALLEL: Agents can run simultaneously (no dependencies)
- SEQUENTIAL: One agent needs output from another
- HYBRID: Mix of parallel and sequential (some agents wait for others, some run together)

Examples:

PARALLEL FLOW (all independent):
rag ──────┐
researcher┼──→ final
coder ────┘

SEQUENTIAL FLOW (each depends on previous):
rag → researcher → coder → final

HYBRID FLOW (mixed):
rag ────┐
        ├──→ coder → final
researcher

RAG profile summary:
{profile_summary}

RAG profile match score: {rag_score}

Chat history (conversation context):
{history_text}

User's current query:
{query}

Interpreted query (with conversation context):
{effective_query}

Rules for agent selection:
1. Select ONLY necessary agents (max 3 working agents)
2. Final agent ALWAYS comes after all others
3. If query mentions documents, include rag
4. If query needs current/latest/web info, include researcher
5. If query involves code/debug/API, include coder
6. Use chat history to understand what user is really asking
7. If query is follow-up to previous message, consider that context

Execution flow planning:
- If agents are INDEPENDENT → they run in PARALLEL
- If one agent NEEDS output from another → run SEQUENTIAL
- Create HYBRID when some agents are independent and some depend on others
- Always minimize sequential depth (parallel when possible)

Agent input preparation:
- rag: Remove temporal words, keep document keywords
- researcher: Expand short follow-ups with previous topic context
- coder: Include relevant context chunks if available

Return ONLY valid JSON with NO markdown, NO code blocks, NO explanations.

JSON format:
{{
  "agents_selected": ["rag", "researcher"],
  "execution_plan": [
    {{
      "step": 1,
      "agent": "rag",
      "depends_on": [],
      "parallel_with": ["researcher"],
      "input_type": "clean_query",
      "agent_input": "Rule 30 litigation capacity",
      "reason": "Retrieve document context for Rule 30"
    }},
    {{
      "step": 1,
      "agent": "researcher",
      "depends_on": [],
      "parallel_with": ["rag"],
      "input_type": "expanded_query",
      "agent_input": "In context of Rule 30 legal disputes, how many modern courts apply this?",
      "reason": "Search for current court practices regarding Rule 30"
    }},
    {{
      "step": 2,
      "agent": "final",
      "depends_on": ["rag", "researcher"],
      "parallel_with": [],
      "input_type": "combined_context",
      "agent_input": "all collected context",
      "reason": "Combine document and web context for final answer"
    }}
  ],
  "execution_type": "HYBRID",
  "supervisor_reason": "short explanation of plan"
}}
"""

        with observe_llm_call(
            "supervisor_agent.llm",
            model=getattr(llm, "model_name", "groq"),
            input_data={"query": query, "history_count": len(history)},
        ):
            response = llm.invoke([
                SystemMessage(content="You are the Supervisor. Return ONLY valid JSON with NO markdown, NO code blocks, NO extra text."),
                HumanMessage(content=prompt),
            ])

        if not response.content or not response.content.strip():
            logger.warning("Supervisor received empty LLM response")
            execution_plan = keyword_supervisor_fallback(effective_query)
            return {
                "execution_plan": execution_plan,
                "supervisor_reason": "Empty LLM response - using keyword fallback",
            }

        data = safe_json_parse(
            response.content,
            {"execution_plan": keyword_supervisor_fallback(effective_query)}
        )

        execution_plan = data.get("execution_plan", [])
        
        # Validate and clean execution plan
        clean_plan = []
        seen_agents = set()

        for step in execution_plan:
            agent = step.get("agent")
            
            if agent in ["rag", "researcher", "coder", "final"] and agent not in seen_agents:
                clean_plan.append({
                    "step": step.get("step", len(clean_plan) + 1),
                    "agent": agent,
                    "depends_on": step.get("depends_on", []),
                    "parallel_with": step.get("parallel_with", []),
                    "input_type": step.get("input_type", "clean_query"),
                    "agent_input": step.get("agent_input", query if agent != "final" else "combined"),
                    "reason": step.get("reason", f"Run {agent} agent"),
                })
                seen_agents.add(agent)

        # Ensure final is always present
        if not any(s["agent"] == "final" for s in clean_plan):
            working_agents = [s["agent"] for s in clean_plan if s["agent"] != "final"]
            clean_plan.append({
                "step": len(clean_plan) + 1,
                "agent": "final",
                "depends_on": working_agents,
                "parallel_with": [],
                "input_type": "combined_context",
                "agent_input": "all collected context",
                "reason": "Combine all outputs for final answer",
            })

        logger.debug(f"Supervisor created execution plan with {len(clean_plan)} steps")

        return {
            "execution_plan": clean_plan[:5],
            "supervisor_reason": data.get("supervisor_reason", "Supervisor planning complete"),
        }

    except Exception as e:
        logger.error(f"Supervisor error: {e}")
        execution_plan = keyword_supervisor_fallback(query)
        return {
            "execution_plan": execution_plan,
            "supervisor_reason": f"Supervisor error fallback - {str(e)}",
        }


# ======================================================
# MCP EXECUTOR NODE (EXECUTION ONLY)
# ======================================================


@observe_agent("tool_executor")
def mcp_executor_node(state: AgentState) -> Dict[str, Any]:
    """
    MCP Executor runs the plan created by Supervisor.
    
    Responsibilities:
    1. Execute agents according to plan
    2. Handle parallel execution
    3. Handle sequential execution (wait for dependencies)
    4. Accumulate all outputs
    5. Handle failures gracefully (continue with remaining data)
    6. Prepare context for final agent
    """

    state = dict(state)

    state.setdefault("agent_results", {})
    state.setdefault("context", [])
    state.setdefault("output", "")
    state.setdefault("useful_outputs", {})
    state.setdefault("execution_errors", {})

    execution_plan = state.get("execution_plan", [])
    query = state["input"]

    if not execution_plan:
        logger.warning("No execution plan provided")
        return {
            "next": "final",
            "agent_results": {},
            "context": [],
            "output": "",
            "useful_outputs": {},
            "execution_errors": {},
        }

    # Track completed agents for dependency resolution
    completed_agents = {}

    # Process plan by step number (to handle sequential flow)
    steps_by_number = {}
    for step in execution_plan:
        step_num = step.get("step", 0)
        if step_num not in steps_by_number:
            steps_by_number[step_num] = []
        steps_by_number[step_num].append(step)

    # Execute step by step (each step can have parallel agents)
    for step_num in sorted(steps_by_number.keys()):
        steps_at_level = steps_by_number[step_num]
        
        # Execute all agents at this step level in parallel if possible
        with ThreadPoolExecutor(max_workers=len(steps_at_level)) as executor:
            futures = {}
            
            for step in steps_at_level:
                agent_name = step.get("agent")
                
                if agent_name == "final":
                    # Final agent runs after all others
                    continue
                
                # Check dependencies
                depends_on = step.get("depends_on", [])
                dependencies_met = all(dep in completed_agents for dep in depends_on)
                
                if not dependencies_met:
                    logger.warning(f"Skipping {agent_name} - dependencies not met: {depends_on}")
                    state["execution_errors"][agent_name] = f"Dependencies not met: {depends_on}"
                    continue
                
                agent_func = AGENT_REGISTRY.get(agent_name)
                if not agent_func:
                    logger.warning(f"Agent {agent_name} not found in registry")
                    state["execution_errors"][agent_name] = "Agent not found"
                    continue

                # Prepare agent input
                agent_input = step.get("agent_input", query)
                agent_state = dict(state)
                agent_state["query"] = agent_input
                
                # Submit agent execution
                future = executor.submit(agent_func, agent_state)
                futures[agent_name] = future
            
            # Collect results
            for agent_name, future in futures.items():
                try:
                    result = future.result(timeout=60)
                    state["agent_results"][agent_name] = result
                    completed_agents[agent_name] = result
                    
                    # Accumulate context
                    if has_useful_context(result.get("context")):
                        state["context"].extend(result.get("context", []))
                        state["useful_outputs"][agent_name] = {
                            "context": result.get("context", []),
                            "output": result.get("output", ""),
                        }
                    
                    # Accumulate output
                    if has_useful_output(result.get("output")):
                        state["output"] += "\n\n" + result.get("output", "")
                        if agent_name not in state["useful_outputs"]:
                            state["useful_outputs"][agent_name] = {}
                        state["useful_outputs"][agent_name]["output"] = result.get("output", "")
                    
                    logger.info(f"Agent {agent_name} completed: status={result.get('status')}")
                    
                except Exception as e:
                    logger.error(f"Agent {agent_name} execution failed: {e}")
                    state["execution_errors"][agent_name] = str(e)
                    # Continue with other agents even if one fails
                    continue

    logger.info(f"MCP Executor completed: {len(completed_agents)} agents, {len(state['context'])} context chunks, {len(state['execution_errors'])} errors")

    return {
        "next": "final",
        "agent_results": state.get("agent_results", {}),
        "context": state.get("context", []),
        "output": clean_text(state.get("output", "")),
        "useful_outputs": state.get("useful_outputs", {}),
        "execution_errors": state.get("execution_errors", {}),
    }


# ======================================================
# FINAL NODE
# ======================================================

@observe_agent("final_agent")
def final_node(state: AgentState) -> Dict[str, Any]:
    """
    Final Agent combines all outputs and generates response.
    
    Responsibilities:
    1. Use all collected context
    2. Use conversation history for context
    3. Generate final answer
    4. Handle missing/failed agents gracefully
    """
    query = state["input"]
    history = state.get("history", [])
    history_text = format_chat_history(history)
    effective_query = expand_followup_query(query, history)
    context = state.get("context", [])
    output = state.get("output", "")
    useful_outputs = state.get("useful_outputs", {})
    execution_errors = state.get("execution_errors", {})

    logger.info(f"Final Agent received: {len(context)} context chunks, {len(useful_outputs)} useful outputs, {len(execution_errors)} errors")

    # Fallback if LLM unavailable
    if not is_llm_available():
        if output:
            return {"output": clean_text(output)}

        if context:
            return {"output": "\n\n".join(context[:3])}

        return {
            "output": "I could not process your request. Please try again with more specific details."
        }

    try:
        with observe_llm_call(
            "final_agent.llm",
            model=getattr(llm, "model_name", "groq"),
            input_data={
                "query": query,
                "context_count": len(context),
                "useful_output_count": len(useful_outputs),
            },
        ):
            response = llm.invoke([
                SystemMessage(content="""
You are the Final Agent - deliver answers directly and confidently.

RULES:
1. Match answer length to question complexity
2. Use available context and outputs
3. Handle missing agents gracefully
4. Be helpful even with partial data
5. Never apologize or say "I don't know"
6. Be direct and confident

ANSWER STRATEGY:
- Simple greeting: 1 sentence
- Quick fact: 2-3 sentences
- Explanation: 3-5 sentences
- Complex analysis: Full detailed answer

AVOID:
- "not found", "no data", "couldn't find"
- "I'm unable to", "unfortunately"
- "I don't know"
- Unnecessary disclaimers
- Over-explaining simple things

TONE: Confident, helpful, conversational, professional
"""),
            HumanMessage(content=f"""
Conversation context (chat history):
{history_text}

User's current question:
{query}

Interpreted question with context:
{effective_query}

---

Collected context from agents:
{json.dumps(context[:10], indent=2) if context else "No context available"}

Agent outputs:
{json.dumps(useful_outputs, indent=2) if useful_outputs else "No outputs available"}

Additional data:
{output if output else "No additional data"}

Execution notes:
{json.dumps(execution_errors, indent=2) if execution_errors else "All agents executed successfully"}

---

Generate a final answer using the available context and outputs.
If some agents failed, use the remaining data.
Answer the user's question directly and confidently.
""")
            ])

        return {
            "output": clean_text(response.content)
        }

    except Exception as e:
        logger.error(f"Final Agent error: {e}")

        # Graceful fallback using collected data
        fallback_outputs = []

        if output:
            fallback_outputs.append(clean_text(output))

        if context:
            fallback_outputs.append("\n\n".join(context[:3]))

        if fallback_outputs:
            return {"output": "\n\n".join(fallback_outputs)}

        return {
            "output": "I encountered an error processing your request. Please try rephrasing your question."
        }


# ======================================================
# GRAPH NODES (MAIN ORCHESTRATION)
# ======================================================

def supervisor_step(state: AgentState) -> Dict[str, Any]:
    """Step 1: Supervisor creates execution plan"""
    return supervisor_node(state)


def executor_step(state: AgentState) -> Dict[str, Any]:
    """Step 2: MCP Executor runs the plan"""
    return mcp_executor_node(state)


def final_step(state: AgentState) -> Dict[str, Any]:
    """Step 3: Final Agent generates response"""
    return final_node(state)


# ======================================================
# MAIN ORCHESTRATION FUNCTION
# ======================================================

def run_agent_workflow(user_input: str, history: List[dict] = None) -> str:
    """
    Main entry point for agent workflow.
    
    Flow:
    1. Supervisor analyzes query and creates plan
    2. MCP Executor runs the plan (parallel/sequential/hybrid)
    3. Final Agent generates response
    
    Args:
        user_input: User's query
        history: Chat history for context
    
    Returns:
        Final answer as string
    """
    if history is None:
        history = []

    # Initial state
    state: AgentState = {
        "input": user_input,
        "history": history,
        "agent_results": {},
        "context": [],
        "output": "",
        "useful_outputs": {},
        "execution_errors": {},
    }

    # Step 1: Supervisor
    logger.info("=== SUPERVISOR STEP ===")
    supervisor_result = supervisor_step(state)
    state.update(supervisor_result)
    logger.info(f"Supervisor created plan: {len(state.get('execution_plan', []))} steps")

    # Step 2: MCP Executor
    logger.info("=== EXECUTOR STEP ===")
    executor_result = executor_step(state)
    state.update(executor_result)
    logger.info(f"Executor completed: {len(state.get('context', []))} context chunks")

    # Step 3: Final Agent
    logger.info("=== FINAL STEP ===")
    final_result = final_step(state)
    state.update(final_result)
    logger.info("Final Agent generated response")

    return state.get("output", "")


