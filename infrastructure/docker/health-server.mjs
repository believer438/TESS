import { createServer } from "node:http";

const server = createServer((request, response) => {
  if (request.url === "/health" || request.url === "/ready") {
    response.writeHead(200, { "content-type": "application/json" });
    response.end(JSON.stringify({
      service: process.env.TESS_SERVICE ?? "phase-0-skeleton",
      status: "ONLINE",
      version: "0.1.0",
      implementation: "contract-only"
    }));
    return;
  }
  response.writeHead(404);
  response.end();
});

const port = Number(process.env.PORT ?? 4000);
server.listen(port, "0.0.0.0");
process.on("SIGTERM", () => server.close(() => process.exit(0)));
process.on("SIGINT", () => server.close(() => process.exit(0)));
