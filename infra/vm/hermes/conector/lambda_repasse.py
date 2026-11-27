"""Endereço fixo do conector do Claude (27/11): uma Lambda com URL própria (HTTPS válido, não muda) que repassa
/conector/... ao túnel do portal, cujo endereço muda quando a VM reinicia. O endereço atual vem do SSM
(/agentepessoal/agent-url, que a VM já publica), guardado por 60 s e relido quando o túnel falha.
Não decide nada nem guarda nada: o segredo do caminho é conferido lá no conector. Só o caminho /conector/ passa."""
import base64
import json
import os
import time
import urllib.error
import urllib.request

PARAMETRO = os.environ.get("PARAMETRO_URL", "/agentepessoal/agent-url")
CABECALHOS = ("content-type", "accept", "mcp-session-id", "mcp-protocol-version", "last-event-id")
_cache = {"url": "", "em": 0.0}


def _url_atual(forcar: bool = False) -> str:
    if forcar or not _cache["url"] or time.time() - _cache["em"] > 60:
        import boto3
        v = boto3.client("ssm", region_name=os.environ.get("REGIAO_SSM", "us-east-1")).get_parameter(Name=PARAMETRO)
        _cache.update(url=v["Parameter"]["Value"].rstrip("/"), em=time.time())
    return _cache["url"]


def _repassar(base: str, metodo: str, caminho: str, corpo: bytes | None, cab: dict):
    req = urllib.request.Request(base + caminho, data=corpo, method=metodo, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=140) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def handler(evento, contexto=None):
    caminho = evento.get("rawPath") or "/"
    if not caminho.startswith("/conector/"):
        return {"statusCode": 404, "headers": {"content-type": "text/plain"}, "body": "nao encontrado"}
    if evento.get("rawQueryString"):
        caminho += "?" + evento["rawQueryString"]
    metodo = evento.get("requestContext", {}).get("http", {}).get("method", "GET")
    corpo = evento.get("body")
    if corpo is not None:
        corpo = base64.b64decode(corpo) if evento.get("isBase64Encoded") else corpo.encode()
    cab = {k: v for k, v in (evento.get("headers") or {}).items() if k.lower() in CABECALHOS}
    try:
        status, cabs, dados = _repassar(_url_atual(), metodo, caminho, corpo, cab)
        if status in (502, 503, 530):  # túnel trocou de endereço: relê o SSM e tenta uma vez
            status, cabs, dados = _repassar(_url_atual(forcar=True), metodo, caminho, corpo, cab)
    except (urllib.error.URLError, TimeoutError, OSError):
        status, cabs, dados = _repassar(_url_atual(forcar=True), metodo, caminho, corpo, cab)
    sai = {k: v for k, v in cabs.items() if k.lower() in ("content-type", "mcp-session-id")}
    sai["cache-control"] = "no-store"
    return {"statusCode": status, "headers": sai, "body": base64.b64encode(dados).decode(), "isBase64Encoded": True}
