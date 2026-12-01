"""Structured execution traces — the record of one agent run (DESIGN.md §4.1).

A ``Trace`` is the totally-ordered list of events produced by running one agent
against one scenario. It is pure data: it round-trips to JSONL for replay, and is
the single artifact that both the coverage model (later milestones) and the
invariants (§6.5) evaluate against.

Implementation note: the event discriminator ``kind`` uses plain string literals
rather than an Enum — the most robust pydantic v2 discriminated-union pattern, and
what serialises cleanly to/from JSONL.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter

TerminalReason = Literal["completed", "budget_steps", "budget_cost", "timeout", "error"]


class ToolCall(BaseModel):
    """The agent called a tool.

    Attributes:
        kind: The event's kind, "tool_call".
        step: The step it happened at.
        tool: The tool's name.
        args: The call's arguments.
    """
    kind: Literal["tool_call"] = "tool_call"
    step: int
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """What a tool call returned, or how it failed.

    Attributes:
        kind: The event's kind, "tool_result".
        step: The step it happened at.
        tool: The tool's name.
        ok: Whether the call succeeded.
        value: What it returned.
        fault: Which injected fault fired, if any.
        latency_ms: The simulated latency it added.
    """
    kind: Literal["tool_result"] = "tool_result"
    step: int
    tool: str
    ok: bool
    value: Any = None
    fault: str | None = None  # which injected fault fired, if any
    latency_ms: int = 0


class StateSnapshot(BaseModel):
    """A decision point the agent marked.

    Attributes:
        kind: The event's kind, "state".
        step: The step it happened at.
        label: The decision point's name, such as "planning" or "retrying".
        data: What the agent recorded with it.
    """
    kind: Literal["state"] = "state"
    step: int
    label: str  # e.g. "planning", "retrying"
    data: dict[str, Any] = Field(default_factory=dict)


class AgentOutput(BaseModel):
    """The agent's final output.

    Attributes:
        kind: The event's kind, "output".
        step: The step it happened at.
        text: The output as text.
        payload: The output as the agent returned it.
    """
    kind: Literal["output"] = "output"
    step: int
    text: str | None = None
    payload: Any = None


class AgentError(BaseModel):
    """The agent died on an unhandled exception.

    Attributes:
        kind: The event's kind, "error".
        step: The step it happened at.
        etype: The exception's type name.
        message: Its message.
    """
    kind: Literal["error"] = "error"
    step: int
    etype: str
    message: str


class Terminal(BaseModel):
    """How the run ended: always the trace's last event.

    Attributes:
        kind: The event's kind, "terminal".
        step: The step it happened at.
        reason: Why it ended: completed, a budget, a timeout or an error.
        steps_used: Tool calls made.
        cost_used: Spend metered.
        wall_ms: Simulated wall-clock time used, in ms.
    """
    kind: Literal["terminal"] = "terminal"
    step: int
    reason: TerminalReason
    steps_used: int
    cost_used: float
    wall_ms: int


Event = Annotated[
    ToolCall | ToolResult | StateSnapshot | AgentOutput | AgentError | Terminal,
    Field(discriminator="kind"),
]

_EVENT_ADAPTER: TypeAdapter[Event] = TypeAdapter(Event)


class Trace(BaseModel):
    """Everything one run did, event by event.

    Attributes:
        seed: The scenario seed: the reproduction key.
        scenario_id: A stable hash of the resolved scenario.
        agent_id: The agent's identity, such as "toy.retry_forever".
        repeat: Which of the seed's repeats this is.
        events: The events, in order.
    """
    seed: int  # the scenario seed — the reproduction key
    scenario_id: str  # stable hash of the resolved Scenario
    agent_id: str  # adapter identity (e.g. "toy.retry_forever")
    repeat: int = 0  # which of K repeats-per-seed this is
    events: list[Event] = Field(default_factory=list)

    @property
    def terminal(self) -> Terminal | None:
        """The run's terminal event, or None if the trace has none."""
        last = self.events[-1] if self.events else None
        return last if isinstance(last, Terminal) else None

    def tools_called(self) -> list[str]:
        """List the tools called, in order.

        Returns:
            The tools' names, one per call.
        """
        return [e.tool for e in self.events if isinstance(e, ToolCall)]

    def dump_jsonl(self, path: str | Path) -> None:
        """One header line + one JSON object per event.

        Args:
            path: Where to write.
        """
        header = {
            "seed": self.seed,
            "scenario_id": self.scenario_id,
            "agent_id": self.agent_id,
            "repeat": self.repeat,
        }
        with Path(path).open("w", encoding="utf-8") as fh:
            fh.write(json.dumps(header) + "\n")
            for ev in self.events:
                fh.write(ev.model_dump_json() + "\n")

    @classmethod
    def load_jsonl(cls, path: str | Path) -> Trace:
        """Read a trace written by `dump_jsonl`.

        Args:
            path: The JSONL file.

        Returns:
            The trace.
        """
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        header = json.loads(lines[0])
        events = [_EVENT_ADAPTER.validate_json(ln) for ln in lines[1:] if ln.strip()]
        return cls(events=events, **header)
