"""Tests of aprovacoes_hermes with browser_exec (Hermes 1.0, 18/12): the browser is code now. Reading passes without
the reviewer; anything that acts ALWAYS reaches the reviewer (no word pre-filter: a click by coordinates does not say
what it clicks), with the agent's step, the actions, the real address of this conversation's tab and the label of the
element under each click; and the same rules decide (allow, never, ask, routine without anyone to ask).
Run from the repository root: python3 infra/vm/tests/test_aprovacoes_exec.py"""
import importlib.util
import sys
import types
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
P = RAIZ / "infra" / "vm" / "hermes" / "plugins" / "agentepessoal"
falhas = []


def checa(cond, msg):
    if not cond:
        falhas.append(msg)


def carregar(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, P / arquivo)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nome] = m
    spec.loader.exec_module(m)
    return m


carregar("agentepessoal_navegador_codigo", "navegador_codigo.py")
aba = carregar("agentepessoal_navegador_aba", "navegador_aba.py")
ap = carregar("teste_aprovacoes", "aprovacoes_hermes.py")

ponte = types.ModuleType("agentepessoal_ponte_a0")
ponte.login_da_sessao = lambda s: "matheus"
ponte.conversa = lambda s: types.SimpleNamespace(get_data=lambda k: {})
sys.modules["agentepessoal_ponte_a0"] = ponte

# a aba desta conversa: o endereço de verdade e o que está debaixo do clique
aba.onde = lambda task_id, args=None: {"nome": "s1", "alvo": "T1", "url": "https://www.instagram.com/direct/t/9/",
                                        "ws": "ws://x/devtools/page/T1"}
aba.avaliar = lambda ws, expr, timeout=2.0: 'button "Enviar"' if "640, 410" in expr else ""

classificados = []


class Revisor:
    SAIDA = ("mensagem_terceiros",)
    TAREFA_MAX = 3600
    decisao = "perguntar"
    categoria = "mensagem_terceiros"

    def valores_do_cofre(self, login):
        return []

    def digitando_para_alguem(self, *a):
        return False

    def vazamento(self, *a):
        return []

    def precisa_revisao(self, tool, args, quer):
        return False  # o filtro de palavras diria "não": o browser_exec tem de ir ao revisor mesmo assim

    def classificar(self, tool, args, quer, sempre):
        classificados.append((tool, args, quer))
        return {"categoria": self.categoria, "sempre_permitida": False, "resumo": "Enviar no Instagram"}

    def veredito(self, regras, analise):
        return self.decisao

    def livre_erp(self, *a):
        return False

    def liberacao_vale(self, *a):
        return False

    def livre_instagram(self, *a):
        return False

    def livre_meta_raiz(self, *a):
        return False

    def livre_99food(self, *a):
        return False


rv = Revisor()
ap.revisor = lambda: rv
ap.config = lambda: {"regras": {}, "sempre_permitir": ""}

LER = '# lê a caixa\nnew_tab("https://www.instagram.com/direct/inbox/")\nwait_for_load()\nprint(js("document.body.innerText"))'
checa(ap.checar("browser_exec", {"code": LER}, session_id="s1", task_id="s1") is None and not classificados,
      "só ler: passa sem revisor")

r = ap.checar("browser_exec", {"code": "# clica em Enviar na conversa\nclick_at_xy(640, 410)"}, session_id="s1",
              task_id="s1")
checa(isinstance(r, dict) and r.get("action") == "approve", f"clicar pede o ok (regra perguntar): {r}")
checa(classificados and classificados[-1][0] == "browser" and classificados[-1][1].get("action") == "evaluate",
      "o revisor recebe como ação do navegador")
quer = classificados[-1][2] if classificados else ""
checa("passo: clica em Enviar na conversa" in quer and 'no elemento button "Enviar"' in quer
      and "na página https://www.instagram.com/direct/t/9/" in quer, f"a intenção leva passo, rótulo e página: {quer}")

rv.decisao = "permitir"
checa(ap.checar("browser_exec", {"code": "click_at_xy(10, 10)"}, session_id="s1", task_id="s1") is None,
      "regra permitir: segue")
rv.decisao = "nunca"
r = ap.checar("browser_exec", {"code": "press_key('Enter')"}, session_id="s1", task_id="s1")
checa(isinstance(r, dict) and r.get("action") == "block", "regra nunca: bloqueia")

# rotina (cron) com uma ação que pede ok: não roda, Matheus é avisado
rv.decisao = "perguntar"
avisos = []
ap._avisar = lambda login, texto: avisos.append(texto)
r = ap.checar("browser_exec", {"code": "click_at_xy(640, 410)"}, session_id="cron_abc123_20261218_101500",
              task_id="cron_abc123_20261218_101500")
checa(isinstance(r, dict) and r.get("action") == "block" and avisos, f"rotina sem ninguém para aprovar: {r}")

# o leitor quebrou: o revisor decide sem o resumo (nunca passa direto)
sys.modules["agentepessoal_navegador_codigo"].analisar, original = (lambda c: 1 / 0), \
    sys.modules["agentepessoal_navegador_codigo"].analisar
r = ap.checar("browser_exec", {"code": LER}, session_id="s2", task_id="s2")
checa(isinstance(r, dict) and r.get("action") == "approve", f"leitor fora: pergunta em vez de deixar passar: {r}")
sys.modules["agentepessoal_navegador_codigo"].analisar = original

# a sessão do harness: a dada, ou a do dono (como o patch da imagem); rótulos só do que a aba responde
checa(aba.nome_da_sessao("x", {"session": "minha"}) == "minha", "session dada pelo agente vale")
checa(aba.rotulos("", [(1, 2)]) == {}, "sem aba: sem rótulo")
checa(aba.rotulos("ws://x", [(640, 410), (1, 1)], avaliar_fn=lambda ws, e: 'button "Enviar"' if "640, 410" in e else "")
      == {(640, 410): 'button "Enviar"'}, "rótulo só do clique que a aba respondeu")
checa(aba.aba("T2", [{"id": "T1", "url": "a"}, {"id": "T2", "url": "b"}]).get("url") == "b", "aba pelo targetId")

if falhas:
    raise SystemExit("test_aprovacoes_exec: " + "; ".join(falhas))
print("test_aprovacoes_exec: ok")
