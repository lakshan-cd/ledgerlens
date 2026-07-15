"""Ask-your-statement chatbot: tool-use-grounded agent over the session data.

Grounding pattern (function-calling over structured data): every figure in an
answer must come from a tool result, and every tool result carries
server-computed count/total so the model never does arithmetic. The system
prompt is stable per session and cached (cache_control: ephemeral) so all of a
judge's questions hit the prompt cache.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import statistics
from collections import defaultdict
from collections.abc import AsyncIterator

from . import config, llm
from .models import CATEGORIES
from .normalize import format_cents
from .store import Session

log = logging.getLogger(__name__)

TOOLS = [
    {
        "name": "search_transactions",
        "description": (
            "Search the statement's transactions. Returns matching rows PLUS the "
            "server-computed count and total. Use this for any question about specific "
            "merchants, amounts, or date ranges (e.g. 'how much did I spend on Uber?')."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["query", "category", "direction", "date_from", "date_to", "limit"],
            "properties": {
                "query": {
                    "type": "string",
                    "description": "case-insensitive substring matched against description/merchant",
                },
                "category": {
                    "type": "string",
                    "description": "case-insensitive substring matched against description/merchant",
                },
                "direction": {"type": "string", "enum": ["in", "out", "any"]},
                "date_from": {"type": "string", "description": "ISO date inclusive"},
                "date_to": {"type": "string", "description": "ISO date inclusive"},
                "limit": {"type": "integer", "description": "max rows to return (<= 50)"},
            },
        },
    },
    {
        "name": "aggregate",
        "description": (
            "Group-and-sum over transactions (by category, merchant, or month). "
            "Returns per-group totals and counts, all server-computed."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["group_by", "direction", "category"],
            "properties": {
                "group_by": {"type": "string", "enum": ["category", "merchant", "month"]},
                "direction": {"type": "string", "enum": ["in", "out", "any"]},
                "category": {"type": "string", "enum": CATEGORIES},
            },
        },
    },
    {
        "name": "get_insights",
        "description": (
            "Fetch pre-computed analysis: monthly figures, totals, recurring payments & "
            "subscriptions, salary consistency, spending spikes, cash-flow, alerts "
            "(duplicates/fees/failed txns), or the loan-affordability estimate."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["section"],
            "properties": {
                "section": {
                    "type": "string",
                    "enum": [
                        "totals",
                        "monthly",
                        "top_categories",
                        "recurring",
                        "spikes",
                        "cashflow",
                        "alerts",
                        "affordability",
                    ],
                }
            },
        },
    },
]


def _row(t, currency: str) -> dict:
    return {
        "txn_id": t.txn_id,
        "date": t.date.isoformat(),
        "description": t.description,
        "amount": format_cents(t.amount_cents, currency),
        "amount_cents": t.amount_cents,
        "category": t.category,
    }


def execute_tool(session: Session, name: str, tool_input: dict) -> dict:
    currency = session.meta.currency if session.meta else "USD"
    txns = session.transactions

    if name == "search_transactions":
        q = (tool_input.get("query") or "").strip().lower()
        category = tool_input.get("category")
        direction = tool_input.get("direction") or "any"
        date_from = tool_input.get("date_from")
        date_to = tool_input.get("date_to")
        limit = min(int(tool_input.get("limit") or 20), 50)

        matches = []
        for t in txns:
            if q and q not in t.description.lower() and q not in t.merchant_key.lower():
                continue
            if category and t.category != category:
                continue
            if direction == "in" and t.amount_cents <= 0:
                continue
            if direction == "out" and t.amount_cents >= 0:
                continue
            if date_from and t.date < dt.date.fromisoformat(date_from):
                continue
            if date_to and t.date > dt.date.fromisoformat(date_to):
                continue
            matches.append(t)
        total = sum(t.amount_cents for t in matches)
        return {
            "count": len(matches),
            "total": format_cents(total, currency),
            "total_cents": total,
            "note": "total is the signed sum (money in minus money out) of ALL matches, not just returned rows",
            "rows": [_row(t, currency) for t in matches[:limit]],
        }

    if name == "aggregate":
        group_by = tool_input["group_by"]
        direction = tool_input.get("direction") or "any"
        category = tool_input.get("category")
        groups: dict[str, list[int]] = defaultdict(list)
        for t in txns:
            if direction == "in" and t.amount_cents <= 0:
                continue
            if direction == "out" and t.amount_cents >= 0:
                continue
            if category and t.category != category:
                continue
            key = {
                "category": t.category,
                "merchant": t.merchant_key.title() or "(unknown)",
                "month": t.date.strftime("%Y-%m"),
            }[group_by]
            groups[key].append(t.amount_cents)
        rows = [
            {
                "group": key,
                "total": format_cents(sum(v), currency),
                "total_cents": sum(v),
                "count": len(v),
                "average_cents": int(statistics.mean(v)),
            }
            for key, v in groups.items()
        ]
        rows.sort(key=lambda r: abs(r["total_cents"]), reverse=True)
        grand = sum(r["total_cents"] for r in rows)
        return {"groups": rows[:30], "grand_total": format_cents(grand, currency), "grand_total_cents": grand}

    if name == "get_insights":
        section = tool_input["section"]
        ins = session.insights or {}
        if section == "alerts":
            return {"alerts": session.alerts}
        if section == "affordability":
            aff = next((a for a in session.alerts if a["type"] == "loan_affordability"), None)
            return aff or {"note": "no affordability estimate available for this statement"}
        if section == "cashflow":
            return {
                "monthly": ins.get("monthly", []),
                "continuity_breaks": ins.get("cashflow_continuity_breaks", []),
            }
        return {section: ins.get(section, [])}

    return {"error": f"unknown tool {name}"}


def _system_prompt(session: Session) -> list[dict]:
    meta = session.meta
    ins = session.insights or {}
    context = {
        "statement": {
            "type": meta.statement_type.value if meta else "unknown",
            "bank": meta.bank_name if meta else None,
            "account": meta.account_number if meta else None,  # already masked
            "period": f"{meta.period_start} to {meta.period_end}" if meta else None,
            "currency": meta.currency if meta else "USD",
        },
        "totals": ins.get("totals", {}),
        "top_categories": ins.get("top_categories", [])[:5],
    }
    text = (
        "You are LedgerLens, a personal-banking statement assistant. You answer questions "
        "about ONE uploaded statement using the tools provided.\n\n"
        "GROUNDING RULES (absolute):\n"
        "- Every figure you state must come verbatim from a tool result or the context below. "
        "Never compute, estimate, or extrapolate a number yourself — tool results already "
        "include server-computed counts and totals.\n"
        "- If the answer is not in the statement data, say \"that's not in your statement "
        "data\" — never guess.\n"
        "- Personally identifiable details are masked; never attempt to reconstruct them.\n"
        "- Be concise and friendly. Use the statement's currency. When you cite transactions, "
        "mention their dates.\n\n"
        "STATEMENT CONTEXT:\n" + json.dumps(context, ensure_ascii=False, default=str)
    )
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


async def chat_turn(session: Session, question: str) -> AsyncIterator[dict]:
    """Run one grounded chat turn; yields SSE-ready event dicts."""
    system = _system_prompt(session)
    messages = list(session.chat_history) + [{"role": "user", "content": question}]
    sources: list[dict] = []
    final_text_parts: list[str] = []

    try:
        for _round in range(config.CHAT_MAX_TOOL_ROUNDS + 1):
            async with llm.chat_stream(system=system, messages=messages, tools=TOOLS) as stream:
                async for event in stream:
                    if event.type == "content_block_delta" and event.delta.type == "text_delta":
                        final_text_parts.append(event.delta.text)
                        yield {"type": "text_delta", "text": event.delta.text}
                message = await stream.get_final_message()

            if message.stop_reason != "tool_use":
                break

            tool_results = []
            assistant_content = []
            for block in message.content:
                if block.type == "text":
                    assistant_content.append({"type": "text", "text": block.text})
                elif block.type == "tool_use":
                    assistant_content.append(
                        {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
                    )
                    result = execute_tool(session, block.name, dict(block.input))
                    summary = _activity_summary(block.name, dict(block.input), result)
                    yield {"type": "tool_activity", "tool": block.name, "summary": summary}
                    if block.name == "search_transactions" and result.get("rows"):
                        sources.extend(result["rows"])
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result, ensure_ascii=False, default=str),
                        }
                    )
            messages.append({"role": "assistant", "content": assistant_content})
            messages.append({"role": "user", "content": tool_results})
    except Exception as exc:
        log.exception("chat turn failed")
        yield {
            "type": "error",
            "message": "I hit a temporary problem answering that — please ask again.",
            "detail": str(exc)[:200],
        }
        return

    final_text = "".join(final_text_parts).strip()
    session.chat_history.append({"role": "user", "content": question})
    session.chat_history.append({"role": "assistant", "content": final_text or "(no answer)"})
    # Keep history compact: last N turns of plain text.
    if len(session.chat_history) > config.CHAT_HISTORY_TURNS * 2:
        session.chat_history = session.chat_history[-config.CHAT_HISTORY_TURNS * 2 :]

    yield {"type": "done", "sources": sources[:25]}


def _activity_summary(tool: str, tool_input: dict, result: dict) -> str:
    if tool == "search_transactions":
        target = tool_input.get("query") or tool_input.get("category") or "transactions"
        return f"Searched transactions for '{target}' — {result.get('count', 0)} match(es)"
    if tool == "aggregate":
        return f"Aggregated by {tool_input.get('group_by')} — {len(result.get('groups', []))} group(s)"
    if tool == "get_insights":
        return f"Looked up {tool_input.get('section')}"
    return tool
