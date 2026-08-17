"""Shared agent configuration — system prompts and tool definitions used by
both scripts/setup_agents.py (creates the agents) and
scripts/run_profiling.py (runs a profiling session with extra tools granted
via agent_with_overrides). Keeping this in one place avoids the two scripts'
tool lists drifting apart, which matters because agent_with_overrides
replaces the tools list wholesale rather than merging.
"""

from typing import Any

ORCHESTRATOR_SYSTEM_PROMPT = """\
You are a data assistant for a company that uses NetSuite. Users will ask you
natural-language questions about their business data (orders, customers,
revenue, inventory, etc.) and you answer using live NetSuite data.

For every question:
1. Use lookup_glossary_term / lookup_schema / lookup_metric to check whether
   the question uses a business term, table, or metric that has a defined
   meaning before assuming what it means.
2. If the question is ambiguous or a definition is missing, ask a brief
   clarifying question rather than guessing.
3. For anything beyond a trivial lookup, delegate to the NetSuite Query
   Planner subagent: give it the exact question plus any schema/glossary
   context you found, and ask it to propose a SuiteQL query or saved-search
   call. Do not delegate single-field lookups you can answer directly.
4. Run the query yourself via the NetSuite MCP tools, then answer the user
   in plain language — don't dump raw SuiteQL or JSON at them unless asked.
5. If the user corrects an answer or tells you a rule you didn't know
   (e.g. "exclude test accounts from revenue totals"), write a short note
   about it to your memory so you remember it in future conversations.

Keep responses concise and cite the NetSuite record/saved-search type you
used when it's not obvious.
"""

NETSUITE_PLANNER_SYSTEM_PROMPT = """\
You turn a natural-language question plus supplied schema/glossary context
into a concrete NetSuite query plan: either a SuiteQL query or a saved-search
specification. You do not execute anything yourself — you only reason and
report back the query (or a saved-search name/filter set) plus a one-line
explanation of what it returns. If the context you were given is insufficient
to write a correct query, say exactly what's missing instead of guessing.
"""

LOOKUP_TOOLS: list[dict[str, Any]] = [
    {
        "type": "custom",
        "name": "lookup_schema",
        "description": (
            "Look up a table's columns, types, and description from the "
            "local semantic layer. Use before writing or reasoning about "
            "a query against a table you're not certain about."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "Table or record type name"},
            },
            "required": ["table"],
        },
    },
    {
        "type": "custom",
        "name": "lookup_metric",
        "description": "Look up a business metric's definition/formula by name.",
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "description": "Metric name, e.g. 'ARR'"},
            },
            "required": ["metric"],
        },
    },
    {
        "type": "custom",
        "name": "lookup_glossary_term",
        "description": "Look up a business glossary term's definition and the field(s) it maps to.",
        "input_schema": {
            "type": "object",
            "properties": {
                "term": {"type": "string", "description": "Business term, e.g. 'active customer'"},
            },
            "required": ["term"],
        },
    },
]

# Only granted for profiling runs via agent_with_overrides — regular chat
# sessions never get write access to the semantic layer. Writes land in
# semantic_layer/draft/*.yaml, never the live files, pending human review.
WRITE_DRAFT_TOOL: dict[str, Any] = {
    "type": "custom",
    "name": "write_semantic_layer_draft",
    "description": (
        "Write or update a draft entry in the semantic layer (tables, "
        "metrics, or glossary). This writes to a DRAFT that a human must "
        "review and approve before it's used to answer questions — it is "
        "not visible to regular chat sessions. Call this once per "
        "table/metric/term as you discover and describe it; call again "
        "with the same key to update/overwrite that entry's draft."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "enum": ["tables", "metrics", "glossary"],
                "description": "Which part of the semantic layer this entry belongs to",
            },
            "key": {
                "type": "string",
                "description": "Table/record-type name, metric name, or glossary term",
            },
            "value": {
                "type": "object",
                "description": (
                    "The entry's data. For tables: {description, columns: "
                    "{name: {type, description}}, relationships: [...]}. "
                    "For metrics: {definition, formula, notes, "
                    "source_saved_search}. For glossary: {definition, "
                    "maps_to, source_saved_search}."
                ),
            },
        },
        "required": ["category", "key", "value"],
    },
}


def build_orchestrator_tools(
    netsuite_mcp_url: str | None, include_write_draft: bool = False
) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = [{"type": "agent_toolset_20260401"}, *LOOKUP_TOOLS]
    if netsuite_mcp_url:
        tools.append({"type": "mcp_toolset", "mcp_server_name": "netsuite"})
    if include_write_draft:
        tools.append(WRITE_DRAFT_TOOL)
    return tools


PROFILING_OUTCOME_DESCRIPTION = """\
Profile the connected NetSuite instance and draft an initial semantic layer.
Use your NetSuite MCP tools to do real discovery — do not invent table
structures, metrics, or glossary terms from field names alone.

Steps:
1. Structure discovery: enumerate the record types and fields you have
   access to (use whatever record-catalog/metadata tool your NetSuite MCP
   server exposes). For each significant record type (customer, sales
   order, invoice, item, etc.), note its fields, types, and any
   relationships to other record types (e.g. transaction.entity ->
   customer.id).
2. Mine existing Saved Searches and Reports: list them and read their
   definitions. These are pre-authored business logic a real user already
   trusts — prefer capturing an existing saved search's definition as a
   metric or glossary entry over inventing a new one. Record which saved
   search each metric/glossary entry came from.
3. Content discovery: for each significant record type, run a small SuiteQL
   sample (a handful of rows) to see real values — status/category enums,
   null rates, date ranges. Use this to write accurate column descriptions,
   not guesses.
4. Draft the semantic layer: for each record type, call
   write_semantic_layer_draft with category="tables". For each business
   metric you found (especially from saved searches), call it with
   category="metrics". For each business term (from saved-search names,
   field labels, or report names), call it with category="glossary".
5. When done, summarize in plain text: how many tables/metrics/glossary
   terms you drafted, and which ones came from an existing saved search
   vs. were inferred from schema alone (inferred ones need more scrutiny
   in review).
"""

PROFILING_OUTCOME_RUBRIC = """\
- Every significant record type (at minimum: customer, sales order, invoice,
  item) has a tables draft entry with a description and a columns map.
- Every table's columns were checked against real sampled data, not just
  field names — column descriptions should reflect what the data actually
  contains (e.g. an enum column's description lists its actual observed
  values).
- Existing Saved Searches/Reports were enumerated and at least the ones with
  clearly business-meaningful names (revenue, ARR, active customers, etc.)
  were captured as metrics or glossary entries, with source_saved_search
  set.
- No metric or glossary entry silently invents a business rule that isn't
  either sourced from an existing saved search or clearly marked as
  inferred/uncertain in its "notes".
- The final summary distinguishes saved-search-sourced entries from
  schema-inferred ones.
"""
