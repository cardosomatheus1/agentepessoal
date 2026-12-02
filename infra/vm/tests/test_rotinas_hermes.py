"""Tests of the routines in the Hermes (23/10 migration, phase 5): every scheduled task of the A0 has its Hermes
version (same schedule, same request with only the tools changed, nothing essential lost, created paused); a cron
round gets the scheduled-task block and the corrections Matheus approved, and its final answer goes to the owner's
phone with the A0 rules (SEM NOVIDADE quiet, PRECISA DE VOCÊ urgent, the A0 id for the morning summary), the gate is
confirmed and the self-assessment runs; the first turn of any session carries the person's profile and decisions;
`reuniao` schedules its briefing and follow-up as Hermes one-shot jobs. Run from the repository root:
python3 infra/vm/tests/test_rotinas_hermes.py"""
import asyncio
import importlib.util
import json
import re
import sys
import tempfile
import time
import types
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
P = RAIZ / "infra" / "vm" / "hermes" / "plugins" / "agentepessoal"
PLUGINS = RAIZ / "infra" / "vm" / "plugins"
H = RAIZ / "infra" / "vm" / "hermes"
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


# --- 1. the sources: 23 routines, A0 schedule, nothing of the A0 tools, essentials kept
fontes = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((H / "rotinas").glob("*.json"))}
checa(len(fontes) == 24, f"as 23 tarefas agendadas do A0 têm a versão do Hermes, mais a 🔥 Assuntos do dia ({len(fontes)})")
ANTIGAS = re.compile(r"`browser`|vision_load|code_execution|search_engine|ferramentas_extras|call_subordinate|notify_user|"
                     r"document_query|`response`|`scheduler`|scheduler/tasks\.json|salvar_rotina|me_mostre|tarefa_limite|"
                     r"criar_gatilho|browser_id|`pesquisar`|`canal`|painel_vivo|skills_tool|memory_save|memory_load")
for uuid, r in fontes.items():
    checa(r["a0"] == uuid and r["nome"] and r["fuso"] == "America/Bahia", f"{uuid}: id, nome e fuso do A0")
    checa(re.fullmatch(r"\S+ \S+ \S+ \S+ \S+", r["agenda"]), f"{uuid}: horário em cron de 5 campos ({r['agenda']})")
    checa(not ANTIGAS.search(r["pedido"]), f"{uuid} ainda cita ferramenta do A0: {ANTIGAS.findall(r['pedido'])[:3]}")
    checa("sonnet" in r["modelo"], f"{uuid}: rotina no Sonnet (decisão 4 do Matheus: Haiku no dia a dia, Sonnet nas rotinas)")
desligadas = {u for u, r in fontes.items() if not r["ligada_no_a0"]}
checa(desligadas == {"H8kWmYP1", "qAvKcIyw", "2FQESGed", "8COQyGTD", "gOqdMBE3", "PZoyGwEh"},
      f"as desligadas no A0 seguem marcadas como desligadas ({sorted(desligadas)})")
ess = carregar("teste_essenciais", RAIZ / "infra" / "vm" / "tests" / "test_rotinas_essenciais.py")
for uuid, itens in ess.ESSENCIAIS.items():
    if uuid in fontes:
        for item in itens:
            checa(item in fontes[uuid]["pedido"], f"{uuid}: a versão do Hermes perdeu «{item}»")
for chave, uuid in (("prospeccao:buscar", "laMIuaPt"), ("prospeccao:executar", "F9Ku9frw")):
    for item in ess.ESSENCIAIS[chave]:
        if "skill `prospeccao-instagram`" == item:
            item = "prospeccao-instagram"
        checa(item in fontes[uuid]["pedido"], f"{uuid} ({chave}): a versão do Hermes perdeu «{item}»")
# 04/11, Matheus: "eu não quero um agente para ficar esperando eu falar ... sem depender de mim": the content routines
# create and let the Crítico decide; the end-of-day one fills a missing day through the Gestor instead of asking
semana_posts, fechamento = fontes["4qfNuwRX"]["pedido"], fontes["Iq73JPEP"]["pedido"]
checa("Você cria; o Crítico decide." in semana_posts and "o Matheus aprova" not in semana_posts
      and "pelos botões" not in semana_posts and "Nunca pergunte a ele se aprova" in semana_posts,
      "4qfNuwRX: o agente cria e o Crítico decide, sem o ok do Matheus")
# 11/11, Matheus: "Esses storys iguais só com texto diferente ... zero criatividade ... não buscam tendências de outros
# concorrentes": no layout per weekday; the routine reads the common briefing and the radar, and declares a reference
checa('seg "dica"' not in semana_posts and "no esquema" not in semana_posts
      and "NÃO existe mais layout fixo por dia da semana" in semana_posts,
      "4qfNuwRX: o story não tem mais layout fixo por dia da semana")
checa('`conteudo` acao "briefing"' in semana_posts and '`concorrentes` acao "radar"' in semana_posts
      and '"referencia"' in semana_posts and "nunca cite concorrente" in semana_posts,
      "4qfNuwRX: cria pelo briefing comum e pelo radar de referências, e cada proposta declara a referência")
checa("em_producao" in semana_posts and "NÃO chame de novo" in semana_posts and "se ela disse enviada" not in semana_posts,
      "4qfNuwRX: a semana é produzida em segundo plano; a rotina não chama de novo nem espera")
checa("nunca um salgado a R$ 0,80" in semana_posts and "com a conta fechando" in semana_posts and "nunca para um total em R$" in semana_posts,
      "4qfNuwRX: números concretos e plausíveis em cada cena, e a lupa fora dos totais da conta de exemplo")
# 19/11, Matheus, depois do reels do lançamento do GTA VI: "nosso agente de conteudo, precisa entender mais essas
# nuances, de datas, de hypes e etc": a semana começa pesquisando o que vai mexer com o Brasil e registrando
checa("`web_search`" in semana_posts and '`conteudo` acao "hype"' in semana_posts and "pelo menos uma peça da semana aproveita" in semana_posts
      and semana_posts.index('acao "hype"') < semana_posts.index('3. `conteudo` acao "briefing"'),
      "4qfNuwRX: pesquisa datas e assuntos do momento e registra antes de ler o briefing")
# 19/11, Matheus: "Não so datas, mas esses hypes mesmo, memes da semana, hypes, assuntos polêmicos": a semana também
# olha meme, viral e polêmica leve, e uma rotina diária pega o que nasce no meio da semana
checa("memes da semana" in semana_posts and "trends24.in/brazil" in semana_posts and "tipo (meme" in semana_posts
      and "nunca política, religião" in semana_posts, "4qfNuwRX: a pesquisa da semana inclui meme, viral e polêmica leve, com régua")
dia = fontes.get("Hy9dAsTo", {})
pd = dia.get("pedido", "")
checa(dia.get("nome") == "🔥 Assuntos do dia" and dia.get("ligada_no_a0") and dia.get("agenda") == "23 9 * * *",
      "Hy9dAsTo: a rotina diária de assuntos do dia existe, de manhã, e é para ficar ligada")
checa('`web_search`' in pd and "trends.google.com.br" in pd and "trends24.in/brazil" in pd and '`conteudo` acao "hype"' in pd
      and "tipo (meme" in pd, "Hy9dAsTo: pesquisa o que está em alta hoje e registra com o tipo")
checa('`conteudo` acao "cobrir" UMA vez' in pd and "assunto do momento:" in pd and "o Crítico aprova" in pd,
      "Hy9dAsTo: assunto forte e não aproveitado vai ao gestor (cria e o Crítico decide), uma vez por rodada")
checa("nunca política, religião, tragédia" in pd and "não manda mensagem a ninguém" in pd and 'exatamente "SEM NOVIDADE"' in pd
      and pd.index('acao "calendario"') < pd.index('acao "hype" com'), "Hy9dAsTo: régua da polêmica, sem mandar mensagem, quieta quando não há nada")
# 19/11, Matheus: "N poste nada em consciência negra, é un tema sensível": as rotinas não cobrem o dia sem post
checa("`sem_post`" in fechamento and "não cobre nem avisa" in fechamento, "Iq73JPEP: o dia sem post não vai ao gestor")
checa("`sem_post`" in pd and "Consciência Negra" in pd, "Hy9dAsTo: nunca aciona o gestor para o dia sem post")
checa("SEM NOVIDADE: nada a criar" in semana_posts, "4qfNuwRX: semana cheia fica registrada como nada a criar, não só SEM NOVIDADE")
checa("REGRA FIXA: FUNCIONALIDADES" in semana_posts and "acao \"funcionalidades\"" in semana_posts and "PRÓXIMAS SEMANAS" not in semana_posts,
      "4qfNuwRX: uma funcionalidade por peça é regra fixa (Matheus, 02/12), não campanha de algumas semanas")
checa('`conteudo` acao "cobrir"' in fechamento and "sessão do Claude que cuida" not in fechamento
      and "pedir o post" not in fechamento, "Iq73JPEP: dia sem post vai ao gestor, não ao Matheus nem à sessão do Claude")
ap = (H / "rotinas_aplicar.py").read_text()
checa("paused=True" in ap and "jobs.update_job(job_id, campos)" in ap and '"enabled"' not in ap.split("campos =")[1].split("}")[0],
      "rotina nova nasce pausada; atualizar não liga nem desliga")
sh = (H / "subir.sh").read_text()
checa("HERMES_SEM_ROTINAS" in sh and "rotinas_aplicar.py" in sh, "a implantação aplica as rotinas (o git é a fonte)")

# --- 2. a cron round: block, corrections, delivery, gate, self-assessment
tmp = Path(tempfile.mkdtemp())
ponte = carregar("agentepessoal_ponte_a0", P / "ponte_a0.py")
ponte.PLUGINS = PLUGINS
ponte.SESSOES = tmp / "sessoes.json"
ponte.SESSOES.write_text('{"s-ilia": "ilia"}')
rh = carregar("teste_rotinas_hermes", P / "rotinas_hermes.py")
rh.PLUGINS = PLUGINS
rh.MAPA = tmp / "rotinas.json"
rh.CHECKPOINTS = tmp / "rotinas"
rh.JOBS = tmp / "jobs.json"
rh.MAPA.write_text(json.dumps({"abc123": {"a0": "HL76nfIg", "nome": "🔎 Radar e fios soltos"}}))
enviados, confirmados, avaliados = [], [], []
falso = types.ModuleType("whatsapp_ponte")
real = carregar("ponte_real_teste", PLUGINS / "whatsapp" / "helpers" / "ponte.py")
falso.SILENCIO, falso.urgente, falso.pede_tela = real.SILENCIO, real.urgente, real.pede_tela
falso.enviar = lambda *a, **k: enviados.append((a, k)) or ""
falso._mtime = (PLUGINS / "whatsapp" / "helpers" / "ponte.py").stat().st_mtime
sys.modules["whatsapp_ponte"] = falso
rot = types.ModuleType("rotinas_helper")
rot.correcoes_agendada = lambda u: ["Não repita o fio do PayGo"] if u == "HL76nfIg" else []
rot._mtime = (PLUGINS / "rotinas" / "helpers" / "rotinas.py").stat().st_mtime
sys.modules["rotinas_helper"] = rot
port = types.ModuleType("rotinas_portao")
port.confirmar = lambda u: confirmados.append(u) or True
port._mtime = (PLUGINS / "rotinas" / "helpers" / "portao.py").stat().st_mtime
sys.modules["rotinas_portao"] = port
auto = types.ModuleType("rotinas_autoavaliacao")
auto.autoavaliar = lambda u, n, t, pedido="": avaliados.append((u, n, t)) or {"motivo": "avaliada"}
auto._mtime = (PLUGINS / "rotinas" / "helpers" / "autoavaliacao.py").stat().st_mtime
sys.modules["rotinas_autoavaliacao"] = auto

sess = "cron_abc123_20261023_084000"
c = rh.contexto(session_id=sess, is_first_turn=True)["context"]
checa("LER → ENTENDER → AGIR" in c and "SEM NOVIDADE" in c and "PRECISA DE VOCÊ:" in c and "🔎 Radar e fios soltos" in c
      and str(rh.CHECKPOINTS / "HL76nfIg" / "contexto.md") in c and "whatsapp_enviar" in c, "bloco de tarefa agendada do A0")
checa("Não repita o fio do PayGo" in c, "as correções aprovadas pelo Matheus entram na rodada")
import glob as _glob, re as _re
for _f in _glob.glob(str(Path(__file__).resolve().parents[1] / "hermes" / "rotinas" / "*.json")):
    _t = json.loads(Path(_f).read_text()).get("pedido", "")
    for _m in _re.finditer(r"write_file|patch", _t):
        checa("/a0/usr/" not in _t[max(0, _m.start() - 200):_m.end() + 60],
              f"{Path(_f).name}: rotina não manda gravar em /a0/usr com write_file/patch (o Hermes recusa; 27/10)")
ck = rh.CHECKPOINTS / "HL76nfIg" / "contexto.md"
checa(ck.exists() and "primeira rodada" in ck.read_text(), "a 1ª rodada já encontra o checkpoint para ler (27/10)")
ck.write_text("visto: x")
rh.contexto(session_id=sess, is_first_turn=True)
checa(ck.read_text() == "visto: x", "checkpoint que já existe não é tocado")
# 24-27/10, 🎯 Prospecção — executar (4 rodadas): o bloco mandava reler o checkpoint com read_file e reescrever com
# write_file; a 2ª leitura na mesma rodada volta do Hermes como {"status": "unchanged", "dedup": true} sem "content" e o
# código do agente (`read_file(p, limit=2000)["content"]`) quebrava com KeyError: 'content'. Agora: acrescentar no fim.
checa(f"cat >> {ck} <<'FIM_CHECKPOINT_7F3'" in c and "read_file` inteiro" not in c and "reescreva com `write_file`" not in c,
      "registrar no checkpoint é acrescentar no fim pelo terminal, sem reler nem reescrever")
for _f in _glob.glob(str(Path(__file__).resolve().parents[1] / "hermes" / "rotinas" / "*.json")):
    _t = json.loads(Path(_f).read_text()).get("pedido", "")
    checa(not _re.search(r"contexto\.md[^\n]{0,80}(read_file|Leia)[^\n]{0,60}(write_file|patch)", _t),
          f"{Path(_f).name}: checkpoint da rotina não é relido e reescrito (2ª leitura volta 'unchanged'; 27/10)")
ck.write_text("# Checkpoint da rotina 🔎 Radar e fios soltos\n\n" + "".join(f"{i:05d} rodada antiga\n" for i in range(3000)))
rh.contexto(session_id=sess, is_first_turn=True)
cortado = ck.read_text()
checa(len(cortado) <= rh.CHECKPOINT_MAX + 200 and cortado.startswith("# Checkpoint da rotina 🔎 Radar")
      and cortado.endswith("02999 rodada antiga\n") and "\n00000 rodada antiga" not in cortado
      and "anotações mais antigas cortadas" in cortado,
      f"checkpoint grande perde o começo e fica com o cabeçalho e o fim ({len(cortado)} caracteres)")
checa(rh.contexto(session_id="api-123", is_first_turn=True) is None and rh.contexto(session_id=sess) is None,
      "só no 1º turno de uma rodada do cron")
rh.entregar(session_id=sess, assistant_response="Achei 2 e-mails novos do PayGo.", user_message="pedido")
time.sleep(0.2)
(a, k) = enviados[-1]
checa(a[0] == "matheus" and a[1].startswith("*🔎 Radar e fios soltos*\n\nAchei 2") and a[5] == "progresso"
      and a[7] == "🔎 Radar e fios soltos" and k.get("reenviar"),
      f"resultado ao celular do dono, com o nome da rotina (o 📰 junta os avisos da noite, como no A0): {enviados[-1]}")
checa(confirmados == ["HL76nfIg"] and avaliados and avaliados[-1][0] == "HL76nfIg", "portão confirmado e autoavaliação")
rh.entregar(session_id=sess, assistant_response="de novo")
checa(len(enviados) == 1, "a mesma rodada nunca vira 2 mensagens")
rh.entregar(session_id="cron_abc123_20261023_114000", assistant_response="SEM NOVIDADE: nada mudou")
checa(len(enviados) == 1, "SEM NOVIDADE fica quieto")
rh.entregar(session_id="cron_abc123_20261023_144000", assistant_response="PRECISA DE VOCÊ: o login do Gmail caiu")
checa(enviados[-1][0][5] == "urgente", "PRECISA DE VOCÊ vai como urgente")
rh.entregar(session_id="api-999", assistant_response="conversa normal")
checa(len(enviados) == 2, "conversa que não é do cron não passa por aqui")
# 26-28/10, 🔎 Radar: o Google pedia login em quase toda chamada e a rodada respondia SEM NOVIDADE (o resultado real)
rh.AVISOS_LOGIN = tmp / "avisos_conector.json"
login_google = ('{"error": "Error calling tool \'search_gmail_messages\': **ACTION REQUIRED: Google Authentication '
                'Needed for Google Gmail for \'§§secret(NEXOS_REVISOR_EMAIL)\'**\\n\\n1. Open this URL in your browser"}')
cofre_falso = types.SimpleNamespace(DEPOIS=[])
rh.registrar_fontes(cofre_falso); rh.registrar_fontes(cofre_falso)
checa(cofre_falso.DEPOIS == [rh.fonte_sem_login], "a anotação entra uma vez no gancho do cofre")
radar = "cron_abc123_20261028_084045"
checa(rh.fonte_sem_login("mcp__google__search_gmail_messages", login_google, {"session_id": radar}) == login_google,
      "o resultado da ferramenta não muda")
rh.fonte_sem_login("mcp__google__search_gmail_messages", login_google, {"session_id": "tg-matheus"})
rh.fonte_sem_login("browser_click", "Authentication required", {"session_id": "cron_abc123_20261028_090000"})
checa(set(rh._sem_login) == {radar}, f"só conector (mcp__) e só rodada do cron: {rh._sem_login}")
rh.entregar(session_id=radar, assistant_response="SEM NOVIDADE")
(a, k) = enviados[-1]
checa(len(enviados) == 3 and "PRECISA DE VOCÊ:" in a[1] and "Google (Gmail, Agenda e Drive)" in a[1]
      and "pede login de novo" in a[1] and a[5] == "urgente" and "§§secret" not in a[1],
      f"SEM NOVIDADE com o Google pedindo login vira aviso urgente: {a[1]}")
outra = "cron_abc123_20261028_114045"
rh.fonte_sem_login("mcp__google__get_events", login_google, {"session_id": outra})
rh.entregar(session_id=outra, assistant_response="SEM NOVIDADE")
checa(len(enviados) == 3, "no mesmo dia, as outras rodadas não repetem o aviso")
terceira = "cron_abc123_20261028_144045"
rh.fonte_sem_login("mcp__google__get_events", login_google, {"session_id": terceira})
rh.entregar(session_id=terceira, assistant_response="O Rafael respondeu o PayGo.")
checa(len(enviados) == 4 and enviados[-1][0][1].endswith("nesta rodada nada dele foi lido. Para religar é preciso entrar "
      "de novo nessa conta pelo computador (o operador tem o passo a passo).") and "⚠️ Também:" in enviados[-1][0][1],
      "resposta com novidade leva a linha do conector junto")
checa(rh._sem_login == {}, "a anotação da rodada some depois da entrega")
# revisão de 29/10: o modelo que esquece o e-mail não é login que caiu (23× no log de 28/10)
esqueceu = ("{\"error\": \"Error calling tool 'search_gmail_messages': Authentication required for search_gmail_messages. "
            "No valid 'user_google_email' provided. Please provide a valid Google email address.\"}")
rh.fonte_sem_login("mcp__google__search_gmail_messages", esqueceu, {"session_id": "cron_abc123_20261028_184045"})
checa(rh._sem_login == {}, "e-mail esquecido na chamada não vira aviso de login")
for texto in ("**Authentication Required: Token Expired/Revoked for Google Gmail**",
              "**ACTION REQUIRED: Google sign-in needed**"):
    rh.fonte_sem_login("mcp__google__get_events", texto, {"session_id": "cron_abc123_20261028_200000"})
    checa(rh._sem_login.pop("cron_abc123_20261028_200000", None) == {"google"}, f"login caído: {texto}")
# envio que falha não gasta o aviso do dia; rodada sem resposta não deixa anotação
rh.AVISOS_LOGIN.unlink()
falso.enviar = lambda *a, **k: "ponte fora do ar"
s1 = "cron_abc123_20261029_084045"
rh.fonte_sem_login("mcp__google__get_events", login_google, {"session_id": s1})
rh.entregar(session_id=s1, assistant_response="SEM NOVIDADE")
checa(not rh.AVISOS_LOGIN.exists(), "o aviso que não saiu não conta como dado")
falso.enviar = lambda *a, **k: enviados.append((a, k)) or ""
s2 = "cron_abc123_20261029_114045"
rh.fonte_sem_login("mcp__google__get_events", login_google, {"session_id": s2})
rh.entregar(session_id=s2, assistant_response="SEM NOVIDADE")
checa("PRECISA DE VOCÊ:" in enviados[-1][0][1] and rh.AVISOS_LOGIN.exists(), "a rodada seguinte avisa")
s3 = "cron_abc123_20261029_144045"
rh.fonte_sem_login("mcp__google__get_events", login_google, {"session_id": s3})
rh.entregar(session_id=s3, assistant_response="")
checa(s3 not in rh._sem_login, "rodada sem resposta não deixa a anotação para trás")
rh.JOBS.write_text(json.dumps({"jobs": [{"id": "zzz", "name": "📅 Briefing: X"}]}))
checa(rh.rotina("zzz") == {"a0": "", "nome": "📅 Briefing: X"}, "rotina sem mapa (briefing): nome do cron do Hermes")

# --- 3. profile and decisions on the first turn
cx = carregar("teste_contexto_hermes", P / "contexto_hermes.py")
cx.PLUGINS = PLUGINS
dec = types.ModuleType("memoria_pessoal_decisoes")
dec.texto_para_prompt = lambda login: f"- #1 **pagamento** (não pode): nunca pagar ({login})"
dec._mtime = (PLUGINS / "memoria_pessoal" / "helpers" / "decisoes.py").stat().st_mtime
fic = types.ModuleType("memoria_pessoal_ficha")
fic.texto_para_prompt = lambda login: (f"- mora em Salvador ({login})", True)
fic._mtime = (PLUGINS / "memoria_pessoal" / "helpers" / "ficha.py").stat().st_mtime
sys.modules.update({"memoria_pessoal_decisoes": dec, "memoria_pessoal_ficha": fic})
r = cx.contexto(session_id="api-1", is_first_turn=True)["context"]
checa("Decisões em vigor" in r and "nunca pagar (matheus)" in r and "Salvador (matheus)" in r, f"ficha e decisões do dono: {r}")
checa("(ilia)" in cx.contexto(session_id="s-ilia", is_first_turn=True)["context"] and "(matheus)" not in
      cx.contexto(session_id="s-ilia", is_first_turn=True)["context"], "convidado vê só as dele")
checa(cx.contexto(session_id="api-1", is_first_turn=False) is None, "só no 1º turno")

# --- 4. reuniao over the Hermes cron
rn = carregar("teste_reuniao_hermes", P / "reuniao_hermes.py")
rn.PLUGINS = PLUGINS
a = rn.aux()
a.PASTA = tmp / "auxiliar"
criados, removidos = [], []


class CronFalso:
    def create_job(self, **kw):
        criados.append(kw)
        return {"id": f"j{len(criados)}"}

    def remove_job(self, job_id):
        removidos.append(job_id)
        return True


cf = CronFalso()
inicio = (a.agora() + a.dt.timedelta(hours=3)).isoformat()
fim = (a.agora() + a.dt.timedelta(hours=4)).isoformat()
msg = rn.agendar("teste_hermes", "ev1", "Alinhamento NEXOS", inicio, fim, "João", "Meet", cron=cf)
checa("briefing às" in msg and "pergunta do pós" in msg and len(criados) == 2, f"briefing e pós agendados no cron do Hermes: {msg}")
checa(criados[0]["name"].startswith("📅 Briefing:") and criados[0]["repeat"] == 1 and criados[1]["name"].startswith("📝 Pós-reunião:")
      and "Alinhamento NEXOS" in criados[0]["prompt"] and criados[0]["deliver"] == "local", f"uma vez só, com o pedido do A0: {criados}")
reg = a.carregar("teste_hermes")["reunioes"][0]
checa(reg["tarefa_briefing"] == "hermes:j1" and reg["tarefa_pos"] == "hermes:j2", "o registro guarda os ids do Hermes")
checa("já estava agendada" in rn.agendar("teste_hermes", "ev1", "Alinhamento NEXOS", inicio, fim, cron=cf), "mesma hora: nada muda")
novo_ini = (a.agora() + a.dt.timedelta(hours=5)).isoformat()
rn.agendar("teste_hermes", "ev1", "Alinhamento NEXOS", novo_ini, "", cron=cf)
checa(removidos == ["j1", "j2"] and len(criados) == 4, "horário mudou: os antigos saem, os novos entram")
checa("cancelada" in rn.cancelar("teste_hermes", "ev1", cron=cf) and removidos[-2:] == ["j3", "j4"]
      and not a.carregar("teste_hermes")["reunioes"], "cancelar tira os agendamentos e o registro")
# a gravação falha (ex.: só leitura): nenhum agendamento fica órfão no cron
salvar_real = a.salvar
a.salvar = lambda *x, **k: (_ for _ in ()).throw(OSError(30, "Read-only file system"))
antes = len(criados)
try:
    rn.agendar("teste_hermes", "ev2", "Outra", inicio, fim, cron=cf)
except OSError:
    pass
a.salvar = salvar_real
checa(len(criados) == antes + 2 and removidos[-2:] == [f"j{antes + 1}", f"j{antes + 2}"],
      "gravação falhou: os agendamentos criados saem (nada órfão rodando o modelo)")
import os
os.environ["AGENTEPESSOAL_ENSAIO"] = "1"
n = len(criados)
r_ensaio = asyncio.run(rn.executar({"acao": "agendar", "evento_id": "ev3", "titulo": "X", "inicio": inicio}, session_id="s"))
checa("Ensaio" in r_ensaio and len(criados) == n, f"no ensaio nada é agendado: {r_ensaio}")
os.environ.pop("AGENTEPESSOAL_ENSAIO")
esq = rn.esquema()
checa(esq["name"] == "reuniao" and {"acao", "evento_id", "titulo", "inicio"} <= set(esq["parameters"]["properties"]),
      "mesmo nome e parâmetros da ferramenta do A0")

rr = (H / "rotina_rodar.py").read_text()
checa("run_job(dict(job))" in rr and "trigger_job" not in rr.split('"""', 2)[2] and "rotina_rodar.py" in sh,
      "rodar à mão sem ligar a rotina (o run do cron liga a pausada)")
# --- 5. the gate script
pt = (H / "scripts" / "portao.py").read_text()
checa('"wakeAgent": False' in pt and "hermes-mcp:8765" in pt and "P.preparar" in pt, "portão: contrato wakeAgent do cron do Hermes")
checa('printf' in sh and 'portao_$u.py' in sh, "um embrulho do portão por rotina que tem portão")

if falhas:
    raise SystemExit("test_rotinas_hermes: " + "; ".join(falhas))
print("test_rotinas_hermes: ok")
