"""A aba de cada conversa no navegador logado (Hermes 1.0, 18/12): com o browser_exec cada conversa (e cada rotina) tem
uma sessão do browser-harness com nome (patch sessao_por_conversa da imagem) e a aba dela. Daqui sai, antes de rodar o
código, ONDE ela está (o endereço de verdade da aba, não um link qualquer do resultado) e O QUE está debaixo de um
clique por coordenada (o rótulo do elemento: papel + texto curto, nunca o conteúdo da página). O revisor lê isso; o
"Resolver aqui" usa a aba. Tudo com tempo curto e sem erro para fora: sem resposta, volta vazio e o revisor decide sem.
"""
import json
import logging
import os
import urllib.request

log = logging.getLogger("agentepessoal.navegador")

# o rótulo do elemento num ponto da tela: papel (ou tag) + aria-label/texto, até 80 caracteres
ROTULO_JS = """(() => { const e = document.elementFromPoint(%d, %d); if (!e) return "";
const a = e.closest('a,button,[role],input,textarea,select,label,summary') || e;
const papel = a.getAttribute('role') || a.tagName.toLowerCase();
const t = (a.getAttribute('aria-label') || a.getAttribute('title') || a.getAttribute('placeholder') || a.value ||
           a.innerText || a.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 80);
return t ? papel + ' "' + t + '"' : papel; })()"""


def nome_da_sessao(task_id: str, args: dict | None = None) -> str:
    """O BU_NAME que o browser_exec desta chamada usa (o `session` dado, ou o do dono, como o patch da imagem)."""
    dado = str((args or {}).get("session") or "")
    if dado:
        return dado
    try:
        from tools.browser_use_cli import _hermes_sessao_do_dono
    except ImportError:
        return ""
    return _hermes_sessao_do_dono(task_id)


def alvo_da_sessao(nome: str) -> str:
    """O targetId da aba que o daemon da sessão `nome` usa ("" se ele ainda não existe)."""
    if not nome:
        return ""
    try:
        from tools.browser_harness_dirs import harness_current_target
        from tools.browser_use_cli import _base_subprocess_env
        env = _base_subprocess_env()
        env["BU_NAME"] = nome
        return harness_current_target(env, timeout=1.5) or ""
    except Exception as exc:
        log.debug("navegador: aba da sessão %s não lida: %s", nome, exc)
        return ""


def _cdp_http() -> str:
    url = os.environ.get("BROWSER_CDP_URL", "").strip().rstrip("/")
    if url.startswith("ws"):
        url = "http" + url[2:].split("/devtools", 1)[0]
    return url


def abas(cdp_http: str = "", ler=None) -> list:
    """As abas do navegador (/json/list do CDP)."""
    base = cdp_http or _cdp_http()
    if not base:
        return []
    try:
        if ler:
            return ler(f"{base}/json/list")
        with urllib.request.urlopen(f"{base}/json/list", timeout=2) as r:
            dados = json.loads(r.read())
        return [a for a in dados if isinstance(a, dict) and a.get("type") == "page"]
    except Exception as exc:
        log.debug("navegador: lista de abas não lida: %s", exc)
        return []


def aba(alvo: str, lista: list | None = None) -> dict:
    """{"id", "url", "title", "webSocketDebuggerUrl"} da aba `alvo` ({} se não achou)."""
    if not alvo:
        return {}
    for a in (lista if lista is not None else abas()):
        if a.get("id") == alvo:
            return a
    return {}


def avaliar(ws_url: str, expressao: str, timeout: float = 2.0):
    """Runtime.evaluate numa aba (sem ligar o Runtime: nada de sinal de automação para o Cloudflare)."""
    from websockets.sync.client import connect  # vem com o Hermes
    with connect(ws_url, open_timeout=timeout, close_timeout=1, max_size=1 << 20) as ws:
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                            "params": {"expression": expressao, "returnByValue": True}}))
        while True:
            msg = json.loads(ws.recv(timeout=timeout))
            if msg.get("id") == 1:
                return ((msg.get("result") or {}).get("result") or {}).get("value")


def onde(task_id: str, args: dict | None = None) -> dict:
    """A aba desta conversa agora: {"nome", "alvo", "url", "ws"} (vazios se não há)."""
    nome = nome_da_sessao(task_id, args)
    alvo = alvo_da_sessao(nome)
    a = aba(alvo)
    return {"nome": nome, "alvo": alvo, "url": str(a.get("url") or ""), "ws": str(a.get("webSocketDebuggerUrl") or "")}


def rotulos(ws_url: str, cliques: list, avaliar_fn=None) -> dict:
    """{(x, y): 'button "Enviar"'} para cada clique por coordenada que a aba responder."""
    if not ws_url:
        return {}
    fn = avaliar_fn or avaliar
    saida = {}
    for x, y in cliques[:5]:
        try:
            r = fn(ws_url, ROTULO_JS % (int(x), int(y)))
        except Exception as exc:
            log.debug("navegador: rótulo em (%s, %s) não lido: %s", x, y, exc)
            continue
        if isinstance(r, str) and r:
            saida[(x, y)] = r[:100]
    return saida


SENHA_NO_SELETOR = r"(?i)password|senha|passwd|\bpwd\b|\bpass\b"


def campo_de_senha(ws_url: str, seletor: str, avaliar_fn=None) -> bool:
    """O campo do `fill_input` é de senha? Na aba desta conversa (type=password ou autocomplete de senha); sem a aba
    para perguntar, só pelo seletor (que tem de dizer password/senha)."""
    import re
    if ws_url:
        expr = ("(() => { const e = document.querySelector(%s); return !!e && (e.type === 'password' || "
                "/(current|new)-password/.test(e.autocomplete || '')); })()" % json.dumps(seletor))
        try:
            r = (avaliar_fn or avaliar)(ws_url, expr)
            if isinstance(r, bool):
                return r
        except Exception as exc:
            log.debug("navegador: campo %s não conferido: %s", seletor, exc)
    return bool(re.search(SENHA_NO_SELETOR, seletor or ""))
