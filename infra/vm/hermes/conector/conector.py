"""O conector do Claude (Matheus, 27/11: "Precisando conectar o claude duet a essa maquina do hermes"): um servidor MCP
remoto com o que ele escolheu liberar: consultar (Segundo Cérebro, agenda do Instagram, prospecção, tarefas), falar com
o Hermes, mexer no Instagram e mexer na prospecção.

Como chega aqui: Claude → endereço fixo (Lambda na AWS, lambda_repasse.py) → túnel do portal → portal (/conector/...) →
este servidor em 127.0.0.1:8660. A porta só existe dentro da VM.

Segurança (decisão do Matheus: "endereço secreto"): todo pedido precisa do segredo no caminho
(/conector/<segredo>/mcp), comparado em tempo constante; sem ele, 404 sem dizer nada. O segredo fica só na VM
(/conector/segredo) e no cofre do Matheus (para ele colar nas configurações do Claude), nunca no chat nem no git.
Toda mudança passa pelas funções dos helpers (as mesmas do operador), com AUTOR "operador: claude duet: <motivo>",
que valida e registra no diário de cada um; nada edita dado vivo por fora delas.
Executa: python3 conector.py (CONECTOR_PORTA, padrão 8660, só 127.0.0.1)."""
import asyncio
import hmac
import importlib.util
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

PLUGINS = Path(os.environ.get("CONECTOR_PLUGINS", "/a0/usr/plugins"))
SEGREDO = Path(os.environ.get("CONECTOR_SEGREDO", "/conector/segredo"))
HERMES_URL = os.environ.get("HERMES_URL", "http://127.0.0.1:8642")
HERMES_CHAVE = Path(os.environ.get("HERMES_CHAVE", "/conector/hermes_api_key"))
LOGIN = "matheus"
QUEM = "operador: claude duet"
ESPERA_HERMES = 100  # s que uma chamada espera a resposta do Hermes; depois devolve o id para hermes_resultado


def _modulo(nome: str, caminho: Path):
    antigo = sys.modules.get(nome)
    mtime = caminho.stat().st_mtime
    if antigo is None or getattr(antigo, "_mtime", None) != mtime:
        spec = importlib.util.spec_from_file_location(nome, caminho)
        m = importlib.util.module_from_spec(spec)
        sys.modules[nome] = m
        spec.loader.exec_module(m)
        m._mtime = mtime
    return sys.modules[nome]


def conteudo():
    return _modulo("conector_conteudo", PLUGINS / "conteudo" / "helpers" / "conteudo.py")


def semana():
    return _modulo("conector_semana", PLUGINS / "conteudo" / "helpers" / "semana.py")


def prospeccao():
    return _modulo("conector_prospeccao", PLUGINS / "prospeccao" / "helpers" / "prospeccao.py")


def pasta():
    return _modulo("conector_pasta", PLUGINS / "cerebro" / "helpers" / "pasta.py")


def quadro():
    return _modulo("conector_quadro", PLUGINS / "quadro" / "helpers" / "quadro.py")


class _Autor:
    """AUTOR["quem"] de um helper durante uma mudança feita pelo conector (validado e registrado pelo próprio helper)."""

    def __init__(self, modulo, motivo: str):
        self.m, self.motivo = modulo, str(motivo or "").strip()

    def __enter__(self):
        if len(self.motivo) < 5:
            raise ValueError("diga o motivo (o que o Matheus pediu), com pelo menos 5 letras")
        self.antes = self.m.AUTOR["quem"]
        self.m.AUTOR["quem"] = f"{QUEM}: {self.motivo[:150]}"
        return self.m

    def __exit__(self, *exc):
        self.m.AUTOR["quem"] = self.antes


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


# ------------------------------------------------------------------ as ferramentas (funções puras, testáveis)

def cerebro_buscar(texto: str, limite: int = 8) -> str:
    """Notas do Segundo Cérebro sobre um assunto (decisões, pendências, assuntos, reuniões), as melhores primeiro."""
    achados = pasta().buscar(str(texto), max(1, min(int(limite), 20)))
    return _json([{k: a.get(k) for k in ("titulo", "nota", "area", "estado", "trecho", "fora_do_filtro")
                   if a.get(k) not in (None, "")} for a in achados])


def instagram_agenda(dias: int = 7) -> str:
    """A agenda do @raiz.connect nos próximos dias: cada post e story, hora e estado; dias vazios e dias sem post."""
    return _json(conteudo().agenda_proxima(max(1, min(int(dias), 30))))


def instagram_calendario() -> str:
    """Datas e assuntos do momento (memes, lançamentos, feriados) que o agente de conteúdo vai usar nos próximos dias."""
    return semana().calendario_texto() or "(nada nos próximos dias)"


def instagram_segurar(id_post: str, motivo: str) -> str:
    """Segura um post ou story que ainda não saiu (ele não é publicado). Diga o motivo."""
    with _Autor(conteudo(), motivo) as c:
        return _json(c.segurar(str(id_post), motivo))


def instagram_remarcar(id_post: str, data: str, hora: str, motivo: str) -> str:
    """Muda o dia (AAAA-MM-DD) e a hora (HH:MM) de um post ou story que ainda não saiu. Diga o motivo."""
    with _Autor(conteudo(), motivo) as c:
        return _json(c.remarcar(str(id_post), str(data), str(hora), motivo))


def instagram_cancelar(id_post: str, motivo: str) -> str:
    """Cancela um post ou story que ainda não saiu (nunca apaga o que já foi publicado). Diga o motivo."""
    with _Autor(conteudo(), motivo) as c:
        return _json(c.cancelar(str(id_post), motivo))


def _lead_resumo(l: dict) -> dict:
    return {"id": l.get("id"), "handle": l.get("handle"), "nome": l.get("nome"), "etapa": l.get("etapa"),
            "segmento": l.get("segmento"), "cidade": l.get("cidade"), "humano": bool(l.get("humano")),
            "ultimo": (l.get("historico") or [{}])[-1].get("texto", "")[:160] if l.get("historico") else ""}


def prospeccao_leads(etapa: str = "", busca: str = "", limite: int = 20) -> str:
    """Leads da prospecção pelo Instagram: filtre pela etapa (novo, aquecido, abordado, respondeu, lead, demo, teste,
    cliente...) e/ou por um pedaço do @ ou do nome. Os mais recentes primeiro."""
    d = prospeccao().carregar(LOGIN)
    leads = list(reversed(d.get("leads") or []))
    if etapa:
        leads = [l for l in leads if l.get("etapa") == etapa]
    if busca:
        b = busca.lower().lstrip("@")
        leads = [l for l in leads if b in str(l.get("handle", "")).lower() or b in str(l.get("nome", "")).lower()]
    return _json({"total": len(leads), "leads": [_lead_resumo(l) for l in leads[: max(1, min(int(limite), 50))]]})


def prospeccao_painel() -> str:
    """O funil da prospecção (aquecidos, abordados, responderam, leads, demos, clientes) e o que está devido hoje."""
    p = prospeccao()
    return p.painel(LOGIN)


def prospeccao_assumir(id_lead: str, motivo: str) -> str:
    """O Matheus assume a conversa com esse lead: a automação para de mandar mensagens para ele."""
    with _Autor(prospeccao(), motivo) as p:
        lead = p.assumir_lead(LOGIN, str(id_lead))
        return _json(_lead_resumo(lead) if lead else {"erro": "lead não existe"})


def prospeccao_devolver(id_lead: str, motivo: str) -> str:
    """Devolve o lead à automação (ela volta a poder mandar mensagens)."""
    with _Autor(prospeccao(), motivo) as p:
        lead = p.devolver_lead(LOGIN, str(id_lead))
        return _json(_lead_resumo(lead) if lead else {"erro": "lead não existe"})


def prospeccao_etapa(id_lead: str, etapa: str, nota: str, motivo: str) -> str:
    """Muda a etapa de um lead (só avança; ex.: respondeu, lead, demo, teste, cliente) com uma nota do que aconteceu."""
    with _Autor(prospeccao(), motivo) as p:
        if etapa not in p.ETAPAS:
            return _json({"erro": f"etapa: {', '.join(p.ETAPAS)}"})
        lead = p.mudar_etapa(LOGIN, str(id_lead), etapa, str(nota or motivo), onde="direct")
        return _json(_lead_resumo(lead) if lead else {"erro": "lead não existe"})


def tarefas() -> str:
    """As tarefas e fios soltos do Matheus: ativas, a conferir, próximas e resolvidas há pouco."""
    m = quadro().montar(LOGIN)
    return _json({k: v[:20] for k, v in m.items() if isinstance(v, list)} if isinstance(m, dict) else m)


def _hermes(caminho: str, corpo=None) -> dict:
    chave = HERMES_CHAVE.read_text().strip()
    req = urllib.request.Request(HERMES_URL + caminho, data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Authorization": "Bearer " + chave, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def _estado_run(st: dict, rid: str) -> str:
    status = st.get("status")
    if status == "waiting_for_approval":
        return _json({"run_id": rid, "estado": "esperando ok", "pedido": st.get("approval"),
                      "aviso": "o Hermes pediu um ok: o Matheus aprova pelo celular"})
    if status in ("completed", "failed", "cancelled", "stopped"):
        return _json({"run_id": rid, "estado": status, "resposta": str(st.get("output") or "")[-8000:]})
    return _json({"run_id": rid, "estado": "trabalhando", "aviso": "chame hermes_resultado com este run_id daqui a pouco"})


def hermes_pedir(pedido: str, sessao: str = "claude-duet") -> str:
    """Manda um pedido ao Hermes (o agente do Matheus), como se fosse pelo celular, e devolve a resposta. Se demorar,
    devolve o run_id para buscar depois com hermes_resultado. A resposta não vai ao celular de ninguém."""
    sessao = "".join(ch for ch in str(sessao or "claude-duet") if ch.isalnum() or ch in "-_")[:64] or "claude-duet"
    r = _hermes("/v1/runs", {"input": str(pedido), "session_id": sessao})
    rid = r.get("run_id") or r.get("id")
    fim = time.time() + ESPERA_HERMES
    st = {}
    while time.time() < fim:
        st = _hermes(f"/v1/runs/{rid}")
        if st.get("status") in ("waiting_for_approval", "completed", "failed", "cancelled", "stopped"):
            break
        time.sleep(3)
    return _estado_run(st, rid)


def hermes_resultado(run_id: str) -> str:
    """O resultado de um pedido ao Hermes que ainda estava trabalhando."""
    rid = "".join(ch for ch in str(run_id) if ch.isalnum() or ch in "-_")[:80]
    return _estado_run(_hermes(f"/v1/runs/{rid}"), rid)


LEITURA = (cerebro_buscar, instagram_agenda, instagram_calendario, prospeccao_leads, prospeccao_painel, tarefas,
           hermes_resultado)
MUDANCA = (instagram_segurar, instagram_remarcar, instagram_cancelar, prospeccao_assumir, prospeccao_devolver,
           prospeccao_etapa, hermes_pedir)


# ------------------------------------------------------------------ o servidor

def servidor():
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations
    s = MCPServer(name="hermes-matheus", instructions=(
        "Ferramentas do agente pessoal do Matheus (Hermes) e da Raiz Connect: Segundo Cérebro, Instagram @raiz.connect, "
        "prospecção pelo Instagram, tarefas e o próprio Hermes. Português. Toda mudança pede o motivo (o que o Matheus "
        "pediu) e fica registrada."))
    for f in LEITURA:
        s.tool(annotations=ToolAnnotations(readOnlyHint=True))(f)
    for f in MUDANCA:
        s.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=f is instagram_cancelar))(f)
    return s


def com_segredo(app, segredo: str):
    """ASGI: só passa o caminho /conector/<segredo>/..., reescrito para /...; o resto recebe 404 sem corpo útil."""
    prefixo = f"/conector/{segredo}"

    async def asgi(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        caminho = scope.get("path", "")
        dado = caminho[: len(prefixo)]
        if len(segredo) < 32 or not hmac.compare_digest(dado.encode(), prefixo.encode()) or (
                len(caminho) > len(prefixo) and caminho[len(prefixo)] != "/"):
            await send({"type": "http.response.start", "status": 404, "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"nao encontrado"})
            return
        novo = caminho[len(prefixo):] or "/"
        return await app(dict(scope, path=novo, raw_path=novo.encode()), receive, send)
    return asgi


def main():
    import uvicorn
    from mcp.server.transport_security import TransportSecuritySettings
    segredo = SEGREDO.read_text().strip()
    app = servidor().streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True,
        # o portal repassa com o Host do túnel; quem barra é o segredo do caminho
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    uvicorn.run(com_segredo(app, segredo), host="127.0.0.1", port=int(os.environ.get("CONECTOR_PORTA", "8660")),
                log_level="warning", proxy_headers=False)


if __name__ == "__main__":
    main()
