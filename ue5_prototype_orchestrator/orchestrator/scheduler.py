from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from orchestrator.dag import get_ready_tickets, validate_dag
from orchestrator.executor import execute_single_ticket
from orchestrator.models import TicketRecord, TicketStatus
from orchestrator.state_and_locks import HierarchicalLockManager, SharedStateStore
from orchestrator.validation import CONTRACT_SCHEMA


async def run_dag_pipeline(
    tickets: dict[str, TicketRecord],
    state_store: SharedStateStore,
    lock_manager: HierarchicalLockManager,
    dispatcher: Any,
    verifier: Any,
    contract_schema: dict[str, Any] = CONTRACT_SCHEMA,
    workspace_root: Path = Path("."),
    max_cycles: int = 1000,
    on_event: Any | None = None,
) -> dict[str, TicketStatus]:
    """Runs ready tickets in parallel until all reach a terminal or blocked state."""
    validate_dag(tickets)

    terminal_states = {
        TicketStatus.COMPLETED,
        TicketStatus.FAILED,
        TicketStatus.ESCALATED,
        TicketStatus.BLOCKED_BY_ESCALATION,
    }

    for _ in range(max_cycles):
        if all(rec.status in terminal_states for rec in tickets.values()):
            break

        ready_ids = get_ready_tickets(tickets)
        if not ready_ids:
            break

        await asyncio.gather(
            *(
                execute_single_ticket(
                    rec=tickets[tid],
                    state_store=state_store,
                    lock_manager=lock_manager,
                    dispatcher=dispatcher,
                    verifier=verifier,
                    contract_schema=contract_schema,
                    workspace_root=workspace_root,
                    on_event=on_event,
                )
                for tid in ready_ids
            )
        )

    return {tid: rec.status for tid, rec in tickets.items()}
