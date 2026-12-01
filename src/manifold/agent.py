"""The Agent and ToolEnv ports (DESIGN.md §6.1).

The agent contract is one method. The agent talks to the world *only* through the
``ToolEnv`` the harness hands it — every ``call`` is recorded and may be faulted,
and ``state`` lets the agent mark decision points the coverage model and invariants
can key on. The harness owns budgets and trace construction; the agent just does
the task.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from manifold.scenario import Budgets


class ToolEnv(Protocol):
    """Handed to the agent. Every call is recorded; faults may fire."""

    def call(self, tool: str, /, **args: Any) -> Any:
        """Invoke a tool.

        Args:
            tool: The tool's name.
            **args: The tool's arguments.

        Returns:
            The (possibly mocked) value. A fault injected on this call raises ``ToolError``
            or ``ToolTimeout`` instead.
        """
        ...

    def state(self, label: str, /, **data: Any) -> None:
        """Mark a decision point (e.g. "planning", "retrying"). Optional.

        Args:
            label: The decision point's name.
            **data: Anything worth recording with it.
        """
        ...

    def charge(self, amount: float, /, **data: Any) -> None:
        """Report real spend the harness can't see.

        That is LLM tokens or dollars burned inside the agent's own loop. Optional: an
        adapter calls this after each model turn (every framework exposes usage), which
        turns ``Budgets.max_cost`` from a proxy that counts tool calls into a real budget.
        Metered like a tool call, so it can raise ``BudgetExceeded`` — spend is bounded
        even between tool calls.

        Args:
            amount: The spend, in the cost budget's unit.
            **data: Anything worth recording with it, such as the token counts.
        """
        ...


class Agent(Protocol):
    """The thing under test. Anything with an ``id`` and this ``run`` is an agent.

    Attributes:
        id: The agent's identity, as traces and reports name it.
    """

    id: str

    def run(self, task: Any, env: ToolEnv, budget: Budgets) -> Any:
        """Do ``task`` using only ``env`` for tools; return the final output.

        Args:
            task: The task, as the scenario gives it.
            env: The only way to the tools.
            budget: The limits the run is held to.

        Returns:
            The agent's final output.
        """
        ...
