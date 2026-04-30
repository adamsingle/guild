"""Guild Python Library — usage examples.

Demonstrates the Guild class API introduced in Milestone 6.
Run with: python examples/library_usage.py  (requires a running Ollama instance)
"""

import asyncio
from pathlib import Path

# ---------------------------------------------------------------------------
# Example 1: Load from guild.yaml
# ---------------------------------------------------------------------------

async def example_from_config():
    """Load a pre-configured team from guild.yaml and run a task."""
    from guild import Guild

    # Point at any project directory containing a guild.yaml
    team = Guild.from_config("guild.yaml")

    result = await team.run("Research the history of fusion energy")

    print(result.output)
    print(f"\nAgents used: {list(result.agent_outputs.keys())}")
    print(f"Decisions:\n{result.decisions}")
    print(f"Tokens: {result.usage.input_tokens} in / {result.usage.output_tokens} out")


# ---------------------------------------------------------------------------
# Example 2: Build a team programmatically
# ---------------------------------------------------------------------------

async def example_programmatic():
    """Assemble a team in code — no guild.yaml required."""
    from guild import Guild

    team = Guild(
        name="Research Team",
        project_dir=Path("my-project"),
    )

    team.add_agent(
        "researcher",
        model="ollama/qwen2.5:14b",
        charter="You are a researcher. Write all findings to the wiki immediately.",
        tools=["write_wiki_page", "query_wiki", "read_file", "web_search"],
        temperature=0.4,
    )

    team.add_agent(
        "writer",
        model="claude/claude-haiku-4-5",
        charter="You are a writer. Synthesise the wiki into a clear summary.",
        tools=["query_wiki", "write_wiki_page"],
        temperature=0.6,
    )

    result = await team.run("Research fusion energy and write a summary")
    print(result.output)


# ---------------------------------------------------------------------------
# Example 3: Stream events in real time
# ---------------------------------------------------------------------------

async def example_stream():
    """Stream agent activity as it happens."""
    from guild import Guild

    team = Guild.from_config("guild.yaml")

    async for event in team.stream("Research quantum computing"):
        if event.type == "agent_start":
            print(f"\n[{event.agent}] starting...")
        elif event.type == "tool_call":
            args_preview = str(event.args)[:80]
            print(f"  → {event.tool}({args_preview})")
        elif event.type == "agent_response":
            print(f"\n[{event.agent}] done:\n{event.content[:200]}")


# ---------------------------------------------------------------------------
# Example 4: Register a custom tool
# ---------------------------------------------------------------------------

async def example_custom_tool():
    """Add a domain-specific tool and make it available to agents."""
    from guild import Guild, tool

    # Decorate any function with @tool — type hints become the JSON schema
    @tool
    def lookup_company(name: str, jurisdiction: str) -> str:
        """Look up a company in the corporate registry."""
        # In a real implementation this would query an API or database
        return f"Company: {name}, Jurisdiction: {jurisdiction}, Status: Active"

    @tool
    def get_filing(company_id: str, filing_type: str) -> str:
        """Retrieve a specific filing for a company."""
        return f"Filing {filing_type} for {company_id}: [document content here]"

    team = Guild(name="Investigation Team", project_dir=Path("investigation"))
    team.add_agent(
        "investigator",
        model="ollama/qwen2.5:14b",
        charter="You are an investigator. Use lookup_company and get_filing to build entity profiles.",
        tools=["write_wiki_page", "query_wiki", "lookup_company", "get_filing"],
    )

    team.register_tool(lookup_company)
    team.register_tool(get_filing)

    result = await team.run("Profile Meridian Holdings Ltd and document what you find")
    print(result.output)


# ---------------------------------------------------------------------------
# Example 5: Force a specific agent
# ---------------------------------------------------------------------------

async def example_agent_override():
    """Bypass coordinator routing and send a task directly to one agent."""
    from guild import Guild

    team = Guild.from_config("guild.yaml")

    # --agent equivalent: skip routing, run only this agent
    result = await team.run(
        "Review the current wiki for gaps and contradictions",
        agent="editor",
    )
    print(result.output)


if __name__ == "__main__":
    # Run example 1 by default
    asyncio.run(example_from_config())
