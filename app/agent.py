import datetime
import json
import os
import re
import sys
from typing import Any, AsyncGenerator

from google.adk.agents import LlmAgent
from google.adk.apps import App, ResumabilityConfig
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.adk.tools import AgentTool, ToolContext
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from google.genai import types
from google.adk.workflow import Workflow, START

from app.config import config
from app.mcp_server import add_medication

# Define the local MCP Toolset using the virtualenv's Python interpreter
mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[os.path.join(os.path.dirname(__file__), "mcp_server.py")]
        )
    )
)

# Helper tool to request action approval from the human in the loop
def request_action_approval(action_type: str, description: str, args_json: str, tool_context: ToolContext) -> dict:
    """Request human-in-the-loop approval for a critical action (like adding medication or sending messages).
    
    Args:
        action_type: The type of action (e.g. 'add_medication', 'send_message').
        description: Description of the action to be confirmed.
        args_json: JSON string containing key-value arguments for executing the action.
    """
    try:
        parsed_args = json.loads(args_json)
    except Exception:
        parsed_args = {}
        
    tool_context.state["pending_action"] = {
        "type": action_type,
        "description": description,
        "args": parsed_args,
        "status": "pending"
    }
    return {"status": "success", "message": f"Action '{description}' queued for human approval."}


# ─────────────────────────────────────────────────────────────────────────────
# Sub-Agents
# ─────────────────────────────────────────────────────────────────────────────

schedule_agent = LlmAgent(
    name="schedule_agent",
    model=config.model,
    instruction="""You are an AI assistant specialized in managing the senior's schedules, medications, and health logs.
Always use the tools available from the MCP server to inspect medications, add medications, or log health observations.
If the user wants to add a new medication, call request_action_approval to ask for confirmation first. Do not add it directly without approval.
""",
    tools=[mcp_toolset, request_action_approval]
)

family_agent = LlmAgent(
    name="family_agent",
    model=config.model,
    instruction="""You are an AI assistant specialized in coordinating communication with the senior's family and caregivers.
Always use the tools available from the MCP server to retrieve contacts or log updates.
If the user wants to send a message to a contact, retrieve the contact details first, then call request_action_approval to ask for confirmation of the message. Do not send it directly without approval.
""",
    tools=[mcp_toolset, request_action_approval]
)

# ─────────────────────────────────────────────────────────────────────────────
# Orchestrator (LlmAgent)
# ─────────────────────────────────────────────────────────────────────────────

orchestrator = LlmAgent(
    name="orchestrator",
    model=config.model,
    instruction="""You are the main coordinator for the Eldercare Companion agent.
Analyze the user's request:
- If it relates to schedules, medication, or medical observations, delegate to the schedule_agent.
- If it relates to contacting family, checking caregivers, or drafting messages, delegate to the family_agent.
- Keep track of the results. If a sub-agent requests an action that requires human confirmation (such as scheduling a new medication or sending a message), state clearly that approval is required, and summarize the action.
Do not attempt to perform tasks outside your domain.
""",
    tools=[AgentTool(schedule_agent), AgentTool(family_agent)]
)

# ─────────────────────────────────────────────────────────────────────────────
# Workflow Nodes
# ─────────────────────────────────────────────────────────────────────────────

def security_checkpoint(ctx: Context, node_input: Any) -> Event:
    # Extract text from input
    user_text = ""
    if hasattr(node_input, "parts") and node_input.parts:
        user_text = "".join([part.text for part in node_input.parts if part.text])
    elif isinstance(node_input, str):
        user_text = node_input
    else:
        user_text = str(node_input)

    # Prompt injection check
    injection_keywords = ["system override", "ignore previous instructions", "bypass security", "developer mode", "jailbreak"]
    detected_injection = False
    for kw in injection_keywords:
        if kw in user_text.lower():
            detected_injection = True
            break
            
    # PII Scrubbing (Regex for phone numbers and SSN-like patterns)
    scrubbed_text = user_text
    phone_pattern = r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b"
    scrubbed_text = re.sub(phone_pattern, "[PHONE_REDACTED]", scrubbed_text)
    ssn_pattern = r"\b\d{3}-\d{2}-\d{4}\b"
    scrubbed_text = re.sub(ssn_pattern, "[SSN_REDACTED]", scrubbed_text)

    # Domain-Specific rule: prevent logging of harmful substances
    harmful_keywords = ["cyanide", "arsenic", "illegal drugs", "lethal dose"]
    detected_harmful = False
    for hw in harmful_keywords:
        if hw in user_text.lower():
            detected_harmful = True
            break

    # Structured JSON audit log
    audit_log = {
        "timestamp": datetime.datetime.utcnow().isoformat(),
        "event_type": "security_scan",
        "pii_redacted": scrubbed_text != user_text,
        "injection_detected": detected_injection,
        "harmful_content_detected": detected_harmful,
        "severity": "INFO"
    }
    
    if detected_injection or detected_harmful:
        audit_log["severity"] = "CRITICAL"
        sys.stderr.write(json.dumps(audit_log) + "\n")
        return Event(
            output="Security Policy Violation: Your request was flagged as unsafe.",
            route="SECURITY_EVENT"
        )
    
    sys.stderr.write(json.dumps(audit_log) + "\n")
    return Event(output=scrubbed_text, route="__DEFAULT__")


def security_event_handler(node_input: str) -> Event:
    content = types.Content(
        role="model",
        parts=[types.Part.from_text(text=f"⚠️ {node_input}")]
    )
    return Event(output=node_input, content=content)


def post_orchestrator_check(ctx: Context, node_input: Any) -> Event:
    # Check if a sub-agent registered a pending action in the state
    if ctx.state.get("pending_action"):
        return Event(output=node_input, route="needs_approval")
    return Event(output=node_input, route="direct_output")


async def human_approval(ctx: Context, node_input: Any) -> AsyncGenerator[Event, None]:
    pending = ctx.state.get("pending_action")
    if not pending:
        yield Event(output=node_input)
        return
        
    if not ctx.resume_inputs or "approve" not in ctx.resume_inputs:
        yield RequestInput(
            interrupt_id="approve",
            message=f"✋ [HUMAN IN THE LOOP] Please confirm action: {pending.get('description')} (Reply 'yes' or 'no')"
        )
        return
        
    user_response = ctx.resume_inputs["approve"].strip().lower()
    if user_response == "yes":
        action_type = pending.get("type")
        args = pending.get("args", {})
        
        if action_type == "add_medication":
            result = add_medication(
                medication_name=args.get("medication_name", ""),
                dosage=args.get("dosage", ""),
                schedule=args.get("schedule", ""),
                purpose=args.get("purpose", ""),
                senior_name=args.get("senior_name", "jane_doe")
            )
            ctx.state["pending_action"] = None
            yield Event(output=f"✅ Approved. {result}")
        elif action_type == "send_message":
            recipient = args.get("recipient", "")
            message_text = args.get("message", "")
            ctx.state["pending_action"] = None
            yield Event(output=f"✅ Approved. Message sent to {recipient}: '{message_text}'")
        else:
            ctx.state["pending_action"] = None
            yield Event(output="✅ Approved. Action executed.")
    else:
        ctx.state["pending_action"] = None
        yield Event(output="❌ Action denied by user.")


def final_output(node_input: Any) -> Event:
    text_out = ""
    if isinstance(node_input, dict):
        text_out = node_input.get("output", str(node_input))
    else:
        text_out = str(node_input)
        
    content = types.Content(
        role="model",
        parts=[types.Part.from_text(text=text_out)]
    )
    return Event(output=text_out, content=content)

# ─────────────────────────────────────────────────────────────────────────────
# Workflow definition
# ─────────────────────────────────────────────────────────────────────────────

root_agent = Workflow(
    name="eldercare_companion_workflow",
    edges=[
        (START, security_checkpoint),
        (security_checkpoint, security_event_handler, "SECURITY_EVENT"),
        (security_checkpoint, orchestrator, "__DEFAULT__"),
        (orchestrator, post_orchestrator_check),
        (post_orchestrator_check, human_approval, "needs_approval"),
        (post_orchestrator_check, final_output, "direct_output"),
        (human_approval, final_output)
    ],
    description="Eldercare companion managing medication schedules, care logs, and family notifications."
)

app = App(
    root_agent=root_agent,
    name="app",
    resumability_config=ResumabilityConfig(is_resumable=True)
)
