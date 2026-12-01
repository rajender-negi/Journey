"""MCP server: policy. Hybrid search over the policy documents, reranked (1·10 Retrieval)."""
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from ..retrieval.search import search

server = MCPServer("policy", instructions="Search the store's return, refund, billing and shipping policies.")


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def policy_search(query: str) -> dict:
    """Search the store policies (returns, electronics, refunds, billing, duplicate charges, shipping, damaged items).
    Returns the best matching sections with their source. Quote the source when you state a policy to the customer.
    Write the query as a short question, for example 'electronics return window'."""
    return {"results": search(query)}


if __name__ == "__main__":
    server.run("stdio")
