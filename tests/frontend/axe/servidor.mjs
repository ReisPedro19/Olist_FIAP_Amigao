// Servidor estático mínimo para Prototipo/, usado pelos scripts de navegador (axe e
// comportamento). Os módulos ES e o sprite SVG precisam de HTTP, não de file://.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = fileURLToPath(new URL("../../../Prototipo/", import.meta.url));
const TIPOS = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".woff2": "font/woff2" };

export async function iniciarServidor() {
  const servidor = createServer(async (req, res) => {
    const caminho = normalize(join(RAIZ, decodeURIComponent(new URL(req.url, "http://x").pathname)));
    if (!caminho.startsWith(RAIZ)) return res.writeHead(403).end();
    try {
      const corpo = await readFile(caminho);
      res.writeHead(200, { "content-type": TIPOS[extname(caminho)] ?? "application/octet-stream" }).end(corpo);
    } catch {
      res.writeHead(404).end();
    }
  });
  await new Promise((ok) => servidor.listen(0, "127.0.0.1", ok));
  return { servidor, origem: `http://127.0.0.1:${servidor.address().port}` };
}
