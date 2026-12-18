"""O que um `browser_exec` vai fazer (Hermes 1.0, 18/12): a 1.0 tirou as ferramentas browser_navigate/snapshot/click/type
e deixou uma só, que roda código Python no navegador (browser-harness: goto_url, page_info, click_at_xy, fill_input,
press_key, js…). As nossas travas olhavam cada ação; agora leem o código antes de rodar (sem executar nada):

- `leitura`: só abre, espera, lê, rola e tira print (as funções de LER abaixo, `js` com expressão constante que não
  muda a página, e o Python puro de juntar texto). Passa sem revisor, e é o que o ensaio e o convidado só-leitura podem.
  Na dúvida (sintaxe ruim, nome desconhecido, expressão montada na hora, import fora da lista) NÃO é leitura.
- `livre`: código que sai do navegador (import de os/subprocess/socket…, open, eval, __import__, dunder). Isso é
  terminal disfarçado: as travas mandam usar o terminal (onde as regras dele valem).
- `segredos` / `segredo_fora`: `§§secret(NOME)` (o cofre troca pelo valor antes de rodar) só pode ser o TEXTO de um
  `fill_input(seletor, "§§secret(NOME)")` (e o campo tem de ser de senha: navegador_aba confere na aba). Em qualquer
  outro lugar (endereço, http_get, js, type_text, variável) é `segredo_fora`: a senha iria para outro lugar.
- `resumo`: o que o revisor lê (o comentário da primeira linha, que a 1.0 obriga, e cada ação com os argumentos), sem
  o conteúdo da página.
"""
import ast
import re

# helpers do browser-harness que só leem (ou movem a vista sem mudar nada fora)
LER = frozenset({
    "goto_url", "new_tab", "wait", "wait_for_load", "wait_for_element", "wait_for_network_idle", "page_info",
    "capture_screenshot", "list_tabs", "current_tab", "switch_tab", "activate_tab", "ensure_real_tab", "iframe_target",
    "scroll", "drain_events", "http_get",
})
# helpers que agem na página (o revisor olha)
AGIR = frozenset({"click_at_xy", "type_text", "fill_input", "press_key", "dispatch_key", "upload_file", "close_tab",
                  "js", "cdp"})
PYTHON = frozenset({
    "print", "len", "str", "int", "float", "bool", "list", "dict", "set", "tuple", "range", "enumerate", "zip", "min",
    "max", "sum", "sorted", "reversed", "any", "all", "abs", "round", "isinstance", "repr", "map", "filter", "format",
})
MODULOS_OK = frozenset({"json", "re", "time", "math", "datetime", "base64", "urllib.parse", "html", "textwrap",
                        "collections", "itertools", "string", "random"})
LIVRE = frozenset({"open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals",
                   "vars", "breakpoint", "input", "memoryview"})
# CDP que só lê
CDP_LER = frozenset({"DOM.getDocument", "DOM.querySelector", "DOM.querySelectorAll", "DOM.getBoxModel",
                     "DOM.describeNode", "DOM.getOuterHTML", "Page.getLayoutMetrics", "Page.getFrameTree",
                     "Page.captureScreenshot", "Target.getTargets", "Accessibility.getFullAXTree",
                     "Accessibility.getPartialAXTree", "Runtime.getProperties"})
# JS que muda a página ou fala com fora: qualquer um destes e a expressão não é leitura
JS_ACAO = re.compile(
    r"(?i)\.click\s*\(|\.submit\s*\(|requestSubmit|dispatchEvent|new\s+(Mouse|Keyboard|Input|Submit)?Event|fetch\s*\(|"
    r"XMLHttpRequest|sendBeacon|WebSocket|postMessage|\beval\s*\(|Function\s*\(|import\s*\(|window\.open|\.open\s*\(|"
    r"localStorage|sessionStorage|indexedDB|document\.cookie|\.remove\s*\(|\.append|\.prepend|\.insert|\.replace(Child|With)|"
    r"\.set(Attribute|Item)|\.removeAttribute|execCommand|\.focus\s*\(|\.blur\s*\(|\.select\s*\(|\.reset\s*\(|"
    r"location\.(assign|replace|reload)|history\.(push|replace|back|go)|navigator\.clipboard|\+\+|--")
# atribuição no JS (=, +=…), tirando ==, ===, !=, <=, >= e =>
JS_ATRIBUI = re.compile(r"(?<![=!<>])=(?![=>])")
URL = re.compile(r"https?://[^\s'\"\\)]+")
SEGREDO = re.compile(r"§§secret\(")


def _texto_constante(no) -> str | None:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value
    return None


def js_le(expr: str) -> bool:
    """A expressão JS só lê a página (constante, sem ação nem atribuição)."""
    sem_texto = re.sub(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`(?:[^`\\]|\\.)*`", "''", expr)
    return not JS_ACAO.search(expr) and not JS_ATRIBUI.search(sem_texto)


def _nome_chamado(no: ast.Call) -> str:
    f = no.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        partes = [f.attr]
        base = f.value
        while isinstance(base, ast.Attribute):
            partes.append(base.attr)
            base = base.value
        if isinstance(base, ast.Name):
            partes.append(base.id)
            return ".".join(reversed(partes))
        return "." + f.attr  # método de um valor (texto, lista…)
    return ""


def _arg(no: ast.Call, i: int, nome: str = ""):
    if len(no.args) > i:
        return no.args[i]
    for k in no.keywords:
        if k.arg == nome:
            return k.value
    return None


def _curto(no, limite: int = 160) -> str:
    try:
        t = ast.unparse(no) if no is not None else ""
    except Exception:
        t = "?"
    return t if len(t) <= limite else t[:limite] + "…"


def analisar(code: str) -> dict:
    """{"leitura", "livre", "comentario", "acoes": [str], "urls": [str], "cliques": [(x, y)]} sem rodar nada."""
    code = str(code or "")
    primeira = code.lstrip().splitlines()[0].strip() if code.strip() else ""
    r = {"leitura": False, "livre": False, "comentario": primeira[1:].strip() if primeira.startswith("#") else "",
         "acoes": [], "urls": sorted(set(URL.findall(code))), "cliques": [], "motivo": "", "segredos": [],
         "segredo_fora": bool(SEGREDO.search(code))}
    try:
        arvore = ast.parse(code)
    except SyntaxError as exc:
        r["motivo"] = f"sintaxe: {exc.msg}"
        r["acoes"].append("código com erro de sintaxe")
        return r
    locais = {n.name for n in ast.walk(arvore) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    importados = set()
    # variáveis do próprio código (texto.split(), info.get()…): método de um valor não age na página
    variaveis = {alvo.id for no in ast.walk(arvore) for alvo in ast.walk(no)
                 if isinstance(no, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.comprehension, ast.With,
                                    ast.NamedExpr))
                 and isinstance(alvo, ast.Name) and isinstance(alvo.ctx, ast.Store)}
    variaveis |= {a.arg for no in ast.walk(arvore) if isinstance(no, ast.arguments)
                  for a in no.args + no.kwonlyargs + no.posonlyargs}
    leitura = True
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Import, ast.ImportFrom)):
            nomes = [a.name for a in no.names] if isinstance(no, ast.Import) else [no.module or ""]
            for m in nomes:
                if m not in MODULOS_OK:
                    r["livre"] = True
                    r["acoes"].append(f"import {m}")
            for a in no.names:
                importados.add((a.asname or a.name).split(".")[0])
        elif isinstance(no, ast.Attribute) and no.attr.startswith("__"):
            r["livre"] = True
            r["acoes"].append(f"acesso interno .{no.attr}")
        elif isinstance(no, ast.Name) and no.id in LIVRE:
            r["livre"] = True
            r["acoes"].append(f"{no.id}(…)")
        elif isinstance(no, (ast.Global, ast.Nonlocal)):
            leitura = False
        elif isinstance(no, ast.Call):
            nome = _nome_chamado(no)
            raiz = nome.split(".")[0]
            metodo_de_valor = "." in nome and raiz in variaveis
            if (nome in LER or nome in PYTHON or raiz in importados or nome.startswith(".") or raiz in locais
                    or metodo_de_valor):
                if nome == "goto_url" or nome == "new_tab":
                    alvo = _texto_constante(_arg(no, 0, "url"))
                    if alvo is None and _arg(no, 0, "url") is not None:
                        r["acoes"].append(f"{nome}({_curto(_arg(no, 0, 'url'))})")
                continue
            if nome == "js":
                expr = _texto_constante(_arg(no, 0, "expression"))
                if expr is not None and js_le(expr):
                    continue
                leitura = False
                r["acoes"].append(f"js({_curto(_arg(no, 0, 'expression'), 400)})")
            elif nome == "cdp":
                metodo = _texto_constante(_arg(no, 0, "method"))
                if metodo in CDP_LER:
                    continue
                leitura = False
                r["acoes"].append(f"cdp({', '.join(_curto(a) for a in no.args)}"
                                  f"{''.join(f', {k.arg}={_curto(k.value)}' for k in no.keywords)})")
            elif nome == "click_at_xy":
                leitura = False
                x, y = _arg(no, 0, "x"), _arg(no, 1, "y")
                xy = tuple(v.value if isinstance(v, ast.Constant) and isinstance(v.value, (int, float)) else None
                           for v in (x, y))
                if None not in xy:
                    r["cliques"].append(xy)
                r["acoes"].append(f"click_at_xy({_curto(x)}, {_curto(y)})")
            elif nome in AGIR:
                leitura = False
                r["acoes"].append(f"{nome}({', '.join(_curto(a) for a in no.args)}"
                                  f"{''.join(f', {k.arg}={_curto(k.value)}' for k in no.keywords)})")
            else:
                leitura = False
                r["acoes"].append(f"{nome or _curto(no.func)}(…) (função desconhecida)")
    # segredo: só como texto inteiro de fill_input; contado de novo pelo que achou no lugar certo
    certos = 0
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and _nome_chamado(no) == "fill_input":
            texto = _texto_constante(_arg(no, 1, "text"))
            if texto is not None and SEGREDO.search(texto):
                r["segredos"].append({"seletor": _texto_constante(_arg(no, 0, "selector")) or "", "texto": texto})
                certos += len(SEGREDO.findall(texto))
    if r["segredo_fora"]:
        r["segredo_fora"] = len(SEGREDO.findall(code)) != certos or any(
            not x["seletor"] or not re.fullmatch(r"§§secret\([A-Za-z0-9_]+\)", x["texto"].strip()) for x in r["segredos"])
    r["leitura"] = leitura and not r["livre"] and not SEGREDO.search(code)
    if r["livre"]:
        r["motivo"] = "código fora do navegador"
    return r


def resumo(analise: dict, url: str = "", rotulos: dict | None = None) -> str:
    """A intenção que o revisor lê: o passo (comentário do agente), as ações e a página."""
    partes = []
    if analise.get("comentario"):
        partes.append(f"passo: {analise['comentario'][:300]}")
    acoes = list(analise.get("acoes") or [])
    for (x, y), rotulo in (rotulos or {}).items():
        acoes = [a.replace(f"click_at_xy({x}, {y})", f"click_at_xy({x}, {y}) no elemento {rotulo}") for a in acoes]
    if acoes:
        partes.append("ações: " + "; ".join(acoes)[:1500])
    if url:
        partes.append(f"na página {url}")
    return " | ".join(partes) or "browser_exec"
