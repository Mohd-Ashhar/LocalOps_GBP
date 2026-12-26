const VERSION = "2026-07-28"; // of the MCP specification

/**
 * Uses one tool of the MCP server, as an AI assistant would.
 * @param {import("@playwright/test").APIRequestContext} request
 * @param {string} server the address, such as http://127.0.0.1:8100/mcp
 * @param {string} token
 * @param {string} name
 * @param {Record<string, unknown>} given
 */
export async function callTool(request, server, token, name, given = {}) {
  const answer = await request.post(server, {
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": VERSION,
      "Mcp-Method": "tools/call",
      "Mcp-Name": name,
    },
    data: {
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: {
        name,
        arguments: given,
        _meta: {
          "io.modelcontextprotocol/protocolVersion": VERSION,
          "io.modelcontextprotocol/clientInfo": { name: "localops-demo", version: "1" },
          "io.modelcontextprotocol/clientCapabilities": {},
        },
      },
    },
  });
  return { status: answer.status(), result: answer.ok() ? (await answer.json()).result : null };
}
