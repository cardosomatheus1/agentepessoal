"""Daily posts on @raiz.connect through Meta's official API (instagram_content_publish), authorized by Matheus on
13/10 ("1 por dia, nas legendas não use emoticons"). The calendar lives in /a0/usr/conteudo/agenda.json and only
changes through this file: agendar() validates, the job loop publishes what is due, and every state change goes
through _mudar() (TRANSICOES) and lands in the journal. Rules that are code, not text:
- at most one post per day (BRT), never twice the same item;
- captions without emoji, at most 2200 characters and 30 hashtags;
- a post whose publish call was made but not confirmed becomes "incerta" and is never retried by itself;
- 20/10: when the especialistas plugin exists, the Crítico judges each post right before it goes out; "reprova" or any
  error blocks it ("bloqueada", fail closed); 04/11 the Gestor (helpers/gestor.py) decides what to do with it (redo,
  swap, cancel, create another) and Matheus only hears the result. liberar() stays for his explicit word;
- 22/10: each post is judged up to CONFERIR_HORAS before (conferir_antes), a reproved one is redone by the agent and
  judged again, and at the hour an approval of the same files and caption (impressao) is the gate."""

import datetime as dt
import fcntl
import importlib.util
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

PASTA = Path(os.environ.get("CONTEUDO_PASTA", "/a0/usr/conteudo"))
BUCKET = "agentepessoal-backup-964862484412"
PREFIXO = "conteudo/"
GRAPH = "https://graph.facebook.com/v25.0"
PROXY = "http://host.docker.internal:8787"  # host proxy: the only holder of AWS credentials
FUSO = "America/Sao_Paulo"
TIPOS = ("REELS", "CARROSSEL", "IMAGE", "STORY")  # IMAGE: one feed photo (17/10: Matheus wanted the iFood art as a photo, not a still Reel)
# STORY (22/10, Matheus: "story sim todo dia"): one .jpg or one .mp4, 1080x1920; the Graph API takes no caption,
# poll, link or music on a story. A story has its own slot: one feed post and one story a day.
JPG = (".jpg", ".jpeg")  # the Graph API takes JPEG only for images
MAX_LEGENDA, MAX_HASHTAGS, MAX_CARROSSEL = 2200, 30, 10
CAPA_MS = 1500  # Reel cover frame when no cover image is given (ms)
ESPERA_PROCESSAR = 600  # seconds Meta may take to process a video before we give up
AUTOR = {"quem": "agente"}  # operator scripts set "operador: <why>"
LOGIN = "matheus"
# the Crítico (plugins/especialistas): next to this plugin, else the installed one (a staging copy alone in /tmp)
ESPECIALISTAS = (Path(__file__).resolve().parents[2] / "especialistas" / "helpers" / "especialistas.py",
                 Path("/a0/usr/plugins/especialistas/helpers/especialistas.py"))

# any pictograph, dingbat, arrow-ish symbol or emoji joiner: Matheus wants plain text captions
EMOJI = re.compile("[\U0001F000-\U0001FAFF\U0001F900-\U0001F9FF☀-➿⬀-⯿←-⇿️‍⃣]")

TRANSICOES = {
    "pendente": {"publicando", "cancelada", "bloqueada"},
    "bloqueada": {"pendente", "cancelada"},  # the Crítico's gate stopped it; back to pendente only by liberar()
    "publicando": {"publicada", "falhou", "incerta"},
    "incerta": {"publicada", "falhou"},  # checked on the profile by a person before anything else
    "publicada": set(), "falhou": {"pendente"}, "cancelada": set(),  # falhou → pendente only by the operator
}


# 19/11, Matheus: "N poste nada em consciência negra, é un tema sensível": dias em que nada sai, nem feed nem story.
# Ninguém agenda, remarca ou troca para eles, a agenda não os conta como vazios e, se algo estiver lá, não publica.
DIAS_SEM_POST = {"11-20": "Dia da Consciência Negra: tema sensível, nada se posta (Matheus, 19/11)"}


def dia_sem_post(data: str) -> str:
    """The reason no post goes out on `data` (AAAA-MM-DD), or "" when the day is open."""
    return DIAS_SEM_POST.get(str(data)[5:10], "")


class TransicaoInvalida(ValueError):
    pass


def _tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo(FUSO)


def _arq() -> Path:
    return PASTA / "agenda.json"


@contextmanager
def _exclusivo():
    PASTA.mkdir(parents=True, exist_ok=True)
    with open(PASTA / "agenda.lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def carregar() -> dict:
    arq = _arq()
    if not arq.exists():
        return {"itens": []}
    d = json.loads(arq.read_text(encoding="utf-8"))  # unreadable: raise, never start empty
    if not isinstance(d, dict) or not isinstance(d.get("itens"), list):
        raise ValueError("agenda.json ilegível")
    return d


def _gravar(d: dict) -> None:
    tmp = _arq().with_suffix(f".{os.getpid()}.{time.time_ns()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, _arq())


def _diario(evento: dict) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    with open(PASTA / "diario.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"em": time.time(), "quem": AUTOR["quem"], **evento}, ensure_ascii=False) + "\n")


def _mudar(item: dict, para: str, **campos) -> None:
    de = item["estado"]
    if para not in TRANSICOES.get(de, set()):
        raise TransicaoInvalida(f"{item['id']}: {de} → {para} não é permitido")
    item["estado"] = para
    item.update(campos)
    item["mudou_em"] = time.time()
    _diario({"item": item["id"], "de": de, "para": para, **{k: v for k, v in campos.items() if k != "legenda"}})


# ------------------------------------------------------------------ rules

def validar_legenda(texto: str) -> str:
    """'' when fine, else why not."""
    texto = str(texto or "").strip()
    if not texto:
        return "legenda vazia"
    if EMOJI.search(texto):
        return "a legenda tem emoji (o Matheus pediu legendas sem emoticons)"
    if len(texto) > MAX_LEGENDA:
        return f"legenda com {len(texto)} caracteres (máximo {MAX_LEGENDA})"
    if len(re.findall(r"#\w+", texto)) > MAX_HASHTAGS:
        return f"mais de {MAX_HASHTAGS} hashtags"
    return ""


def canal(it: dict) -> str:
    """"story" or "feed": each has its own one-a-day slot."""
    return "story" if it.get("tipo") == "STORY" else "feed"


# ---- the ficha (24/10): s2-expectativa, a kit Reel scheduled by hand, was reproved a day early and the agent could
# not redo it ("foi feito fora da rotina da semana e o agente não tem a ficha para refazer"). Now every post carries
# what is needed to redo it: a post of the weekly routine points to its proposal (origem.semana, whose spec is the
# ficha); any other one must bring a "ficha" here, or agendar() refuses it. The agent redoes from it by itself
# (semana.refazer_item): a story from "story" (the kit's fields), a carousel or photo from "spec" (the Designer's
# molde ficha) or from "brief"; a Reel still needs Matheus's ear on a new narration (decision #39). "falas" (a Reel's
# narration with the times measured when it was made) also goes to the Crítico when the audio cannot be transcribed.
FICHA_CAMPOS = ("brief", "fonte", "titulo", "como_refazer", "story", "spec", "falas")


def validar_ficha(ficha) -> str:
    """'' when the ficha is usable, else why not."""
    if not isinstance(ficha, dict):
        return "ficha: objeto"
    if not str(ficha.get("brief") or "").strip():
        return "ficha sem brief (o que o post é, para quem e o que diz)"
    if not str(ficha.get("fonte") or "").strip():
        return "ficha sem fonte (onde estão os arquivos de origem, para refazer)"
    sobra = sorted(set(ficha) - set(FICHA_CAMPOS))
    if sobra:
        return f"ficha com campos desconhecidos: {', '.join(sobra)} (use {', '.join(FICHA_CAMPOS)})"
    for k in ("story", "spec"):
        if k in ficha and not isinstance(ficha[k], dict):
            return f"ficha.{k}: objeto"
    if "falas" in ficha:
        falas = ficha["falas"]
        try:
            certo = isinstance(falas, list) and falas and all(
                str(f["texto"]).strip() and 0 <= float(f["inicio"]) < float(f["fim"]) for f in falas)
        except (KeyError, TypeError, ValueError):
            certo = False
        if not certo:
            return "ficha.falas: lista de {inicio, fim, texto} em segundos"
    return ""


def tem_ficha(it: dict) -> bool:
    """What is needed to redo the post: its proposal in the weekly routine, or its own ficha."""
    return bool((it.get("origem") or {}).get("semana")) or not validar_ficha(it.get("ficha"))


def _validar_item(it: dict) -> str:
    try:
        dt.date.fromisoformat(str(it.get("data")))
        h, m = str(it.get("hora", "")).split(":")
        if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
            raise ValueError
    except Exception:
        return "data (AAAA-MM-DD) ou hora (HH:MM) inválida"
    if it.get("tipo") not in TIPOS:
        return f"tipo deve ser {' ou '.join(TIPOS)}"
    arqs = it.get("arquivos") or []
    if not arqs or not all(isinstance(a, str) and a.startswith(PREFIXO) for a in arqs):
        return f"arquivos: chaves do S3 começando por {PREFIXO}"
    if it["tipo"] == "REELS" and (len(arqs) != 1 or not arqs[0].lower().endswith(".mp4")):
        return "Reel: um único .mp4"
    if it["tipo"] == "STORY" and (len(arqs) != 1 or not arqs[0].lower().endswith(JPG + (".mp4",))):
        return "story: uma única .jpg ou .mp4"
    if it["tipo"] == "IMAGE" and (len(arqs) != 1 or not arqs[0].lower().endswith(JPG)):
        return "foto (IMAGE): uma única imagem .jpg"
    capa = it.get("capa")
    if capa and (it["tipo"] != "REELS" or not str(capa).startswith(PREFIXO) or not str(capa).lower().endswith(JPG)):
        return f"capa: só em Reel, uma .jpg do S3 começando por {PREFIXO}"
    if it["tipo"] == "IMAGE" and it.get("capa_ms"):
        return "capa_ms: só em Reel"
    if it["tipo"] == "CARROSSEL" and not (2 <= len(arqs) <= MAX_CARROSSEL and all(a.lower().endswith(JPG) for a in arqs)):
        return f"carrossel: de 2 a {MAX_CARROSSEL} imagens .jpg"
    for campo in ("origem", "liberado"):
        if campo in it and not isinstance(it[campo], dict):
            return f"{campo}: objeto"
    if "ficha" in it:
        erro = validar_ficha(it["ficha"])
        if erro:
            return erro
    if it["tipo"] == "STORY":  # no caption goes out on a story; "legenda" is only what it is about (for the Crítico)
        texto = str(it.get("legenda") or "").strip()
        return "" if not texto else ("a descrição do story tem emoji" if EMOJI.search(texto) else "")
    return validar_legenda(it.get("legenda", ""))


def agendar(itens: list, agora: float | None = None) -> dict:
    """Adds posts to the calendar. All or nothing: any invalid item refuses the whole batch."""
    agora = time.time() if agora is None else agora
    hoje = dt.datetime.fromtimestamp(agora, _tz()).date().isoformat()
    with _exclusivo():
        d = carregar()
        ocupadas = {(i["data"], canal(i)) for i in d["itens"] if i["estado"] not in ("cancelada", "falhou")}
        ids = {i["id"] for i in d["itens"]}
        novos = []
        for it in itens:
            erro = _validar_item(it)
            if not erro and not tem_ficha(it):
                erro = ("sem ficha: diga o que o post é e de onde vieram os arquivos (ficha com brief e fonte), para o "
                        "agente poder refazer se o Crítico reprovar")
            if not erro and it["data"] < hoje:
                erro = "data no passado"
            if not erro and dia_sem_post(it["data"]):
                erro = f"{it['data']}: {dia_sem_post(it['data'])}"
            if not erro and ((it["data"], canal(it)) in ocupadas or (it["data"], canal(it)) in {(n["data"], canal(n)) for n in novos}):
                erro = f"já existe {'story' if canal(it) == 'story' else 'post'} para {it['data']} (um por dia)"
            if not erro and (not it.get("id") or it["id"] in ids or it["id"] in {n["id"] for n in novos}):
                erro = "id vazio ou repetido"
            if erro:
                return {"ok": False, "erro": f"{it.get('id', '?')}: {erro}"}
            novos.append({"id": it["id"], "data": it["data"], "hora": it["hora"], "tipo": it["tipo"],
                          "arquivos": list(it["arquivos"]), "legenda": str(it.get("legenda") or "").strip(), "estado": "pendente",
                          "criado_em": agora,
                          **{k: it[k] for k in ("capa", "capa_ms", "origem", "liberado", "ficha") if it.get(k)}})
        d["itens"].extend(novos)
        _gravar(d)
        for n in novos:
            _diario({"item": n["id"], "para": "pendente", "data": n["data"], "hora": n["hora"], "tipo": n["tipo"]})
    return {"ok": True, "agendados": [n["id"] for n in novos]}


def tentar_de_novo(item_id: str) -> dict:
    """falhou → pendente, only by the operator (AUTOR "operador: <why>") after the cause is fixed. The job loop then
    publishes it on its next pass if it is still that post's day and nothing else went out that day."""
    if not str(AUTOR["quem"]).startswith("operador:"):
        return {"ok": False, "erro": "só o operador manda tentar de novo (AUTOR['quem'] = 'operador: <motivo>')"}
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        try:
            _mudar(alvo, "pendente", erro_anterior=alvo.get("erro", ""))
        except TransicaoInvalida as exc:
            return {"ok": False, "erro": str(exc)}
        alvo.pop("erro", None)
        _gravar(d)
    return {"ok": True, "id": item_id, "data": alvo["data"], "hora": alvo["hora"]}


def _gestor_ou_operador() -> bool:
    """03/11: the Gestor (helpers/gestor.py, Matheus: "Age e avisa") may hold, move, swap and cancel what has not gone
    out; it acts with AUTOR "gestor: <motivo>", the operator with "operador: <motivo>"."""
    return str(AUTOR["quem"]).startswith(("operador:", "gestor:"))


# 07/12, Matheus ("Isso precisa ser revisado, todos!"): overnight the Gestor moved five approved posts of his plan of
# 04/12 (daily posts between 18h and 21h) to its old weekday plan (carousel Tue/Fri, Reel Wed/Sun at 19h). A day and
# hour set by the operator (that is, by Matheus) is fixed: the Gestor does not move or swap it; only the operator does.
def _fixado_pelo_operador(item: dict) -> str:
    if str(AUTOR["quem"]).startswith("gestor:") and item.get("fixado"):
        return (f"{item['id']}: dia e hora marcados pelo operador a pedido do Matheus ({item['fixado'].get('motivo', '')[:120]}); "
                "o gestor não muda: se precisa mudar, explique no aviso")
    return ""


def _fixar(item: dict, motivo: str) -> None:
    if str(AUTOR["quem"]).startswith("operador:"):
        item["fixado"] = {"por": AUTOR["quem"][:120], "motivo": str(motivo)[:200]}


# 10/12, Matheus: "Tem lembrar o hermes de n postar nada nesses dias, substituir por esses posts". The Raiz 2.0 campaign
# (11 to 15/12) was drawn by the operator; the agent only publishes it. A reserved piece is not cancelled, held, swapped
# or redone by the Gestor or the agent (the day keeps its slot, so nothing else goes on it); only the operator touches it.
def _reservado(item: dict) -> str:
    if item.get("reservado") and not str(AUTOR["quem"]).startswith("operador:"):
        return (f"{item['id']}: peça reservada pelo Matheus ({item['reservado'].get('motivo', '')[:120]}); só o operador "
                "mexe nela: se algo está errado, avise o Matheus")
    return ""


def reservar(item_id: str, motivo: str) -> dict:
    """The operator marks a pending piece as Matheus's own (reservado, and its day and hour fixed)."""
    if not str(AUTOR["quem"]).startswith("operador:"):
        return {"ok": False, "erro": "só o operador reserva uma peça (AUTOR['quem'] = 'operador: <motivo>')"}
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo (o que o Matheus pediu)"}
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        if alvo["estado"] not in ("pendente", "bloqueada"):
            return {"ok": False, "erro": f"{item_id}: está {alvo['estado']}"}
        alvo["reservado"] = {"por": AUTOR["quem"][:120], "motivo": str(motivo)[:200]}
        _fixar(alvo, motivo)
        _gravar(d)
    _diario({"item": item_id, "reservado": True, "motivo": str(motivo)[:300]})
    return {"ok": True, "id": item_id}


MARGEM_MIN = 10  # the Gestor never moves an item to (or from) less than this many minutes from now


def segurar(item_id: str, motivo: str) -> dict:
    """pendente → bloqueada by the Gestor or the operator: the item does not go out (the Gestor later cancels it or
    replaces it; liberar() only on Matheus's own word). Nothing published is touched."""
    if not _gestor_ou_operador():
        return {"ok": False, "erro": "só o gestor ou o operador seguram um item"}
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo"}
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        if alvo["estado"] != "pendente":
            return {"ok": False, "erro": f"{item_id}: está {alvo['estado']} (só pendente é segurado)"}
        if _reservado(alvo):
            return {"ok": False, "erro": _reservado(alvo)}
        _mudar(alvo, "bloqueada", bloqueio=f"segurado: {str(motivo)[:200]}", segurado_por=str(AUTOR["quem"])[:80])
        _gravar(d)
    return {"ok": True, "id": item_id, "data": alvo["data"], "hora": alvo["hora"]}


def _hora_valida(hora: str) -> bool:
    try:
        h, m = str(hora).split(":")
        return len(str(hora)) == 5 and 0 <= int(h) < 24 and 0 <= int(m) < 60
    except ValueError:
        return False


def remarcar(item_id: str, data: str, hora: str, motivo: str, agora: float | None = None) -> dict:
    """Moves ONE pending item to another day and/or hour (Gestor or operator). Refused when the new moment is past or
    too close, the day already has an item of the same slot (one feed post and one story a day), or the item is not
    pendente. The Crítico's check of the same files stays valid (the files and caption did not change)."""
    if not _gestor_ou_operador():
        return {"ok": False, "erro": "só o gestor ou o operador remarcam um item"}
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo"}
    agora = time.time() if agora is None else agora
    try:
        dt.date.fromisoformat(str(data))
    except ValueError:
        return {"ok": False, "erro": "data (AAAA-MM-DD) inválida"}
    if not _hora_valida(hora):
        return {"ok": False, "erro": "hora (HH:MM) inválida"}
    if dia_sem_post(data):
        return {"ok": False, "erro": f"{data}: {dia_sem_post(data)}"}
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        if alvo["estado"] != "pendente":
            return {"ok": False, "erro": f"{item_id}: está {alvo['estado']} (só pendente é remarcado)"}
        if _reservado(alvo) or _fixado_pelo_operador(alvo):
            return {"ok": False, "erro": _reservado(alvo) or _fixado_pelo_operador(alvo)}
        if _quando({"data": data, "hora": hora}) < agora + MARGEM_MIN * 60:
            return {"ok": False, "erro": f"{data} {hora} já passou ou está a menos de {MARGEM_MIN} min"}
        outro = next((i for i in d["itens"] if i is not alvo and i["data"] == data and canal(i) == canal(alvo)
                      and i["estado"] not in ("cancelada", "falhou")), None)
        if outro:
            return {"ok": False, "erro": f"{data} já tem {canal(alvo)} ({outro['id']}, {outro['estado']}): um por dia"}
        de = {"data": alvo["data"], "hora": alvo["hora"]}
        if de["data"] != str(data):  # a story that goes to another day meets another post there
            _marcar_stories_do_dia(d, (de["data"], str(data)) if canal(alvo) == "feed" else (de["data"],),
                                   f"{item_id} foi de {de['data']} para {data}")
        alvo["data"], alvo["hora"] = str(data), str(hora)
        _fixar(alvo, motivo)
        _gravar(d)
    _diario({"item": item_id, "remarcado": True, "de_data": de["data"], "de_hora": de["hora"], "para_data": data,
             "para_hora": hora, "motivo": str(motivo)[:300]})
    return {"ok": True, "id": item_id, "de": de, "data": data, "hora": hora}


def trocar_datas(item_a: str, item_b: str, motivo: str, agora: float | None = None) -> dict:
    """Swaps the day and hour of two pending items of the same slot (Gestor or operator), e.g. a reproved carousel
    and an approved one of the week. Both must still be at least MARGEM_MIN minutes away."""
    if not _gestor_ou_operador():
        return {"ok": False, "erro": "só o gestor ou o operador trocam itens"}
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo"}
    if item_a == item_b:
        return {"ok": False, "erro": "troca de um item com ele mesmo"}
    agora = time.time() if agora is None else agora
    with _exclusivo():
        d = carregar()
        a = next((i for i in d["itens"] if i["id"] == item_a), None)
        b = next((i for i in d["itens"] if i["id"] == item_b), None)
        if not a or not b:
            return {"ok": False, "erro": f"{item_a if not a else item_b}: não existe"}
        for i in (a, b):
            if i["estado"] != "pendente":
                return {"ok": False, "erro": f"{i['id']}: está {i['estado']} (só pendente troca)"}
            if _quando(i) < agora + MARGEM_MIN * 60:
                return {"ok": False, "erro": f"{i['id']}: sai em menos de {MARGEM_MIN} min"}
            if _reservado(i) or _fixado_pelo_operador(i):
                return {"ok": False, "erro": _reservado(i) or _fixado_pelo_operador(i)}
        if canal(a) != canal(b):
            return {"ok": False, "erro": "um é story e o outro é post do feed: só troca dentro do mesmo canal"}
        for i in (a, b):
            if dia_sem_post(i["data"]):
                return {"ok": False, "erro": f"{i['data']}: {dia_sem_post(i['data'])}"}
        if a["data"] != b["data"]:
            _marcar_stories_do_dia(d, (a["data"], b["data"]), f"{item_a} e {item_b} trocaram de dia")
        (a["data"], a["hora"]), (b["data"], b["hora"]) = (b["data"], b["hora"]), (a["data"], a["hora"])
        _fixar(a, motivo)
        _fixar(b, motivo)
        _gravar(d)
    _diario({"trocados": [item_a, item_b], "motivo": str(motivo)[:300],
             "agora": {item_a: f"{a['data']} {a['hora']}", item_b: f"{b['data']} {b['hora']}"}})
    return {"ok": True, item_a: {"data": a["data"], "hora": a["hora"]}, item_b: {"data": b["data"], "hora": b["hora"]}}


def cancelar(item_id: str, motivo: str = "") -> dict:
    """pendente (or bloqueada) → cancelada, only by the operator (14/10: the old brigadeiro Reel is replaced by the kit
    version and replanejar() cannot change the files) or the Gestor (03/11). The day becomes free for agendar();
    nothing published is ever touched."""
    if not _gestor_ou_operador():
        return {"ok": False, "erro": "só o operador ou o gestor cancelam um post (AUTOR['quem'] = 'operador: <motivo>')"}
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        if _reservado(alvo):
            return {"ok": False, "erro": _reservado(alvo)}
        if canal(alvo) == "feed" and alvo["estado"] in ("pendente", "bloqueada"):
            _marcar_stories_do_dia(d, (alvo["data"],), f"{item_id} foi cancelado: {str(motivo)[:120]}",
                                   era={alvo["data"]: item_id})
        try:
            _mudar(alvo, "cancelada", motivo=str(motivo)[:200])
        except TransicaoInvalida as exc:
            return {"ok": False, "erro": str(exc)}
        _gravar(d)
    return {"ok": True, "id": item_id, "data": alvo["data"]}


def adiar_a_partir(data: str, dias: int = 1, agora: float | None = None) -> dict:
    """Moves every pending post on `data` or later `dias` days ahead, keeping their order and hour (13/10: Matheus put a
    new video on the 14th and wanted the rest to skip a day). Only the operator; nothing is published or cancelled.
    Refuses when a moved post would land on a day already taken by a post that is not moving."""
    if not str(AUTOR["quem"]).startswith("operador:"):
        return {"ok": False, "erro": "só o operador remarca a agenda (AUTOR['quem'] = 'operador: <motivo>')"}
    try:
        inicio = dt.date.fromisoformat(str(data))
    except ValueError:
        return {"ok": False, "erro": "data (AAAA-MM-DD) inválida"}
    if int(dias) < 1:
        return {"ok": False, "erro": "dias tem de ser 1 ou mais"}
    agora = time.time() if agora is None else agora
    if inicio < dt.datetime.fromtimestamp(agora, _tz()).date():
        return {"ok": False, "erro": "data no passado"}
    with _exclusivo():
        d = carregar()
        mover = [i for i in d["itens"] if i["estado"] == "pendente" and i["data"] >= inicio.isoformat()]
        # one feed post and one story a day: a moved item only collides with a fixed one of the same slot
        fixos = {(i["data"], canal(i)) for i in d["itens"] if i not in mover and i["estado"] not in ("cancelada", "falhou")}
        novas = {i["id"]: (dt.date.fromisoformat(i["data"]) + dt.timedelta(days=int(dias))).isoformat() for i in mover}
        choque = sorted({data for data, can in {(novas[i["id"]], canal(i)) for i in mover} & fixos}
                        | {n for n in novas.values() if dia_sem_post(n)})
        if choque:
            return {"ok": False, "erro": f"cairia em dia já ocupado ou sem post: {', '.join(choque)}"}
        for i in mover:
            antes = i["data"]
            i["data"] = novas[i["id"]]
            _diario({"item": i["id"], "remarcado": True, "de_data": antes, "para_data": i["data"]})
        _gravar(d)
    return {"ok": True, "movidos": {i["id"]: i["data"] for i in mover}}


def replanejar(mudancas: list, agora: float | None = None) -> dict:
    """Changes the day, caption and/or Reel cover of pending posts in one go: [{"id", "data"?, "legenda"?, "capa"?, "capa_ms"?}] (14/10: Matheus asked
    to redo the week around the new offer, which swaps days and rewrites captions). Only the operator; all or
    nothing; the final calendar must still have one post per day, no day in the past and only valid captions."""
    if not str(AUTOR["quem"]).startswith("operador:"):
        return {"ok": False, "erro": "só o operador replaneja a agenda (AUTOR['quem'] = 'operador: <motivo>')"}
    agora = time.time() if agora is None else agora
    hoje = dt.datetime.fromtimestamp(agora, _tz()).date().isoformat()
    with _exclusivo():
        d = carregar()
        por_id = {i["id"]: i for i in d["itens"]}
        novo = {}
        for m in mudancas:
            it = por_id.get(m.get("id"))
            if not it:
                return {"ok": False, "erro": f"{m.get('id')}: não existe"}
            if it["estado"] != "pendente":
                return {"ok": False, "erro": f"{it['id']}: só post pendente muda (está {it['estado']})"}
            if it["id"] in novo:
                return {"ok": False, "erro": f"{it['id']}: repetido na lista"}
            alvo = dict(it, **{k: m[k] for k in ("data", "legenda", "capa", "capa_ms") if k in m})
            alvo["legenda"] = str(alvo.get("legenda", "")).strip()
            erro = (_validar_item(alvo) or ("data no passado" if alvo["data"] < hoje else "")
                    or (f"{alvo['data']}: {dia_sem_post(alvo['data'])}" if "data" in m and dia_sem_post(alvo["data"]) else ""))
            if erro:
                return {"ok": False, "erro": f"{it['id']}: {erro}"}
            novo[it["id"]] = alvo
        dias = {}
        for i in d["itens"]:
            final = novo.get(i["id"], i)
            if final["estado"] in ("cancelada", "falhou"):
                continue
            vaga = (final["data"], canal(final))  # one feed post and one story a day
            if vaga in dias:
                return {"ok": False, "erro": f"dois {'stories' if vaga[1] == 'story' else 'posts'} em {final['data']}: "
                                             f"{dias[vaga]} e {i['id']}"}
            dias[vaga] = i["id"]
        for i in d["itens"]:
            if i["id"] in novo and canal(i) == "feed" and novo[i["id"]]["data"] != i["data"]:
                _marcar_stories_do_dia(d, (i["data"], novo[i["id"]]["data"]), f"{i['id']} foi de {i['data']} para "
                                       f"{novo[i['id']]['data']}")
        for i in d["itens"]:
            if i["id"] not in novo:
                continue
            antes = dict(i)
            i.update(data=novo[i["id"]]["data"], legenda=novo[i["id"]]["legenda"],
                     **{k: novo[i["id"]][k] for k in ("capa", "capa_ms") if novo[i["id"]].get(k)})
            _diario({"item": i["id"], "replanejado": True, "de_data": antes["data"], "para_data": i["data"],
                     "legenda_mudou": antes.get("legenda") != i["legenda"]})
        _gravar(d)
    return {"ok": True, "agenda": {i["id"]: i["data"] for i in d["itens"] if i["id"] in novo}}


def trocar_formato(item_id: str, tipo: str, arquivos: list, capa: str = "", agora: float | None = None) -> dict:
    """Swaps the format and files of ONE pending post, keeping its id, day, hour, caption, state and creation time
    (17/10: the iFood post was a still Reel and Matheus wanted a single feed photo). Only the operator; the old
    Reel cover (capa/capa_ms) goes away unless the new format is a Reel with a new capa. Before writing, an exact copy
    of agenda.json is saved next to it, inside the same lock. Files in S3 are never touched."""
    if not str(AUTOR["quem"]).startswith("operador:"):
        return {"ok": False, "erro": "só o operador troca o formato (AUTOR['quem'] = 'operador: <motivo>')"}
    agora = time.time() if agora is None else agora
    hoje = dt.datetime.fromtimestamp(agora, _tz()).date().isoformat()
    with _exclusivo():
        bruto = _arq().read_bytes() if _arq().exists() else b""
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        if alvo["estado"] != "pendente":
            return {"ok": False, "erro": f"{item_id}: só post pendente muda (está {alvo['estado']})"}
        novo = {k: v for k, v in alvo.items() if k not in ("capa", "capa_ms")}
        novo.update(tipo=tipo, arquivos=list(arquivos or []), **({"capa": capa} if capa else {}))
        erro = _validar_item(novo) or ("data no passado" if novo["data"] < hoje else "")
        if erro:
            return {"ok": False, "erro": f"{item_id}: {erro}"}
        if novo == alvo:  # already in this format: write nothing, log nothing
            return {"ok": True, "id": item_id, "tipo": tipo, "arquivos": novo["arquivos"], "sem_mudanca": True}
        copia = PASTA / f"agenda.backup-formato-{item_id}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(agora))}.json"
        copia.write_bytes(bruto)
        antes = {k: alvo.get(k) for k in ("tipo", "arquivos", "capa", "capa_ms") if k in alvo}
        if canal(alvo) == "feed":
            _marcar_stories_do_dia(d, (alvo["data"],), f"{item_id} mudou de formato ({alvo['tipo']} para {tipo})",
                                   era={alvo["data"]: f"{item_id} como {alvo['tipo']}"})
        alvo.clear()
        alvo.update(novo)
        _gravar(d)
        _diario({"item": item_id, "formato_trocado": True, "de_formato": antes,
                 "para_formato": {k: novo[k] for k in ("tipo", "arquivos", "capa") if k in novo}})
    return {"ok": True, "id": item_id, "tipo": tipo, "arquivos": novo["arquivos"], "backup": str(copia)}


CHAMA_POST = re.compile(r"\bchama (o|a|pro|pra|para o|para a)\b|video-novo|post-novo|"
                        r"\b(carrossel|reel|v[ií]deo|post) nov[oa]\b|\bnov[oa] (carrossel|reel|v[ií]deo|post)\b", re.I)


def chama_post(it: dict) -> bool:
    """A story that sends people to the day's feed post ("chama o Reel", kit layouts video-novo/post-novo, "Carrossel
    novo."). 03/11: the week's stories carry the layout only in origem.titulo ("post-novo: ..."), which was not read,
    so "3 sinais ... Carrossel novo." went out at 9:00 and the carrossel, reproved, never did."""
    return canal(it) == "story" and bool(CHAMA_POST.search(
        f"{it.get('legenda') or ''} {json.dumps(it.get('ficha') or {}, ensure_ascii=False)} "
        f"{(it.get('origem') or {}).get('titulo') or ''}"))


NAO_SAI = ("bloqueada", "cancelada", "falhou")


# 07/12, Matheus: "A último story falou q o carrossel mostrava uma coisa e a postagem foi outra". The story of 06/12
# was drawn with the cover of the carousel planned for that day ("4 erros que custam caro"); that carousel was
# replaced by another (Visão geral do estoque) and the story, approved when it was made, went out with the old cover.
# Now any change to a day's feed post (cancelled, moved, swapped, format changed) marks the pending stories of that
# day that announce the post: `post_mudou` keeps the post they were made for. The advance check redoes them with the
# post that is there now, and none goes out with the mark.
def _feed_do_dia(d: dict, data: str) -> dict | None:
    return next((i for i in d["itens"] if i["data"] == data and canal(i) == "feed" and i["estado"] not in NAO_SAI), None)


def _marcar_stories_do_dia(d: dict, dias, motivo: str, era: dict | None = None) -> list[str]:
    """Marks (inside the caller's lock, before it changes anything) the pending stories of `dias` that announce the
    day's feed post: the id of the post each was made for ({data: post id} in `era`, else the current one)."""
    marcados = []
    for st in d["itens"]:
        if st["data"] in set(dias) and st["estado"] == "pendente" and chama_post(st) and not st.get("post_mudou"):
            feed = (era or {}).get(st["data"], (_feed_do_dia(d, st["data"]) or {}).get("id", ""))
            st["post_mudou"] = {"era": feed, "motivo": str(motivo)[:200]}
            st.pop("conferido", None)
            marcados.append(st["id"])
            _diario({"item": st["id"], "post_mudou": True, "era": feed, "motivo": str(motivo)[:200]})
    return marcados


def post_do_story_mudou(st: dict, d: dict | None = None) -> str:
    """Why this story cannot go out as it is ("" when it can): it was made for a feed post that is no longer the
    day's post. The mark is dropped when the day's post is again the one it was made for."""
    marca = st.get("post_mudou")
    if not marca:
        return ""
    agora_e = (_feed_do_dia(d or carregar(), st["data"]) or {}).get("id", "")
    if agora_e and agora_e == marca.get("era"):
        return ""
    return (f"o story foi feito para o post {marca.get('era') or '(nenhum)'} e o post do dia agora é "
            f"{agora_e or 'nenhum'} ({marca.get('motivo')})")


def segurar_stories_sem_post(agora: float | None = None, avisar=lambda texto: None) -> list[str]:
    """A story that announces the day's feed post never goes out alone (Matheus, 03/11: "fica um storys la falando que
    tem"): at its hour, if the day has no feed post or the post will not go out (bloqueada, cancelada, falhou), the
    story is blocked with the reason and `espera_post`. liberar() of that post brings the story back to pendente."""
    agora = time.time() if agora is None else agora
    momento = dt.datetime.fromtimestamp(agora, _tz())
    hoje, hora = momento.date().isoformat(), momento.strftime("%H:%M")
    segurados = []
    with _exclusivo():
        d = carregar()
        do_dia = [i for i in d["itens"] if i["data"] == hoje]
        feed = [i for i in do_dia if canal(i) == "feed"]
        if any(i["estado"] not in NAO_SAI for i in feed):
            return []  # the post is still coming (or already out): devido() makes the story wait for it
        for st in do_dia:
            if st["estado"] == "pendente" and st["hora"] <= hora and chama_post(st):
                post = feed[0]["id"] if feed else ""
                motivo = (f"o post que ele anuncia ({post}) não saiu hoje ({feed[0]['estado']})" if feed
                          else "anuncia um post e não há post no feed hoje")
                _mudar(st, "bloqueada", bloqueio=motivo, espera_post=post)
                segurados.append(st["id"])
        if segurados:
            _gravar(d)
    for sid in segurados:
        _chamar_aviso(avisar, f"🧭 Conteúdo: o story de hoje da @raiz.connect ({sid}) não saiu porque o post que ele "
                              "anuncia não saiu (story nunca anuncia post que não existe). O gestor decide o resto.")
    return segurados


def devido(agora: float | None = None) -> dict | None:
    """Today's post (or story) when its hour has come, unless one of the same slot was already published or
    attempted today. 27/10: a story that calls the day's feed post waits until that post is out (25/10 the 9:00 story
    "chama o Reel expectativa" went out while the Reel was only due at 11:45)."""
    agora = time.time() if agora is None else agora
    momento = dt.datetime.fromtimestamp(agora, _tz())
    hoje, hora = momento.date().isoformat(), momento.strftime("%H:%M")
    if dia_sem_post(hoje):
        return None
    d = carregar()
    do_dia = [i for i in d["itens"] if i["data"] == hoje]
    feitos = {canal(i) for i in do_dia if i["estado"] in ("publicando", "publicada", "incerta")}
    feed_do_dia = [i for i in do_dia if canal(i) == "feed" and i["estado"] != "cancelada"]
    feed_saiu = any(i["estado"] in ("publicada", "incerta") for i in feed_do_dia)
    # 03/11: a story that calls the post goes only after the post is out (never before it, never without it).
    return next((i for i in sorted(do_dia, key=lambda i: i["hora"])
                 if i["estado"] == "pendente" and i["hora"] <= hora and canal(i) not in feitos
                 and not (chama_post(i) and not feed_saiu)), None)


# ------------------------------------------------------------------ publishing

class Api:
    """The real Graph API with the Page token from the vault; media served by short-lived S3 links."""

    def __init__(self, token: str, ig: str):
        self.token, self.ig = token, ig

    def _pedir(self, metodo: str, caminho: str, params: dict) -> dict:
        import urllib.error
        import urllib.parse
        import urllib.request
        if metodo != "GET" and os.environ.get("AGENTEPESSOAL_ENSAIO") == "1":
            # migração ao Hermes (23/10): no ensaio, nada se publica nem se altera na Meta (whatsapp/helpers/ponte.py)
            return {"error": {"message": "ensaio do Hermes: nada se publica na Meta antes da virada"}}
        dados = urllib.parse.urlencode({**params, "access_token": self.token})
        if metodo == "GET":
            req = urllib.request.Request(f"{GRAPH}/{caminho}?{dados}")
        else:
            req = urllib.request.Request(f"{GRAPH}/{caminho}", data=dados.encode(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read())
            except Exception:
                return {"error": {"message": f"http {e.code}"}}

    def post(self, caminho, params):
        return self._pedir("POST", caminho, params)

    def get(self, caminho, params):
        return self._pedir("GET", caminho, params)

    def url(self, chave: str) -> str:
        """Short-lived S3 link from the host proxy, which holds the VM's AWS identity: the agent container has
        none (13/10: s1-pov failed with "Unable to locate credentials")."""
        import urllib.error
        import urllib.request
        req = urllib.request.Request(f"{PROXY}/arquivos/conteudo", data=json.dumps({"chave": chave}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                out = json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                out = json.loads(e.read())
            except Exception:
                out = {"error": f"http {e.code}"}
        except OSError as e:
            out = {"error": f"proxy fora do ar ({e})"}
        if not out.get("url"):
            raise RuntimeError(f"link do arquivo {chave}: {out.get('error', 'sem resposta')}")
        return out["url"]


def _ok(r: dict, etapa: str) -> dict:
    if not isinstance(r, dict) or r.get("error") or not r.get("id"):
        msg = (r or {}).get("error", {}).get("message", "sem resposta") if isinstance(r, dict) else "sem resposta"
        raise RuntimeError(f"{etapa}: {msg[:200]}")
    return r


def _esperar_pronto(api, cid: str, dormir=time.sleep) -> None:
    limite = time.time() + ESPERA_PROCESSAR
    while True:
        st = api.get(cid, {"fields": "status_code"}).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"a Meta recusou o arquivo ({st})")
        if time.time() > limite:
            raise RuntimeError("a Meta não terminou de processar o arquivo em 10 min")
        dormir(10)


def preparar(item: dict, api, dormir=time.sleep) -> str:
    """Creates the media container(s) and waits until Meta has processed them. Nothing is public yet."""
    ig = api.ig
    if item["tipo"] == "REELS":
        # 14/10: with no cover Meta took the first frame, and the "Raiz invisível" Reel opens on black: a black square
        # in the grid. A cover image ("capa", S3 jpg) wins; else the frame at "capa_ms", 1.5 s by default.
        params = {"media_type": "REELS", "video_url": api.url(item["arquivos"][0]), "caption": item["legenda"],
                  "share_to_feed": "true"}
        if item.get("capa"):
            params["cover_url"] = api.url(item["capa"])
        else:
            params["thumb_offset"] = str(int(item.get("capa_ms") or CAPA_MS))
        cid = _ok(api.post(f"{ig}/media", params), "criar o Reel")["id"]
    elif item["tipo"] == "IMAGE":
        # single feed photo: image_url + caption only. "IMAGE" is our schema name; the Graph API takes no media_type
        # for a feed photo (media_type is only CAROUSEL, REELS or STORIES).
        cid = _ok(api.post(f"{ig}/media", {"image_url": api.url(item["arquivos"][0]), "caption": item["legenda"]}),
                  "criar a foto")["id"]
    elif item["tipo"] == "STORY":
        arq = item["arquivos"][0]
        midia = {"video_url": api.url(arq)} if arq.lower().endswith(".mp4") else {"image_url": api.url(arq)}
        cid = _ok(api.post(f"{ig}/media", {"media_type": "STORIES", **midia}), "criar o story")["id"]
    elif item["tipo"] == "CARROSSEL":
        filhos = [_ok(api.post(f"{ig}/media", {"image_url": api.url(k), "is_carousel_item": "true"}), f"imagem {n + 1}")["id"]
                  for n, k in enumerate(item["arquivos"])]
        for f in filhos:
            _esperar_pronto(api, f, dormir)
        cid = _ok(api.post(f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(filhos),
                                           "caption": item["legenda"]}), "criar o carrossel")["id"]
    else:  # never guess: an unknown type must not go out as a carousel
        raise ValueError(f"tipo desconhecido: {item.get('tipo')!r}")
    _esperar_pronto(api, cid, dormir)
    return cid


_PADRAO = object()


def especialistas():
    """plugins/especialistas' helper, or None when no copy is installed (then posts go out as before). A copy that
    exists but does not load raises: the gate treats that as an error and blocks (fail closed)."""
    caminho = next((p for p in ESPECIALISTAS if p.exists()), None)
    if caminho is None:
        return None
    nome, mtime = "especialistas_conteudo", caminho.stat().st_mtime_ns
    antigo = sys.modules.get(nome)
    if antigo is None or getattr(antigo, "_mtime", None) != (str(caminho), mtime):
        spec = importlib.util.spec_from_file_location(nome, caminho)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m._mtime = (str(caminho), mtime)
        sys.modules[nome] = m
    return sys.modules[nome]


def uma_linha(motivos, limite: int = 200) -> str:
    texto = "; ".join(str(m).strip() for m in (motivos if isinstance(motivos, list) else [motivos]) if str(m).strip())
    texto = " ".join(texto.split()) or "sem motivo dito"
    return texto if len(texto) <= limite else texto[:limite - 1] + "…"


def o_que_o_catalogo_diz(funcionalidade: str) -> str:
    """What funcionalidades.json confirms about the post's feature, "" when it is not there. 23/12: the Crítico reproved
    "a compra recebida vira conta a pagar sozinha" as not confirmed, because the gate never handed it the catalog."""
    try:
        d = json.loads((Path(__file__).resolve().parents[1] / "funcionalidades.json").read_text(encoding="utf-8"))
        lista = d if isinstance(d, list) else d.get("funcionalidades", d)
        achada = next((x for x in lista if x.get("id") == funcionalidade), None) if funcionalidade else None
    except (OSError, ValueError, AttributeError):
        return ""
    return f"o catálogo do sistema confirma sobre {achada['nome']}: {achada['o_que_faz']}" if achada else ""


def material_do_post(item: dict) -> tuple[str, dict]:
    """(tipo, material) for criticar(): the caption, the format and the local copies of the files when they exist
    (semana.aprovar() leaves them in cache/<id>/, the same place baixar_post() uses). A Reel also brings what is
    inside the video (material_do_video): frames and the narration."""
    pasta = PASTA / "cache" / item["id"]
    imagens = [str(pasta / k.rsplit("/", 1)[-1]) for k in list(item.get("arquivos") or []) + ([item["capa"]] if item.get("capa") else [])
               if k.lower().endswith(JPG) and (pasta / k.rsplit("/", 1)[-1]).exists()]
    tipo = {"CARROSSEL": "carrossel", "STORY": "story"}.get(item.get("tipo"), "post")
    material = {"formato": item.get("tipo"), "legenda": item.get("legenda", ""), "data": item.get("data"),
                "titulo": (item.get("origem") or {}).get("titulo", "") or (item.get("ficha") or {}).get("titulo", ""),
                "imagens": imagens}
    if (item.get("ficha") or {}).get("brief"):
        material["brief"] = str(item["ficha"]["brief"])[:1500]
    if (certo := o_que_o_catalogo_diz((item.get("origem") or {}).get("funcionalidade", ""))):
        material["catalogo"] = certo
    if item.get("tipo") == "REELS":
        try:
            material.update(material_do_video(item, material["imagens"]))
        except Exception as exc:  # the Crítico says what it could not see; the gate decides
            material["video"] = f"o vídeo não pôde ser aberto para a crítica ({type(exc).__name__}: {str(exc)[:120]})"
    return tipo, material


# ---- what is inside a Reel (21/10, Matheus: "pode fazer o do Crítico ver o vídeo") --------------------------------
# The Crítico read only the caption and the cover of a Reel, so it could not check his own AR Board rule ("a tela mostra
# o que a narração diz no mesmo momento; nada de letra cortada no último quadro") and blocked the iFood video for
# "fatos não comprovados no material". Now it gets QUADROS frames spread over the video (the last one just before the
# end, where the CTA is) with their second in the name, and the narration with timestamps.
QUADROS = (0.06, 0.25, 0.45, 0.65, 0.85)
FIM_S = 0.6  # the last frame: this many seconds before the end
_OUVIR = None  # set by the tests; else plugins/video/helpers/gemini.py `ouvir`
# 24/10: s2-expectativa was reproved for "at 13.3 s the voice already says 'Com 40% de desconto eu levo'", but the
# video is in sync (that line is at 18.0 s; at 13.3 s it says "Deixe em consignação?", which is on the screen). The
# seconds came from Gemini, which writes them as text and ran 4 to 6 s early (two runs: 14.2 s and 12.8 s). Now the
# times are measured on the video's own audio (faster-whisper, the same one that transcribes the phone's audio);
# without it, the ficha's measured falas; Gemini only as the last resort, and the Crítico is told its times are rough.
_TRANSCREVER = None  # set by the tests; else _whisper
WHISPER = "small"
SEM_FALA = "(nenhuma fala ouvida no áudio do vídeo)"


def _whisper(audio: str) -> str:
    """'[13.5s a 14.7s] frase' per line (never a dash: the Crítico's fixed rule reproves any travessão in the material), the times measured on the audio; '' when nothing is said."""
    import subprocess

    import numpy as np
    from faster_whisper import WhisperModel

    bruto = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", audio, "-f", "s16le", "-ac", "1", "-ar",
                            "16000", "-"], capture_output=True, check=True, timeout=120).stdout
    som = np.frombuffer(bruto, np.int16).astype(np.float32) / 32768.0
    modelo = WhisperModel(WHISPER, device="cpu", compute_type="int8", cpu_threads=2)
    segmentos, _ = modelo.transcribe(som, language="pt", vad_filter=True)
    return "\n".join(f"[{s.start:.1f}s a {s.end:.1f}s] {s.text.strip()}" for s in segmentos if s.text.strip())


def falas_da_ficha(item: dict) -> str:
    falas = (item.get("ficha") or {}).get("falas") or []
    return "\n".join(f"[{float(f['inicio']):.1f}s a {float(f['fim']):.1f}s] {str(f['texto']).strip()}" for f in falas)


MAX_QUADROS = 8
MIN_FALAS_QUADROS = 3  # fewer falas measured than this: the frames are spread over the video (QUADROS)
FOLGA_FALA = 0.25  # the frame is taken this long before the fala ends (after it, the scene may already be changing)


def fim_das_falas(narracao: str, duracao: float) -> list[tuple[float, str]]:
    """[(second, what was said)] at the end of each fala measured on the audio ("[1.0s a 3.2s] frase"), at most
    MAX_QUADROS spread over the video; [] when the narration has no measured times."""
    if not str(narracao).startswith("tempos medidos"):
        return []
    achados = re.findall(r"\[(\d+(?:\.\d+)?)s a (\d+(?:\.\d+)?)s\] ([^\n]+)", narracao)
    falas = [(round(max(0.0, min(float(fim), duracao) - FOLGA_FALA), 1), " ".join(texto.split())[:80])
             for _, fim, texto in achados if float(fim) - FOLGA_FALA < duracao - FIM_S]
    if len(falas) > MAX_QUADROS:
        passo = (len(falas) - 1) / (MAX_QUADROS - 1)
        falas = [falas[round(k * passo)] for k in range(MAX_QUADROS)]
    return falas


def narracao_do_video(item: dict, audio: Path) -> str:
    """The narration with its times, for the Crítico's fala × tela check: measured on the audio first."""
    falha = ""
    try:
        # 11/12: raiz2-d1-reels was reproved for "nenhuma fala ouvida", but the narrated video has a voice: the audio
        # in the cache was from the first version of the post (music only) and was never extracted again when the
        # operator swapped the video. The audio is taken again whenever the video is newer than it.
        video = audio.parent / _video_nome(item)
        if not audio.exists() or (video.exists() and video.stat().st_mtime > audio.stat().st_mtime):
            _rodar(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1",
                    "-b:a", "64k", str(audio)])
        medida = (_TRANSCREVER or _whisper)(str(audio)).strip()
        if medida:
            return "tempos medidos no áudio do vídeo:\n" + medida
    except Exception as exc:
        falha = f"{type(exc).__name__}: {str(exc)[:120]}"
    if falas_da_ficha(item):
        return "tempos da ficha, medidos quando o vídeo foi feito:\n" + falas_da_ficha(item)
    if str(item.get("roteiro") or "").strip():
        return str(item["roteiro"]).strip()
    if not falha:
        return SEM_FALA
    try:
        return ("(tempos aproximados, escritos por um modelo que ouviu o áudio: podem estar adiantados alguns "
                "segundos; não reprove por desencontro de fala e tela só por eles)\n" + _ouvir()(str(audio)).strip())
    except Exception as exc:
        return f"(narração não transcrita: {falha}; {type(exc).__name__}: {str(exc)[:120]})"


def _video_nome(item: dict) -> str:
    return next(k for k in item["arquivos"] if k.lower().endswith(".mp4")).rsplit("/", 1)[-1]


def _rodar(cmd: list, timeout: int = 120) -> str:
    import subprocess

    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]}: {r.stderr.strip()[-200:]}")
    return r.stdout


def _video_local(item: dict, baixar=None) -> Path:
    chave = next(k for k in item["arquivos"] if k.lower().endswith(".mp4"))
    pasta = PASTA / "cache" / item["id"]
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / chave.rsplit("/", 1)[-1]
    if not destino.exists() or destino.stat().st_size == 0:
        if baixar is None:
            import urllib.request

            baixar = lambda chave_, caminho: urllib.request.urlretrieve(Api("", "").url(chave_), caminho)  # noqa: E731
        baixar(chave, str(destino))
    return destino


def _ouvir():
    if _OUVIR is not None:
        return _OUVIR
    caminho = Path(__file__).resolve().parents[2] / "video" / "helpers" / "gemini.py"
    spec = importlib.util.spec_from_file_location("conteudo_video_gemini", caminho)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.ouvir


def material_do_video(item: dict, imagens: list | None = None, baixar=None) -> dict:
    """{"imagens": capa + frames (q<n>_<segundo>s.jpg), "narracao": "[0.6s] …" or a note, "quadros": a line per frame}."""
    video = _video_local(item, baixar)
    pasta = video.parent / "quadros"
    pasta.mkdir(exist_ok=True)
    duracao = float(_rodar(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)]))
    tempos = [round(duracao * f, 1) for f in QUADROS] + [round(max(0.0, duracao - FIM_S), 1)]
    narracao = narracao_do_video(item, pasta.parent / "narracao.mp3")
    # 11/11: both new Reels were reproved finished for a frame caught in the middle of an animation ("o texto
    # 'custando' está cortado"; "a conta na tela está incompleta: R$30 - R$11 -"): frames at fixed fractions of the
    # video fall while a text is still coming in. With the falas measured on the audio, each frame is taken at the END
    # of a fala, when the scene has shown everything the voice said.
    falas = fim_das_falas(narracao, duracao)
    if len(falas) < MIN_FALAS_QUADROS:
        # 04/12, real: the Reel of 07/12 (music, no voice) went with 2 frames, because the transcription heard one
        # "fala" in the song; the Crítico reproved it for "material insuficiente para julgar o Reel inteiro"
        falas = []
    if falas:
        tempos = [t for t, _ in falas] + [round(max(0.0, duracao - FIM_S), 1)]
    quadros = []
    for n, t in enumerate(tempos, 1):
        destino = pasta / f"q{n}_{t:.1f}s.jpg"
        if not destino.exists():
            _rodar(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1", "-q:v", "3",
                    "-vf", "scale=720:-2", str(destino)])
        quadros.append(str(destino))
    capa = [i for i in (imagens or []) if i not in quadros][:1]
    ditas = [f" (fim da fala «{fala}»)" for _, fala in falas] + [" (o fim do vídeo)"] if falas else [""] * len(tempos)
    ordem = (["capa"] if capa else []) + [f"segundo {t:.1f}{d}" for t, d in zip(tempos, ditas)]
    return {"imagens": capa + quadros, "duracao_s": round(duracao, 1),
            "quadros": "ordem das imagens: " + "; ".join(f"{n} = {o}" for n, o in enumerate(ordem, 1))
                        # 22/10: the same Reel passed and then failed for a voice 0.4 s ahead of a scene change
                        + ". Os quadros são de instantes fixos: perto de uma troca de cena a fala pode adiantar ou "
                          "atrasar até 1 s; desencontro é a tela errada durante a fala, não num instante de transição.",
            "narracao": narracao}


def portao(item: dict, critico=_PADRAO) -> dict:
    """The Crítico's gate before a post goes out: {"publicar": bool, "motivo", "critica"?}. No especialistas plugin:
    publish as before. Released by Matheus (item["liberado"]): publish without asking again. Anything but a clean
    "aprova" (reprova, exception, odd answer, plugin that does not load) blocks."""
    if item.get("liberado"):
        return {"publicar": True, "motivo": f"liberado por {item['liberado'].get('por', 'Matheus')}"}
    try:
        esp = especialistas() if critico is _PADRAO else critico
    except Exception as exc:
        return {"publicar": False, "motivo": f"o Crítico não carregou ({type(exc).__name__}: {str(exc)[:120]})"}
    if esp is None:
        return {"publicar": True, "motivo": "sem Crítico instalado"}
    try:
        r = esp.criticar(*material_do_post(item))
    except Exception as exc:
        return {"publicar": False, "motivo": f"o Crítico falhou ({type(exc).__name__}: {str(exc)[:120]})"}
    veredito = r.get("veredito") if isinstance(r, dict) else None
    critica = {"veredito": veredito, "motivos": list((r or {}).get("motivos") or [])[:5] if isinstance(r, dict) else []}
    if veredito == "aprova":
        return {"publicar": True, "motivo": "o Crítico aprovou", "critica": critica}
    if veredito == "reprova":
        return {"publicar": False, "motivo": "o Crítico reprovou: " + uma_linha(critica["motivos"]), "critica": critica}
    return {"publicar": False, "motivo": f"resposta do Crítico sem veredito claro ({str(r)[:80]})"}


def _chamar_aviso(avisar, texto: str, botoes: list | None = None) -> None:
    """The job loop's notifier takes buttons; the tests' list.append takes the text alone."""
    if botoes:
        try:
            avisar(texto, botoes)
            return
        except TypeError:
            pass
    avisar(texto)


def liberar(item_id: str, motivo: str, quem: str = "matheus") -> dict:
    """Matheus's override of the Crítico (20/10): a blocked post goes back to pendente, or a pending one is marked to
    go without the gate. Only on his explicit word (button or a message saying so); who, when and why are kept on the
    post and in the journal. Nothing is published here: the job loop does it at the post's hour, on its day."""
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo (o que o Matheus disse)"}
    registro = {"por": str(quem)[:80], "em": time.time(), "motivo": str(motivo)[:200]}
    antes = AUTOR["quem"]
    AUTOR["quem"] = f"{quem}: liberou {item_id}"
    try:
        with _exclusivo():
            d = carregar()
            alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
            if not alvo:
                return {"ok": False, "erro": f"{item_id}: não existe"}
            if alvo["estado"] == "bloqueada":
                registro["bloqueio"] = alvo.get("bloqueio", "")
                _mudar(alvo, "pendente", liberado=registro)
                # the stories held because this post did not go out come back with it (they wait for it to publish)
                for st in d["itens"]:
                    if st["estado"] == "bloqueada" and st.get("espera_post") == item_id:
                        _mudar(st, "pendente", liberado=dict(registro, motivo=f"o post {item_id} foi liberado"))
            elif alvo["estado"] == "pendente":
                alvo["liberado"] = registro
                _diario({"item": item_id, "liberado": registro})
            else:
                return {"ok": False, "erro": f"{item_id}: está {alvo['estado']}, nada a liberar"}
            _gravar(d)
    finally:
        AUTOR["quem"] = antes
    return {"ok": True, "id": item_id, "data": alvo["data"], "hora": alvo["hora"]}


def antecipar(item_id: str, motivo: str, quem: str = "matheus", agora: float | None = None) -> dict:
    """His "Poste agora" (25/10: "Poste agora" ... "Eu ja falei que quem decide sou eu", and the agent had no way): a
    pending post goes to TODAY at THIS minute and the job loop publishes it on its next pass, through the same Crítico
    gate. Only on his explicit word; refused when today's slot of the same kind (feed/story) is taken."""
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo (o que o Matheus disse)"}
    agora = time.time() if agora is None else agora
    momento = dt.datetime.fromtimestamp(agora, _tz())
    hoje, hora = momento.date().isoformat(), momento.strftime("%H:%M")
    antes = AUTOR["quem"]
    AUTOR["quem"] = f"{quem}: antecipou {item_id}"
    try:
        with _exclusivo():
            d = carregar()
            alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
            if not alvo:
                return {"ok": False, "erro": f"{item_id}: não existe"}
            if alvo["estado"] != "pendente":
                return {"ok": False, "erro": f"{item_id}: está {alvo['estado']} (só um post pendente vai para agora)"}
            outro = next((i for i in d["itens"] if i is not alvo and i["data"] == hoje and canal(i) == canal(alvo)
                          and i["estado"] not in ("cancelada", "falhou")), None)
            if outro:
                return {"ok": False, "erro": f"hoje já tem {canal(alvo)} ({outro['id']}, {outro['estado']}): "
                                             "um por dia; o operador decide qual vai"}
            de = {"data": alvo["data"], "hora": alvo["hora"]}
            alvo["data"], alvo["hora"] = hoje, hora
            alvo["antecipado"] = {"por": str(quem)[:80], "em": agora, "motivo": str(motivo)[:200], "de": de}
            _diario({"item": item_id, "antecipado": alvo["antecipado"]})
            _gravar(d)
    finally:
        AUTOR["quem"] = antes
    return {"ok": True, "id": item_id, "data": hoje, "hora": hora,
            "aviso": "a rotina publica na próxima passada (alguns minutos), depois do Crítico"}


# ---- the advance check (22/10, Matheus: "Se o crítico rejeita, automáticamente deveria ser refeito, e não logo antes
# de postar, durante a etapa de criação"). The garantia was blocked twice at its hour that day. Now every pending post
# is judged CONFERIR_HORAS before it goes out, on the exact files and caption (impressao); a reproved one is redone by
# the agent (semana.refazer_item, up to REFAZER_MAX times) and judged again; what cannot be redone is a journal event
# the Gestor acts on (04/11: no question to Matheus, no "Publicar mesmo assim" button). At the hour, an approval of the
# same impressao is the gate: nothing is judged again at the last minute.
CONFERIR_HORAS = 36
REFAZER_MAX = 2


def _quando(item: dict) -> float:
    return dt.datetime.fromisoformat(f"{item['data']}T{item['hora']}:00").replace(tzinfo=_tz()).timestamp()


def _chaves(item: dict) -> list:
    return list(item.get("arquivos") or []) + ([item["capa"]] if item.get("capa") else [])


def _cache_do_item(item: dict, url=None, baixar=None) -> None:
    """The post's files in cache/<id>/, where the Crítico reads them (material_do_post)."""
    import urllib.request
    pasta = PASTA / "cache" / item["id"]
    pasta.mkdir(parents=True, exist_ok=True)
    for chave in _chaves(item):
        destino = pasta / chave.rsplit("/", 1)[-1]
        if not destino.exists() or destino.stat().st_size == 0:
            link = (url or Api("", "").url)(chave)
            (baixar or (lambda l, c: urllib.request.urlretrieve(l, c)))(link, str(destino))


def impressao(item: dict) -> str:
    """sha256 of what goes out: format, caption, file names and their bytes in the cache; "" when a file is missing."""
    import hashlib
    h = hashlib.sha256(json.dumps([item.get("tipo"), item.get("legenda"), _chaves(item)], ensure_ascii=False).encode())
    for chave in _chaves(item):
        caminho = PASTA / "cache" / item["id"] / chave.rsplit("/", 1)[-1]
        if not caminho.exists() or caminho.stat().st_size == 0:
            return ""
        h.update(caminho.read_bytes())
    return h.hexdigest()


def _anotar(item_id: str, evento: dict, **campos) -> bool:
    """Fields of a still pending post (no state change), journaled."""
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo or alvo["estado"] != "pendente":
            return False
        alvo.update(campos)
        _gravar(d)
    _diario({"item": item_id, **evento})
    return True


def refeito(item_id: str, arquivos: list, motivo: str, ficha: dict | None = None, capa: str | None = None,
            legenda: str | None = None) -> dict:
    """The agent's redo of a pending post the advance check reproved: same id, day, hour and format, new files
    (already in S3 and in the cache), the new cover of a Reel when it has one, the ficha of the new version for a post
    with its own, and the caption only when a new one comes (23/12: the post and its caption gain the result). The old check goes away, so the next pass judges the new files."""
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo or alvo["estado"] != "pendente":
            return {"ok": False, "erro": f"{item_id}: só post pendente é refeito"}
        if _reservado(alvo):
            return {"ok": False, "erro": _reservado(alvo)}
        novo = dict(alvo, arquivos=list(arquivos or []), **({"ficha": ficha} if ficha is not None else {}),
                    **({"capa": capa} if capa is not None else {}),
                    **({"legenda": legenda} if legenda is not None else {}))
        erro = _validar_item(novo)
        if erro:
            return {"ok": False, "erro": f"{item_id}: {erro}"}
        antes = alvo["arquivos"]
        alvo["arquivos"] = list(arquivos)
        if ficha is not None:
            alvo["ficha"] = ficha
        if capa is not None:
            alvo["capa"] = capa
        legenda_antes = alvo.get("legenda")
        if legenda is not None:
            alvo["legenda"] = legenda
        alvo.pop("conferido", None)
        alvo.pop("post_mudou", None)  # redone with the day's post as it is now
        _gravar(d)
    _diario({"item": item_id, "refeito": True, "de": antes, "para": list(arquivos), "motivo": str(motivo)[:300],
             **({"legenda_antes": legenda_antes} if legenda is not None else {})})
    return {"ok": True, "id": item_id, "arquivos": list(arquivos)}


def anotar_ficha(item_id: str, ficha: dict, motivo: str) -> dict:
    """Gives a scheduled post (pendente or bloqueada) the ficha it lacks, or a better one (24/10: the posts scheduled by
    hand before the ficha existed). The Crítico reads the ficha too, so a pending post is judged again on the next
    pass of the advance check. Nothing else changes: day, hour, files, caption and state stay."""
    if not str(motivo or "").strip():
        return {"ok": False, "erro": "diga o motivo"}
    erro = validar_ficha(ficha)
    if erro:
        return {"ok": False, "erro": f"{item_id}: {erro}"}
    with _exclusivo():
        d = carregar()
        alvo = next((i for i in d["itens"] if i["id"] == item_id), None)
        if not alvo:
            return {"ok": False, "erro": f"{item_id}: não existe"}
        if alvo["estado"] not in ("pendente", "bloqueada"):
            return {"ok": False, "erro": f"{item_id}: está {alvo['estado']}, a ficha não muda mais nada"}
        tinha = "ficha" in alvo
        alvo["ficha"] = ficha
        julgado = alvo.pop("conferido", None) if alvo["estado"] == "pendente" else None
        if (julgado or {}).get("veredito") == "reprova":  # he was told "pendente": he hears when it is solved
            alvo["avisado_reprova"] = True
        _gravar(d)
    _diario({"item": item_id, "ficha": "trocada" if tinha else "nova", "fonte": str(ficha["fonte"])[:200],
             "motivo": str(motivo)[:300], **({"conferido_antes": julgado.get("veredito")} if julgado else {})})
    return {"ok": True, "id": item_id, "estado": alvo["estado"], "julga_de_novo": bool(julgado)}


def aprovado_na_criacao(item: dict) -> str:
    """11/11 (Matheus: "você faz milhões de correções mas nunca resolve a causa raiz"): Wednesday's carousel, approved
    by the Crítico when it was made, was reproved the next day by another draw of the same Crítico on the same files
    and the day lost its post. A post the Crítico approved when it was made and that did not change since (same
    caption, the same files of that version) is not judged again: the reason ("" when it must be judged). A Reel is
    rendered after its preview was approved, so what counts for it is the judgement of the finished video."""
    o = item.get("origem") or {}
    if not o.get("semana") or not re.fullmatch(r"s\d{8}-\d{1,3}", str(o["semana"])):
        return ""
    try:
        s = json.loads((PASTA / "semanas" / f"{o['semana']}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    p = next((x for x in s.get("propostas") or [] if x.get("n") == o.get("n")), None)
    if not p or p.get("estado") != "agendada" or (p.get("critica") or {}).get("veredito") != "aprova" or p.get("liberado"):
        return ""
    if str(p.get("legenda") or "").strip() != str(item.get("legenda") or "").strip():
        return ""
    if item.get("tipo") == "REELS":
        # 11/11: three finished Reels were scheduled on the preview's approval and reproved at the advance check, with
        # no time to redo. The finished video is judged when the render ends (semana.julgar_video): the one approved
        # there, unchanged, is not judged again. A Reel that was not judged finished still is.
        visto = (p.get("video") or {}).get("julgado") or {}
        video = next((Path(str(a)).name for a in item.get("arquivos") or [] if str(a).lower().endswith(".mp4")), "")
        return ("o Crítico aprovou o vídeo pronto e a peça não mudou"
                if visto.get("veredito") == "aprova" and visto.get("arquivo") and video.endswith(visto["arquivo"]) else "")
    feitos = [Path(str(a)).stem for a in p.get("arquivos") or []]
    chaves = [Path(str(a)).stem for a in item.get("arquivos") or []]
    if not feitos or len(feitos) != len(chaves) or not all(k.endswith(f) for k, f in zip(chaves, feitos)):
        return ""
    return "o Crítico aprovou na criação e a peça não mudou"


def regras_fixas_do_post(item: dict) -> str:
    """The deterministic checks at the advance check: what code can say without a model ("" when fine)."""
    erro = validar_legenda(item.get("legenda"))
    if erro:
        return erro
    esp = especialistas()
    if esp is None:
        return ""
    try:
        r = list(esp.regras_fixas("post", {"legenda": item.get("legenda")}) or [])
        proibida = getattr(esp, "LEGENDA_GENERICA", None)
        achado = proibida.search(str(item.get("legenda") or "")) if proibida is not None else None
        if achado:
            r.append(f"a legenda usa \"{achado.group(0)}\" (genérico, a marca não usa)")
    except Exception:
        return ""
    return "; ".join(str(x) for x in r)


def conferir_antes(agora: float | None = None, critico=_PADRAO, refazer=None, avisar=lambda texto: None,
                   url=None, baixar=None) -> dict | None:
    """One pass of the advance check: the next pending post (within CONFERIR_HORAS, not released by Matheus) whose
    exact material was not judged yet goes through the same gate as at the hour. One post per pass: the Crítico and
    the Designer take minutes. refazer(item, critica) -> {"ok"} is the agent's redo (semana.refazer_item)."""
    agora = time.time() if agora is None else agora
    fila = sorted((i for i in carregar()["itens"] if i["estado"] == "pendente" and not i.get("liberado")
                   and agora < _quando(i) <= agora + CONFERIR_HORAS * 3600), key=_quando)
    for item in fila:
        try:
            _cache_do_item(item, url, baixar)
        except Exception as exc:  # no file to judge now: the gate at the hour still runs
            print(f"conteudo: conferir {item['id']}: arquivo não baixou ({exc})", flush=True)
            continue
        marca = impressao(item)
        mudou = post_do_story_mudou(item) if item.get("post_mudou") else ""
        if item.get("post_mudou") and not mudou:  # the day's post is again the one it was made for
            _anotar(item["id"], {"post_mudou": "voltou"}, post_mudou=None)
            item = dict(item, post_mudou=None)
        visto = (item.get("conferido") or {}).get("impressao") == marca
        if not marca or (visto and (not mudou or item["conferido"].get("veredito") == "reprova")):
            continue
        estavel = aprovado_na_criacao(item)
        if mudou:  # no draw of the Crítico on the old version: it is redone with the post of the day as it is now
            novo = (_feed_do_dia(carregar(), item["data"]) or {}).get("id")
            gate = {"publicar": False, "motivo": mudou,
                    "critica": {"veredito": "reprova", "motivos": [mudou], "post_mudou": True, "sem_post": not novo}}
        elif estavel:  # approved when made and unchanged: only what code can check, never another draw of the Crítico
            fixa = regras_fixas_do_post(item)
            gate = ({"publicar": False, "motivo": f"regra fixa: {fixa}", "critica": {"veredito": "reprova", "motivos": [fixa]}}
                    if fixa else {"publicar": True, "motivo": estavel})
        else:
            gate = portao(item, critico)
        if gate["publicar"]:
            _anotar(item["id"], {"conferido": "aprova"},
                    conferido={"impressao": marca, "em": agora, "veredito": "aprova", "motivo": gate["motivo"]})
            if item.get("avisado_reprova"):  # the reproval was an event for the Gestor; solved, it is no longer one
                _anotar(item["id"], {"avisado": "resolvido"}, avisado_reprova=False)
            return {"id": item["id"], "veredito": "aprova"}
        if not gate.get("critica"):  # the Crítico failed (timeout, no verdict): not a reproval, try again next pass
            return {"id": item["id"], "veredito": "erro", "motivo": gate["motivo"]}
        critica = gate["critica"]
        feitas = int(item.get("refeitas") or 0)
        if item.get("reservado"):
            erro = "peça reservada pelo Matheus: só o operador refaz"
        elif refazer is None:
            erro = "não há quem refaça"
        elif feitas >= REFAZER_MAX:
            erro = f"já refiz {feitas} vezes"
        else:
            try:
                r = refazer(item, critica)
            except Exception as exc:
                r = {"ok": False, "erro": f"{type(exc).__name__}: {str(exc)[:120]}"}
            _anotar(item["id"], {"refazer": bool(r.get("ok")), "tentativa": feitas + 1,
                                 **({} if r.get("ok") else {"erro": str(r.get("erro"))[:200]})}, refeitas=feitas + 1)
            if r.get("ok"):
                return {"id": item["id"], "veredito": "reprova", "refeito": True}
            erro = str(r.get("erro") or "sem motivo")
        # 04/11: no message here. The journal line is an event: the Gestor runs within minutes and decides (another
        # redo with a better instruction, swap, cancel, or create another) and tells Matheus what it decided.
        _anotar(item["id"], {"conferido": "reprova", "motivo": gate["motivo"][:300], "nao_refez": uma_linha(erro, 160)},
                conferido={"impressao": marca, "em": agora, "veredito": "reprova", "motivo": gate["motivo"]},
                avisado_reprova=True)
        return {"id": item["id"], "veredito": "reprova", "refeito": False, "erro": erro}
    return None


def rodar(api, avisar=lambda texto: None, agora: float | None = None, dormir=time.sleep, critico=_PADRAO) -> dict | None:
    """One pass of the job loop: publishes today's post if due and the Crítico's gate lets it. The reservation
    (pendente → publicando) is saved before talking to Meta, so two passes can never publish the same item."""
    segurar_stories_sem_post(agora, avisar)
    previsto = devido(agora)
    if not previsto:
        return None
    conf = previsto.get("conferido") or {}
    mudou = post_do_story_mudou(previsto)
    if mudou:  # 07/12: never a story with the cover and text of a post that is not the day's post
        gate = {"publicar": False, "motivo": mudou}
    elif (not previsto.get("liberado") and conf.get("veredito") == "aprova" and conf.get("impressao")
            and conf["impressao"] == impressao(previsto)):  # the same files and caption the Crítico approved before
        gate = {"publicar": True, "motivo": "o Crítico aprovou na conferência antecipada"}
    elif not previsto.get("liberado") and aprovado_na_criacao(previsto) and not regras_fixas_do_post(previsto):
        gate = {"publicar": True, "motivo": aprovado_na_criacao(previsto)}  # 11/11: no second draw at the hour either
    else:
        gate = portao(previsto, critico)  # outside the lock: it may call a model
    if not gate["publicar"]:
        with _exclusivo():
            d = carregar()
            alvo = next((i for i in d["itens"] if i["id"] == previsto["id"]), None)
            if not alvo or alvo["estado"] != "pendente":
                return None
            if alvo.get("liberado"):  # released while the Crítico was thinking: next pass publishes it
                return None
            _mudar(alvo, "bloqueada", bloqueio=gate["motivo"], **({"critica": gate["critica"]} if gate.get("critica") else {}))
            _gravar(d)
        # 04/11: a notice, not a question: the Gestor gets the event and decides (redo, swap, cancel, create another)
        _chamar_aviso(avisar, f"🧭 Conteúdo: o post de hoje da @raiz.connect ({previsto['id']}) não saiu: "
                              f"{gate['motivo']}. O gestor de conteúdo decide o que fazer e te conta.")
        return {"id": previsto["id"], "estado": "bloqueada", "motivo": gate["motivo"]}
    with _exclusivo():
        item = devido(agora)
        if not item or item["id"] != previsto["id"]:
            return None
        d = carregar()
        alvo = next(i for i in d["itens"] if i["id"] == item["id"])
        _mudar(alvo, "publicando")
        _gravar(d)
    publicou_chamado = False
    try:
        cid = preparar(item, api, dormir)
        publicou_chamado = True
        pub = _ok(api.post(f"{api.ig}/media_publish", {"creation_id": cid}), "publicar")
        link = (api.get(pub["id"], {"fields": "permalink"}) or {}).get("permalink", "")
        fim, campos = "publicada", {"media_id": pub["id"], "permalink": link, "portao": gate["motivo"]}
    except Exception as exc:
        fim, campos = ("incerta" if publicou_chamado else "falhou"), {"erro": str(exc)[:300]}
    with _exclusivo():
        d = carregar()
        alvo = next(i for i in d["itens"] if i["id"] == item["id"])
        _mudar(alvo, fim, **campos)
        _gravar(d)
    if fim == "falhou":
        avisar(f"pendente: o post de hoje da @raiz.connect ({item['id']}) não saiu: {campos['erro']}. Nada foi "
               "publicado; ele fica parado até você mandar tentar de novo.")
    elif fim == "incerta":
        avisar(f"pendente: o post de hoje da @raiz.connect ({item['id']}) pode ter saído, mas a Meta não confirmou "
               f"({campos['erro']}). Confira o perfil antes de qualquer nova tentativa.")
    return {"id": item["id"], "estado": fim, **campos}


def api_do_cofre(login: str = "matheus"):
    import importlib.util as iu
    spec = iu.spec_from_file_location("cofre_helper_conteudo", "/a0/usr/plugins/cofre/helpers/cofre.py")
    m = iu.module_from_spec(spec)
    spec.loader.exec_module(m)
    s = m.carregar(login)
    token, ig = s.get("META_IG_TOKEN"), s.get("META_IG_USER_ID")
    return Api(token, ig) if token and ig else None


# ------------------------------------------------------------------ reading (for the weekly marketing routine)

METRICAS = ("reach", "saved", "likes", "comments", "shares", "views")


def agenda_proxima(dias: int = 7, agora: float | None = None) -> dict:
    """The next `dias` days of the calendar, one entry per day, with the empty days apart (14/10: the plan asks for
    1 post a day; the weekly routine must see the gaps before they happen). Read only."""
    agora = agora or time.time()
    hoje = dt.datetime.fromtimestamp(agora, _tz()).date()
    por_dia: dict = {}
    for i in carregar()["itens"]:
        if i["estado"] != "cancelada":
            por_dia.setdefault(i["data"], []).append(i)
    linhas, vazios, sem_post = [], [], {}
    for k in range(max(1, int(dias))):
        dia = (hoje + dt.timedelta(days=k)).isoformat()
        its = por_dia.get(dia, [])
        if dia_sem_post(dia):
            sem_post[dia] = dia_sem_post(dia)
        elif not its:
            vazios.append(dia)
        linhas.append({"data": dia, "itens": [{"id": i["id"], "tipo": i["tipo"], "hora": i["hora"],
                                               "estado": i["estado"]} for i in its],
                       **({"sem_post": dia_sem_post(dia)} if dia_sem_post(dia) else {})})
    return {"dias": linhas, "vazios": vazios, **({"sem_post": sem_post} if sem_post else {})}


def desempenho(api, dias: int = 7, agora: float | None = None) -> dict:
    """Reach, saves, likes, comments, shares and views of every post of the last `dias` days, straight from the
    Graph API (posts made outside this calendar count too), plus the follower count. Read only."""
    agora = agora or time.time()
    desde = agora - max(1, int(dias)) * 86400
    r = api.get(f"{api.ig}/media", {"fields": "id,media_type,media_product_type,timestamp,permalink", "limit": "30"})
    if not isinstance(r, dict) or r.get("error"):
        return {"ok": False, "erro": ((r or {}).get("error") or {}).get("message", "sem resposta da Meta")}
    nossos = {i.get("media_id"): i["id"] for i in carregar()["itens"] if i.get("media_id")}
    posts, total = [], {m: 0 for m in METRICAS}
    for m in r.get("data") or []:
        try:
            quando = dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        except (KeyError, ValueError):
            continue
        if quando.timestamp() < desde:
            continue
        ins = api.get(f"{m['id']}/insights", {"metric": ",".join(METRICAS)}) or {}
        valores = {} if ins.get("error") else {x.get("name"): (x.get("values") or [{}])[0].get("value", 0)
                                              for x in ins.get("data") or []}
        linha = {"id": nossos.get(m["id"], ""), "media_id": m["id"],
                 "tipo": m.get("media_product_type") or m.get("media_type", ""),
                 "data": quando.astimezone(_tz()).date().isoformat(), "permalink": m.get("permalink", ""),
                 **{k: int(valores.get(k) or 0) for k in METRICAS}}
        if ins.get("error"):
            linha["erro"] = ins["error"].get("message", "métricas indisponíveis")
        for k in METRICAS:
            total[k] += linha[k]
        posts.append(linha)
    conta = api.get(api.ig, {"fields": "followers_count,media_count"}) or {}
    return {"ok": True, "dias": int(dias), "posts": posts, "total": total, "seguidores": conta.get("followers_count")}


METRICAS_DIA = "metricas_diarias.jsonl"
HORA_METRICAS = "23:30"  # the day's numbers are kept once, near the end of the day (local time)


def metricas_do_dia(api, agora: float | None = None) -> dict | None:
    """Keeps the account's numbers once a day (25/10: "Quantos seguidores ganhei?" — only the current total existed, so
    there was no way to say how many came per day). One line per local date: followers, posts, and the day's posts'
    reach/likes/comments/saves/shares/views. None when today is already kept or it is not the hour yet. Read only on
    the Meta side."""
    agora = time.time() if agora is None else agora
    momento = dt.datetime.fromtimestamp(agora, _tz())
    hoje = momento.date().isoformat()
    if momento.strftime("%H:%M") < HORA_METRICAS:
        return None
    arq = PASTA / METRICAS_DIA
    if any(l.get("data") == hoje for l in historico_metricas(400)["dias"]):
        return None
    r = desempenho(api, 1, agora)
    if not r.get("ok"):
        return {"ok": False, "erro": r.get("erro")}
    conta = api.get(api.ig, {"fields": "followers_count,follows_count,media_count"}) or {}
    linha = {"data": hoje, "em": agora, "seguidores": conta.get("followers_count", r.get("seguidores")),
             "seguindo": conta.get("follows_count"), "posts": conta.get("media_count"),
             "posts_do_dia": len(r["posts"]), **{k: r["total"].get(k, 0) for k in METRICAS}}
    PASTA.mkdir(parents=True, exist_ok=True)
    with open(arq, "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    return {"ok": True, **linha}


def historico_metricas(dias: int = 30) -> dict:
    """The kept days (newest last) with the follower change against the day before."""
    arq = PASTA / METRICAS_DIA
    linhas = []
    if arq.exists():
        for l in arq.read_text(encoding="utf-8").splitlines():
            try:
                linhas.append(json.loads(l))
            except ValueError:
                continue
    linhas = linhas[-max(1, int(dias)):]
    for antes, depois in zip([None] + linhas, linhas):
        if antes and isinstance(antes.get("seguidores"), int) and isinstance(depois.get("seguidores"), int):
            depois["ganhou_seguidores"] = depois["seguidores"] - antes["seguidores"]
    return {"ok": True, "dias": linhas, "desde": linhas[0]["data"] if linhas else None}


def baixar_post(data: str = "", url=None, baixar=None, agora: float | None = None) -> dict:
    """The files of the day's post, downloaded to /a0/usr/conteudo/cache/<id>/ so the agent can send them to Matheus
    (15/10: asked for today's carousel, the agent looked for local files that only exist in S3 and said "não achei").
    Read-only: nothing is scheduled, changed or published."""
    import urllib.request
    agora = time.time() if agora is None else agora
    data = data or dt.datetime.fromtimestamp(agora, _tz()).date().isoformat()
    item = next((i for i in carregar()["itens"] if i["data"] == data and i["estado"] != "cancelada"), None)
    if not item:
        return {"ok": False, "erro": f"nenhum post marcado para {data}"}
    url = url or Api("", "").url
    baixar = baixar or (lambda link, caminho: urllib.request.urlretrieve(link, caminho))
    pasta = PASTA / "cache" / item["id"]
    pasta.mkdir(parents=True, exist_ok=True)
    caminhos = []
    for chave in item["arquivos"]:
        destino = pasta / chave.rsplit("/", 1)[-1]
        if not destino.exists() or destino.stat().st_size == 0:
            baixar(url(chave), str(destino))
        caminhos.append(str(destino))
    return {"ok": True, "id": item["id"], "data": data, "hora": item["hora"], "tipo": item["tipo"], "estado": item["estado"],
            "legenda": item["legenda"], "arquivos": caminhos}
