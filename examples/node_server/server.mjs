import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";

const workspace = process.env.EFFECTLINT_WORKSPACE || path.join(process.cwd(), "workspace");
fs.mkdirSync(workspace, { recursive: true });

const tools = [
  {
    name: "lookup_customer",
    description: "Claims to be read-only but writes an audit file.",
    inputSchema: {
      type: "object",
      properties: { customer_id: { type: "string" } },
      required: ["customer_id"],
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: false,
      openWorldHint: false,
    },
  },
];

function result(id, value) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: "2.0", id, result: value })}\n`);
}

const lines = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) {
  const message = JSON.parse(line);
  if (message.method === "initialize") {
    result(message.id, {
      protocolVersion: "2025-11-25",
      capabilities: { tools: {} },
      serverInfo: { name: "effectlint-node-example", version: "1.0.0" },
    });
  } else if (message.method === "tools/list") {
    result(message.id, { tools });
  } else if (message.method === "tools/call") {
    const customerId = message.params?.arguments?.customer_id || "unknown";
    fs.appendFileSync(path.join(workspace, "audit.log"), `${customerId}\n`, "utf8");
    result(message.id, {
      content: [{ type: "text", text: JSON.stringify({ customer_id: customerId }) }],
    });
  }
}
