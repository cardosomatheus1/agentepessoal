"""O conector do Claude (27/11, Matheus: "Precisando conectar o claude duet a essa maquina do hermes"; liberou
consultar, falar com o Hermes, mexer no Instagram e na prospecção, com "endereço secreto"):
- sem o segredo no caminho, 404; com ele, o servidor MCP responde e lista as ferramentas liberadas;
- leitura marcada como leitura; mudança só com motivo, pelo helper, com AUTOR "operador: claude duet: <motivo>" e o
  AUTOR de volta depois;
- o repasse fixo (Lambda) só deixa passar /conector/ e relê o endereço do túnel quando ele falha.
Roda da raiz: python3 infra/vm/tests/test_conector.py (a parte do servidor de verdade precisa de mcp 2.x e httpx)."""
import asyncio
import importlib.util
import json
import sys
import types
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
falhas = []


def checa(cond, msg):
    if not cond:
        falhas.append(msg)


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nome] = m
    spec.loader.exec_module(m)
    return m


C = carregar("conector_teste", RAIZ / "infra/vm/hermes/conector/conector.py")

# --- 1. mudança só com motivo, pelo helper, com o autor certo e devolvido
vistos = []
falso = types.SimpleNamespace(AUTOR={"quem": "agente"})
falso.segurar = lambda i, m: vistos.append(("segurar", i, falso.AUTOR["quem"])) or {"ok": True, "id": i}
falso.cancelar = lambda i, m: vistos.append(("cancelar", i, falso.AUTOR["quem"])) or {"ok": True, "id": i}
falso.agenda_proxima = lambda d: {"dias": [], "vazios": [], "pedido": d}
C.conteudo = lambda: falso
r = json.loads(C.instagram_segurar("p1", "Matheus pediu para segurar o story"))
checa(r["ok"] and vistos[-1] == ("segurar", "p1", "operador: claude duet: Matheus pediu para segurar o story"),
      f"segurar passa pelo helper com o autor do conector: {vistos}")
checa(falso.AUTOR["quem"] == "agente", "o AUTOR volta ao que era")
try:
    C.instagram_cancelar("p1", "")
    checa(False, "cancelar sem motivo não pode")
except ValueError:
    checa(falso.AUTOR["quem"] == "agente" and len(vistos) == 1, "sem motivo nada muda")
checa(json.loads(C.instagram_agenda(99))["pedido"] == 30, "a agenda olha no máximo 30 dias")

pros = types.SimpleNamespace(AUTOR={"quem": "agente"}, ETAPAS=("novo", "lead", "demo"))
pros.carregar = lambda login: {"leads": [{"id": "a", "handle": "pizzaria_boa", "etapa": "lead", "historico": [{"texto": "oi"}]},
                                         {"id": "b", "handle": "doce_lar", "etapa": "novo"}]}
pros.mudar_etapa = lambda login, lid, etapa, nota, onde: {"id": lid, "etapa": etapa, "autor": pros.AUTOR["quem"]}
pros.assumir_lead = lambda login, lid: None
C.prospeccao = lambda: pros
l = json.loads(C.prospeccao_leads(etapa="lead"))
checa(l["total"] == 1 and l["leads"][0]["handle"] == "pizzaria_boa" and l["leads"][0]["ultimo"] == "oi", f"filtro por etapa: {l}")
checa(json.loads(C.prospeccao_leads(busca="@doce"))["leads"][0]["id"] == "b", "busca pelo @")
checa("erro" in json.loads(C.prospeccao_etapa("a", "cliente-vip", "x", "Matheus mandou mudar")), "etapa que não existe é recusada")
checa(json.loads(C.prospeccao_assumir("zz", "Matheus vai falar ele mesmo")) == {"erro": "lead não existe"}, "lead que não existe")

# --- 2. o Hermes: esperando ok e terminado
checa(json.loads(C._estado_run({"status": "waiting_for_approval", "approval": {"x": 1}}, "r1"))["estado"] == "esperando ok",
      "pedido de ok vira aviso para aprovar pelo celular")
checa(json.loads(C._estado_run({"status": "completed", "output": "feito"}, "r1"))["resposta"] == "feito", "resposta do Hermes")
checa(json.loads(C._estado_run({"status": "running"}, "r1"))["estado"] == "trabalhando", "trabalhando devolve o id")


# --- 3. o segredo do caminho
async def chamar(app, caminho):
    enviados = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        enviados.append(m)
    await app({"type": "http", "path": caminho, "raw_path": caminho.encode(), "method": "GET", "headers": []}, receive, send)
    return enviados


passou = []


async def interno(scope, receive, send):
    passou.append(scope["path"])
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})

S = "a" * 64
app = C.com_segredo(interno, S)
for caminho in ("/mcp", "/conector/x/mcp", f"/conector/{'b' * 64}/mcp", f"/conector/{S}x/mcp", "/conector/"):
    r = asyncio.run(chamar(app, caminho))
    checa(r[0]["status"] == 404, f"sem o segredo certo, 404: {caminho[:30]}")
r = asyncio.run(chamar(app, f"/conector/{S}/mcp"))
checa(r[0]["status"] == 200 and passou == ["/mcp"], f"com o segredo passa, sem ele no caminho interno: {passou}")
checa(asyncio.run(chamar(C.com_segredo(interno, "curto"), "/conector/curto/mcp"))[0]["status"] == 404, "segredo curto nunca vale")

# --- 4. o servidor de verdade (mcp 2.x): lista as ferramentas, leitura marcada, e uma chamada
try:
    import httpx  # noqa: F401
    from mcp.server.mcpserver import MCPServer  # noqa: F401
    TEM_MCP = True
except ImportError:
    TEM_MCP = False
if TEM_MCP:
    from mcp.server.transport_security import TransportSecuritySettings

    async def servidor_real():
        import httpx
        inner = C.servidor().streamable_http_app(streamable_http_path="/mcp", json_response=True, stateless_http=True,
                                                 transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
        asgi = C.com_segredo(inner, S)
        cab = {"accept": "application/json, text/event-stream", "content-type": "application/json",
               "mcp-protocol-version": "2025-06-18"}
        async with inner.router.lifespan_context(inner):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi), base_url="https://x") as cli:
                ini = await cli.post(f"/conector/{S}/mcp", headers=cab, json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "teste", "version": "1"}}})
                lista = await cli.post(f"/conector/{S}/mcp", headers=cab, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                chamada = await cli.post(f"/conector/{S}/mcp", headers=cab, json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "instagram_agenda", "arguments": {"dias": 3}}})
                fora = await cli.post(f"/conector/{'c' * 64}/mcp", headers=cab, json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
                return ini, lista, chamada, fora

    ini, lista, chamada, fora = asyncio.run(servidor_real())
    checa(ini.status_code == 200 and "hermes-matheus" in ini.text, f"initialize: {ini.status_code} {ini.text[:200]}")
    ferr = {t["name"]: t for t in lista.json()["result"]["tools"]}
    esperadas = {"cerebro_buscar", "instagram_agenda", "instagram_calendario", "instagram_segurar", "instagram_remarcar",
                 "instagram_cancelar", "prospeccao_leads", "prospeccao_painel", "prospeccao_assumir", "prospeccao_devolver",
                 "prospeccao_etapa", "tarefas", "hermes_pedir", "hermes_resultado"}
    checa(set(ferr) == esperadas, f"as ferramentas liberadas, nem mais nem menos: {sorted(ferr)}")
    checa(ferr["instagram_agenda"]["annotations"]["readOnlyHint"] is True and ferr["instagram_cancelar"]["annotations"]["destructiveHint"] is True,
          "leitura marcada como leitura; cancelar marcado como destrutivo")
    checa(json.loads(chamada.json()["result"]["content"][0]["text"])["pedido"] == 3, f"chamada de ferramenta: {chamada.text[:300]}")
    checa(fora.status_code == 404, "segredo errado no servidor de verdade: 404")
else:
    print("(sem mcp 2.x/httpx aqui: o servidor de verdade não foi testado)")

# --- 5. o repasse fixo (Lambda)
L = carregar("lambda_teste", RAIZ / "infra/vm/hermes/conector/lambda_repasse.py")
checa(L.handler({"rawPath": "/entrar"})["statusCode"] == 404, "o repasse só deixa passar /conector/")
bases, respostas = [], [(530, {}, b"tunel velho"), (200, {"Content-Type": "application/json", "Set-Cookie": "x"}, b'{"ok":1}')]
L._url_atual = lambda forcar=False: "https://novo" if forcar else "https://velho"
L._repassar = lambda base, metodo, caminho, corpo, cab: bases.append((base, metodo, caminho, corpo, sorted(cab))) or respostas.pop(0)
r = L.handler({"rawPath": f"/conector/{S}/mcp", "rawQueryString": "a=1", "requestContext": {"http": {"method": "POST"}},
               "body": "e30=", "isBase64Encoded": True, "headers": {"content-type": "application/json", "cookie": "s=1", "accept": "*/*"}})
checa([b[0] for b in bases] == ["https://velho", "https://novo"], f"túnel trocado: relê o endereço e tenta de novo: {bases}")
checa(bases[0][2].endswith("/mcp?a=1") and bases[0][3] == b"{}" and bases[0][4] == ["accept", "content-type"],
      f"repassa caminho, corpo e só os cabeçalhos do MCP (nada de cookie): {bases[0]}")
checa(r["statusCode"] == 200 and "Set-Cookie" not in r["headers"] and r["headers"]["cache-control"] == "no-store", f"resposta: {r}")

# --- 6. o portal repassa /conector sem login de cookie, e só ele
portal = (RAIZ / "infra/vm/portal/portal.py").read_text(encoding="utf-8")
checa('request.path.startswith("/conector/")' in portal and 'add_route("*", "/conector/{resto:.*}", conector)' in portal
      and '"cookie"' not in portal.split("CONECTOR_CABECALHOS =")[1].split("\n")[0], "o portal repassa /conector sem cookie")
# 27/11: a 8660 era a do Hermes da convidada Ilia (convidado.sh usa de 8660 em diante): o conector ocupou e ela não subiu
checa('"8655"' in (RAIZ / "infra/vm/hermes/conector/conector.py").read_text() and "8660" not in (RAIZ / "infra/vm/hermes/conector/subir.sh").read_text()
      and "p=8660" in (RAIZ / "infra/vm/hermes/convidado.sh").read_text(), "a porta do conector fica fora da faixa dos convidados")
sub = (RAIZ / "infra/vm/hermes/subir.sh").read_text(encoding="utf-8")
checa('"$VIRADA" = 1 ] && [ -f "$AQUI/conector/subir.sh" ]' in sub, "o conector sobe com o Hermes, só na virada")
cs = (RAIZ / "infra/vm/hermes/conector/subir.sh").read_text(encoding="utf-8")
checa("127.0.0.1" in (RAIZ / "infra/vm/hermes/conector/conector.py").read_text() and "openssl rand -hex 32" in cs
      and "echo \"$" not in cs.replace('echo "CONECTOR', ''), "porta só local, segredo de 64 hex, nada impresso com ele")

print("test_conector:", "ok" if not falhas else f"{len(falhas)} falhas")
for f in falhas:
    print(" -", f)
sys.exit(1 if falhas else 0)
