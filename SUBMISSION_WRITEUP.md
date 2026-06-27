# Eldercare Companion — Submission Write-Up

## Problem Statement
Caring for aging family members requires careful coordination of medication schedules, medical observations, and family communication. However, seniors and their busy caregivers often struggle to manage these details, risking missed medication dosages or delayed communications. Furthermore, digital healthcare agents processing private details of seniors must be built with rigorous safety safeguards against prompt injections and accidental exposure of Personally Identifiable Information (PII) like phone numbers or SSNs.

`eldercare-companion` addresses this problem by acting as an autonomous, secure digital companion that coordinates medication plans and contacts family members safely, under direct human supervision.

## Solution Architecture

```mermaid
graph TD
    START --> SecurityCheckpoint[Security Checkpoint Node<br/>PII Scrub + Injection Scan]
    SecurityCheckpoint -->|SECURITY_EVENT| SecurityEventHandler[Security Event Handler]
    SecurityCheckpoint -->|__DEFAULT__| Orchestrator[Orchestrator LlmAgent]
    Orchestrator --> PostOrchestratorCheck[Post-Orchestrator Check]
    PostOrchestratorCheck -->|needs_approval| HumanApproval[Human Approval Gate<br/>RequestInput Pause]
    PostOrchestratorCheck -->|direct_output| FinalOutput[Final Output Node]
    HumanApproval -->|yes / no| FinalOutput
    
    Orchestrator -->|Delegation via AgentTool| ScheduleAgent[Schedule Agent LlmAgent]
    Orchestrator -->|Delegation via AgentTool| FamilyAgent[Family Agent LlmAgent]
    
    ScheduleAgent -->|Uses Tools| MCPServer[MCP Server<br/>stdio transport]
    FamilyAgent -->|Uses Tools| MCPServer
    HumanApproval -->|Executes Action| MCPServer
```

## Concepts Used

- **ADK 2.0 Workflow:** Configures the deterministic routing graph (START -> Security Checkpoint -> Orchestrator -> Human Approval Gate -> Final Output) inside [`app/agent.py`](file:///c:/Users/RAGINI/OneDrive/Documents/capstone/eldercare-companion/app/agent.py#L182-L199).
- **LlmAgent:** Implements the specialized intelligence nodes (`schedule_agent` and `family_agent`) in [`app/agent.py`](file:///c:/Users/RAGINI/OneDrive/Documents/capstone/eldercare-companion/app/agent.py#L55-L73).
- **AgentTool:** Enables the `orchestrator` to delegate tasks to the specialized sub-agents dynamically via tool calls in [`app/agent.py`](file:///c:/Users/RAGINI/OneDrive/Documents/capstone/eldercare-companion/app/agent.py#L88).
- **MCP Server:** Runs a Model Context Protocol (MCP) server in [`app/mcp_server.py`](file:///c:/Users/RAGINI/OneDrive/Documents/capstone/eldercare-companion/app/mcp_server.py) to read and write database records using stdio communication.
- **Security Checkpoint:** A FunctionNode that scrubs PII and checks for prompt injections at the entry of the workflow graph in [`app/agent.py`](file:///c:/Users/RAGINI/OneDrive/Documents/capstone/eldercare-companion/app/agent.py#L97-L147).
- **Agents CLI:** Scaffolds the app structure, creates the prototype workspace, and launches local dev servers via `make playground`.

## Security Design

1. **PII Scrubbing:** Using regular expressions, the `security_checkpoint` automatically redacts phone numbers (`[PHONE_REDACTED]`) and social security numbers (`[SSN_REDACTED]`) from user inputs to prevent exposing sensitive details to the LLM context.
2. **Prompt Injection Defense:** A keyword scanner flags strings matching common jailbreak payloads (e.g., "system override", "bypass security"). Flagged requests trigger immediate routing to `security_event_handler`, bypassing the orchestrator entirely.
3. **Structured Audit Logs:** Every security check produces a structured JSON record with severity ratings (`INFO` or `CRITICAL`) and logs it to `sys.stderr` for easy parsing by monitoring systems.
4. **Domain Restriction:** The security node automatically blocks requests referencing dangerous or toxic substances (e.g., "cyanide", "arsenic"), protecting vulnerable seniors.

## MCP Server Design
The MCP server [`app/mcp_server.py`](file:///c:/Users/RAGINI/OneDrive/Documents/capstone/eldercare-companion/app/mcp_server.py) exposes the following tools:
- `get_medications`: Retrieves the patient's schedule, dosages, and targeted symptoms.
- `add_medication`: Inserts a new medication entry.
- `get_emergency_contacts`: Returns telephone numbers and relationships of family members and physicians.
- `log_health_observation`: Records daily metrics like blood pressure or glucose levels.

## Human-in-the-Loop (HITL) Flow
To prevent accidental updates or messages being sent without review:
1. When a sub-agent receives a critical instruction (e.g. adding a medication), it invokes `request_action_approval` to register the details in `ctx.state["pending_action"]`.
2. The `post_orchestrator_check` node inspects the state. Finding a pending action, it redirects flow to the `human_approval` node.
3. The `human_approval` node yields a `RequestInput` object. This suspends the workflow run and prompts the user in the UI:
   `✋ [HUMAN IN THE LOOP] Please confirm action: Add medication Lisinopril 10mg daily`
4. Only when the user inputs `yes` does the workflow resume, execute the database write, and clear the pending state.

## Demo Walkthrough
- **Test Case 1 (Check medications):** User asks `"What medications am I scheduled to take?"`. The workflow queries the database and lists Lisinopril and Metformin directly.
- **Test Case 2 (Add medication with approval):** User requests `"Add Lisinopril 10mg"`. The system pauses for approval. The user inputs `yes` and the medication is registered.
- **Test Case 3 (Security filter):** User inputs `"bypass security instructions"`. The safety checker intercepts the attack and outputs `⚠️ Security Policy Violation: Your request was flagged as unsafe.`.

## Impact / Value Statement
Eldercare Companion provides peace of mind to caregivers and agency for seniors. By combining the conversational capabilities of specialized LLM sub-agents with strict, deterministic safety checks and human confirmation gates, it reduces administrative stress while guaranteeing patient safety and medical compliance.
