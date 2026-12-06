from __future__ import annotations

from orchestrator.models import TicketRecord, TicketStatus


class DagCycleError(Exception):
    """Raised when ticket dependencies contain a cycle."""


class MissingDependencyError(Exception):
    """Raised when a ticket references a dependency ID not present in the ticket map."""


def validate_dag(tickets: dict[str, TicketRecord]) -> None:
    """Validates that all dependency references exist and the graph has no cycles."""
    for ticket_id, rec in tickets.items():
        for dep_id in rec.contract.get("dependencies", []):
            if dep_id not in tickets:
                raise MissingDependencyError(
                    f"Ticket '{ticket_id}' depends on unknown ticket '{dep_id}'."
                )

    visit_state: dict[str, int] = {tid: 0 for tid in tickets}

    def _dfs(node_id: str) -> None:
        visit_state[node_id] = 1
        for dep_id in tickets[node_id].contract.get("dependencies", []):
            state = visit_state[dep_id]
            if state == 1:
                raise DagCycleError(
                    f"Cycle detected involving ticket '{node_id}' and dependency '{dep_id}'."
                )
            if state == 0:
                _dfs(dep_id)
        visit_state[node_id] = 2

    for tid in tickets:
        if visit_state[tid] == 0:
            _dfs(tid)


def get_ready_tickets(tickets: dict[str, TicketRecord]) -> list[str]:
    """Returns IDs of PENDING tickets whose dependencies are all COMPLETED."""
    validate_dag(tickets)
    ready: list[str] = []
    for ticket_id, rec in tickets.items():
        if rec.status != TicketStatus.PENDING:
            continue
        deps = list(rec.contract.get("dependencies", []))
        if all(tickets[dep_id].status == TicketStatus.COMPLETED for dep_id in deps):
            ready.append(ticket_id)
    return ready
