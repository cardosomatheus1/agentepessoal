"""Tests of plugins/prospeccao. Only "teste_*" logins; their phone messages are recorded to
/a0/usr/testes/celular.jsonl. The clock is simulated by replacing the helper's agora().

12/10 review: the suite loads its OWN copy of the helper (never the "prospeccao_helper" the live rounds use) and always
runs in a separate process (implantar.py, rodar_suites_locais.py, or POST /plugins/prospeccao/testar, which starts one):
it used to swap the reviewer for an approve-all stand-in and the clock inside the agent itself."""

import asyncio
import datetime as dt
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

LOGIN, OUTRO = "teste_pro", "teste_pro2"
SO_NA_VM = ("t_botoes",)  # uses /a0/usr/plugins/whatsapp/api/receber.py as installed on the VM
RAIZ = Path(__file__).resolve().parents[1]
CAIXA = Path("/a0/usr/testes/celular.jsonl")


def _carregar(nome: str, caminho: Path):
    antigo = sys.modules.get(nome)
    mtime = caminho.stat().st_mtime
    if antigo is None or getattr(antigo, "_mtime", None) != mtime:
        spec = importlib.util.spec_from_file_location(nome, caminho)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        modulo._mtime = mtime
        sys.modules[nome] = modulo
    return sys.modules[nome]


class Falha(AssertionError):
    pass


def eq(a, b, o):
    if a != b:
        raise Falha(f"{o}: esperado {b!r}, veio {a!r}")


def ok(c, o):
    if not c:
        raise Falha(o)


def caixa(desde):
    if not CAIXA.exists():
        return []
    return [m for m in (json.loads(l) for l in CAIXA.read_text(encoding="utf-8").splitlines() if l.strip())
            if m["em"] >= desde and m["usuario"] in (LOGIN, OUTRO)]


TEXTOS = [
    "Oi, {n}! Vi o bolo de pote de ninho com morango de vocês, que capricho na camada. Vocês sabem quanto sobra em cada pote depois da embalagem? Faço essa conta de graça para vocês, se quiserem.\nMatheus, da Raiz Connect",
    "Oi, {n}! Acompanhei o cardápio fit da semana, gostei da opção de escondidinho de mandioca. Com a carne subindo, muita marmitaria vende com margem menor sem perceber. Calculo de graça o lucro de 1 marmita. Topa?\nMatheus, da Raiz Connect",
    "Oi, {n}! Que lindo o kit de salgados para festa com coxinha de costela. Vocês já sabem quanto lucram por cento de salgado depois do óleo e das embalagens? Se quiser, faço essa conta sem custo.\nMatheus, da Raiz Connect",
    "Oi, {n}! Vi que vocês abriram encomendas de congelados para o mês, a lasanha de berinjela parece ótima. Se quiserem, eu calculo de graça quanto sobra em cada uma.\nMatheus, da Raiz Connect",
]

DM_A = ("Oi, Ana! Vi a marmita de frango com batata-doce de vocês, capricho no tempero. Vocês sabem quanto sobra de "
        "verdade em cada marmita depois de embalagem e taxa do iFood? Se quiser, eu faço essa conta de graça.\nMatheus, da Raiz Connect")


class Suite:
    def __init__(self):
        self.p = _carregar("prospeccao_helper_teste", RAIZ / "helpers" / "prospeccao.py")  # never the live one
        self.p._commercial_permit = lambda lead, login="matheus": (True, "")  # isolated transport; production never bypasses the ERP
        self.resultados = []
        self.relogio = None

    def limpar(self):
        for l in (LOGIN, OUTRO):
            (self.p.PASTA / f"{l}.json").unlink(missing_ok=True)
            (self.p.PASTA / f"{l}_fontes.json").unlink(missing_ok=True)
            (self.p.PASTA / f"{l}_vereditos.json").unlink(missing_ok=True)

    def _fontes(self):
        f = _carregar("prospeccao_fontes_teste", RAIZ / "helpers" / "fontes.py")
        f.PAUSA_BUSCA = f.PAUSA_GUIAPJ = f.PAUSA_APIFY = 0
        return f

    def _padrao_dos_testes(self):
        """Spacing fixed at INTERVALO and no peak window: the tests of the flow stay deterministic; t_espaco_variado and
        t_sem_dm_no_pico test the real rules."""
        p = self.p
        if not hasattr(self, "_espera_real"):
            self._espera_real, self._pico_real, self._pico_seg_real = p._espera, p.PICO_DM, dict(p.PICO_SEGMENTO)
        p._espera = lambda ultima: p.INTERVALO
        p.PICO_DM = ()
        p.PICO_SEGMENTO = {}
        p.FOLGA = 9  # no rest day (the suite runs on any weekday); t_folga_e_noite tests it

    def em(self, ts):  # simulated clock
        self.relogio = ts
        self.p.agora = lambda: self.relogio

    def hora(self, h, dias=0):
        base = dt.datetime.now(self.p._tz()).replace(hour=h, minute=0, second=0, microsecond=0) + dt.timedelta(days=dias)
        return base.timestamp()

    async def rodar(self, so=""):
        original = self.p.agora
        fora_da_vm = bool(os.environ.get("CI"))  # CI: no installed whatsapp plugin to press the phone buttons on
        for nome in sorted(n for n in dir(self) if n.startswith("t_") and (not so or so in n)
                           and not (fora_da_vm and n in SO_NA_VM)):
            self.limpar()
            self.p.agora = original
            self._padrao_dos_testes()
            inicio = time.time()
            try:
                r = getattr(self, nome)()
                if asyncio.iscoroutine(r):
                    await r
                self.resultados.append({"teste": nome, "ok": True, "s": round(time.time() - inicio, 2)})
            except Exception as exc:
                self.resultados.append({"teste": nome, "ok": False, "erro": f"{type(exc).__name__}: {exc}",
                                        "onde": traceback.format_exc().splitlines()[-3:]})
        self.p.agora = original
        self.limpar()
        return {"passou": sum(r["ok"] for r in self.resultados), "total": len(self.resultados), "resultados": self.resultados}

    def _dia(self, dias_atras=0):
        return (dt.datetime.fromtimestamp(self.p.agora(), self.p._tz()).date() - dt.timedelta(days=dias_atras)).isoformat()

    def _lead(self, handle="marmitasdaana", **extra):
        base = {"canal": "instagram", "handle": handle, "nome": "Marmitas da Ana", "segmento": "marmitaria",
                "cidade": "Salvador", "motivo": "marmitas fit por encomenda, cardápio semanal com preços",
                "seguidores": "3.2k", "ultimo_post": self._dia(2), "canais": ["encomenda", "whatsapp"],
                "sinais": ["kits"], "cardapio": True, "post_recente": "marmita de frango com batata-doce"}
        r = self.p.registrar(LOGIN, [{**base, **extra}])
        return r["criados"][0]["id"] if r["criados"] else None

    def _executar(self, lid, tipo, texto="", variante=""):
        """Propose, approve and execute one action (clock inside business hours, spaced)."""
        out = self.p.propor(LOGIN, [{"lead_id": lid, "tipo": tipo, "texto": texto, "variante": variante}])
        ok(out["propostas"], f"proposta de {tipo} aceita: {out['recusadas']}")
        aid = out["propostas"][0]["id"]
        self.p.decidir(LOGIN, aid, "aprovar")
        d = self.p.carregar(LOGIN)
        d["config"]["executar_em_teste"] = True
        d["config"]["conta_instagram"] = "raizconnect"
        self.p.salvar(LOGIN, d)
        a, motivo = self.p.proxima(LOGIN, "raizconnect")
        ok(a and a["id"] == aid, f"próxima é a aprovada ({motivo})")
        self.p.resultado(LOGIN, aid, True, "feito")
        return aid

    # ------------------------------------------------------------------ leads
    def t_registro_dedupe_e_validacao(self):
        p = self.p
        lid = self._lead("marmitasdaana")
        for variante in ("@MarmitasDaAna", "https://www.instagram.com/marmitasdaana/?hl=pt", "instagram.com/marmitasdaana"):
            r = p.registrar(LOGIN, [{"canal": "instagram", "handle": variante, "nome": "x", "segmento": "x", "cidade": "x", "motivo": "x"}])
            eq(r["repetidos"][0]["id"], lid, f"mesmo perfil: {variante}")
        r = p.registrar(LOGIN, [{"canal": "instagram", "handle": "outro", "nome": "Outro"}])
        ok(r["recusados"] and "faltam" in r["recusados"][0]["motivo"], "sem cidade/segmento/motivo é recusado")
        r = p.registrar(LOGIN, [{"canal": "tiktok", "handle": "y", "nome": "y", "segmento": "y", "cidade": "y", "motivo": "y"}])
        ok(r["recusados"], "canal fora do playbook")
        eq(len(p.carregar(LOGIN)["leads"]), 1, "um lead só")
        eq(p.carregar(OUTRO)["leads"], [], "isolado por pessoa")

    # ------------------------------------------------------------------ lead score
    def t_nota_rubrica(self):
        p = self.p
        self.em(self.hora(11))
        r = p.registrar(LOGIN, [{"canal": "instagram", "handle": "topo", "nome": "Topo", "segmento": "Marmitaria fit",
                                 "cidade": "Salvador - BA", "motivo": "m", "seguidores": "3,2 mil", "ultimo_post": self._dia(3),
                                 "canais": ["ifood", "encomenda", "whatsapp", "telepatia"], "sinais": ["reajuste", "kits", "inventado"],
                                 "cardapio": True, "link_pedido": True}])
        eq(r["criados"][0]["nota"], 95, f"25+15+15+10+10+10+10 (desconhecidos não contam): {p.carregar(LOGIN)['leads'][0]['avaliacao']}")
        eq(r["criados"][0]["faixa"], "quente", "95 é quente")
        lead = p.carregar(LOGIN)["leads"][0]
        eq(lead["avaliacao"]["partes"]["canais"], 10, "3 canais = 9 +1")
        eq(lead["evidencias"]["ultimo_post"], self._dia(3), "evidência guardada")
        r = p.registrar(LOGIN, [{"canal": "instagram", "handle": "medio", "nome": "Médio", "segmento": "confeitaria",
                                 "cidade": "Campinas", "motivo": "m", "seguidores": "18,9 mil", "ultimo_post": self._dia(12)}])
        ok(r["recusados"] and "nota 54" in r["recusados"][0]["motivo"], f"54 fica abaixo de 55: {r}")
        eq(p._numero("18,9 mil"), 18900, "18,9 mil")
        eq(p._numero("2.194"), 2194, "2.194")
        eq(p._numero("33.3k"), 33300, "33.3k")
        eq(p._numero(816), 816, "número")

    def t_nota_exclusoes_e_cortes(self):
        p = self.p
        self.em(self.hora(11))
        boa = {"canal": "instagram", "nome": "X", "segmento": "marmitaria", "cidade": "Salvador", "motivo": "m",
               "seguidores": "2000", "ultimo_post": self._dia(1)}
        casos = [({"ultimo_post": self._dia(40)}, "parado"), ({"seguidores": "120"}, "pequeno"),
                 ({"seguidores": "80 mil"}, "grande"), ({"cidade": "Lisboa, Portugal"}, "fora do Brasil"), ({"exclusoes": ["franquia"]}, "franquia"),
                 ({"exclusoes": ["curso"]}, "parceiro"), ({"segmento": "pet shop"}, "segmento"), ({"ultimo_post": ""}, "último post"),
                 ({"ultimo_post": "ontem"}, "último post")]
        for i, (mudar, chave) in enumerate(casos):
            r = p.registrar(LOGIN, [{**boa, "handle": f"fora{i}", **mudar}])
            ok(not r["criados"] and r["recusados"] and chave in r["recusados"][0]["motivo"], f"{chave}: {r}")
        d = p.carregar(LOGIN)
        eq(d["leads"], [], "nenhum virou lead")
        eq(len(d["rejeitados"]), len(casos), "todos anotados como examinados (não voltam por 60 dias)")
        ok("fora0" in p.resumo_contexto(LOGIN), "contexto mostra os recusados pela nota")

    def t_ordem_por_nota(self):
        p = self.p
        self.em(self.hora(11))
        fraco = self._lead("fraco", segmento="padaria", seguidores="400", sinais=["kits"], canais=["loja", "delivery", "whatsapp"],
                           ultimo_post=self._dia(20))  # 15+8+6+10+10+5+5 = 59
        forte = self._lead("forte", link_pedido=True, sinais=["reajuste", "insumo", "kits"])
        notas = {l["handle"]: l["nota"] for l in p.carregar(LOGIN)["leads"]}
        ok(notas["forte"] > notas["fraco"] >= p.NOTA_MINIMA, f"notas {notas}")
        eq([l["id"] for l in p.devidos(LOGIN)["aquecer"]], [forte, fraco], "maior nota primeiro na fila")
        ok("nota " in p.resumo_contexto(LOGIN), "contexto mostra a nota")

    # ------------------------------------------------------------------ pre-approved (reviewer)
    def _revisor(self, reprovar=(), erro=False, lixo=False):
        chamadas = []

        def fake(pedido):
            ids = re.findall(r"## Item (\w+) — ", pedido)
            chamadas.append({"ids": ids, "pedido": pedido})
            if erro:
                raise TimeoutError("sem rede")
            if lixo:
                return "não sei"
            return json.dumps({"itens": [{"id": i, "aprovado": i not in reprovar, "motivo": "ok" if i not in reprovar else "cita post que não existe"}
                                         for i in ids]})
        self.p.revisor = fake
        return chamadas

    def _aquecido(self, handle):
        lid = self._lead(handle)
        d = self.p.carregar(LOGIN)
        l = self.p._lead(d, lid)
        l["etapa"], l["atualizado"] = "aquecido", l["atualizado"] - 3 * 86400
        self.p.salvar(LOGIN, d)
        return lid

    def t_auto_aprova_com_revisor(self):
        p = self.p
        self.em(self.hora(10))
        p.definir_auto(LOGIN, True)
        chamadas = self._revisor()
        try:
            a1, a2, a3 = self._lead("um"), self._lead("dois"), self._aquecido("tres")
            p.mudar_etapa(LOGIN, a2, "respondeu", "quero saber mais")
            out = p.propor(LOGIN, [{"lead_id": a1, "tipo": "aquecer", "texto": "Que capricho nessa marmita de frango! Sai mais no almoço ou no jantar?",
                                    "base": "post de ontem: marmita de frango"},
                                   {"lead_id": a3, "tipo": "dm_abertura", "texto": DM_A},
                                   {"lead_id": a2, "tipo": "resposta", "texto": "Oi, pessoal da Dois! Que bom que gostou. A calculadora grátis mostra quanto sobra em cada marmita: raizconnect.com.br/materiais/precificacao/calculadora\nMatheus"}])
            eq(sorted(a["tipo"] for a in out["automaticas"]), ["aquecer", "dm_abertura", "resposta"], f"pré-aprovadas: {out}")
            eq(out["propostas"], [], "resposta também sai pelo revisor (11/10)")
            eq(len(chamadas), 1, "uma chamada ao revisor para o lote")
            eq(len(chamadas[0]["ids"]), 3, "resposta vai ao revisor com o lote")
            ok("O QUE A PESSOA DISSE: quero saber mais" in chamadas[0]["pedido"], "revisor vê o que a pessoa disse")
            ok("post de ontem: marmita de frango" in chamadas[0]["pedido"] and "Playbook de prospecção" in chamadas[0]["pedido"],
               "revisor recebe o que o agente viu e o playbook")
            d = p.carregar(LOGIN)
            auto = [a for a in d["acoes"] if a.get("auto")]
            ok(all(a["estado"] == "aprovada" and a.get("decidida") for a in auto), "aprovadas e com hora")
            d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
            p.salvar(LOGIN, d)
            a, motivo = p.proxima(LOGIN, "raizconnect")
            ok(a and a.get("auto"), f"execução pega a pré-aprovada ({motivo})")
            eq(a["tipo"], "resposta", "resposta sai antes das outras pré-aprovadas")

            class Ctx:
                dados = {}
                def set_data(self, k, v): self.dados[k] = v
                def get_data(self, k): return self.dados.get(k)
            c = Ctx()
            p.liberar(c, a)
            ok("pré-aprovada" in c.get_data("_aprovacoes_liberadas")["motivo"], "revisor de aprovações vê que é pré-aprovada")
            # follow/like without text: no reviewer call needed
            chamadas.clear()
            out = p.propor(LOGIN, [{"lead_id": self._lead("quatro"), "tipo": "aquecer", "texto": ""}])
            eq(len(out["automaticas"]), 1, "seguir e curtir sem texto passa direto")
            eq(chamadas, [], "sem texto, sem revisor")
        finally:
            p.revisor = None

    def t_ordem_do_matheus_acima_do_revisor(self):
        # 21/10, Maria's Fit: ele mandou "Envia link p ela", o revisor reprovou 3 versões ("o link deve ser enviado sem
        # https e sem parâmetros") e o agente parou. Decisão #73: "Minha decisao deve ser acima do revisor".
        p = self.p
        self.em(self.hora(10))
        p.definir_auto(LOGIN, True)
        try:
            lid = self._lead("maria_sfit")
            p.mudar_etapa(LOGIN, lid, "respondeu", "me manda o link da calculadora")
            reprova = lambda pedido: json.dumps({"itens": [{"id": i, "aprovado": False, "motivo": "O link deve ser enviado sem https e sem parâmetros"}
                                                           for i in re.findall(r"## Item (\w+) — ", pedido)]})
            self.p.revisor = reprova
            texto = "Oi, Maria! Segue a calculadora grátis: raizconnect.com.br/materiais/precificacao/calculadora\nMatheus"
            for n in range(p.VERSOES_REVISOR):
                p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": texto + " " * n}])
            out = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": texto}])
            ok("amanhã" in out["recusadas"][0]["motivo"], f"sem a ordem, segue barrado: {out}")
            falas = ["Envia link p ela", "Sim", "Minha decisao deve ser acima do revisor", "Sim 1", "Atualiza a pagina e tenta novamente"]
            # a ordem precisa estar nas falas dele, e não vale só "sim"
            for ordem in ("sim", "manda o link pra Maria agora"):
                out = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": texto, "ordem_matheus": ordem}], falas)
                ok(not out["automaticas"] and "ordem_matheus" in out["recusadas"][0]["motivo"], f"ordem {ordem!r} recusada: {out}")
            chamadas = []
            self.p.revisor = lambda pedido: chamadas.append(pedido) or reprova(pedido)
            out = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": texto, "ordem_matheus": "envia link p ela"}], falas)
            eq([a["lead_id"] for a in out["automaticas"]], [lid], f"a ordem dele passa: {out}")
            eq(chamadas, [], "nem vai ao revisor")
            a = out["automaticas"][0]
            ok(a["estado"] == "aprovada" and a["ordem_matheus"] == "envia link p ela" and "acima do revisor" in a["revisao"], f"registrada: {a}")
            ev = [e for e in p.eventos(LOGIN, 50) if e["acao"] == a["id"]]
            ok(any("ordem do Matheus" in e["motivo"] for e in ev), f"diário diz que foi ordem dele: {ev}")
            # uma ordem vale um envio: a mesma frase não libera texto limpo para outro lead
            outra = self._lead("outra")
            p.mudar_etapa(LOGIN, outra, "respondeu", "quero o link")
            out = p.propor(LOGIN, [{"lead_id": outra, "tipo": "resposta", "texto": texto, "ordem_matheus": "Envia link p ela"}], falas)
            ok(not out["automaticas"] and "já foi usada" in out["recusadas"][0]["motivo"], f"ordem reaproveitada recusada: {out}")
            # frase de princípio, negação, abertura: não valem como ordem
            out = p.propor(LOGIN, [{"lead_id": outra, "tipo": "resposta", "texto": texto, "ordem_matheus": "link p ela"}], falas)
            ok(not out["automaticas"], f"cortar a frase não reaproveita a ordem: {out}")
            eq(p.ordem_confere("deve ser acima do revisor", falas), "", "princípio não é ordem de envio")
            eq(p.ordem_confere("mandei o link p ela", ["mandei o link p ela ontem"]), "", "descrição no passado não é ordem")
            eq(p.ordem_confere("envia link p ela", ["Não envia link p ela ainda"]), "", "negação não vale")
            eq(p.ordem_confere("Não envia link p ela ainda", ["Não envia link p ela ainda"]), "", "negação citada junto não vale")
            for fala in ("N envia link p ela", "nn envia link p ela", "envia link p ela nem pensar", "jamais envia link p ela"):
                eq(p.ordem_confere("envia link p ela", [fala]), "", f"abreviação de não: {fala}")
            eq(p.ordem_confere("envia link p ela", ["Envia link p ela?"]), "", "pergunta não é ordem")
            eq(p.ordem_confere("envia link p ela", ["Envia link p ela? Nao, melhor nao"]), "", "voltou atrás")
            hist = json.dumps({"messages": [{"content": {"user_message": "Envia link p ela"}},
                                             {"content": {"user_message": "[Usuário] Recusou a ação «envia o link pra maria»"}},
                                             {"content": {"user_message": "## Task: responda a Maria hoje"}},
                                             {"content": {"user_message": "[Enquanto esta conversa estava ocupada, ele falou… Ele: manda pra ana]\n\nResponde a Bia"}},
                                             {"content": {"user_intervention": "manda o link pra ana"}},
                                             {"content": {"tool_result": '"user_message": "manda o link"'}}]}, ensure_ascii=False)
            eq(p.falas_de_historico(hist), ["Envia link p ela", "Responde a Bia"], "só o que ele digitou (depois do aviso da paralela também)")
            # a ferramenta de verdade (com um Tool falso do Agent Zero): 21/10 um nome errado ali recusava toda ordem
            import types
            guardados = {k: sys.modules.get(k) for k in ("helpers", "helpers.tool")}
            sys.modules["helpers"], sys.modules["helpers.tool"] = types.ModuleType("helpers"), types.SimpleNamespace(Response=object, Tool=object)
            try:
                spec = importlib.util.spec_from_file_location("prospeccao_tool_teste", Path(__file__).resolve().parents[1] / "tools" / "prospeccao.py")
                ferramenta = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(ferramenta)
            finally:
                for k, v in guardados.items():
                    if v is None:
                        sys.modules.pop(k, None)
                    else:
                        sys.modules[k] = v
            hst = types.SimpleNamespace(serialize=lambda: hist)
            eq(ferramenta._falas_dele(types.SimpleNamespace(number=0, history=hst)), ["Envia link p ela", "Responde a Bia"], "ferramenta lê as falas dele")
            eq(ferramenta._falas_dele(types.SimpleNamespace(number=1, history=hst)), [], "subagente: o usuário dele é o agente de cima")
            eq(p.ordem_confere("envia link p ela", ["Envia link p ela", "a", "b", "c", "d", "e"]), "", "só as últimas mensagens dele")
            ok(p.ordem_confere("envia link p ela", ["Envia link p ela\n\n(leitura automática das abreviações)"]), "fala com a leitura das abreviações")
            out = p.propor(LOGIN, [{"lead_id": self._aquecido("nova"), "tipo": "dm_abertura", "texto": DM_A, "ordem_matheus": "pode mandar a abertura pra nova"}],
                           ["pode mandar a abertura pra nova"])
            ok(not out["automaticas"] and "fluxo normal" in out["recusadas"][0]["motivo"], f"abertura não vai por ordem: {out}")
        finally:
            p.revisor = None

    def t_auto_revisor_reprova_ou_falha(self):
        p = self.p
        self.em(self.hora(10))
        p.definir_auto(LOGIN, True)
        try:
            a, b, c = self._aquecido("aa1"), self._aquecido("bb1"), self._aquecido("cc1")
            self._revisor(reprovar=())
            prim = p.propor(LOGIN, [{"lead_id": a, "tipo": "dm_abertura", "texto": DM_A}])
            ok(prim["automaticas"], "a primeira passa")
            reprova = lambda pedido: json.dumps({"itens": [{"id": i, "aprovado": False, "motivo": "cita escondidinho que não aparece no perfil"}
                                                           for i in re.findall(r"## Item (\w+) — ", pedido)]})
            # sem aprovação (padrão, pedido do Matheus 12/10): reprovada volta ao agente para reescrever, não vai ao celular
            self.p.revisor = reprova
            for n in range(p.VERSOES_REVISOR):
                out = p.propor(LOGIN, [{"lead_id": b, "tipo": "dm_abertura", "texto": TEXTOS[1].format(n="Bia") + " " * n}])
                eq((out["automaticas"], out["propostas"]), ([], []), f"versão {n}: não sai e não vai ao Matheus")
                ok(out["recusadas"] and "escondidinho" in out["recusadas"][0]["motivo"], f"motivo do revisor volta ao agente: {out['recusadas']}")
                if n < p.VERSOES_REVISOR - 1:
                    ok(out["recusadas"][0]["motivo"].startswith("REESCREVA"), "manda reescrever")
            ok("amanhã" in out["recusadas"][0]["motivo"], f"última versão avisa que acabou: {out['recusadas']}")
            out = p.propor(LOGIN, [{"lead_id": b, "tipo": "dm_abertura", "texto": TEXTOS[2].format(n="Bia")}])
            ok(out["recusadas"] and "amanhã" in out["recusadas"][0]["motivo"] and not self.p.carregar(LOGIN)["acoes"][-1]["texto"].startswith(TEXTOS[2][:10]),
               f"depois de {p.VERSOES_REVISOR} versões, nem vai ao revisor: {out['recusadas']}")
            ok(all(x["estado"] == "pulada" for x in p.carregar(LOGIN)["acoes"] if x["lead_id"] == b), "reprovadas ficam como puladas")
            # revisor fora do ar: nada sai sozinho e nada vai ao celular
            for n, modo in enumerate(({"erro": True}, {"lixo": True}, {"erro": True}, {"lixo": True})):
                self._revisor(**modo)
                out = p.propor(LOGIN, [{"lead_id": c, "tipo": "dm_abertura", "texto": TEXTOS[3].format(n="Cida") + " " * n}])
                eq((out["automaticas"], out["propostas"]), ([], []), f"revisor {modo}: falha fechada, sem celular")
                ok(out["recusadas"] and "fora do ar" in out["recusadas"][0]["motivo"], f"diz que o revisor está fora, não que reprovou: {out['recusadas']}")
            eq(p._versoes_reprovadas(p.carregar(LOGIN), c, "dm_abertura"), 0, "revisor fora do ar não gasta as versões do dia")
            # quem desligar o "sem aprovação" volta ao fluxo antigo (vai ao ✅)
            d = p.carregar(LOGIN)
            d["config"]["sem_aprovacao"] = False
            p.salvar(LOGIN, d)
            self.p.revisor = reprova
            d2 = self._aquecido("dd1")
            out = p.propor(LOGIN, [{"lead_id": d2, "tipo": "dm_abertura", "texto": TEXTOS[0].format(n="Dani")}])
            eq(len(out["propostas"]), 1, "com sem_aprovacao desligado, reprovada vai ao Matheus")
            eq(out["propostas"][0]["estado"], "proposta", "fica esperando o ✅")
        finally:
            p.revisor = None

    def t_auto_respeita_limites_e_desligado(self):
        p = self.p
        self.em(self.hora(10))
        p.definir_auto(LOGIN, True)
        chamadas = self._revisor()
        try:
            n = p.LIMITE_PILOTO["aquecer"] + 2
            lids = [self._lead(f"lim{i}") for i in range(n)]
            out = p.propor(LOGIN, [{"lead_id": l, "tipo": "aquecer", "texto": ""} for l in lids])
            eq(len(out["automaticas"]), p.LIMITE_PILOTO["aquecer"], "só até o limite do dia (piloto)")
            eq(len(out["recusadas"]), n - p.LIMITE_PILOTO["aquecer"], "o resto é recusado pelo limite")
            ok(all("limite" in r["motivo"] for r in out["recusadas"]), "motivo é o limite")
            d = p.carregar(LOGIN)
            d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
            p.salvar(LOGIN, d)
            feitas = 0
            for _ in range(n + 2):
                a, _m = p.proxima(LOGIN, "raizconnect")
                if not a:
                    break
                p.resultado(LOGIN, a["id"], True, "ok")
                feitas += 1
                self.em(self.relogio + p.INTERVALO + 1)
            eq(feitas, p.LIMITE_PILOTO["aquecer"], "execução também para no limite")
            p.definir_auto(LOGIN, False)
            chamadas.clear()
            self.em(self.relogio + 86400)
            out = p.propor(LOGIN, [{"lead_id": self._lead("manual1"), "tipo": "aquecer", "texto": "Esse bolo de pote ficou lindo! Qual sabor sai mais?"}])
            ok("automaticas" not in out and out["propostas"], "desligado: tudo vai ao Matheus")
            eq(chamadas, [], "desligado: revisor nem é chamado")
        finally:
            p.revisor = None

    # ------------------------------------------------------------------ end-of-day summary
    def t_resumo_hoje(self):
        p = self.p
        self.em(self.hora(10))
        eq(p.resumo_hoje(LOGIN), "", "dia vazio: nada a mandar")
        a = self._lead("resumo1")
        self._executar(a, "aquecer", "Que capricho nessa marmita! Vocês entregam no fim de semana também?")
        b = self._aquecido("resumo2")
        self.em(self.relogio + p.INTERVALO + 1)
        self._executar(b, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, b, "respondeu", "quanto custa?")
        p.registrar(LOGIN, [{"canal": "instagram", "handle": "parado", "nome": "P", "segmento": "marmitaria", "cidade": "Salvador",
                             "motivo": "m", "seguidores": "900", "ultimo_post": self._dia(90)}])
        txt = p.resumo_hoje(LOGIN)
        ok("Responderam" in txt and "@resumo2" in txt, f"respostas primeiro: {txt}")
        ok(txt.index("Responderam") < txt.index("Feito hoje"), "respostas antes do resto")
        ok("1 aquecidos" in txt and "1 primeiras mensagens" in txt, f"contagem do dia: {txt}")
        ok(txt.count("•") >= 3, "uma linha por perfil")
        ok("Oi, Ana!" in txt, "mostra a DM que saiu")
        ok("@resumo1 — seguiu e curtiu; comentou «Que capricho" in txt, f"cada aquecimento com o comentário: {txt}")
        ok("@resumo2 — primeira mensagem: «Oi, Ana!" in txt, "cada mensagem com o texto")
        ok("2 entraram hoje" in txt and "estoque " in txt and "prontos para aquecer" in txt and "1 descartados hoje" in txt,
           f"leads: novos de hoje separados do estoque e dos descartados: {txt}")
        # a visit that failed: one readable line per profile, first sentence of why
        c = self._lead("resumo3")
        self.em(self.relogio + p.INTERVALO + 1)
        aid = p.propor(LOGIN, [{"lead_id": c, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        p.proxima(LOGIN, "raizconnect")
        p.resultado(LOGIN, aid, False, "Perfil parado há 90 dias. Não segui nem curti; o último post é de julho.")
        txt = p.resumo_hoje(LOGIN)
        ok("Não saíram" in txt and "@resumo3 (🔥 Aquecer) — Perfil parado há 90 dias." in txt and "julho" not in txt,
           f"falha legível, uma linha por perfil: {txt}")
        ok(len(txt) < 1500, "curto")
        self.em(self.relogio + 86400)
        eq(p.resumo_hoje(LOGIN), "", "no dia seguinte, sem novidade não manda nada")

    def t_resposta_em_comentario_avisa_uma_vez(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("comentou1")
        dm = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": DM_A}])["propostas"][0]
        r1 = p.mudar_etapa(LOGIN, lid, "respondeu", "Obrigada! O mais pedido é o frango com batata-doce", "comentario")
        ok(r1["novidade"], "primeira vez é novidade")
        r2 = p.mudar_etapa(LOGIN, lid, "respondeu", "Obrigada! O mais pedido é o frango com batata-doce", "comentario")
        ok(not r2["novidade"], "a rodada seguinte relendo a mesma resposta não avisa de novo")
        eq(sum(1 for h in p._lead(p.carregar(LOGIN), lid)["historico"] if h["tipo"] == "etapa:respondeu"), 1, "registrada uma vez")
        eq(next(a for a in p.carregar(LOGIN)["acoes"] if a["id"] == dm["id"])["estado"], "cancelada",
           "a DM fria cancela: quem respondeu recebe resposta pessoal")
        ok(p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi! Vi sua resposta lá no post: frango com batata-doce é campeão mesmo. Quer que eu calcule quanto sobra em cada uma?\nMatheus"}])["propostas"],
           "resposta pessoal pode ser proposta")
        ok(p.mudar_etapa(LOGIN, lid, "respondeu", "E vocês fazem o cálculo como?", "direct")["novidade"], "mensagem nova é novidade")
        txt = p.resumo_hoje(LOGIN)
        ok("no Direct: «E vocês fazem o cálculo como?»" in txt, f"relatório mostra a última resposta e onde: {txt}")

    def t_etapa_e_proposta_aceitam_o_arroba(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("arroba1")
        r = p.mudar_etapa(LOGIN, "@arroba1", "respondeu", "oieeee….entra sim!!!", "comentario")
        ok(r and r["id"] == lid and r["novidade"], f"etapa pelo @ (11/10: zen.marmitas recusado): {r and r['id']}")
        ok(p.mudar_etapa(LOGIN, "https://www.instagram.com/arroba1/", "lead", "mandou a receita"), "etapa pela URL do perfil")
        prop = p.propor(LOGIN, [{"lead_id": "arroba1", "tipo": "resposta",
                                 "texto": "Oi! Que bom que o rondelli entra. Quer que eu calcule quanto sobra em cada kit?\nMatheus"}])
        ok(prop["propostas"] and prop["propostas"][0]["lead_id"] == lid, f"proposta pelo @ guarda o id interno: {prop}")
        eq(p.mudar_etapa(LOGIN, "@naoexiste", "respondeu", "x"), None, "@ desconhecido continua recusado")

    def t_fontes_leem_o_catalogo_de_cnpj(self):
        f = self._fontes()
        card = """<article class=\"panel result-card advanced-result-row\"><div class=\"advanced-result-summary\"><div class=\"advanced-result-content\"><div class=\"advanced-result-line advanced-result-line-top\"><h3 class=\"result-card-title\">COZINHA DE CHEF</h3><span class=\"advanced-result-legal-name\" title=\"CCLAY COMERCIO DE REFEICAO LTDA\">CCLAY COMERCIO DE REFEICAO LTDA</span><span class=\"pill neutral\">09.205.662/0001-72</span><span class=\"pill light\">SALVADOR/BA</span><span class=\"pill\">Ativa</span><span class=\"pill\">Matriz</span></div><div class=\"advanced-result-line advanced-result-line-middle\"><span class=\"advanced-line-item\"><strong>Tel:</strong> <!-- -->(71) 99922-3577</span><span class=\"advanced-line-item\" title=\"x@gmail.com\"><strong>E-mail:</strong> <!-- -->cozinhadechef@gmail.com</span></div><div class=\"advanced-result-line advanced-result-line-bottom\"><span class=\"advanced-line-item\"><strong>Bairro:</strong> <!-- -->PITUBA</span><span class=\"advanced-line-item\"><strong>Abertura:</strong> <!-- -->12/11/2007</span><span class=\"advanced-line-item\"><strong>CNAE:</strong> <!-- -->5620104</span></div></div></div></article>"""
        e = f.ler_listagem(card + card.replace("COZINHA DE CHEF", "BAR DO ZE").replace("09.205.662", "09.205.663"))
        eq(len(e), 2, "dois cartões")
        eq((e[0]["nome"], e[0]["cnpj"], e[0]["cidade"], e[0]["telefone"], e[0]["cnae"], e[0]["situacao"]),
           ("COZINHA DE CHEF", "09.205.662/0001-72", "Salvador", "(71) 99922-3577", "5620104", "Ativa"), f"campos: {e[0]}")
        eq(f._nome_busca("COZINHA DE CHEF"), "Cozinha de Chef", "nome sem caixa alta para a busca")

    def t_fontes_so_aceitam_instagram_que_bate(self):
        f = self._fontes()
        empresa = {"nome": "COZINHA DE CHEF", "cidade": "Salvador", "telefone": "(71) 99922-3577"}
        bom = {"url": "https://www.instagram.com/cozinhadechef", "title": "Cozinha de Chef (@cozinhadechef) · Salvador, BA",
               "content": "11K seguidores - Seu almoço delivery. Quentinhas frescas ou Congelados 71 99922.3577. Follow."}
        outro = {"url": "https://www.instagram.com/peumesquita", "title": "Peu Mesquita (@peumesquita)",
                 "content": "Compartilho o meu mundo da cozinha. Salvador, Bahia Chef Executivo"}
        post = {"url": "https://www.instagram.com/p/C2lU3e2r1og/", "title": "Cozinha de Chef", "content": "71 99922-3577"}
        f._buscar = lambda q: [post, outro, bom]
        ig = f.achar_instagram(empresa)
        eq((ig["handle"], ig["confianca"], ig["seguidores"]), ("cozinhadechef", "telefone", "11K"), f"perfil certo pelo telefone: {ig}")
        ok("Quentinhas" in ig["bio"] and "Follow" not in ig["bio"], f"bio do resultado: {ig['bio']}")
        f._buscar = lambda q: [post, outro]
        eq(f.achar_instagram(empresa), None, "perfil de outra pessoa ou post solto não vale")
        f._buscar = lambda q: [{**bom, "content": "Seu almoço delivery em Salvador"}]
        eq(f.achar_instagram({**empresa, "telefone": ""})["confianca"], "nome", "sem telefone, vale nome + cidade")
        def falha(q):
            raise OSError("fora do ar")
        f._buscar = falha
        try:
            f.achar_instagram(empresa)
            ok(False, "buscador fora do ar tinha de avisar")
        except RuntimeError:
            pass

    def t_fontes_viram_lead_com_conferencia_na_visita(self):
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        cozinha = {"nome": "COZINHA DE CHEF", "razao": "CCLAY", "cnpj": "09.205.662/0001-72", "cidade": "Salvador", "uf": "BA",
                   "situacao": "Ativa", "telefone": "(71) 99922-3577", "abertura": "12/11/2007", "cnae": "5620104", "fonte": "GuiaPJ"}
        d = f.carregar(LOGIN)
        for e in (cozinha, {**cozinha, "nome": "MERCADINHO DO TONHAO", "cnpj": "1"}, {**cozinha, "nome": "11.568.582 SONIA MARIA", "cnpj": "2"},
                  {**cozinha, "nome": "PADARIA DO JOAO", "cnpj": "3", "telefone": "(71) 91111-2222"}):
            d["empresas"][f._chave(e)] = {**e, "estado": "fila"}
        f.salvar(LOGIN, d)
        f.importar(LOGIN, [{"nome": "Doce Lar", "cidade": "Salvador", "uf": "BA", "segmento": "Confeitaria",
                            "instagram": "@docelar.ssa", "evidencia": "Grok: bolos sob encomenda", "fonte": "Planilha SDR Grok"},
                           {"nome": "Doce Lar", "cidade": "Salvador"}])
        consultas = []
        def buscar(q):
            consultas.append(q)
            if "Cozinha de Chef" in q:
                return [{"url": "https://www.instagram.com/cozinhadechef/", "title": "Cozinha de Chef (@cozinhadechef)",
                         "content": "2.194 seguidores - Quentinhas e congelados por encomenda 71 99922-3577"}]
            return []
        f._buscar = buscar
        out = f.enriquecer(LOGIN, p, 10)
        handles = {c["handle"] for c in out["criados"]}
        eq(handles, {"cozinhadechef", "docelar.ssa"}, f"leads criados: {out}")
        eq(out["pulados"], 2, "mercado e MEI com nome de pessoa pulados sem gastar busca")
        eq(out["sem_instagram"], 1, "padaria sem perfil achado")
        ok(not any("docelar" in q for q in consultas), f"quem já veio com @ não gasta busca: {consultas}")
        d = p.carregar(LOGIN)
        lead = next(l for l in d["leads"] if l["handle"] == "cozinhadechef")
        ok(lead["conferir_atividade"] and lead["nota"] >= p.NOTA_MINIMA, f"lead com nota e conferência pendente: {lead['nota']}")
        ok("CNPJ 09.205.662/0001-72" in lead["motivo"] and "aberta em 2007" in lead["motivo"], f"motivo com a origem: {lead['motivo']}")
        doce = next(l for l in d["leads"] if l["handle"] == "docelar.ssa")
        eq(doce["avaliacao"]["partes"]["porte"], 12, "tamanho desconhecido conta como mediano até a visita")
        eq(f.importar(LOGIN, [{"nome": "Doce Lar", "cidade": "Salvador"}])["importadas"], 0, "lista importada sem repetir")
        out2 = f.enriquecer(LOGIN, p, 10)
        eq(out2["criados"], [], "segunda passada não cria de novo")
        aid = p.propor(LOGIN, [{"lead_id": lead["id"], "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        ok(aid, "aquecer sem comentário pode ser proposto")

    def t_brasil_todo(self):
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        for cidade in ("Recife", "Belo Horizonte", "Porto Alegre", "Feira de Santana", "Manaus"):
            ok(self._lead(f"br{cidade[:4].lower()}", cidade=cidade), f"{cidade}: qualquer cidade do Brasil entra (Matheus, 12/10)")
        ev = p._evidencia({"handle": "x", "nome": "Doces da Lu", "bio": "Bolos por encomenda em Belo Horizonte - MG", "posts": []})
        eq(ev["cidade"], "Belo Horizonte", "cidade lida da bio fora da Bahia")
        ok(("SP", "sao paulo") in f.CIDADES and ("PE", "recife") in f.CIDADES and f.CIDADES[0] == ("BA", "salvador"),
           "catálogo anda pela Bahia e depois pelas capitais")
        paginas = []
        f._baixar = lambda url: paginas.append(url) or ('<a href="/cnae/5620104/municipio/1234">RECIFE/PE</a>' if "/uf/PE/" in url else "")
        d = f.carregar(LOGIN)
        eq(f._municipios(d, "5620104", "PE"), {"recife": "1234"}, "municípios de outro estado")
        ok(any("/uf/PE/cnae/5620104" in u for u in paginas), "lê a página do estado certo")

    def t_revisor_le_o_playbook_inteiro(self):
        # 14/10: with the offer the playbook passed the old 20000-character cut, and the reviewer stopped seeing the
        # facts at the end (section 7 and 8)
        texto = (RAIZ / "playbook.md").read_text(encoding="utf-8")
        ok(len(texto) <= self.p.LIMITE_PLAYBOOK, f"playbook com {len(texto)} caracteres passa do que o revisor lê")
        ok("Lucro na Mão em 30 Dias" in texto and "Preço Certo" not in texto,
           "a oferta (nome de 20/10, Lucro na Mão em 30 Dias) está no playbook, sem o nome antigo")
        # 14/10, Matheus: the guarantee is not charging the next monthly fee (not "not paying the first month")
        ok("não cobra a sua próxima mensalidade" in texto and "não paga o primeiro mês" not in texto,
           "a garantia do playbook é não cobrar a próxima mensalidade")

    def t_oferta_preco_certo_e_o_nome_antigo(self):
        # Matheus, 20/10: the offer is "Lucro na Mão em 30 Dias" (glossary); the old name never goes out, old notes count
        p = self.p
        eq(p.OFERTA, "Lucro na Mão em 30 Dias", "nome da oferta")
        texto = (RAIZ / "playbook.md").read_text(encoding="utf-8")
        ok('"pendente: Lucro na Mão: <nome>"' in texto and '"ofereci Lucro na Mão"' in texto, "marcas novas no playbook")
        # nothing the agent reads to write (playbook, prompts, tool, rounds) carries the old name
        for f in [RAIZ / "playbook.md", RAIZ / "rodadas.py", *(RAIZ / "prompts").glob("*.md"), *(RAIZ / "tools").glob("*.py")]:
            ok(not p.NOME_ANTIGO_OFERTA.search(f.read_text(encoding="utf-8")), f"nome antigo em {f.name}")
        ok(not p.NOME_ANTIGO_OFERTA.search(p.REVISOR), "nem no pedido ao revisor")
        self.em(self.hora(10))
        lid = self._aquecido("oferta1")
        d = p.carregar(LOGIN)
        for tipo, t in (("resposta", "Fechado! Isso é o Preço Certo em 30 Dias: eu cadastro seus 10 principais produtos."),
                        ("resposta", "Fechado! Isso é o preco certo em 30 dias: eu cadastro seus 10 principais produtos."),
                        ("seguimento", "Conseguiu fazer a conta? O Preço Certo cadastra o cardápio inteiro pra você. Topa?"),
                        ("dm_abertura", DM_A.replace("Se quiser,", "Tem o Preço Certo em 30 Dias. Se quiser,"))):
            ok("Lucro na Mão em 30 Dias" in p.validar_texto(tipo, t, d, lid), f"{tipo} com o nome antigo barrado: {t}")
        eq(p.validar_texto("resposta", "Fechado! Isso é o Lucro na Mão em 30 Dias: eu cadastro seus 10 principais produtos.",
                           d, lid), "", "com o nome novo passa")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Fechado! É o Preço Certo, eu cadastro tudo."}])
        ok(not r["propostas"], f"proposta com o nome antigo não entra: {r}")
        # the notes: new and old marker both count
        for marca, esperado in (("pendente: Lucro na Mão: Ana", "topou"), ("pendente: Preço Certo: Ana", "topou"),
                                ("pendente: preco certo: receber as receitas", "topou"), ("ofereci Lucro na Mão", "ofereci"),
                                ("ofereci Preço Certo", "ofereci"), ("pendente: ouvir áudio", ""), ("oi", "")):
            eq(p.nota_da_oferta(marca), esperado, f"nota {marca!r}")
        ok(p.avisar_agora("lead", "pendente: Lucro na Mão: Ana"), "quem topou toca na hora")
        outro = self._aquecido("oferta2")
        p.mudar_etapa(LOGIN, lid, "lead", "ofereci Preço Certo", "direct")
        p.mudar_etapa(LOGIN, outro, "lead", "pendente: Lucro na Mão: Bia", "direct")
        m = p.metricas(LOGIN, 7)["oferta"]
        eq((m["nome"], m["ofereci"], m["topou"]), ("Lucro na Mão em 30 Dias", 2, 1), f"oferta nas métricas: {m}")

    def t_cliente_e_quem_produz_alimento(self):
        # Matheus, 14/10: "o icp é o produtor de alimentos de fato e não só esses ramos grandes" (two closing make
        # ice-cream syrup and granola): small factories of any food enter the walk, the search words and the rubric
        p, f = self.p, self._fontes()
        segs = dict(f.CNAES)
        for cnae in ("1099699", "1095300", "1093701", "1053800", "1031700", "1052000"):
            eq(segs.get(cnae), "fabrica", f"atividade {cnae} entra como pequena fábrica")
        ok(segs.get("5620104") == "marmitaria" and f.CNAES[0][0] == "5620104", "os ramos grandes continuam")
        for nome in ("FABRICA DE SORVETES DONA BELA", "POLPAS DE ACAI DO NORTE", "GELATO DA VILA"):
            ok(not f.FORA.search(nome), f"{nome}: quem produz sorvete ou polpa não é descartado pelo nome")
        ok(not f.FORA.search("BAR DO ZE") and f.FORA.search("MERCADINHO CENTRAL"), "bar entra como atendimento; mercado continua fora")
        for bio in ("Caldas e coberturas para sorvete, atacado e varejo", "Granola artesanal sem açúcar",
                    "Geleias e conservas da roça", "Molho de pimenta artesanal", "Pães de fermentação natural",
                    "Queijo artesanal da serra", "Kombucha feita aqui"):
            eq(p.segmento_rubrica(bio), "fabrica", f"bio de produtor vira pequena fábrica: {bio}")
        eq(p.segmento_rubrica("Marmitas fit congeladas"), "marmitaria", "marmita continua marmitaria")
        palavras = " ".join(f.PALAVRAS_INSTAGRAM)
        ok(all(w in palavras for w in ("geleia", "chocolate artesanal", "sorvete artesanal", "queijo")),
           "a busca do Instagram vai além dos ramos grandes")
        comuns = {"marmita fit", "marmitaria", "marmitas congeladas", "confeitaria", "bolo caseiro", "salgados",
                  "doces gourmet", "comida congelada"}
        ok(f.PALAVRAS_INSTAGRAM[1] not in comuns, "as produções menos comuns se alternam com as grandes desde o início")
        # the directory walk takes turns between activities: each run starts at the next one
        paginas = []
        f._baixar = lambda url: paginas.append(url) or (
            re.sub(r".*/uf/BA/cnae/(\d+).*", r'<a href="/cnae/\1/municipio/3849">SALVADOR/BA</a>', url) if "/uf/BA/" in url else "")
        primeiras = []
        for _ in range(3):
            antes = len(paginas)
            f.coletar(LOGIN, paginas=1)
            lidas = [u for u in paginas[antes:] if "/municipio/" in u]
            primeiras.append(lidas[0].split("/cnae/")[1].split("/")[0] if lidas else "")
        eq(primeiras, [c for c, _ in f.CNAES[:3]], f"cada rodada começa na próxima atividade: {primeiras}")

    def t_estoque_de_leads_e_teto_de_buscas(self):
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        tot = lambda e: {k: e[k] for k in ("prontos", "alvo", "faltam")}  # noqa: E731
        eq(tot(p.estoque(LOGIN)), {"prontos": 0, "alvo": 100, "faltam": 100}, "estoque vazio: faltam 100")
        a, b = self._lead("est1"), self._lead("est2")
        self._aquecido("est3")
        e = p.estoque(LOGIN)
        eq((e["prontos"], e["faltam"]), (2, 98), "só leads novos contam no estoque (aquecido não)")
        aid = p.propor(LOGIN, [{"lead_id": a, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect", "estoque_alvo": 3})
        p.salvar(LOGIN, d)
        x, _ = p.proxima(LOGIN, "raizconnect")
        p.resultado(LOGIN, x["id"], False, "perfil parado")
        eq(tot(p.estoque(LOGIN)), {"prontos": 1, "alvo": 3, "faltam": 2}, "visita que falhou sai do estoque; alvo configurável")
        ok("Estoque de leads prontos para aquecer: 1 de 3 — FALTAM 2" in p.resumo_contexto(LOGIN), "contexto mostra o estoque e quanto falta")
        ok("estoque 1/3" in p.resumo_hoje(LOGIN), "resumo do dia mostra o estoque")
        # daily cap of paid search calls
        d = f.carregar(LOGIN)
        for i in range(4):
            e = {"nome": f"MARMITARIA TESTE {i}", "cidade": "Salvador", "uf": "BA", "situacao": "Ativa", "cnae": "5620104",
                 "fonte": "GuiaPJ", "cnpj": f"9{i}"}
            d["empresas"][f._chave(e)] = {**e, "estado": "fila"}
        d["buscas_dia"] = 3
        f.salvar(LOGIN, d)
        chamadas = []
        f._buscar = lambda q: chamadas.append(q) or []
        out = f.enriquecer(LOGIN, p, 10)
        ok(len(chamadas) <= 4 and "limite diário de 3 buscas" in out.get("erro_busca", ""), f"para no teto de buscas do dia: {len(chamadas)} {out}")
        n = len(chamadas)
        out = f.enriquecer(LOGIN, p, 10)
        eq(len(chamadas), n, "no mesmo dia, não busca mais nada")
        d = f.carregar(LOGIN)
        d["buscas"]["dia"] = "2000-01-01"  # as if the count were from another day
        f.salvar(LOGIN, d)
        out = f.enriquecer(LOGIN, p, 10)
        ok(len(chamadas) > n, "no dia seguinte o teto zera")

    def t_fontes_divididas_no_estoque_e_na_vez(self):
        # Matheus, 12/10: "acho que temos que dividir as fontes"; and then "se a planilha rende pouco Instagram, como
        # ela vai ficar com 60%?": Instagram 60, planilha 40, catálogo fora da divisão (só quando as outras acabam)
        p = self.p
        self.em(self.hora(10))
        self._revisor()
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        planilha = dict(fonte="Planilha SDR Grok", atividade_pendente=True, ultimo_post="",
                        motivo="Planilha SDR Grok (Solutudo); Instagram achado pela busca (nome)")
        for i in range(3):
            self._lead(f"plan{i}", **planilha)
        # already checked (last post known) but with a lower score than the ones still to be checked
        self._lead("planok", fonte="Planilha SDR Grok", motivo="Planilha SDR Grok (site); perfil conferido", seguidores="40k",
                   ultimo_post=self._dia(10), canais=["encomenda"], sinais=[], cardapio=False)
        for i in range(3):
            self._lead(f"insta{i}")
        self._lead("cat0", fonte="GuiaPJ", atividade_pendente=True, ultimo_post="", motivo="CNPJ 09.205.662/0001-72 (GuiaPJ)")
        d = p.carregar(LOGIN)
        eq({l["handle"]: l["origem"] for l in d["leads"]},
           {"plan0": "planilha", "plan1": "planilha", "plan2": "planilha", "planok": "planilha", "insta0": "instagram",
            "insta1": "instagram", "insta2": "instagram", "cat0": "catalogo"}, "cada lead guarda de onde veio")
        e = p.estoque(LOGIN)
        eq({o: (v["prontos"], v["alvo"]) for o, v in e["por_fonte"].items()},
           {"planilha": (4, 40), "instagram": (3, 60), "catalogo": (1, 0)}, "Instagram com a maior parte; catálogo fora")
        eq(e["por_fonte"]["planilha"]["a_conferir"], 3, "achados fora do Instagram ainda a conferir")
        ctx = p.resumo_contexto(LOGIN)
        ok("Por fonte: planilha 4/40 (FALTAM 36); instagram 3/60 (FALTAM 57); catalogo 1 (fora da divisão)" in ctx, ctx[:700])
        ok("Instagram: faltam 57 (sem Apify e com os scripts desligados" in ctx, "sem Apify e sem scripts: segue com o que há")
        p.definir_scripts_conta(LOGIN, True)
        ok("busque no Instagram (skill, seção 5) até 57 novos" in p.resumo_contexto(LOGIN), "com os scripts ligados: a busca")
        p.definir_scripts_conta(LOGIN, False)
        def vez():
            a, motivo = p.proxima(LOGIN, "raizconnect")
            ok(a and a["tipo"] == "aquecer", f"repõe ({motivo})")
            p.resultado(LOGIN, a["id"], True, "seguiu e curtiu")
            self.em(self.relogio + 4 * 60)
            return p.origem(a["lead"]), a["lead"]["handle"]
        seq = [vez() for _ in range(4)]
        eq([o for o, _ in seq], ["instagram", "planilha", "instagram", "planilha"], f"as fontes se alternam pela parte de cada uma: {seq}")
        eq(seq[1][1], "planok", "dentro da fonte, perfil já conferido vem antes do que falta conferir")
        d = p.carregar(LOGIN)
        next(l for l in d["leads"] if l["handle"] == "plan2")["interagiu"] = True
        p.salvar(LOGIN, d)
        eq(vez()[1], "plan2", "quem interagiu com a Raiz passa na frente da vez das fontes")
        eq([vez()[0] for _ in range(2)], ["instagram", "planilha"], "segue a vez")
        eq(vez(), ("catalogo", "cat0"), "fonte fora da divisão só entra quando as outras acabam")
        d = p.carregar(LOGIN)
        d["config"]["estoque_fontes"] = {"planilha": 1, "instagram": 1, "catalogo": 0}
        p.salvar(LOGIN, d)
        eq({o: v["alvo"] for o, v in p.estoque(LOGIN)["por_fonte"].items()}, {"planilha": 50, "instagram": 50, "catalogo": 0},
           "divisão configurável")

    def t_rendimento_por_fonte(self):
        p = self.p
        self.em(self.hora(10))
        pl = dict(fonte="Planilha SDR Grok", atividade_pendente=True, ultimo_post="", motivo="Planilha SDR Grok (Solutudo)")
        a, b, c = self._lead("pl_parado", **pl), self._lead("pl_grande", **pl), self._lead("pl_bom", **pl)
        i = self._lead("ig_bom")
        for lid, nota in ((a, "Parado há 178 dias; o primeiro post não fixado é de 17 de abril"),
                          (b, "72,5 mil seguidores, acima do limite de 50 mil")):
            aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
            p.decidir(LOGIN, aid, "aprovar")
            p.mudar_etapa(LOGIN, lid, "descartado", nota)  # discarded on the visit: the warm-up is cancelled
        self._executar(c, "aquecer")
        self.em(self.relogio + 4 * 60)
        self._executar(i, "aquecer")
        p.mudar_etapa(LOGIN, i, "respondeu", "oi, quero sim", "comentario")
        m = p.metricas_fontes(LOGIN)
        eq((m["planilha"]["leads"], m["planilha"]["visitados"], m["planilha"]["descartados_visita"], m["planilha"]["descarte_pct"]),
           (3, 3, 2, 67), f"planilha: {m['planilha']}")
        eq(m["planilha"]["motivos"], {"parado": 1, "tamanho": 1}, "por que foram descartados")
        eq((m["instagram"]["aquecidos"], m["instagram"]["responderam"], m["instagram"]["descarte_pct"]), (1, 1, 0), f"instagram: {m['instagram']}")
        linha = p.linha_fontes(LOGIN)
        ok("planilha: 3 leads, 3 visitados (67% descartados na visita: " in linha and "instagram: 1 leads" in linha, linha)
        ok("Rendimento por fonte (28 dias)" in p.resumo_contexto(LOGIN), "a busca vê qual fonte rende")
        ok(p.metricas(LOGIN, 7)["por_fonte"]["planilha"]["leads"] == 3, "o relatório da semana tem a fonte")
        ok("(instagram 1, planilha 3)" in p.resumo_hoje(LOGIN) or "(planilha 3, instagram 1)" in p.resumo_hoje(LOGIN),
           "o resumo do dia diz de onde vieram os leads novos")

    def t_conferir_estoque_antes_da_visita(self):
        # 12/10: 11 of the 15 sheet profiles visited were discarded on the visit; now they are checked before their turn
        p = self.p
        self.em(self.hora(10))
        pl = dict(fonte="Planilha SDR Grok", atividade_pendente=True, ultimo_post="", motivo="Planilha SDR Grok (Solutudo)")
        for h in ("ativo1", "parado1", "grande1", "privado1", "sumiu1", "lento1"):
            self._lead(h, **pl)
        self._lead("doinsta")  # found on Instagram itself: nothing to check
        eq(sorted(p.a_conferir(LOGIN, 10)), ["ativo1", "grande1", "lento1", "parado1", "privado1", "sumiu1"],
           "só os achados fora do Instagram, ainda sem conferir")
        ts = lambda dias: int(p.agora() - dias * 86400)  # noqa: E731
        script = [
            {"handle": "ativo1", "nome": "Ativo", "seguidores": 2400, "privado": False, "bio": "marmitas fit", "link": "",
             "categoria": "", "posts": [{"fixado": True, "ts": ts(200), "codigo": "a", "legenda": "fixado antigo"},
                                         {"fixado": False, "ts": ts(3), "codigo": "b", "legenda": "cardápio da semana"}]},
            {"handle": "parado1", "nome": "Parado", "seguidores": 900, "privado": False, "bio": "", "link": "", "categoria": "",
             "posts": [{"fixado": False, "ts": ts(90), "codigo": "c", "legenda": "x"}]},
            {"handle": "privado1", "nome": "Priv", "seguidores": 800, "privado": True, "bio": "", "link": "", "categoria": "", "posts": []},
            {"handle": "sumiu1", "erro": "perfil não encontrado"},
            {"handle": "lento1", "erro": "http 500"},
            {"handle": "doinsta", "nome": "x", "seguidores": 99, "privado": True, "posts": []},
        ]
        apify = [{"username": "grande1", "fullName": "Grande", "followersCount": 72500, "private": False, "biography": "",
                  "latestPosts": [{"timestamp": dt.datetime.fromtimestamp(ts(2), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                                   "isPinned": False, "shortCode": "g", "caption": "x"}]}]
        out = p.conferir_perfis(LOGIN, json.dumps(script))
        out2 = p.conferir_perfis(LOGIN, apify, "apify")
        eq([c["handle"] for c in out["conferidos"]], ["ativo1"], f"só o ativo passa: {out}")
        eq(sorted(x["handle"] for x in out["descartados"] + out2["descartados"]), ["grande1", "parado1", "privado1", "sumiu1"],
           f"saem do estoque antes da visita: {out} {out2}")
        L = {l["handle"]: l for l in p.carregar(LOGIN)["leads"]}
        ok(not L["ativo1"]["conferir_atividade"] and L["ativo1"]["conferir_negocio"], "atividade conferida; o negócio ainda é olhado na visita")
        eq(L["ativo1"]["evidencias"]["ultimo_post"], self._dia(3), "a data é a do primeiro post NÃO fixado")
        eq(L["ativo1"]["conferencia"]["seguidores"], 2400, "números reais guardados")
        ok("parado há 90 dias" in L["parado1"]["historico"][-1]["texto"], L["parado1"]["historico"][-1])
        ok("grande demais" in L["grande1"]["historico"][-1]["texto"], "dados do Apify no mesmo formato")
        eq(L["doinsta"]["etapa"], "novo", "lead achado no Instagram não é mexido pela conferência")
        eq((L["lento1"]["etapa"], L["lento1"].get("conferencia_falhas")), ("novo", 1), "erro passageiro: tenta de novo depois")
        e = p.estoque(LOGIN)["por_fonte"]["planilha"]
        eq((e["prontos"], e["a_conferir"]), (2, 1), "estoque da planilha: o conferido e o que ainda falta conferir")
        eq(p.a_conferir(LOGIN, 10), ["lento1"], "o que falhou volta à lista")
        p.conferir_perfis(LOGIN, [{"handle": "lento1", "erro": "http 500"}])
        eq(p.a_conferir(LOGIN, 10), [], "depois de 2 falhas fica para a visita")
        # the official API reads only business/creator accounts: a small producer's personal account goes to the
        # browser script, and is never discarded for that
        self._lead("pessoal1", **pl)
        out = p.conferir_perfis(LOGIN, [{"handle": "pessoal1", "erro": "conta pessoal ou inexistente"}], "api")
        eq((out.get("pelo_script"), out["descartados"]), (["pessoal1"], []), f"conta não comercial vai para o script: {out}")
        eq((p.a_conferir(LOGIN, 10, "api"), p.a_conferir(LOGIN, 10)), ([], ["pessoal1"]), "a API não tenta de novo; o script sim")
        ok(not p.api_pausada(LOGIN), "sem 429, sem pausa")
        p.conferir_perfis(LOGIN, [{"handle": "lento1", "erro": "http 429"}])
        ok(p.api_pausada(LOGIN), "429 pausa os scripts de perfil")

    def t_apify_instagram_e_conferencia(self):
        # 12/10 pilot: 6 searches, 38 profiles, 20 fit, ~US$ 0.10; Apify never uses @raiz.connect
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        originais = (f._apify_token, f._apify)
        try:
            ok(f.buscar_instagram(LOGIN, p)["erro"].startswith("sem Apify"), "sem token: avisa, não quebra")
            f._apify_token = lambda: "tok"
            chamadas = []
            ts = lambda dias: dt.datetime.fromtimestamp(p.agora() - dias * 86400, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
            post = lambda dias, fixado=False: {"timestamp": ts(dias), "isPinned": fixado, "shortCode": "x", "caption": "marmita de frango"}  # noqa: E731
            self._lead("jaconhecido")

            def apify(ator, entrada, max_usd):
                chamadas.append((ator, entrada, max_usd))
                if ator.endswith("search-scraper"):
                    t1, t2 = entrada["search"].split(",")[:2]
                    return [{"username": "boamarmita", "fullName": "Boa Marmita", "biography": "marmitas fit por encomenda",
                             "followersCount": 2400, "private": False, "businessCategoryName": "Restaurante",
                             "latestPosts": [post(200, True), post(2)], "searchTerm": t1},
                            {"username": "parada", "fullName": "Parada", "biography": "marmitas", "followersCount": 900,
                             "private": False, "latestPosts": [post(90)], "searchTerm": t1},
                            {"username": "jaconhecido", "fullName": "x", "followersCount": 900, "private": False,
                             "latestPosts": [post(1)], "searchTerm": t2}]
                return [{"username": "plan_ok", "followersCount": 1500, "private": False, "biography": "bolos", "latestPosts": [post(5)]},
                        {"username": "plan_parado", "followersCount": 1500, "private": False, "biography": "bolos", "latestPosts": [post(60)]}]
            f._apify = apify
            out = f.buscar_instagram(LOGIN, p, termos=2, por_termo=10)
            eq(out["termos"], ["marmita fit salvador", "marmita fit lauro de freitas"], "termos em rodízio: palavra + cidade, cidade a cidade")
            eq([c["handle"] for c in out["criados"]], ["boamarmita"], f"só o que encaixa vira lead: {out}")
            eq((out["recusados"], out["ja_conhecidos"]), (1, 1), "o parado é anotado; o conhecido, pulado")
            ok(chamadas[0][1] == {"search": "marmita fit salvador,marmita fit lauro de freitas", "searchType": "user", "searchLimit": 10}
               and chamadas[0][2] < 0.2, f"busca de perfis, com teto de custo por chamada: {chamadas[0]}")
            lead = next(l for l in p.carregar(LOGIN)["leads"] if l["handle"] == "boamarmita")
            eq((lead["origem"], lead.get("conferir_atividade"), lead["cidade"]), ("instagram", None, "Salvador"),
               "lead do Instagram já conferido, com a cidade da busca quando a bio não diz")
            ok("marmita fit salvador" in lead["motivo"] and lead["evidencias"]["ultimo_post"] == self._dia(2),
               f"motivo diz de que busca veio; último post é o não fixado: {lead['motivo']} {lead['evidencias']}")
            ok("parada" in (p.carregar(LOGIN).get("rejeitados") or {}), "o parado não volta por 60 dias")
            eq(f.buscar_instagram(LOGIN, p, termos=2, por_termo=10)["termos"], ["marmita fit camacari", "marmita fit simoes filho"],
               "o rodízio continua de onde parou")
            d = f.carregar(LOGIN)
            d["apify_usd_mes"] = d["apify"]["usd"] + 0.01
            f.salvar(LOGIN, d)
            n = len(chamadas)
            ok("verba do Apify" in f.buscar_instagram(LOGIN, p, termos=2, por_termo=10)["erro"] and len(chamadas) == n,
               "verba do mês acabou: não chama o Apify")
            d = f.carregar(LOGIN)
            d["apify_usd_mes"] = 5
            f.salvar(LOGIN, d)
            pl = dict(fonte="Planilha SDR Grok", atividade_pendente=True, ultimo_post="", motivo="Planilha SDR Grok (Solutudo)")
            for h in ("plan_ok", "plan_parado", "plan_sumido"):
                self._lead(h, **pl)
            out3 = f.conferir_apify(LOGIN, p, p.a_conferir(LOGIN, 25))
            eq([c["handle"] for c in out3["conferidos"]], ["plan_ok"], f"conferido pelo Apify: {out3}")
            eq([x["handle"] for x in out3["descartados"]], ["plan_parado"], "parado sai do estoque antes da visita")
            eq(p.a_conferir(LOGIN, 25), ["plan_sumido"], "quem o Apify não devolveu fica para a próxima (nunca descartado por falta de resposta)")
            ok(f.carregar(LOGIN)["apify"]["usd"] > 0, "o gasto do mês é contado")
        finally:
            f._apify_token, f._apify = originais

    def t_apify_quem_comenta_nos_concorrentes(self):
        # Q15 (21/10): posts dos concorrentes -> comentários -> perfis de quem comentou -> mesma rubrica, com o comentário no motivo
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        originais = (f._apify_token, f._apify)
        try:
            f._apify_token = lambda: "tok"
            chamadas = []
            ts = lambda dias: dt.datetime.fromtimestamp(p.agora() - dias * 86400, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
            post = {"timestamp": ts(2), "isPinned": False, "shortCode": "x", "caption": "marmita de frango"}

            def apify(ator, entrada, max_usd):
                chamadas.append((ator, entrada))
                if ator.endswith("post-scraper"):
                    return [{"url": "https://www.instagram.com/p/AAA/", "ownerUsername": entrada["username"][0]},
                            {"url": "https://www.instagram.com/perfil_que_nao_existe", "error": "not_found"}]
                if ator.endswith("comment-scraper"):
                    return [{"ownerUsername": "marmitadaju", "text": "quanto custa o plano? meu estoque nunca bate",
                             "postUrl": "https://www.instagram.com/p/AAA/"},
                            {"ownerUsername": "usesaipos", "text": "obrigado!", "postUrl": "https://www.instagram.com/p/AAA/"},
                            {"ownerUsername": "fa_qualquer", "text": "lindo", "postUrl": "https://www.instagram.com/p/AAA/"},
                            {"ownerUsername": "marmitasemdata", "text": "uso e gosto", "postUrl": "https://www.instagram.com/p/AAA/"}]
                return [{"username": "marmitadaju", "fullName": "Marmita da Ju", "biography": "marmitas fit Salvador",
                         "followersCount": 1800, "private": False, "businessCategoryName": "Restaurante", "latestPosts": [post]},
                        {"username": "fa_qualquer", "fullName": "Fulano", "biography": "", "followersCount": 120,
                         "private": False, "latestPosts": [post]},
                        {"username": "marmitasemdata", "fullName": "Marmitaria Central", "biography": "marmitaria em Feira de Santana",
                         "followersCount": 900, "private": False, "businessCategoryName": "Restaurante", "latestPosts": []}]
            f._apify = apify
            ok(not f.concorrentes_hoje(LOGIN), "nunca rodou: roda")
            p.rejeitar(LOGIN, [{"handle": "marmitasemdata", "motivo": "sem a data do último post NÃO fixado (ultimo_post AAAA-MM-DD)"}])
            out = f.buscar_concorrentes(LOGIN, p)
            ok(chamadas[1][1]["directUrls"] == ["https://www.instagram.com/p/AAA/"], f"só URL de post vai para os comentários: {chamadas[1]}")
            eq(out["concorrentes"], ["usesaipos", "anotaai.bots"], f"2 concorrentes em rodízio: {out}")
            eq([c["handle"] for c in out["criados"]], ["marmitadaju", "marmitasemdata"], f"só quem encaixa na rubrica vira lead: {out}")
            sem = next(l for l in p.carregar(LOGIN)["leads"] if l["handle"] == "marmitasemdata")
            ok(sem.get("conferir_atividade"), "sem a data do último post: recusado antes por isso, agora entra e a visita confere")
            ok("usesaipos" not in chamadas[2][1]["usernames"], "a resposta do próprio concorrente não vira perfil a buscar")
            lead = next(l for l in p.carregar(LOGIN)["leads"] if l["handle"] == "marmitadaju")
            ok("comentou no post de @usesaipos" in lead["motivo"] and "quanto custa" in lead["sinal"],
               f"motivo e sinal trazem o comentário e o concorrente: {lead['motivo']} | {lead['sinal']}")
            ok({"comentou_concorrente", "duvida_compra", "reclamacao_custo"} <= set(lead["evidencias"].get("sinais") or []),
               f"pergunta de compra e dor viram sinais: {lead['evidencias']}")
            ok(f.concorrentes_hoje(LOGIN), "rodou hoje: não roda de novo antes de 2 dias")
            eq(f.buscar_concorrentes(LOGIN, p)["concorrentes"], ["goomer_br", "cardapio.web"], "o rodízio continua")
            ok(f.carregar(LOGIN)["apify"]["usd"] > 0, "o gasto entra na verba do mês")
            d = f.carregar(LOGIN)
            d["apify_usd_mes"] = d["apify"]["usd"]
            f.salvar(LOGIN, d)
            n = len(chamadas)
            ok("verba do Apify" in f.buscar_concorrentes(LOGIN, p)["erro"] and len(chamadas) == n, "sem verba: não chama")
        finally:
            f._apify_token, f._apify = originais

    def t_concorrentes_ia_le_ramo_cidade_e_dono(self):
        # Matheus, 21/10 ("o que precisar de llm ... pode colocar"): quem comenta costuma ser o perfil pessoal do dono ou
        # bio sem cidade; a IA lê nome, bio e comentário, o negócio citado vira o lead e a rubrica continua decidindo
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        originais = (f._apify_token, f._apify, f.classificador)
        try:
            f._apify_token = lambda: "tok"
            ts = dt.datetime.fromtimestamp(p.agora() - 2 * 86400, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            post = {"timestamp": ts, "isPinned": False, "shortCode": "x", "caption": "tapioca recheada"}
            perfil = lambda u, nome, bio, seg=0, cat="": {"username": u, "fullName": nome, "biography": bio, "followersCount": seg,  # noqa: E731
                                                       "private": False, "businessCategoryName": cat, "latestPosts": [post]}
            pedidos_perfis = []

            def apify(ator, entrada, max_usd):
                if ator.endswith("post-scraper"):
                    return [{"url": "https://www.instagram.com/p/BBB/", "ownerUsername": entrada["username"][0]}]
                if ator.endswith("comment-scraper"):
                    return [{"ownerUsername": "vivendodetapioca", "text": "o meu nunca bate o estoque", "postUrl": "https://www.instagram.com/p/BBB/"},
                            {"ownerUsername": "julia.pessoal", "text": "quanto custa?", "postUrl": "https://www.instagram.com/p/BBB/"}]
                pedidos_perfis.append(entrada["usernames"])
                if "docesdaju" in entrada["usernames"]:
                    return [perfil("docesdaju", "Doces da Ju", "brigadeiros por encomenda", 2100, "Confeitaria")]
                return [perfil("vivendodetapioca", "Vivendo de Tapioca", "tapiocas recheadas, peça pelo direct", 1500),
                        perfil("julia.pessoal", "Julia", "mãe, empreendedora, dona da @docesdaju", 400)]
            f._apify = apify
            f.classificador = lambda pedido: json.dumps({"perfis": [
                {"handle": "vivendodetapioca", "segmento": "outro_alimento", "cidade": "Recife", "pessoal": False, "negocio": ""},
                {"handle": "julia.pessoal", "segmento": "", "cidade": "Salvador", "pessoal": True, "negocio": "docesdaju"}]})
            p.rejeitar(LOGIN, [{"handle": "vivendodetapioca", "motivo": "sem a cidade (confira no perfil)"}])
            out = f.buscar_concorrentes(LOGIN, p)
            eq(sorted(c["handle"] for c in out["criados"]), ["docesdaju", "vivendodetapioca"], f"a IA destrava os dois: {out}")
            eq(pedidos_perfis[1], ["docesdaju"], "o negócio citado pela dona é buscado, não o perfil pessoal")
            leads = {l["handle"]: l for l in p.carregar(LOGIN)["leads"]}
            ok(leads["vivendodetapioca"]["cidade"] == "Recife" and "lidos pela IA" in leads["vivendodetapioca"]["motivo"],
               f"cidade lida pela IA e dito no motivo: {leads['vivendodetapioca']['motivo']}")
            ok("(o dono, @julia.pessoal, comentou)" in leads["docesdaju"]["sinal"] and "quanto custa" in leads["docesdaju"]["sinal"],
               f"o comentário da dona vai no sinal do negócio: {leads['docesdaju']['sinal']}")
            f.classificador = lambda pedido: (_ for _ in ()).throw(RuntimeError("modelo fora"))
            d = f.carregar(LOGIN)
            d["apify"]["concorrentes_dia"] = ""
            f.salvar(LOGIN, d)
            ok("erro" not in f.buscar_concorrentes(LOGIN, p), "modelo fora do ar: segue só com a rubrica, sem quebrar")
        finally:
            f._apify_token, f._apify, f.classificador = originais

    def t_planilha_completa_site_e_partes(self):
        p, f = self.p, self._fontes()
        self.em(self.hora(10))
        f.importar(LOGIN, [{"nome": "Doce Lar", "cidade": "Salvador", "uf": "BA", "segmento": "Marmitas / alimentação",
                            "fonte": "Planilha SDR Grok"}])
        base = {"segmento": "Marmitas / alimentação", "evidencia": "marmitas por encomenda com entrega", "fonte": "Planilha SDR Grok"}
        out = f.importar(LOGIN, [
            {**base, "nome": "Doce Lar", "cidade": "Salvador", "uf": "BA", "tier": "A", "score": 88, "site": "docelar.com.br"},
            {**base, "nome": "Marmita Boa", "cidade": "Recife", "uf": "PE", "tier": "C", "score": 74, "telefone": "(81) 99999-1111"},
            {**base, "nome": "Sabor de Casa", "cidade": "Natal", "uf": "RN", "tier": "A+", "score": 95, "site": "https://sabordecasa.com",
             "fonte_original": "Site oficial — WhatsApp no rodapé"},
            {**base, "nome": "Ja Falei", "cidade": "Natal", "uf": "RN", "tier": "A+", "score": 97, "ja_contatado": True},
            {**base, "nome": "Com Arroba", "cidade": "Natal", "uf": "RN", "tier": "C", "score": 70, "instagram": "@comarroba"}])
        eq((out["importadas"], out["atualizadas"]), (4, 1), f"novas, e a já na fila ganha tier e site: {out}")
        d = f.carregar(LOGIN)
        eq(next(e for e in d["empresas"].values() if e["nome"] == "Ja Falei")["estado"], "pulada",
           "quem já foi contatado pelo WhatsApp fica de fora")
        fila = sorted((k for k, e in d["empresas"].items() if e["estado"] == "fila"), key=lambda k: f._ordem(d["empresas"][k]))
        eq([d["empresas"][k]["nome"] for k in fila], ["Com Arroba", "Sabor de Casa", "Doce Lar", "Marmita Boa"],
           "@ conhecido, depois quem tem site (A+ antes de A), depois o resto por prioridade")
        paginas = {"https://sabordecasa.com": '<a href="https://www.instagram.com/ueni/">Ueni</a> '
                                              '<a href="https://instagram.com/sabordecasa.natal/">IG</a>',
                   "https://docelar.com.br": '<a href="https://www.instagram.com/wix">site feito no wix</a>'}
        f._baixar = lambda url, *a: paginas.get(url, "")
        consultas = []
        f._buscar = lambda q: consultas.append(q) or []
        d = f.carregar(LOGIN)
        d["buscas_dia"] = 1
        f.salvar(LOGIN, d)
        out = f.enriquecer(LOGIN, p, 10, ["catalogo"])
        eq(out["examinadas"], 0, "só a fonte pedida: o catálogo está vazio, a planilha não é tocada")
        out = f.enriquecer(LOGIN, p, 10, ["planilha"])
        handles = {c["handle"] for c in out["criados"]}
        ok({"comarroba", "sabordecasa.natal"} <= handles, f"@ da planilha e @ do site viram leads sem busca paga: {out}")
        ok(not any("Sabor" in q for q in consultas), f"o site achou: não gastou busca ({consultas})")
        ok(any("Doce Lar" in q for q in consultas), f"site só com link de plataforma cai na busca ({consultas})")
        ok("limite diário" in out.get("erro_busca", ""), f"a busca paga para no teto do dia: {out}")
        lead = next(l for l in p.carregar(LOGIN)["leads"] if l["handle"] == "sabordecasa.natal")
        eq((lead["origem"], lead.get("conferir_atividade")), ("planilha", True), "origem guardada; atividade conferida na visita")
        ok("no site da empresa" in lead["motivo"] and "Site oficial" in lead["motivo"], f"motivo diz de onde veio: {lead['motivo']}")
        ok("planilha" in f.resumo(LOGIN), f.resumo(LOGIN))

    def t_descarte_na_visita_pelo_id_da_acao(self):
        # 12/10: the visit found an inactive profile; the agent passed the warm-up's id to discard the lead, was
        # refused and stopped the round with «PRECISA DE VOCÊ»
        p = self.p
        self.em(self.hora(10))
        lid = self._lead("parado1")
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        x, _ = p.proxima(LOGIN, "raizconnect")
        eq(x["id"], aid, "a visita sai")
        lead = p.mudar_etapa(LOGIN, aid, "descartado", "parado há 150 dias")
        ok(lead and lead["id"] == lid and lead["etapa"] == "descartado", f"o id da ação leva ao lead dela: {lead}")
        eq(next(y for y in p.carregar(LOGIN)["acoes"] if y["id"] == aid)["estado"], "cancelada", "descartar encerra a visita")
        ok(p.resultado(LOGIN, aid, False, "parado") is None, "resultado depois do descarte não muda nada")
        ok(p.mudar_etapa(LOGIN, "naoexiste", "descartado", "x") is None, "id desconhecido continua recusado")

    def t_resposta_apagada_libera_uma_nova(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("apagada1")
        p.mudar_etapa(LOGIN, lid, "respondeu", "oieeee….entra sim!!!", "comentario")
        d = p.carregar(LOGIN)
        for estado, desloc in (("falhou", 60), ("falhou", 120), ("executada", 600)):
            d["acoes"].append({"id": f"x{desloc}", "lead_id": lid, "tipo": "resposta", "texto": "Oi!", "estado": estado,
                               "executada_em": p.agora() + desloc, "criada": p.agora()})
        p.salvar(LOGIN, d)
        self.em(p.agora() + 700)
        resp = "Oi, pessoal! Que bom que o rondelli entra no kit da semana. Quer testar a calculadora grátis?\nMatheus, da Raiz Connect"
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": resp}])
        ok(not r["propostas"] and "já respondemos" in r["recusadas"][0]["motivo"], f"enviada conta como respondida: {r['recusadas']}")
        eq(p.marcar_apagada(LOGIN, "x60", "x"), None, "só mensagem executada vira apagada")
        ok(p.marcar_apagada(LOGIN, "x600", "apagada no Instagram por engano")["estado"] == "apagada", "marca apagada")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": resp}])
        ok(r["propostas"], f"apagada + falhas antigas não travam uma nova: {r['recusadas']}")

    def t_estados_so_mudam_pela_regra_e_ficam_no_diario(self):
        p = self.p
        self.em(self.hora(10))
        (p.PASTA / f"{LOGIN}_eventos.jsonl").unlink(missing_ok=True)
        lid = self._lead("diario1")
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        d = p.carregar(LOGIN)
        a = next(x for x in d["acoes"] if x["id"] == aid)
        try:
            p._mudar(d, a, "apagada")
            ok(False, "aprovada → apagada tinha de ser recusado")
        except p.TransicaoInvalida:
            pass
        p._mudar(d, a, "executada", "teste", executada_em=p.agora())
        try:
            p._mudar(d, a, "proposta")
            ok(False, "executada não volta a proposta")
        except p.TransicaoInvalida:
            pass
        p.salvar(LOGIN, d)
        evs = [(e["de"], e["para"]) for e in p.eventos(LOGIN) if e["acao"] == aid]
        eq(evs[:3], [("-", "proposta"), ("proposta", "aprovada"), ("aprovada", "executada")], f"diário: {evs}")
        ok("_eventos" not in p.carregar(LOGIN), "o diário não fica dentro do registro")
        (p.PASTA / f"{LOGIN}_eventos.jsonl").unlink(missing_ok=True)

    def t_revisor_que_contradiz_o_texto_revisa_de_novo(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("revisor1")
        p.mudar_etapa(LOGIN, lid, "respondeu", "oieeee entra sim", "comentario")
        chamadas = []
        def revisor(pedido):
            chamadas.append(pedido)
            ids = re.findall(r"## Item (\w+)", pedido)
            if len(chamadas) == 1:
                return json.dumps({"itens": [{"id": i, "aprovado": False, "motivo": "A resposta não se apresenta como Matheus e não inclui o link da calculadora."} for i in ids]})
            ok("CONFERIDO POR REGRA" in pedido, "a 2ª revisão recebe o fato conferido")
            return json.dumps({"itens": [{"id": i, "aprovado": True, "motivo": "ok"} for i in ids]})
        antigo = p.revisor
        p.revisor = revisor
        try:
            d = p.carregar(LOGIN); d["config"]["auto"] = True; p.salvar(LOGIN, d)
            texto = ("Oi, pessoal! Que bom que entra. Aqui é o Matheus, da Raiz Connect. A calculadora grátis mostra quanto sobra: "
                     "raizconnect.com.br/materiais/precificacao/calculadora, e dá pra começar sem cadastro.")
            out = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": texto}])  # auto on: reviewer runs
        finally:
            p.revisor = antigo
        eq(len(chamadas), 2, "revisou duas vezes")
        ok(out["automaticas"] and not out["propostas"], f"aprovada na 2ª revisão: {out}")

    def t_execucao_exige_conferir_respostas(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._lead("conf1")
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect", "exigir_conferencia": True})
        p.salvar(LOGIN, d)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(not a and "confira as respostas" in motivo, f"sem conferência não executa: {motivo}")
        ok(p.conferido(LOGIN, "nenhuma", "ok"), "conferência vazia é recusada")
        eq(p.conferido(LOGIN, "nenhuma conversa nova", "Notificações · Hoje · emporiodacau começou a seguir você · 2 h"), "", "conferência real")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["id"] == aid, f"com conferência executa ({motivo})")
        p.resultado(LOGIN, aid, True, "ok")
        self.em(self.relogio + p.CONFERENCIA_VALE + 60)
        a2 = self._lead("conf2")
        aid2 = p.propor(LOGIN, [{"lead_id": a2, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid2, "aprovar")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(not a and "confira" in motivo, "conferência vencida: confere de novo na rodada seguinte")

    def t_links_das_iscas(self):
        p = self.p
        d = p.carregar(LOGIN)
        lembrete = ("Oi, Ana! Passando só pra deixar uma coisa útil: fizemos uma calculadora grátis que mostra quanto sobra "
                    "em cada marmita depois de insumo, embalagem e taxa do iFood: {link}, se preferir, me conta o preço de uma 🙂")
        # 12/10 blind review, item 6: the reminder offers the link ("quer que eu te mande?"), it never carries one
        ok("lembrete sem link" in p.validar_texto("dm_lembrete", lembrete.format(link=p.LINK_CALCULADORA), d, "x"),
           "calculadora no lembrete é barrada")
        eq(p.validar_texto("dm_lembrete", "Oi, pessoal da Ana! Sei que a rotina de marmita é corrida. Fizemos uma calculadora "
                                          "grátis que mostra quanto sobra em cada marmita: quer que eu te mande o link aqui?",
                           d, "x"), "", "lembrete oferecendo o link passa")
        ok(p.validar_texto("seguimento", "E aí, conseguiu fazer a conta da marmita? " + p.LINK_CALCULADORA, d, "x"),
           "seguimento sem link")
        eq(p.validar_texto("resposta", lembrete.format(link="raizconnect.com.br/materiais/quanto-sobra-no-delivery"), d, "x"), "",
           "simulador de delivery na resposta, sem https")
        eq(p.validar_texto("resposta", lembrete.format(link="https://raizconnect.com.br/#/register"), d, "x"), "",
           "o cadastro do teste vai na resposta (Matheus, 12/10)")
        for ruim in ("https://raizconnect.com.br/materiais/raio-x-do-lucro", "https://raizconnect.com.br/#/login",
                     "https://raizconnect.com.br/materiais/precificacao", "bit.ly/calc",
                     p.LINK_CALCULADORA + " e www.outro.com.br"):
            ok(p.validar_texto("resposta", lembrete.format(link=ruim), d, "x"), f"link fora da lista barrado: {ruim}")
        ok("primeira mensagem" in p.validar_texto("dm_abertura", DM_A.replace("Se quiser", p.LINK_CALCULADORA + " Se quiser"), d, "x"),
           "nem a calculadora na primeira mensagem")

    def t_tema_que_nao_rende_e_pausado(self):
        # 22/10, Matheus: "o agente ta insistindo em planilha de precificação, pessoal fala que ja tem ... ele msm tinha
        # q perceber isso, devido a poucos resultados e alterar a abordagem, o tema"
        p = self.p
        self.em(self.hora(10))
        eq(p.tema_do_texto("Sou o Matheus, da Raiz Connect, que calcula custo e preço de quem produz comida. Vi o iFood!"),
           "ifood", "a apresentação sozinha não é tema")
        eq(p.tema_do_texto("Como vocês chegam no preço: planilha, caderno ou de cabeça?"), "preco", "pergunta de preço")
        eq(p.tema_do_texto("O preço do kit vocês fecham na planilha?"), "preco", "preço na planilha")
        for frase in ("Vocês controlam o custo na planilha?", "Sabem a margem de cada marmita?", "Qual o lucro em cada bolo?",
                      "O custo de cada produto sai de onde?", "O preço do kit cobre a embalagem?", "Quanto custa fazer o pote?",
                      "Quanto vocês lucram no combo?"):
            eq(p.tema_do_texto(frase), "preco", f"custo, margem e lucro também são o tema preço: {frase}")
        eq(p.tema_do_texto("Sou o Matheus, da Raiz Connect, um sistema de custo pra quem produz comida. Vi o iFood!"), "ifood",
           "a apresentação 'sistema de custo' sozinha não é tema")
        for k, v in p.TEMAS.items():  # what the tool tells the round to say about a theme never counts as another theme
            ok("preco" not in p.temas_do_texto(v["fala"]) or k == "preco", f"a fala do tema {k} não é de preço")
        pb = (RAIZ / "playbook.md").read_text(encoding="utf-8")
        exemplo = pb[pb.index("- **A (produção).**"):pb.index("- **B (estoque).**")]
        ok("preco" not in p.temas_do_texto(exemplo), "o exemplo A do playbook passa com o tema preço pausado")
        ok(not re.search(r"sistema de gest[aã]o|\bERP\b", pb[pb.index("**Primeira mensagem**"):pb.index("**Lembrete**")]
                         .replace('nunca "sistema de gestão", "ERP" ou "solução"', "")),
           "a primeira mensagem não usa o que o revisor chama de jargão")
        d = p.carregar(LOGIN)
        envio = p.agora() - 5 * 86400
        for i in range(16):  # 16 first messages about price; 4 answered, 3 of them "we already have a system"
            lid = self._lead(f"marmita{i}")
            d = p.carregar(LOGIN)
            lead = p._lead(d, lid)
            lead["etapa"] = "abordado"
            d["acoes"].append({"id": f"a{i}", "lead_id": lid, "tipo": "dm_abertura", "estado": "executada",
                               "texto": "Vi o kit! Sou o Matheus. Como vocês definem o preço do kit: planilha ou de cabeça?",
                               "variante": "A", "criada": envio, "executada_em": envio})
            fala = {0: "Já trabalhamos com um sistema que faz esse levantamento", 1: "Olá! Utilizamos um sistema para precificar",
                    2: "já tenho minha planilha, obrigada", 3: "Como funciona?"}.get(i)
            if fala:
                lead["etapa"] = "respondeu"
                lead["historico"].append({"em": envio + 3600, "tipo": "etapa:respondeu", "texto": fala, "onde": "direct"})
            if i == 4:  # a robot, a like or a follow is not an answer
                for nota in ("Olá! Mensagem automática: já já te respondemos", "Curtiu o comentário da @raiz.connect",
                             "Começou a seguir a @raiz.connect (notificação de ontem)", "",
                             "Olá! Seja muito bem-vindo(a) à Marmifit! FALE COM A GENTE POR AQUI"):
                    lead["historico"].append({"em": envio + 60, "tipo": "etapa:respondeu", "onde": "direct", "texto": nota})
            p.salvar(LOGIN, d)
        t = p.desempenho_temas(p.carregar(LOGIN))
        eq((t["preco"]["enviados"], t["preco"]["responderam"], t["preco"]["ja_tem"]), (16, 4, 3), "conta por tema")
        ok("já têm sistema ou planilha" in t["preco"]["fraco"] and not t["ifood"]["fraco"], t["preco"]["fraco"])
        alvo = self._aquecido("pizzariadobairro")
        r = p.propor(LOGIN, [{"lead_id": alvo, "tipo": "dm_abertura", "variante": "A",
                              "texto": "Vi a pizza nova de vocês! Sou o Matheus, da Raiz Connect. Fiz uma calculadora grátis pra ver quanto sobra: te mando?"}])
        ok(not r["propostas"] and "pausado nesta semana pelos números" in r["recusadas"][0]["motivo"], f"preço recusado: {r['recusadas']}")
        r = p.propor(LOGIN, [{"lead_id": alvo, "tipo": "dm_abertura", "variante": "A", "tema": "ifood",
                              "texto": "Vi que vocês vendem no iFood! Sou o Matheus, da Raiz Connect, um sistema pra quem vende comida. "
                                       "Como funciona, aliás: a planilha de preço de vocês é a mesma do iFood?"}])
        ok(not r["propostas"], "tema pausado de passagem também é recusado")
        r = p.propor(LOGIN, [{"lead_id": alvo, "tipo": "dm_abertura", "variante": "A",
                              "texto": "Vi que vocês vendem no iFood! Sou o Matheus, da Raiz Connect, um sistema pra "
                                       "quem produz comida. Os pedidos do iFood vocês passam à mão pra cozinha?"}])
        ok(r["propostas"] and r["propostas"][0]["tema"] == "ifood", f"outro tema passa e fica gravado: {r}")
        d = p.carregar(LOGIN)
        eq(p.tema_sugerido(d, {"motivo": "vende marmitas pelo iFood"}), "ifood", "o gancho do lead manda")
        eq(p.tema_sugerido(d, {"motivo": "kit de marmitas"}), "producao", "sem gancho ativo: o tema com menos dados")
        self._aquecido("docesdaju")  # someone due a first message: the round gets the themes and this lead's theme
        ctx = p.resumo_contexto(LOGIN)
        ok("Temas da primeira mensagem" in ctx and "PAUSADO" in ctx and "TEMA " in ctx, "a rodada vê os números e o tema")
        ok("Temas (revisão de" in p.painel(LOGIN) and "Pausado: preço" in p.painel(LOGIN), "ele vê no painel")
        self.em(self.hora(10, dias=31))
        ok(not p.desempenho_temas(p.carregar(LOGIN))["preco"]["fraco"], "fora da janela de 30 dias os números não pesam mais")
        dec = p.revisar_temas(LOGIN)
        ok("preco" not in dec["pausados"] and "preco" in dec["pesos"], f"na revisão da semana seguinte o tema volta: {dec}")

    def t_temas_revisados_uma_vez_por_semana(self):
        # 22/10, Matheus: "uma vez por semana, ver se ta bom e ai de fato mudar a abordagem; se ta bom em relação aos
        # outros temas, mantém, ou manda uma abordagem p cada e ver oq mais converte e ae depois foca nele"
        p = self.p
        quinta = (3 - dt.datetime.now(p._tz()).weekday()) % 7  # anchor on a Thursday, whatever day the suite runs
        self.em(self.hora(10, dias=quinta))
        dec = p.revisar_temas(LOGIN)
        eq(dec["foco"], "", "sem números: fase de teste")
        ok(len(set(dec["pesos"].values())) == 1 and len(dec["pesos"]) == len(p.TEMAS), f"todos por igual: {dec['pesos']}")
        ok("Fase de teste" in dec["texto"], dec["texto"])
        envio = p.agora() - 3 * 86400
        textos = {"ifood": "Vi que vocês vendem no iFood! Os pedidos do iFood vocês passam à mão pra cozinha?",
                  "estoque": "Vi os congelados! Como vocês controlam a validade de cada lote?"}
        for tema, leads in (("ifood", 4), ("estoque", 1)):  # 16 each: iFood made 4 leads, stock 1; both answered enough
            for i in range(16):
                lid = self._lead(f"{tema}{i}")
                d = p.carregar(LOGIN)
                lead = p._lead(d, lid)
                lead["etapa"] = "lead" if i < leads else "respondeu" if i < 5 else "abordado"
                if i < 5:
                    lead["historico"].append({"em": envio + 3600, "tipo": "etapa:respondeu", "onde": "direct",
                                              "texto": "Como funciona?"})
                d["acoes"].append({"id": f"{tema}{i}", "lead_id": lid, "tipo": "dm_abertura", "estado": "executada",
                                   "texto": textos[tema], "tema": tema, "variante": "A", "criada": envio, "executada_em": envio})
                p.salvar(LOGIN, d)
        eq(p.revisar_temas(LOGIN)["foco"], "", "no meio da semana a decisão não muda, mesmo com números novos")
        self.em(self.hora(10, dias=quinta + 4))  # Monday: a new week
        dec = p.revisar_temas(LOGIN)
        eq(dec["foco"], "ifood", f"foco no que mais converte: {dec['texto']}")
        eq(dec["pesos"]["ifood"], p.PESO_FOCO, "o foco leva a maior parte")
        ok(all(0 < dec["pesos"][k] < p.PESO_FOCO for k in p.TEMAS if k != "ifood"), f"os outros seguem sendo medidos: {dec['pesos']}")
        eq((dec["status"]["estoque"], dec["status"]["preco"]), ("medido", "testando"), "status de cada tema")
        ok("Mudou: o foco era nenhum (teste)" in dec["texto"] and "Foco da semana: pedidos do iFood" in dec["texto"], dec["texto"])
        d = p.carregar(LOGIN)
        escolhas = []
        for i in range(10):  # the week's first messages follow the shares
            t = p.tema_sugerido(d, {"motivo": "doceria"})
            escolhas.append(t)
            d["acoes"].append({"id": f"n{i}", "lead_id": "x", "tipo": "dm_abertura", "estado": "proposta", "tema": t, "texto": ""})
        eq(escolhas.count("ifood"), 6, f"6 de 10 no foco: {escolhas}")
        ok(len(set(escolhas)) == len(p.TEMAS), f"todos os outros temas aparecem: {escolhas}")
        eq(p.tema_sugerido(d, {"motivo": "congelados"}), "estoque", "o gancho do lead vale quando o tema ainda tem vaga")
        eq(len(p.carregar(LOGIN)["config"]["temas_historico"]), 2, "o histórico guarda cada revisão")
        for nome in ("docesdaju", "boloscaseiros", "salgadosdaana"):
            self._aquecido(nome)
        ctx = p.resumo_contexto(LOGIN)
        ok("[FOCO, 60% da semana]" in ctx, "a rodada vê o foco")
        ok(len(set(re.findall(r"; TEMA (\w+):", ctx))) > 1, f"numa rodada com vários leads os temas se dividem: {ctx}")
        self.em(self.hora(10, dias=quinta + 11))  # the Monday after: iFood keeps the focus, the report lists the earlier ones
        rel = p.relatorio_temas(LOGIN)
        ok("Foco da semana: pedidos do iFood" in rel and "Foco nas semanas anteriores:" in rel and "Mudou" not in rel, rel)

    def t_quem_interagiu_vai_primeiro(self):
        p = self.p
        self.em(self.hora(10))
        forte = self._aquecido("forte1")
        d = p.carregar(LOGIN)
        p._lead(d, forte)["nota"] = 95
        p.salvar(LOGIN, d)
        fraco = self._aquecido("fraco1")
        eq([l["id"] for l in p.devidos(LOGIN)["dm_abertura"]][0], forte, "sem interação: maior nota primeiro")
        eq(p.conferido(LOGIN, "nenhuma conversa nova", "fraco1 começou a seguir você · 1 h; outra notificação", ["@fraco1", "desconhecido"]), "", "ok")
        eq([l["id"] for l in p.devidos(LOGIN)["dm_abertura"]][0], fraco, "quem seguiu de volta passa na frente")

    def t_busca_rapida_filtra_conhecidos(self):
        p = self.p
        self._lead("jaconhecido")
        p.rejeitar(LOGIN, [{"handle": "jarejeitado", "motivo": "x"}])
        ok("marmita salvador" in p.montar_busca(["marmita salvador", ""]) and "topsearch" in p.montar_busca(["x"]), "script com os termos")
        achados = json.dumps([{"handle": "JaConhecido"}, {"handle": "jarejeitado"}, {"handle": "cardosomatheus1"},
                              {"handle": "nova.marmita"}, {"handle": "nova.marmita"}, {"handle": "outra_fit"}])
        eq(p.novos_handles(LOGIN, achados), ["nova.marmita", "outra_fit"], "só os novos, sem repetir, sem a conta pessoal")
        eq(len(p.novos_handles(LOGIN, [{"handle": f"h{i}"} for i in range(40)])), 30, "no máximo 30 na fila")
        ok(p.montar_script([f"h{i}" for i in range(9)]).count("\"h") == 5, "5 perfis por script (limite de 30 s)")

    def t_api_oficial_business_discovery(self):
        p = self.p
        self.em(self.hora(11))
        cofre = {}
        class C:
            def carregar(self, login): return dict(cofre)
            def salvar(self, login, n, v): cofre[n] = v
            def descrever(self, *a): pass
        agora = int(p.agora())
        def iso(ts): return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")
        def graph(caminho, params):
            if caminho == "me/accounts":
                return {"data": [{"name": "Outra", "access_token": "EAAoutra", "instagram_business_account": {"id": "9", "username": "outra"}},
                                 {"name": "Raiz Connect", "access_token": "EAApagina", "instagram_business_account": {"id": "178", "username": "raizconnect"}}]}
            if caminho == "debug_token":
                return {"data": {"expires_at": 0}}
            h = params["fields"].split("username(")[1].split(")")[0]
            if h == "pessoal1":
                return {"error": {"code": 110, "message": "Invalid user id"}}
            return {"business_discovery": {"username": h, "name": "Marmitas da Bia", "followers_count": 2300,
                    "biography": "Marmitas fit congeladas | Salvador-BA | Peça no iFood e pelo WhatsApp", "website": "https://wa.me/55719",
                    "media": {"data": [{"timestamp": iso(agora - 3 * 86400), "caption": "Kit 10 marmitas", "permalink": "https://www.instagram.com/p/ABC/"},
                                       {"timestamp": iso(agora - 200 * 86400), "caption": "antigo", "permalink": "https://www.instagram.com/p/OLD/"}]}}}
        orig_c, orig_g = p._cofre, p._graph
        p._cofre, p._graph = (lambda: C()), graph
        try:
            d = p.carregar(LOGIN); d["config"]["conta_instagram"] = "raizconnect"; p.salvar(LOGIN, d)
            eq(p.descobrir_perfis(LOGIN, ["x"])[0]["erro"][:13], "API da Meta n", "sem token: avisa")
            res = p.guardar_token_meta(LOGIN, "EAAusuario")
            ok(res["ok"] and res["pagina"] == "Raiz Connect" and res["expira"] == "nunca", f"pega a Página da conta certa: {res}")
            eq(cofre, {"META_IG_TOKEN": "EAApagina", "META_IG_USER_ID": "178"}, "token da Página e id no cofre")
            ok("EAA" not in json.dumps(res), "o resumo não mostra o token")
            perfis = p.descobrir_perfis(LOGIN, ["@boa.api", "pessoal1"])
            eq(perfis[1]["erro"], "conta pessoal ou inexistente", "conta não comercial")
            out = p.avaliar_perfis(LOGIN, perfis)
            eq([c["handle"] for c in out["criados"]], ["boa.api"], f"avaliada pela API e registrada: {out}")
            lead = next(l for l in p.carregar(LOGIN)["leads"] if l["handle"] == "boa.api")
            eq(lead["evidencias"]["ultimo_post"], dt.datetime.fromtimestamp(agora - 3 * 86400, p._tz()).date().isoformat(), "data do post mais novo")
        finally:
            p._cofre, p._graph = orig_c, orig_g

    def t_token_meta_de_pagina_e_que_vence(self):
        # 12/10: the first token stored expired the same afternoon (Page token from a short user token); the second
        # try read a Page token, for which me/accounts is empty ("nenhuma Página ligada")
        p = self.p
        self.em(self.hora(11))
        cofre = {}
        class C:
            def carregar(self, login): return dict(cofre)
            def salvar(self, login, n, v): cofre[n] = v
            def descrever(self, *a): pass
        vence = int(p.agora()) + 3600
        def graph(caminho, params):
            tok = params.get("access_token") or params.get("input_token")
            if caminho == "debug_token":
                return {"data": {"type": "PAGE" if tok == "EAApagina" else "USER", "expires_at": vence}}
            if caminho == "me":
                return {"name": "Raiz Connect", "instagram_business_account": {"id": "178", "username": "raizconnect"}}
            if caminho == "me/accounts":
                return {"data": [{"name": "Raiz Connect", "access_token": "EAApagina", "instagram_business_account": {"id": "178", "username": "raizconnect"}}]}
            return {}
        orig_c, orig_g = p._cofre, p._graph
        p._cofre, p._graph = (lambda: C()), graph
        try:
            d = p.carregar(LOGIN); d["config"]["conta_instagram"] = "raizconnect"; p.salvar(LOGIN, d)
            infos = {"EAAcurto": {"is_valid": True, "expires_at": vence}, "EAAlongo": {"is_valid": True, "expires_at": vence + 60 * 86400},
                     "EAAvencido": {"is_valid": False, "expires_at": 0}, "EAAeterno": {"is_valid": True, "expires_at": 0}}
            g0 = p._graph
            p._graph = lambda caminho, params: {"data": infos[params["input_token"]]} if caminho == "debug_token" else {}
            eq(p.escolher_token_meta(["EAAcurto", "EAAlongo", "EAAvencido"]), "EAAlongo", "da tela, o que dura mais (não o texto mais longo)")
            eq(p.escolher_token_meta(["EAAlongo", "EAAeterno"]), "EAAeterno", "o que nunca vence ganha")
            p._graph = g0
            res = p.guardar_token_meta(LOGIN, "EAApagina")
            ok(res["ok"] and cofre == {"META_IG_TOKEN": "EAApagina", "META_IG_USER_ID": "178"}, f"token de Página reconhecido e guardado: {res}")
            ok(res["expira"] != "nunca" and "Estender token de acesso" in res["aviso"], f"vence: diz exatamente o que estender: {res}")
            ok("EAA" not in json.dumps(res), "o resumo não mostra o token")
            res = p.guardar_token_meta(LOGIN, "EAAusuario")
            ok(res["ok"] and res["pagina"] == "Raiz Connect", "token de usuário continua funcionando")
            # a Page inside a business portfolio: me/accounts comes back empty without business_management
            def graph_portfolio(caminho, params):
                if caminho == "me/accounts":
                    return {"data": []}
                if caminho == "555":
                    return {"id": "555", "name": "Raiz Connect", "access_token": "EAApaginalonga",
                            "instagram_business_account": {"id": "178", "username": "raizconnect"}}
                if caminho == "debug_token":
                    return {"data": {"type": "USER", "expires_at": 0}}
                return {}
            p._graph = graph_portfolio
            cofre["META_PAGE_ID"] = "555"
            res = p.guardar_token_meta(LOGIN, "EAAusuariolongo")
            ok(res["ok"] and res["expira"] == "nunca" and cofre["META_IG_TOKEN"] == "EAApaginalonga",
               f"Página de portfólio pega pelo id conhecido: {res}")
        finally:
            p._cofre, p._graph = orig_c, orig_g

    def t_ler_direct_pela_api(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("cliente.dm")
        self._executar(lid, "dm_abertura", DM_A)
        outro = self._lead("so.aquecido")
        dados = {"principal": {"erro": "", "threads": [
                    {"usuarios": ["cliente.dm"], "itens": [{"de_mim": False, "tipo": "text", "texto": "Opa! Quanto custa?", "ts": 1},
                                                          {"de_mim": True, "tipo": "text", "texto": "Oi, Ana!", "ts": 0}]},
                    {"usuarios": ["desconhecido"], "itens": [{"de_mim": False, "tipo": "text", "texto": "oi", "ts": 1}]}]},
                 "pedidos": {"erro": "", "threads": [
                    {"usuarios": ["so.aquecido"], "itens": [{"de_mim": True, "tipo": "text", "texto": "nossa msg", "ts": 1}]}]}}
        out = p.processar_direct(LOGIN, json.dumps(dados))
        eq([n["handle"] for n in out["novas"]], ["cliente.dm"], f"só o lead que respondeu por último: {out}")
        eq(out["conversas"], 3, "conta todas as conversas lidas")
        lead = p._lead(p.carregar(LOGIN), lid)
        eq(lead["etapa"], "respondeu", "virou respondeu")
        eq(p._lead(p.carregar(LOGIN), outro)["etapa"], "novo", "quem não respondeu não muda")
        eq(p.processar_direct(LOGIN, json.dumps(dados))["novas"], [], "a mesma resposta não avisa duas vezes")

    def t_avaliacao_rapida_de_perfis(self):
        p = self.p
        self.em(self.hora(11))
        agora = int(p.agora())
        def perfil(h, **k):
            base = {"handle": h, "nome": "Marmitas da Bia", "seguidores": 2300, "privado": False, "categoria": "Restaurante",
                    "bio": "Marmitas fit congeladas | Salvador-BA | Peça no iFood e pelo WhatsApp", "link": "https://wa.me/5571999999999",
                    "posts": [{"fixado": True, "ts": agora - 300 * 86400, "codigo": "FIX", "legenda": "post antigo fixado"},
                              {"fixado": False, "ts": agora - 2 * 86400, "codigo": "ABC", "legenda": "Kit 10 marmitas com preço novo R$ 189"}]}
            base.update(k); return base
        dados = [perfil("boa"),
                 perfil("parada", posts=[{"fixado": False, "ts": agora - 60 * 86400, "codigo": "X", "legenda": "x"}]),
                 perfil("privada", privado=True),
                 perfil("enorme", seguidores=120000),
                 perfil("semcidade", bio="Marmitas fit congeladas, peça pelo WhatsApp"),
                 {"handle": "sumiu", "erro": "perfil não encontrado"}]
        ok("\"boa\"" in p.montar_script(["@boa", "parada"]) and "web_profile_info" in p.montar_script(["boa"]), "script com os @")
        out = p.avaliar_perfis(LOGIN, json.dumps(dados))
        eq([c["handle"] for c in out["criados"]], ["boa"], f"só a boa entra: {out}")
        ok(out["criados"][0]["nota"] >= p.NOTA_MINIMA, "com nota")
        lead = p.carregar(LOGIN)["leads"][0]
        eq(lead["evidencias"]["ultimo_post"], (dt.datetime.fromtimestamp(agora - 2 * 86400, p._tz()).date()).isoformat(),
           "último post = o primeiro NÃO fixado")
        ok("ifood" in lead["evidencias"]["canais"] and "whatsapp" in lead["evidencias"]["canais"], "canais lidos da bio")
        ok("kits" in lead["evidencias"]["sinais"], "sinais lidos das legendas")
        recusados = {r["handle"]: r["motivo"] for r in out["recusados"]}
        ok("parado" in recusados.get("parada", ""), f"parada recusada: {recusados}")
        ok("privado" in recusados.get("privada", ""), "privada recusada")
        ok("grande" in recusados.get("enorme", ""), "enorme recusada")
        eq([c["item"]["handle"] for c in out["conferir"]], ["semcidade"], "sem cidade vai para conferir")
        eq(out["conferir"][0]["falta"], ["cidade"], "diz o que falta")
        eq([e["handle"] for e in out["erros"]], ["sumiu"], "erro do script aparece")
        rej = p.carregar(LOGIN)["rejeitados"]
        ok({"parada", "privada", "enorme"} <= set(rej), "recusados anotados (não voltam por 60 dias)")
        eq(p.avaliar_perfis(LOGIN, json.dumps([perfil("boa")]))["recusados"][0]["motivo"], "já conhecido", "repetido não duplica")
        eq(p.api_pausada(LOGIN), "", "sem 429, sem pausa")
        p.avaliar_perfis(LOGIN, json.dumps([{"handle": "x1", "erro": "http 429"}]))
        eq(p.api_pausada(LOGIN), "amanhã", "429 para as consultas pelo Instagram até o dia seguinte (blind review, item 1)")
        self.em(self.relogio + 16 * 60)
        eq(p.api_pausada(LOGIN), "amanhã", "não volta em 15 min (antes voltava e a rodada abria perfis à mão)")
        self.em(self.hora(10, dias=1))
        eq(p.api_pausada(LOGIN), "", "no dia seguinte, volta")
        p.limite_consulta(LOGIN, "http 429 na busca")
        ok("Matheus" in p.api_pausada(LOGIN), "dois dias seguidos: só volta quando o Matheus liberar")
        self.em(self.hora(10, dias=5))
        ok("Matheus" in p.api_pausada(LOGIN), "e não volta sozinho")
        p.liberar_consultas(LOGIN)
        eq(p.api_pausada(LOGIN), "", "liberado")

    def t_metricas_por_faixa(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("faixa1")
        self._executar(lid, "dm_abertura", DM_A)
        m = p.metricas(LOGIN, 7)
        ok(m["por_faixa"] and list(m["por_faixa"].values())[0]["abordados"] == 1, f"por faixa: {m['por_faixa']}")

    # ------------------------------------------------------------------ texts
    def t_textos_barrados(self):
        p = self.p
        d = p.carregar(LOGIN)
        casos = {
            "dm_abertura": [(DM_A.replace("Se quiser", "Veja raizconnect.com.br. Se quiser"), "link"),
                            (DM_A + " Promoção imperdível!", "palavra"), (DM_A.replace("Matheus", "Equipe"), "assine"),
                            ("Oi! Tudo bem?", "curta"), (DM_A * 5, "longa")],
            "aquecer": [("Que lindo! Conheçam a Raiz Connect", "Raiz"), ("Lindo! www.site.com.br", "link")],
        }
        for tipo, lista in casos.items():
            for texto, chave in lista:
                motivo = p.validar_texto(tipo, texto, d, "x")
                ok(motivo, f"{tipo} deveria barrar ({chave}): {texto[:50]}")
        eq(p.validar_texto("aquecer", "", d, "x"), "", "aquecer sem comentário é válido")
        eq(p.validar_texto("dm_abertura", DM_A, d, "x"), "", "abertura boa passa")
        eq(p.validar_texto("resposta", "Fiz a conta: o CMV dessa marmita deu 41%, ou seja, sobra R$ 3,10 por unidade.\nMatheus", d, "x"),
           "", "resposta pode usar CMV (quem pediu o cálculo)")

    def t_sem_travessao(self):
        p = self.p
        d = p.carregar(LOGIN)
        # AR Board 13/10: o Matheus aprovou as mensagens, mas pediu tirar o travessão (cara de IA)
        for tipo, texto in (("dm_abertura", DM_A.replace("de vocês, capricho", "de vocês — capricho")),
                            ("aquecer", "Esse kit de 5 refeições é prático – qual sabor sai mais?"),
                            ("resposta", "Oi, pessoal da Zen! Que bom que o rondelli entra — fico por aqui.")):
            ok("travessão" in p.validar_texto(tipo, texto, d, "x"), f"{tipo} com travessão é barrado")
        eq(p.validar_texto("dm_abertura", DM_A, d, "x"), "", "a mesma abertura sem travessão passa")

    def t_mesmo_texto_para_duas_pessoas_e_barrado(self):
        p = self.p
        a, b = self._lead("aaa"), self._lead("bbb")
        for lid in (a, b):
            d = p.carregar(LOGIN)
            next(l for l in d["leads"] if l["id"] == lid)["etapa"] = "aquecido"
            next(l for l in d["leads"] if l["id"] == lid)["atualizado"] -= 3 * 86400
            p.salvar(LOGIN, d)
        ok(p.propor(LOGIN, [{"lead_id": a, "tipo": "dm_abertura", "texto": DM_A}])["propostas"], "primeira passa")
        r = p.propor(LOGIN, [{"lead_id": b, "tipo": "dm_abertura", "texto": DM_A}])
        ok(r["recusadas"] and "igual" in r["recusadas"][0]["motivo"], f"igual para outra pessoa: {r}")
        quase = DM_A.replace("Ana", "Bia")
        r = p.propor(LOGIN, [{"lead_id": b, "tipo": "dm_abertura", "texto": quase}])
        ok(r["recusadas"], "trocar só o nome também é massa")

    # ------------------------------------------------------------------ sequence
    def t_sequencia_e_tempos(self):
        p = self.p
        t0 = self.hora(10)
        self.em(t0)
        lid = self._lead()
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": DM_A}])
        ok(r["recusadas"] and "aquecimento" in r["recusadas"][0]["motivo"], "DM antes de aquecer é barrada")
        self._executar(lid, "aquecer", "Que capricho nessa marmita! Vocês entregam no fim de semana também?")
        eq(p._lead(p.carregar(LOGIN), lid)["etapa"], "aquecido", "aquecido")
        eq([l["id"] for l in p.devidos(LOGIN)["dm_abertura"]], [], "abertura ainda não é devida (2 dias)")
        self.em(t0 + 2 * 86400 + 60)
        eq([l["id"] for l in p.devidos(LOGIN)["dm_abertura"]], [lid], "dia 2: abertura devida")
        self._executar(lid, "dm_abertura", DM_A)
        lead = p._lead(p.carregar(LOGIN), lid)
        eq(lead["etapa"], "abordado", "abordado")
        ok(lead.get("variante") in ("A", "B"), "variante registrada no lead")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_lembrete", "texto": "Oi, Ana! Só pra não deixar passar: o cálculo continua de pé, é só me dizer o preço de um 🙂"}])
        ok(r["recusadas"] and "cedo" in r["recusadas"][0]["motivo"], "lembrete antes de 3 dias é barrado")
        self.em(self.relogio + 3 * 86400 + 60)
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_lembrete", "texto": "Oi, Ana! Só pra não deixar passar: o cálculo continua de pé, é só me dizer o preço de um 🙂"}])
        ok(r["recusadas"] and "interagiu" in r["recusadas"][0]["motivo"],
           "sem seguir de volta nem interagir, não há lembrete (a 1ª mensagem está em Solicitações)")
        eq(p.devidos(LOGIN)["dm_lembrete"], [], "e ele não aparece como devido")
        p.conferido(LOGIN, "1 conversa nova: ninguém do registro", "Notificações: marmitasdaana começou a seguir você. Curtiu sua foto.",
                    ["marmitasdaana"])
        self._executar(lid, "dm_lembrete", "Oi, Ana! Só pra não deixar passar: o cálculo continua de pé, é só me dizer o preço de um 🙂")
        eq(p._lead(p.carregar(LOGIN), lid)["etapa"], "lembrado", "lembrado")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_lembrete", "texto": "Oi, Ana! Passando de novo para lembrar do cálculo gratuito da sua marmita, combinado?"}])
        ok(r["recusadas"], "terceira mensagem sem resposta é barrada")
        self.em(self.relogio + 5 * 86400 + 60)
        eq(p.fechar_vencidos(LOGIN), 1, "fecha como sem_resposta")
        eq(p._lead(p.carregar(LOGIN), lid)["etapa"], "sem_resposta", "sem_resposta")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi, Ana! Voltando aqui sobre o cálculo da marmita de vocês.\nMatheus"}])
        ok(r["recusadas"], "encerrado não recebe mais nada")

    def t_repor_aquecer_e_dias_de_calendario(self):
        p = self.p
        self.em(self.hora(10))
        self._revisor()  # never the real model in the suite
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        a1, a2 = self._lead("repor1", seguidores="4k"), self._lead("repor2")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["tipo"] == "aquecer" and not a["texto"], f"vaga livre é reposta com o melhor novo, sem texto ({motivo})")
        p.resultado(LOGIN, a["id"], True, "seguiu e curtiu")
        self.em(self.relogio + 4 * 60)
        b, motivo = p.proxima(LOGIN, "raizconnect")
        ok(b and b["tipo"] == "aquecer" and b["lead_id"] != a["lead_id"], f"depois de uma ação, repõe o próximo ({motivo})")
        p.resultado(LOGIN, b["id"], False, "parado há 90 dias")
        self.em(self.relogio + 4 * 60)
        c, motivo = p.proxima(LOGIN, "raizconnect")
        ok(not c and "nenhuma" in motivo, f"fila vazia: nada a repor ({motivo})")
        d = p.carregar(LOGIN)
        x = next(y for y in d["acoes"] if y["id"] == a["id"])
        x["executada_em"] = p.agora()  # as if an action had just happened
        p.salvar(LOGIN, d)
        c, motivo = p.proxima(LOGIN, "raizconnect")
        ok(not c and "nenhuma" in motivo, f"sem nada a fazer, encerra mesmo logo depois de uma ação, não manda esperar ({motivo})")
        self.em(self.relogio + 4 * 60)
        ok(p.aviso_sem_acao(motivo).startswith("NADA AGORA"), "fila vazia encerra a rodada")
        self._lead("repor_espera1"), self._lead("repor_espera2")
        c, motivo = p.proxima(LOGIN, "raizconnect")
        ok(c and c["tipo"] == "aquecer", f"lead novo na fila: repõe ({motivo})")
        p.resultado(LOGIN, c["id"], True, "seguiu e curtiu")
        c, motivo = p.proxima(LOGIN, "raizconnect")
        ok(not c and motivo.startswith("espaçamento"), f"logo depois de uma ação: espaçamento ({motivo})")
        ok(p.aviso_sem_acao(motivo).startswith("ESPERE"), "espaçamento manda esperar, não encerrar a rodada")
        # 13/10 09h23: the time shown cut the seconds; at the minute shown it was still too early and the agent stopped
        hh, mm = map(int, re.search(r"(\d\d):(\d\d)", motivo).groups())
        mostrado = dt.datetime.fromtimestamp(self.relogio, p._tz()).replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        ult = p._ultima_acao(p.carregar(LOGIN))
        ok(mostrado >= ult + p._espera(ult) and mostrado - (ult + p._espera(ult)) < 60, "o horário mostrado é o minuto seguinte à liberação, nunca antes")
        self.em(self.relogio + 4 * 60)
        c, motivo = p.proxima(LOGIN, "raizconnect")
        ok(c and c["tipo"] == "aquecer", f"depois da espera, repõe o seguinte ({motivo})")
        p.resultado(LOGIN, c["id"], True, "seguiu e curtiu")
        d = p.carregar(LOGIN)
        hoje = sum(1 for x in d["acoes"] if x["tipo"] == "aquecer" and x["estado"] in ("aprovada", "executada"))
        d["config"]["auto"] = False
        p.salvar(LOGIN, d)
        self._lead("repor3")
        c, _ = p.proxima(LOGIN, "raizconnect")
        ok(not c, "sem pré-aprovação (auto desligado), não repõe sozinho")
        eq(hoje, 3, "3 feitas; a que falhou não ocupa vaga")
        # calendar days: warmed at 19h, the first DM is due 2 days later from the morning
        self.em(self.hora(19))
        lid = self._lead("calendario")
        d = p.carregar(LOGIN)
        lead = p._lead(d, lid)
        lead.update({"etapa": "aquecido", "atualizado": self.hora(19)})
        p.salvar(LOGIN, d)
        self.em(self.hora(9, dias=1))
        ok(lid not in [l["id"] for l in p.devidos(LOGIN)["dm_abertura"]], "dia seguinte: ainda não")
        self.em(self.hora(9, dias=2))
        ok(lid in [l["id"] for l in p.devidos(LOGIN)["dm_abertura"]], "2 dias de calendário depois, às 9h: devida")
        p.revisor = None

    def t_comentario_na_visita_e_atrasado(self):
        p = self.p
        self.em(self.hora(10))
        chamadas = self._revisor(reprovar=())
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        l1, l2 = self._lead("coment1"), self._lead("coment2")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["tipo"] == "aquecer" and not a["texto"], f"aquecer sem texto ({motivo})")
        r, m = p.comentar(LOGIN, a["id"], "Que capricho nessa marmita! www.loja.com.br", "post de ontem")
        ok(not r and "sem link" in m, f"link barrado antes do revisor: {m}")
        r, m = p.comentar(LOGIN, a["id"], "Que capricho nessa marmita de frango! Sai mais no almoço ou no jantar?", "post de ontem: marmita de frango")
        ok(r, f"comentário na visita aprovado: {m}")
        ok(len(chamadas) == 1 and "post de ontem: marmita de frango" in chamadas[0]["pedido"], "revisor recebe o post visto")
        r, m = p.comentar(LOGIN, a["id"], "Outro comentário qualquer sobre o post de vocês?", "post")
        ok(not r and "já tem" in m, f"nunca dois comentários no mesmo aquecimento: {m}")
        ok(p.comentado(LOGIN, a["id"], True, "apareceu na lista"), "comentário publicado registrado")
        p.resultado(LOGIN, a["id"], True, "seguiu, curtiu e comentou")
        d = p.carregar(LOGIN)
        x = next(y for y in d["acoes"] if y["id"] == a["id"])
        eq((x["comentario"]["estado"], x["estado"]), ("publicado", "executada"), "comentário publicado e aquecimento feito")
        # catch-up: a warm-up done earlier with no comment
        self.em(self.relogio + 4 * 60)
        b, _ = p.proxima(LOGIN, "raizconnect")
        p.resultado(LOGIN, b["id"], True, "seguiu e curtiu")
        eq([s["acao_id"] for s in p.sem_comentario(LOGIN)], [b["id"]], "lista os aquecimentos sem comentário")
        data = dt.datetime.fromtimestamp(self.relogio - 2 * 86400, p._tz()).strftime("%d/%m")
        r, m = p.comentar(LOGIN, b["id"], "Esse bolo de pote de ninho ficou lindo! Vocês fazem por encomenda pra festa?", f"post de {data}")
        ok(not r and m.startswith("espaçamento"), f"comentário atrasado respeita os 3 minutos: {m}")
        self.em(self.relogio + 4 * 60)
        self._revisor(reprovar=(b["id"],))
        r, m = p.comentar(LOGIN, b["id"], "Esse bolo de pote de ninho ficou lindo! Vocês fazem por encomenda pra festa?", f"post de {data}")
        ok(not r and m.startswith("REESCREVA") and "1 tentativa" in m, f"revisor reprovou: manda reescrever com o motivo: {m}")
        ok(not p.comentado(LOGIN, b["id"], True, "x"), "sem aprovação, 'comentado' não registra nada")
        self._revisor()
        r, m = p.comentar(LOGIN, b["id"], "Esse bolo de pote de ninho ficou lindo! Sai mais por encomenda ou na pronta entrega?", f"post de {data}")
        ok(r, f"nova tentativa aprovada: {m}")
        p.comentado(LOGIN, b["id"], True, "apareceu")
        eq(p.sem_comentario(LOGIN), [], "nada mais sem comentário")
        # the reviewer keeps saying no: at most TENTATIVAS_COMENTARIO versions, then the warm-up stays without comment
        self.em(self.relogio + 4 * 60)
        self._lead("coment3")
        c, _ = p.proxima(LOGIN, "raizconnect")
        self._revisor(reprovar=(c["id"],))
        for n in range(p.TENTATIVAS_COMENTARIO):
            r, m = p.comentar(LOGIN, c["id"], f"Versão {n} de um comentário sobre o kit de marmitas da semana?", "post de ontem")
            ok(not r, f"tentativa {n} reprovada")
        ok("última versão" in m, f"a última tentativa avisa que acabou: {m}")
        r, m = p.comentar(LOGIN, c["id"], "Mais uma versão de um comentário sobre o kit de marmitas?", "post de ontem")
        ok(not r and "versões reprovadas" in m, f"depois do limite, não tenta mais: {m}")
        p.resultado(LOGIN, c["id"], True, "seguiu e curtiu, sem comentário")
        self._revisor()
        self._lead("coment4")  # something to do, so the spacing is what holds it
        self.em(self.relogio + 30)
        c, motivo = p.proxima(LOGIN, "raizconnect")
        ok(not c and motivo.startswith("espaçamento"), f"comentário atrasado conta no espaçamento ({motivo})")
        self.em(self.hora(10, dias=5))
        d = p.carregar(LOGIN)
        d["acoes"] = [y for y in d["acoes"] if y["id"] != b["id"]]
        p.salvar(LOGIN, d)
        r, m = p.comentar(LOGIN, a["id"], "Mais um?", "x")
        ok(not r, "fora da janela de 3 dias / já comentado: recusa")
        p.revisor = None

    def t_nexo_entre_gancho_e_oferta(self):
        # AR Board 20/10 (calibracao/prospeccao/criterios.md, regras 5-7): the detail seen must lead to what is offered
        p = self.p
        pb = (RAIZ / "playbook.md").read_text(encoding="utf-8")
        for termo in ("**Nexo", "iFood", "encomenda / produção programada", "cardápio novo / prato novo",
                      "preço, reajuste, promoção, custo", "Não cite a bio entre aspas"):
            ok(termo in pb, f"playbook ensina o nexo: {termo}")
        ok("SEM NEXO" in p.REVISOR and "entre aspas" in p.REVISOR, "o revisor reprova mensagem sem nexo e bio entre aspas")
        ok("homologada pelo iFood em 20/10/2026" in pb and "entram sozinhos no sistema" in pb,
           "20/10: a integração oficial com o iFood (homologada) é fato do playbook, seção 7")

    def t_direct_script_e_comentario_relido(self):
        p = self.p
        self.em(self.hora(10))
        s = p.script_digitar('Oi, pessoal da "Ana"! 😊 raizconnect.com.br/materiais/precificacao/calculadora')
        ok("CAMPO NÃO ESTÁ VAZIO" in s and "insertText" in s and "await espera" in s,
           "script recusa campo com rascunho, insere uma vez e espera o texto aparecer (editor do Instagram é assíncrono)")
        ok(json.dumps('Oi, pessoal da "Ana"! 😊 raizconnect.com.br/materiais/precificacao/calculadora', ensure_ascii=False) in s,
           "texto exato, com aspas escapadas")
        ok("DUPLICADO" in s and "estavel >= 10" in s, "20/10: só OK com o texto estável e uma vez; texto dobrado = DUPLICADO")
        c = p.script_conferir_envio("Tranquilo! Deixo o link")
        ok("PODE ENVIAR" in c and "NÃO ENVIE" in c and json.dumps("Tranquilo! Deixo o link") in c, "conferência antes do Enter")
        if shutil.which("node"):
            import subprocess
            js = ("const norm = s => (s || '').replace(/\\s+/g, ' ').trim(); const alvo = norm('Tranquilo! Deixo o link.'); "
                  "const dobrado = v => v.length > alvo.length && v.split(alvo).length > 2; "
                  "console.log([dobrado(norm('Tranquilo! Deixo o link.Tranquilo! Deixo o link.')), dobrado(alvo)].join(','))")
            eq(subprocess.run(["node", "-e", js], capture_output=True, text=True).stdout.strip(), "true,false",
               "a regra de texto dobrado acha o caso real e não acusa o texto certo")
        ok(set(p.TIPOS_DIRECT) == {"dm_abertura", "dm_lembrete", "resposta", "parceiro", "seguimento"},
           "todo envio no Direct usa o script")
        lid = self._lead("relida")
        n1 = p.mudar_etapa(LOGIN, lid, "respondeu", "Respondeu ao comentário da Raiz com orientação sobre aquecer marmitas: pode ir ao micro-ondas.", "comentario")
        ok(n1["novidade"], "primeira leitura avisa")
        n2 = p.mudar_etapa(LOGIN, lid, "respondeu", "Respondeu ao comentário: pode aquecer direto no micro-ondas; ou descongelar na geladeira.", "comentario")
        ok(not n2["novidade"], "a mesma resposta no comentário, descrita de outro jeito e sem citação, não avisa de novo")
        d = p.carregar(LOGIN)
        d["acoes"].append({"id": "r1", "lead_id": lid, "tipo": "resposta", "texto": "x", "estado": "executada",
                           "criada": p.agora(), "executada_em": p.agora() + 1})
        p.salvar(LOGIN, d)
        self.em(self.relogio + 3600)
        n3 = p.mudar_etapa(LOGIN, lid, "respondeu", "Respondeu de novo no comentário: obrigada, vou olhar a calculadora!", "comentario")
        ok(n3["novidade"], "depois da nossa resposta, uma fala nova avisa")

    def t_resposta_uma_por_fala(self):
        p = self.p
        self.em(self.hora(10))
        self._revisor()  # never the real model in the suite
        lid = self._lead("fala1")
        p.mudar_etapa(LOGIN, lid, "respondeu", "entra sim!", "comentario")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi, pessoal da Fala! Que bom. A calculadora grátis: raizconnect.com.br/materiais/precificacao/calculadora\nMatheus"}])
        ok(r["propostas"] or r.get("automaticas"), f"primeira resposta passa: {r}")
        d = p.carregar(LOGIN)
        a = next(x for x in d["acoes"] if x["lead_id"] == lid and x["tipo"] == "resposta")
        a.update({"estado": "executada", "executada_em": p.agora()})
        p.salvar(LOGIN, d)
        self.em(self.hora(11))
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi de novo, pessoal da Fala! Conseguiram ver a calculadora?\nMatheus"}])
        ok(r["recusadas"] and "já respondemos" in r["recusadas"][0]["motivo"], f"segunda resposta à mesma fala é barrada: {r}")
        self.em(self.hora(12))
        p.mudar_etapa(LOGIN, lid, "lead", "vou testar, obrigada!", "direct")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Imagina, pessoal da Fala! Qualquer dúvida no uso, me chama 🙂\nMatheus"}])
        ok(not r["recusadas"], f"fala nova libera nova resposta: {r}")
        d = p.carregar(LOGIN)
        a = [x for x in d["acoes"] if x["lead_id"] == lid and x["tipo"] == "resposta"][-1]
        a.update({"estado": "falhou", "executada_em": p.agora()})
        p.salvar(LOGIN, d)
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi, pessoal da Fala! Tentando de novo por aqui 🙂\nMatheus"}])
        ok(r["recusadas"] and "já falhou" in r["recusadas"][0]["motivo"], f"resposta que falhou não vira ciclo: {r}")
        n1 = p.mudar_etapa(LOGIN, lid, "lead", "Respondeu no Direct: «vou testar, obrigada!»", "direct")
        eq(n1["novidade"], False, "a mesma fala descrita com outras palavras não avisa de novo")
        p.revisor = None

    def t_respondeu_avisa_uma_vez(self):
        # 11–12/10: every round re-read the same Direct and described the same message in other words: 3–4 notices
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("dm1")
        eq(p.mudar_etapa(LOGIN, lid, "respondeu", "Respondeu no Direct: «oi, como funciona?»", "direct")["novidade"], True,
           "primeira resposta avisa")
        self.em(self.hora(10) + 1800)
        eq(p.mudar_etapa(LOGIN, lid, "respondeu", "perguntou como funciona a calculadora", "direct")["novidade"], False,
           "relida antes de respondermos, com outras palavras: não avisa de novo")
        n = p.mudar_etapa(LOGIN, lid, "lead", "pediu o link da calculadora", "direct")
        eq((n["novidade"], p._lead(p.carregar(LOGIN), lid)["etapa"]), (False, "lead"),
           "a mesma fala entendida melhor sobe a etapa sem novo aviso")
        d = p.carregar(LOGIN)  # we answer
        d["acoes"].append({"id": "r1", "lead_id": lid, "tipo": "resposta", "texto": "Oi!", "estado": "executada",
                           "criada": p.agora(), "executada_em": p.agora() + 60})
        p.salvar(LOGIN, d)
        self.em(self.hora(12))
        n = p.mudar_etapa(LOGIN, lid, "respondeu", "Respondeu no Direct: «testei, gostei!»", "direct")
        eq((n["novidade"], p._lead(p.carregar(LOGIN), lid)["etapa"]), (True, "lead"),
           "mensagem nova depois da nossa resposta avisa; a etapa não volta de lead para respondeu")
        eq(p.mudar_etapa(LOGIN, lid, "respondeu", "disse que testou e gostou", "direct")["novidade"], False, "e não avisa duas vezes")
        eq(p.mudar_etapa(LOGIN, lid, "respondeu", "comentou no post: adorei", "comentario")["novidade"], True,
           "outro lugar (comentário) é outra fala")

    def t_gravacao_segura(self):
        # 12/10 review: the pre-approval waited minutes for the reviewer and saved over what the execution round had
        # recorded (a sent DM could come back as approved); two writers shared one temporary name; an unreadable file
        # became an empty state that the next save wrote over everything
        import threading
        p = self.p
        self.em(self.hora(10))
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        x = self._lead("visita1")
        aid = p.propor(LOGIN, [{"lead_id": x, "tipo": "aquecer", "texto": ""}])["automaticas"][0]["id"]
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["id"] == aid, f"visita em andamento ({motivo})")
        y = self._aquecido("dm_rev")
        original = p.revisor

        def revisor_lento(pedido):  # while the reviewer "thinks", the execution round records the visit
            p.resultado(LOGIN, aid, True, "seguiu e curtiu")
            m = re.search(r"## Item (\w+)", pedido)
            return json.dumps({"itens": [{"id": m.group(1), "aprovado": True, "motivo": "ok"}]})
        p.revisor = revisor_lento
        try:
            out = p.propor(LOGIN, [{"lead_id": y, "tipo": "dm_abertura", "texto": DM_A, "variante": "A"}])
        finally:
            p.revisor = original
        acoes = {z["id"]: z for z in p.carregar(LOGIN)["acoes"]}
        eq(acoes[aid]["estado"], "executada", "o que outra rodada gravou enquanto o revisor pensava não se perde")
        ok(out.get("automaticas") and acoes[out["automaticas"][0]["id"]]["estado"] == "aprovada", f"e a DM revisada foi aprovada: {out}")

        def registra(prefixo):
            for i in range(15):
                self._lead(f"{prefixo}{i}")
        ts = [threading.Thread(target=registra, args=(f"t{k}_",)) for k in range(3)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        nomes = {l["handle"] for l in p.carregar(LOGIN)["leads"]}
        ok(all(f"t{k}_{i}" in nomes for k in range(3) for i in range(15)), "três escritores ao mesmo tempo: nenhum lead perdido")
        arq = p.PASTA / f"{LOGIN}.json"
        bom = arq.read_text(encoding="utf-8")
        arq.write_text(bom[: len(bom) // 2], encoding="utf-8")
        try:
            p.definir_auto(LOGIN, False)
            ok(False, "arquivo ilegível deveria parar o trabalho")
        except p.EstadoIlegivel:
            pass
        eq(arq.read_text(encoding="utf-8"), bom[: len(bom) // 2], "o arquivo ilegível não vira estado vazio gravado por cima")
        arq.write_text(bom, encoding="utf-8")
        segurando, soltar = threading.Event(), threading.Event()

        def segura():
            with p._exclusivo(LOGIN):
                segurando.set()
                soltar.wait(5)
        t = threading.Thread(target=segura)
        t.start()
        segurando.wait(5)
        espera, p.ESPERA_TRAVA = p.ESPERA_TRAVA, 0.3
        try:
            p.definir_auto(LOGIN, True)
            ok(False, "deveria desistir de esperar a trava")
        except RuntimeError as exc:
            ok("ocupada" in str(exc), str(exc))
        finally:
            p.ESPERA_TRAVA = espera
            soltar.set()
            t.join()
        p.definir_auto(LOGIN, True)
        ok(not list(p.PASTA.glob(f".{LOGIN}.*.tmp")), "nenhum arquivo temporário largado")

    def t_reserva_e_incerta(self):
        # 12/10 review: two rounds could get the same action; a round that fell after sending left it "aprovada"
        p = self.p
        self.em(self.hora(10))
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        x, y = self._lead("res1"), self._lead("res2")
        ids = [p.propor(LOGIN, [{"lead_id": l, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"] for l in (x, y)]
        for i in ids:
            p.decidir(LOGIN, i, "aprovar")
        a1, _ = p.proxima(LOGIN, "raizconnect", quem="rodadaA")
        a2, _ = p.proxima(LOGIN, "raizconnect", quem="rodadaB")
        ok(a1 and a2 and a1["id"] != a2["id"], "duas rodadas ao mesmo tempo nunca pegam a mesma ação")
        eq(p.proxima(LOGIN, "raizconnect", quem="rodadaA")[0]["id"], a1["id"], "a mesma rodada pedindo de novo recebe a dela")
        ok(p.resultado(LOGIN, a1["id"], True, "feito", quem="rodadaB") is None, "outra rodada não registra a ação reservada")
        eq(p.resultado(LOGIN, a1["id"], True, "seguiu e curtiu", quem="rodadaA")["estado"], "executada", "quem reservou registra")
        self.em(self.relogio + 21 * 60)  # rodadaB fell after acting, with no result
        c, motivo = p.proxima(LOGIN, "raizconnect", quem="rodadaC")
        ok(c and c["id"] == a2["id"] and c.get("conferir") and c["estado"] == "incerta",
           f"reserva vencida: volta como conferência na tela, não como reenvio ({motivo})")
        e, _ = p.proxima(LOGIN, "raizconnect", quem="rodadaD")
        ok(not e, "a incerta em conferência não vai para outra rodada")
        r = p.resultado(LOGIN, a2["id"], True, "já seguíamos: a visita tinha saído", quem="rodadaC")
        eq((r["estado"], p._lead(p.carregar(LOGIN), y)["etapa"]), ("executada", "aquecido"), "conferida: conta como feita, sem repetir")
        ok(any(ev["para"] == "incerta" for ev in p.eventos(LOGIN, 50)), "o diário registra a passagem por incerta")

    def t_resposta_e_descarte(self):
        p = self.p
        lid = self._lead()
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi, Ana! Obrigado pela resposta, fico à disposição.\nMatheus"}])
        ok(r["recusadas"], "resposta só para quem escreveu")
        p.mudar_etapa(LOGIN, lid, "descartado", "disse que não tem interesse")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Tranquilo, Ana! Obrigado pelo retorno e sucesso com as marmitas.\nMatheus"}])
        ok(r["propostas"], f"agradecer uma vez a quem disse não: {r['recusadas']}")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])
        ok(r["recusadas"], "descartado não volta a ser aquecido")

    def t_responder_cancela_abordagens_pendentes(self):
        p = self.p
        lid = self._lead()
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        p.mudar_etapa(LOGIN, lid, "respondeu", "perguntou como funciona")
        eq(next(a for a in p.carregar(LOGIN)["acoes"] if a["id"] == aid)["estado"], "cancelada", "abordagem pendente cancelada")

    def t_variantes_alternam(self):
        # since the second blind review: the variant is the one the tool says for each lead (stable, half and half),
        # never the agent's choice, so the A/B comparison is not biased by which profiles get B
        p = self.p
        vs, esperado = [], []
        for i in range(4):
            lid = self._lead(f"lead{i}")
            d = p.carregar(LOGIN)
            l = p._lead(d, lid)
            l["etapa"], l["atualizado"] = "aquecido", l["atualizado"] - 3 * 86400
            p.salvar(LOGIN, d)
            esperado.append(p.variante_sugerida(d, l))
            vs.append(p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": TEXTOS[i].format(n=f"Pessoa {i}")}])["propostas"][0]["variante"])
        eq(vs, esperado, "cada lead com a variante dita pela ferramenta")

    # ------------------------------------------------------------------ limits, hours, pause
    def t_cotas_do_piloto(self):
        p = self.p
        ids = [self._lead(f"c{i}") for i in range(p.LIMITE_PILOTO["aquecer"] + 2)]
        r = p.propor(LOGIN, [{"lead_id": i, "tipo": "aquecer", "texto": ""} for i in ids])
        eq(p.LIMITE_PILOTO["aquecer"], 15, "piloto: 15 aquecer por dia (Matheus, 12/10)")
        eq(len(r["propostas"]), p.LIMITE_PILOTO["aquecer"], "piloto: só até o limite")
        ok(all("limite" in x["motivo"] for x in r["recusadas"]), "o resto por limite")
        d = p.carregar(LOGIN)
        d["config"]["inicio"] = p.agora() - 8 * 86400
        p.salvar(LOGIN, d)
        eq(p.limites(p.carregar(LOGIN))["aquecer"], p.LIMITE_DIA["aquecer"], "depois de 7 dias, limite cheio")

    def t_limites_por_ordem_dele(self):
        p = self.p
        d = p.carregar(LOGIN)
        d["config"]["inicio"] = p.agora() - 30 * 86400
        p.salvar(LOGIN, d)
        antes = p.limites(p.carregar(LOGIN))
        lim = p.definir_limites(LOGIN, {"aquecer": "15", "primeira": 5})  # 26/10: "aquecer pra 15, primeira mensagem 5"
        eq((lim["aquecer"], lim["dm_abertura"]), (15, 5), "o que ele pediu muda")
        eq({k: v for k, v in lim.items() if k not in ("aquecer", "dm_abertura")},
           {k: v for k, v in antes.items() if k not in ("aquecer", "dm_abertura")}, "o resto mantém")
        so_aquecer = p.definir_limites(LOGIN, {})  # back to the ramp, then only "aquecer"
        so_aquecer = p.definir_limites(LOGIN, {"aquecer": 12})
        eq(so_aquecer["dm_abertura"], antes["dm_abertura"], "o que ele não citou segue a rampa (não pula para o teto)")
        p.definir_limites(LOGIN, {"aquecer": 15, "dm_abertura": 5})
        ids = [self._lead(f"lim{i}") for i in range(17)]
        r = p.propor(LOGIN, [{"lead_id": i, "tipo": "aquecer", "texto": ""} for i in ids])
        eq(len(r["propostas"]), 15, "as rodadas respeitam o limite novo")
        for errado in ({"aquecer": p.LIMITE_DIA["aquecer"] + 1}, {"curtidas_extras": 3}, {"aquecer": "muito"}):
            try:
                p.definir_limites(LOGIN, errado)
                ok(False, f"recusado: {errado}")
            except ValueError:
                pass
        eq(p.limites(p.carregar(LOGIN))["aquecer"], 15, "pedido recusado não mexe em nada")
        hist = p.carregar(LOGIN)["config"]["limites_historico"]
        ok(hist[-1]["para"] == {"aquecer": 15, "dm_abertura": 5} and hist[-1]["por"], "fica registrado quem mudou")
        eq(p.definir_limites(LOGIN, {})["aquecer"], antes["aquecer"], "\"padrao\" volta à rampa automática")

    def t_propostas_pendentes_contam_na_cota(self):
        p = self.p
        m = p.LIMITE_PILOTO["aquecer"] // 2 + 2
        r1 = p.propor(LOGIN, [{"lead_id": self._lead(f"q{i}"), "tipo": "aquecer", "texto": ""} for i in range(m)])
        r2 = p.propor(LOGIN, [{"lead_id": self._lead(f"r{i}"), "tipo": "aquecer", "texto": ""} for i in range(m)])
        eq(len(r1["propostas"]) + len(r2["propostas"]), p.LIMITE_PILOTO["aquecer"], "duas rodadas no mesmo dia não passam da cota")

    def t_execucao_horario_espacamento_bloqueio(self):
        p = self.p
        self.em(self.hora(10))
        ids = []
        for i in range(3):
            lid = self._lead(f"e{i}")
            aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
            p.decidir(LOGIN, aid, "aprovar")
            ids.append(aid)
        d = p.carregar(LOGIN)
        d["config"]["conta_instagram"] = "raizconnect"
        p.salvar(LOGIN, d)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "teste" in motivo, "login de teste não executa por padrão")
        d = p.carregar(LOGIN)
        d["config"]["executar_em_teste"] = True
        p.salvar(LOGIN, d)
        a, motivo = p.proxima(LOGIN, "cardosomatheus1")
        ok(a is None and "pessoal" in motivo, f"conta pessoal ativa é recusada ({motivo})")
        a, motivo = p.proxima(LOGIN, "")
        ok(a is None and "conta_ativa" in motivo, "sem dizer a conta ativa, nada")
        a, motivo = p.proxima(LOGIN, "outraconta")
        ok(a is None and "@raizconnect" in motivo, "outra conta qualquer é recusada")
        eq(p.definir_conta(LOGIN, "@cardosomatheus1"), "conta inválida para prospecção", "a pessoal nunca vira a conta da prospecção")
        self.em(self.hora(7))
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "horário" in motivo, f"7h: fora do horário ({motivo})")
        self.em(self.hora(20, 0) + 60)
        ok(p.proxima(LOGIN, "raizconnect")[0] is None, "20h01: fora")
        self.em(self.hora(10))
        a, _ = p.proxima(LOGIN, "raizconnect")
        eq(a["id"], ids[0], "a mais antiga aprovada primeiro")
        p.resultado(LOGIN, a["id"], True, "ok")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "espaçamento" in motivo, "3 min entre ações")
        self.em(self.relogio + 181)
        a, _ = p.proxima(LOGIN, "raizconnect")
        eq(a["id"], ids[1], "segunda depois de 3 min")
        p.resultado(LOGIN, a["id"], False, "Tente novamente mais tarde", bloqueio=True)
        self.em(self.relogio + 600)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "pausado" in motivo, "bloqueio pausa tudo")
        self.em(self.relogio + 48 * 3600)
        if p.HORARIO[0] <= p._hora_local() < p.HORARIO[1]:
            ok(p.proxima(LOGIN, "raizconnect")[0], "volta depois de 48 h")
        eq(p._lead(p.carregar(LOGIN), p.carregar(LOGIN)["acoes"][1]["lead_id"])["etapa"], "novo", "falha não avança a etapa")

    def t_aprovacao_expira_e_nao_decide_duas_vezes(self):
        p = self.p
        lid = self._lead()
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        self.em(p.agora() + 25 * 3600)
        eq(p.decidir(LOGIN, aid, "aprovar")["estado"], "expirada", "depois de 24 h expira")
        eq(p.decidir(LOGIN, aid, "aprovar"), None, "não decide de novo")

    def t_edicao_volta_para_aprovacao(self):
        p = self.p
        lid = self._lead()
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": "Que lindo esse prato!"}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        a, motivo = p.editar(LOGIN, aid, "Ficou lindo! Esse sai mais no iFood ou na encomenda?")
        eq(a["estado"], "proposta", f"editada volta para aprovação ({motivo})")
        a, motivo = p.editar(LOGIN, aid, "Conheça a Raiz Connect!")
        ok(a is None and motivo, "edição também passa pelas regras")

    # ------------------------------------------------------------------ phone and buttons
    async def t_botoes(self):
        p = self.p
        rc = _carregar("receber_testes_pro", Path("/a0/usr/plugins/whatsapp/api/receber.py"))
        a1, a2, a3 = (p.propor(LOGIN, [{"lead_id": self._lead(h), "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
                      for h in ("b1", "b2", "b3"))
        pid = p.guardar_pacote(LOGIN, [a1, a2])
        eq((await rc._botao_prospeccao(OUTRO, f"pa:{LOGIN}:{a3}:aprovar"))["ok"], False, "botão de outra pessoa")
        desde = time.time()
        await rc._botao_prospeccao(LOGIN, f"pa:{LOGIN}:{pid}:todas")
        estados = {a["id"]: a["estado"] for a in p.carregar(LOGIN)["acoes"]}
        eq((estados[a1], estados[a2], estados[a3]), ("aprovada", "aprovada", "proposta"), "aprovar todas do pacote")
        ok("2 aprovadas" in caixa(desde)[-1]["texto"], "confirma quantas")
        await rc._botao_prospeccao(LOGIN, f"pa:{LOGIN}:{a3}:pular")
        eq(next(a for a in p.carregar(LOGIN)["acoes"] if a["id"] == a3)["estado"], "pulada", "pular")
        await rc._botao_prospeccao(LOGIN, f"pa:{LOGIN}:{a3}:aprovar")
        ok("já foi decidida" in caixa(desde)[-1]["texto"], "segundo toque")
        for b in p.botoes_acao(LOGIN, a1) + [{"id": f"pa:{LOGIN}:{pid}:todas"}]:
            ok(len(b["id"].encode()) <= 64, "callback cabe em 64 bytes")
        if hasattr(rc, "_botao_lead") and hasattr(rc._prospeccao(), "assumir_lead"):  # 🙋 (both sides installed)
            lid = self._lead("b4")
            eq((await rc._botao_lead(OUTRO, f"pl:{LOGIN}:{lid}:eu"))["ok"], False, "botão de outra pessoa")
            await rc._botao_lead(LOGIN, f"pl:{LOGIN}:{lid}:eu")
            ok(p._lead(p.carregar(LOGIN), lid).get("humano"), "o toque em 🙋 para a automação para esse @")
            ok("Combinado" in caixa(desde)[-1]["texto"], "e confirma no celular")

    def t_mensagem_no_celular(self):
        p = self.p
        lid = self._lead(seguidores="3.2k")
        a = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": "Que capricho! Vocês entregam no fim de semana?"}])["propostas"][0]
        m = p.mensagem_acao(a, p._lead(p.carregar(LOGIN), lid))
        for trecho in ("🔥 Aquecer", "Marmitas da Ana", "@marmitasdaana", "Salvador", "3.2k", "Por quê:", "comentar", "instagram.com/marmitasdaana"):
            ok(trecho in m, f"mensagem mostra {trecho!r}")

    def t_liberacao_para_o_revisor(self):
        p = self.p

        class Ctx:
            dados = {}

            def set_data(self, k, v):
                self.dados[k] = v

            def get_data(self, k):
                return self.dados.get(k)

        c = Ctx()
        p.liberar(c, {"id": "abc", "tipo": "dm_abertura"})
        lib = c.get_data("_aprovacoes_liberadas")
        eq(sorted(lib["categorias"]), ["mensagem_terceiros", "publicar"], "só essas categorias")
        ok(0 < lib["ate"] - p.agora() <= p.LIBERACAO, "janela de minutos")
        p.encerrar_liberacao(c)
        eq(c.get_data("_aprovacoes_liberadas"), None, "fecha depois do resultado")

    def t_renovar_acesso_da_meta(self):
        # 12/10: the Page token never expires, but Meta cuts data access 90 days after the last authorization; Matheus
        # wants at least 90 days: the round renews it by itself in the last 15 days
        p, agora_ts = self.p, time.time()
        dia = 86400
        eq(p.aviso_acesso_meta({}, agora_ts), "", "sem API configurada: nada")
        eq(p.aviso_acesso_meta({"expira": 0, "acesso_ate": agora_ts + 90 * dia, "valido": True}, agora_ts), "",
           "90 dias pela frente: nada")
        eq(p.aviso_acesso_meta({"expira": 0, "acesso_ate": 0, "valido": True}, agora_ts), "", "sem limite nenhum: nada")
        aviso = p.aviso_acesso_meta({"expira": 0, "acesso_ate": agora_ts + 10 * dia, "valido": True}, agora_ts)
        ok("vence em 10 dia(s)" in aviso and "token_meta" in aviso and "sem pedir ok" in aviso,
           f"nos últimos 15 dias a rodada recebe os passos para renovar: {aviso}")
        ok("já venceu" in p.aviso_acesso_meta({"expira": 0, "acesso_ate": agora_ts - dia, "valido": True}, agora_ts),
           "vencido também")
        ok("já venceu" in p.aviso_acesso_meta({"expira": 0, "acesso_ate": 0, "valido": False}, agora_ts),
           "token inválido também")
        aviso = p.aviso_acesso_meta({"expira": agora_ts + 3 * dia, "acesso_ate": agora_ts + 80 * dia, "valido": True},
                                    agora_ts)
        ok("vence em 3 dia(s)" in aviso, f"vale a data que chegar primeiro: {aviso}")

    def t_livro_de_acoes(self):
        # 12/10 review §4.1: every executed, failed or deleted action also goes to the append-only ledger
        p = self.p

        class LivroFalso:
            def __init__(self):
                self.chamadas = []

            def registrar(self, **kw):
                self.chamadas.append(kw)
                return "id"

        falso = LivroFalso()
        p.LIVRO_MODULO = falso
        try:
            self.em(self.hora(10))
            lid = self._lead("livroteste")
            aid = self._executar(lid, "aquecer")
            eq([(c["fase"], c["verbo"], c["alvo"], c["chave"]) for c in falso.chamadas],
               [("executada", "seguir_curtir", "instagram:@livroteste", f"prosp:{aid}")], "aquecer executado vai ao livro")
        finally:
            p.LIVRO_MODULO = None
        m = p.registro_livro({"id": "a1", "tipo": "dm_abertura", "texto": "Oi, pessoal da Ana!", "lead_id": "l1"},
                             {"handle": "ana"}, "falhou", "script falhou")
        eq((m["verbo"], m["alvo"], m["conteudo"], m["chave"], m["resultado"]),
           ("dm", "instagram:@ana", "Oi, pessoal da Ana!", "prosp:a1", "script falhou"), "DM que falhou")
        c = p.registro_livro({"id": "a2", "tipo": "aquecer", "comentario": {"texto": "Que capricho!"}}, {"handle": "zen"},
                             "executada", comentario=True)
        eq((c["verbo"], c["conteudo"], c["chave"]), ("comentario", "Que capricho!", "prosp:a2:comentario"), "comentário")

    def t_suite_nao_mexe_no_modulo_das_rodadas(self):
        # 12/10 review: the stand-in reviewer (approves everything) and the simulated clock went into the live module
        vivo = sys.modules.get("prospeccao_helper")
        ok(self.p.__name__ == "prospeccao_helper_teste" and self.p is not vivo, "a suíte usa a própria cópia do helper")
        api = (RAIZ / "api" / "testar.py").read_text(encoding="utf-8")
        ok("create_subprocess_exec" in api and "exec_module" not in api, "a API de testes roda a suíte em outro processo")

    def t_ferramenta_nao_trava_as_outras_conversas(self):
        # 12/10 review: the tool called the reviewer (up to 3 min) and the phone bridge right on the event loop, freezing
        # every other chat meanwhile; those calls now go through asyncio.to_thread
        fonte = (RAIZ / "tools" / "prospeccao.py").read_text(encoding="utf-8")
        lentas = "propor|enviar|proxima|comentar|comentado|resultado|mudar_etapa|editar|processar_direct|marcar_apagada"
        diretas = re.findall(r"^\s+(?:[\w, ]+ = )?p\.(" + lentas + r")\(", fonte, re.M)
        eq(diretas, [], "chamadas lentas direto no laço da conversa")
        ok(fonte.count("asyncio.to_thread(p.") >= 15, "as chamadas lentas rodam em outra thread")

    def t_ferramenta_le_numero_mesmo_vindo_como_lista(self):
        # 12/10: `termos` came as the list of searches in "fontes_instagram" and the call crashed (int() of a list)
        import types

        antes = {k: sys.modules.get(k) for k in ("helpers", "helpers.tool")}
        try:
            import helpers.tool  # noqa: F401  (inside the container)
        except Exception:
            sys.modules["helpers"] = types.ModuleType("helpers")
            ferramenta = types.ModuleType("helpers.tool")
            ferramenta.Response, ferramenta.Tool = type("Response", (), {}), type("Tool", (), {})
            sys.modules["helpers.tool"] = ferramenta
        try:
            spec = importlib.util.spec_from_file_location("prospeccao_ferramenta_teste", RAIZ / "tools" / "prospeccao.py")
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
        finally:
            for k, v in antes.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        eq(m._numero(["marmita salvador", "bolo salvador"], 3), 2, "lista vale quantos itens tem")
        eq((m._numero("5", 3), m._numero(4, 3), m._numero("2.0", 3)), (5, 4, 2), "número e texto de número")
        eq((m._numero(None, 3), m._numero("", 3), m._numero("muitos", 3), m._numero([], 3)), (3, 3, 3, 3), "senão, o padrão")

    def t_resumo_conferido_no_livro(self):
        # 12/10 review §7 item 1: "Feito hoje" checked against the append-only ledger
        p = self.p
        self.em(self.hora(10))
        lid = self._lead("conferido")
        self._executar(lid, "aquecer")
        feitas = [a for a in p.carregar(LOGIN)["acoes"] if a["estado"] == "executada"]

        class Livro:
            def __init__(self, linhas):
                self.linhas = linhas

            def do_periodo(self, login, desde, ate=None):
                return [r for r in self.linhas if r["em"] >= desde]

        base = {"origem": "prospeccao", "fase": "executada", "em": p.agora() - 60}
        p.LIVRO_MODULO = Livro([{**base, "verbo": "seguir_curtir"}])
        try:
            ok(p.conferencia_livro(LOGIN, feitas, []).startswith("📒 Conferido no livro: 1 seguir e curtir"),
               p.conferencia_livro(LOGIN, feitas, []))
            p.LIVRO_MODULO = Livro([{**base, "verbo": "seguir_curtir"}, {**base, "verbo": "dm"}])
            ok("não bate" in p.conferencia_livro(LOGIN, feitas, []), "uma DM no livro que a prospecção não tem aparece")
            antes, depois = p.agora() - 3600, p.agora() - 60  # the ledger started between two actions of the day
            p.LIVRO_MODULO = Livro([{**base, "verbo": "dm", "em": depois}])
            r = p.conferencia_livro(LOGIN, [{"tipo": "aquecer", "executada_em": antes},
                                            {"tipo": "dm_abertura", "executada_em": depois}], [])
            ok(r.startswith("📒 Conferido no livro: 1 mensagens"), f"o que saiu antes do livro existir não conta: {r}")
            # 13/10: the day's first action is recorded a moment AFTER it ran; and comments made inside a visit count
            ontem, agora_ = p.agora() - 86400 * 2, p.agora()
            p.LIVRO_MODULO = Livro([{**base, "verbo": "dm", "em": ontem},
                                    {**base, "verbo": "dm", "em": agora_ - 600}, {**base, "verbo": "dm", "em": agora_ - 300},
                                    {**base, "verbo": "comentario", "em": agora_ - 200}])
            dms = [{"tipo": "dm_abertura", "executada_em": agora_ - 602}, {"tipo": "dm_abertura", "executada_em": agora_ - 302}]
            visita = {"tipo": "aquecer", "executada_em": agora_ - 205, "comentario": {"estado": "publicado", "feito_em": agora_ - 202}}
            p.LIVRO_MODULO.linhas.append({**base, "verbo": "seguir_curtir", "em": agora_ - 204})
            r = p.conferencia_livro(LOGIN, dms + [visita], [visita])
            ok(r.startswith("📒 Conferido no livro") and "2 mensagens" in r and "1 comentários" in r, r)
        finally:
            p.LIVRO_MODULO = None

    def t_metrica_conta_resposta_a_comentario(self):
        # 12/10 review: the 2 first answers came from comments; the DM-only rate showed 0
        p = self.p
        self.em(self.hora(10))
        lid = self._lead("comentou", seguidores="2k")
        self._executar(lid, "aquecer", "Que capricho esse bolo de pote! Vocês entregam no fim de semana?")
        outro = self._lead("so_curtiu", seguidores="2k")
        self.em(self.relogio + 400)
        self._executar(outro, "aquecer")
        p.mudar_etapa(LOGIN, lid, "respondeu", "oieeee entra sim!!!", "comentario")
        m = p.metricas(LOGIN, 7)["comentarios"]
        eq((m["comentados"], m["responderam"], m["taxa_resposta"]), (1, 1, 100.0),
           "comentário com resposta conta; o perfil só curtido não entra no grupo")

    def t_revisor_estavel_mesmo_texto_mesmo_veredito(self):
        # 12/10 review: the same text was approved and later held; the verdict is now kept by what the reviewer saw
        p = self.p
        lid = self._lead("estavel")
        chamadas = []

        def revisor(pedido):
            chamadas.append(pedido)
            ids = re.findall(r"## Item (\w+)", pedido)
            return json.dumps({"itens": [{"id": i, "aprovado": len(chamadas) % 2 == 1, "motivo": f"chamada {len(chamadas)}"}
                                         for i in ids]})

        antigo, p.revisor = p.revisor, revisor
        try:
            d = p.carregar(LOGIN)
            item = {"id": "x1", "lead_id": lid, "tipo": "dm_abertura", "texto": "Oi, pessoal! Que capricho no cardápio."}
            v1 = p.revisar_textos(d, [item], LOGIN)["x1"]
            v2 = p.revisar_textos(d, [{**item, "id": "x2"}], LOGIN)["x2"]
            eq((len(chamadas), v1["aprovado"], v2["aprovado"]), (1, True, True), "mesmo texto, mesmo lead: mesmo veredito, sem chamar de novo")
            p.revisar_textos(d, [{**item, "id": "x3", "texto": item["texto"] + " Topa?"}], LOGIN)
            eq(len(chamadas), 2, "texto diferente vai ao revisor")
            p.revisar_textos(d, [{**item, "id": "x4", "tipo": "resposta"}], LOGIN)
            eq(len(chamadas), 3, "mesmo texto em outro tipo de ação é outro item")
            p.revisar_textos(d, [{**item, "id": "x5"}])
            eq(len(chamadas), 4, "sem login (sem cache), sempre pergunta")

            def fora(pedido):
                raise OSError("fora do ar")

            p.revisor = fora
            v = p.revisar_textos(d, [{**item, "id": "x6", "texto": "Outro texto qualquer, bem diferente."}], LOGIN)["x6"]
            ok(not v["aprovado"] and "indisponível" in v["motivo"], "revisor fora do ar: falha fechada")
            p.revisor = revisor
            p.revisar_textos(d, [{**item, "id": "x7", "texto": "Outro texto qualquer, bem diferente."}], LOGIN)
            eq(len(chamadas), 5, "falha do revisor não fica guardada como veredito")
        finally:
            p.revisor = antigo

    def t_nao_pede_receita(self):
        # the playbook forbids asking for the recipe; it is checked in code now, not left to the reviewer's mood
        p = self.p
        d = p.carregar(LOGIN)
        for tipo, texto in (("dm_abertura", "Oi, pessoal! Vi o bolo de pote de vocês, que capricho. Me manda a receita que eu calculo o lucro.\nMatheus, da Raiz Connect"),
                            ("dm_lembrete", "Oi, Ana! O cálculo continua de pé: se mandarem a ficha técnica, faço a conta de graça 🙂")):
            ok("receita" in p.validar_texto(tipo, texto, d, "x"), f"{tipo} pedindo a receita é barrado: {texto[:60]}")
        eq(p.validar_texto("dm_abertura", "Oi, pessoal! Vi a receita nova de brigadeiro no post, ficou linda. Calculo de graça quanto sobra em cada um.\nMatheus, da Raiz Connect", d, "x"),
           "", "citar a receita do post não é pedir")
        eq(p.validar_texto("resposta", "Oi, Ana! Pode mandar a receita sim, que eu calculo.\nMatheus", d, "x"), "",
           "na resposta a quem ofereceu, quem julga é o revisor")

    def t_deixa_comigo_para_a_automacao(self):
        # 12/10 review §7 item 3: "🙋 Deixa comigo" stops the automation for that @ until he hands it back
        p = self.p
        eq(p.botao_assumir(LOGIN, "x")[0]["titulo"], "🙋 Deixa comigo", "o botão diz \"Deixa comigo\" (e cabe no WhatsApp)")
        ok(len(p.botao_assumir(LOGIN, "x")[0]["titulo"]) <= 20, "título de botão do WhatsApp: até 20 caracteres")
        self.em(self.hora(10))
        lid = self._lead("quente")
        aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        lead = p.assumir_lead(LOGIN, "@quente")
        ok(lead and lead.get("humano"), "assumido pelo @")
        a = next(x for x in p.carregar(LOGIN)["acoes"] if x["id"] == aid)
        eq(a["estado"], "cancelada", "o que estava aprovado para ele é cancelado")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])
        ok(not r["propostas"] and "pessoalmente" in r["recusadas"][0]["motivo"], f"nada novo é aceito: {r['recusadas']}")
        b = p.botao_assumir(LOGIN, lid)[0]
        ok(b["id"].startswith("pl:") and len(b["id"].encode()) <= 64, "botão cabe no Telegram")
        p.devolver_lead(LOGIN, lid)
        ok(not p._lead(p.carregar(LOGIN), lid).get("humano"), "devolvido")
        ok(p.propor(LOGIN, [{"lead_id": lid, "tipo": "aquecer", "texto": ""}])["propostas"], "depois de devolver, volta a propor")
        hist = [h["tipo"] for h in p._lead(p.carregar(LOGIN), lid)["historico"]]
        eq(hist.count("humano"), 2, "assumir e devolver ficam no histórico")

    def t_ab_decidido_pelos_numeros(self):
        # 12/10 review §5 item 11: after AB_MINIMO first messages per variant (100 since the blind review: 30 was
        # noise), the weekly report proposes the better one
        p = self.p
        n = p.AB_MINIMO
        eq(n, 100, "100 por variante")
        ok(p.sugestao_ab({"A": {"abordados": n - 1, "taxa_resposta": 3.0}, "B": {"abordados": n + 10, "taxa_resposta": 20.0}}) == "",
           f"menos de {n} em uma das duas: cedo para decidir")
        r = p.sugestao_ab({"A": {"abordados": n + 1, "taxa_resposta": 3.2}, "B": {"abordados": n + 4, "taxa_resposta": 11.8}})
        ok("variante B responde mais" in r and "só a B" in r, r)
        ok("parecido" in p.sugestao_ab({"A": {"abordados": n, "taxa_resposta": 10.0}, "B": {"abordados": n, "taxa_resposta": 12.0}}),
           "diferença pequena: manter as duas")
        eq(p.definir_variante(LOGIN, "b"), "B", "fixa a B")
        self.em(self.hora(10))
        lid = self._lead("ab1")
        d = p.carregar(LOGIN)
        p._lead(d, lid)["etapa"] = "aquecido"
        p.salvar(LOGIN, d)
        texto = "Oi, pessoal da Ana! Vi a marmita de frango de vocês. Fiz uma calculadora grátis que mostra quanto sobra em cada uma.\nMatheus, da Raiz Connect"
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": texto, "variante": "A"}])
        ok(not r["propostas"] and "fixada" in r["recusadas"][0]["motivo"], f"a variante errada é recusada: {r['recusadas']}")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": texto}])
        eq(r["propostas"][0]["variante"], "B", "sem variante, entra a fixada")
        ok("só a variante B" in p.resumo_contexto(LOGIN), "o contexto da rodada diz para não alternar")
        eq(p.definir_variante(LOGIN, ""), "", "volta a alternar")

    def t_rejeitados(self):
        p = self.p
        lid = self._lead("jaelead")
        eq(p.rejeitar(LOGIN, [{"handle": "@RedeGrande", "motivo": "franquia"}, {"handle": "jaelead", "motivo": "x"}]), 1,
           "rejeita só quem não é lead")
        ctx = p.resumo_contexto(LOGIN)
        ok("redegrande" in ctx and "rejeitados" in ctx, "contexto mostra os rejeitados")
        d = p.carregar(LOGIN)
        d["rejeitados"]["redegrande"]["em"] -= 61 * 86400
        p.salvar(LOGIN, d)
        p.rejeitar(LOGIN, [])
        ok("redegrande" not in p.carregar(LOGIN)["rejeitados"], "depois de 60 dias pode ser reexaminado")

    def t_metricas(self):
        p = self.p
        self.em(self.hora(10))
        for i, (var, resp) in enumerate((("A", True), ("A", False), ("B", True), ("B", True))):
            lid = self._lead(f"m{i}")
            d = p.carregar(LOGIN)
            l = p._lead(d, lid)
            l["etapa"], l["atualizado"] = "aquecido", l["atualizado"] - 3 * 86400
            p.salvar(LOGIN, d)
            self.em(self.relogio + 200)
            self._executar(lid, "dm_abertura", TEXTOS[i].format(n=f"Pessoa {i}"), var)
            if resp:
                p.mudar_etapa(LOGIN, lid, "respondeu" if i != 3 else "lead", "")
        m = p.metricas(LOGIN, 7)
        eq(m["geral"]["abordados"], 4, "4 abordados")
        eq(m["geral"]["responderam"], 3, "3 responderam")
        eq(m["geral"]["leads"], 1, "1 lead")
        eq(m["por_variante"]["A"]["taxa_resposta"], 50.0, "A: 50%")
        eq(m["por_variante"]["B"]["taxa_resposta"], 100.0, "B: 100%")

    def t_metricas_coortes_janela_e_maturidade(self):
        """Co-hort rates use mature denominators and only outcomes inside the direct-message window."""
        p = self.p
        self.em(self.hora(10))
        ids = [self._aquecido(f"coorte{i}") for i in range(4)]
        for i, lid in enumerate(ids):
            self.em(self.relogio + 200)
            self._executar(lid, "dm_abertura", TEXTOS[i].format(n=f"Pessoa {i}"), "A")

        now = self.relogio
        d = p.carregar(LOGIN)
        for i, lid in enumerate(ids):
            lead = p._lead(d, lid)
            dm = next(h for h in lead["historico"] if h["tipo"] == "dm_abertura")
            dm["em"] = now - (2 if i == 3 else 10) * 86400
            if i == 0:
                lead["historico"].append({"em": now - 8 * 86400, "tipo": "etapa:respondeu", "texto": "sim", "onde": "direct"})
            elif i == 1:
                lead["historico"].extend([
                    {"em": now - 8 * 86400, "tipo": "etapa:respondeu", "texto": "quero saber mais", "onde": "direct"},
                    {"em": now - 2 * 86400, "tipo": "etapa:lead", "texto": "quero saber mais", "onde": "direct", "mesma_fala": True},
                ])
            elif i == 2:
                lead["historico"].append({"em": now - 2 * 86400, "tipo": "etapa:lead", "texto": "conversão realmente tardia", "onde": "direct"})
            else:
                lead["historico"].append({"em": now - 86400, "tipo": "etapa:respondeu", "texto": "ainda na janela", "onde": "direct"})
        p.salvar(LOGIN, d)

        coortes = p.metricas(LOGIN, 14)["coortes"]
        geral = coortes["resumo"]
        eq(geral["abordados_n"], 4, "denominador bruto: quatro perfis abordados")
        eq(geral["maduros_n"], 3, "só três tiveram sete dias completos")
        eq(geral["pendentes_n"], 1, "um perfil ainda está em observação")
        eq(geral["respondidos_n"], 2, "respostas diretas dentro da janela, inclusive reclassificação tardia")
        eq(geral["respondidos_denominador"], 3, "denominador da taxa: coortes maduras")
        eq(geral["taxa_resposta_pct"], 66.7, "taxa madura: 2/3")
        eq(geral["viraram_lead_n"], 1, "reclassificação tardia da mesma fala conta; conversão realmente tardia não")
        eq(geral["leads_denominador"], 3, "denominador da taxa de lead: coortes maduras")
        eq(geral["taxa_lead_pct"], 33.3, "taxa de lead madura: 1/3")
        eq(sum(x["abordados_n"] for x in coortes["por_semana"]), 4, "abordagens distribuídas por semana sem perder registros")
        eq(sum(x["maduros_n"] for x in coortes["por_semana"]), 3, "maturidade preservada na segmentação semanal")

    def t_cartao_lead(self):
        """12/10 review §7 item 3: the hot lead's one-page card, both sides of the conversation, in order."""
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("cartao1")
        self._executar(lid, "dm_abertura", TEXTOS[0].format(n="Ana"), "A")
        self.em(self.relogio + 3600)
        p.mudar_etapa(LOGIN, lid, "lead", "quero a calculadora, como funciona?", "direct")
        p.mudar_etapa(LOGIN, lid, "demo", "quero a calculadora, como funciona?", "direct")  # same answer, read better
        dados = p.cartao_lead(LOGIN, "@cartao1")
        eq([c["quem"] for c in dados["conversa"]], ["Raiz no Direct", "Marmitas da Ana no Direct"], "os dois lados, em ordem")
        eq(dados["conversa"][-1]["texto"], "quero a calculadora, como funciona?", "o que a pessoa disse")
        eq((dados["etapa"], dados["handle"]), ("demo", "cartao1"), "etapa e @ (a mesma fala lida melhor não repete)")
        ok(dados["proximo_passo"] and dados["motivo"], f"próximo passo e por que encaixa: {dados}")
        eq(p.cartao_lead(LOGIN, "naoexiste"), None, "lead que não existe")
        if not shutil.which("soffice"):  # the PDF itself only where LibreOffice is (the agent container)
            return
        spec = importlib.util.spec_from_file_location("prospeccao_cartao_teste", RAIZ / "helpers" / "cartao.py")
        c = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(c)
        pasta = Path(tempfile.mkdtemp(prefix="cartao-"))
        try:
            longo = {**dados, "motivo": "m" * 400, "vistos": ["v" * 250] * 3,
                     "conversa": [{"quando": "12/10 10:00", "quem": "Raiz no Direct", "texto": "palavra " * 37}] * 8,
                     "proxima": "Oi, Ana! " * 30}
            for nome, d_ in (("normal", dados), ("cheio", longo)):
                destino = pasta / f"{nome}.pdf"
                eq(c.gerar_pdf(d_, destino), "", f"PDF {nome} gerado")
                ok(destino.read_bytes()[:4] == b"%PDF", "é PDF")
                from pypdf import PdfReader

                eq(len(PdfReader(str(destino)).pages), 1, f"cartão {nome} cabe em 1 página")
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    async def t_crm_planilha(self):
        """12/10 review §5.2 item 10: the "CRM Raiz" sheet, a daily view of the register."""
        p = self.p
        spec = importlib.util.spec_from_file_location("prospeccao_crm_teste", RAIZ / "helpers" / "crm.py")
        crm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(crm)
        self.em(self.hora(10))
        quente = self._aquecido("crmquente")
        self._lead("crmnovo")
        p.mudar_etapa(LOGIN, quente, "respondeu", "quero saber mais")
        p.assumir_lead(LOGIN, quente)
        apagadas, chamadas, fora = set(), [], {"no_ar": True}
        novo_id = iter(["1AbCdEfGhIjKlMnOpQrStUvWx0001", "1AbCdEfGhIjKlMnOpQrStUvWx0002"])

        async def chamar(ferramenta, args):
            chamadas.append((ferramenta, args))
            if not fora["no_ar"]:
                return False, "connection refused"
            if args.get("spreadsheet_id") in apagadas:
                return False, "HttpError 404: Requested entity was not found."
            if ferramenta == "create_spreadsheet":
                return True, f"Successfully created spreadsheet 'CRM Raiz' for x. ID: {next(novo_id)} | URL: https://x | Locale: pt_BR"
            return True, "Successfully updated"

        sid, criada = await crm.sincronizar(p, LOGIN, chamar, "conta@x")
        eq((sid, criada), ("1AbCdEfGhIjKlMnOpQrStUvWx0001", True), "cria na primeira vez")
        eq(p.carregar(LOGIN)["config"]["crm_planilha"], sid, "guarda o id no registro")
        escrita = next(a for f, a in chamadas if f == "modify_sheet_values" and a.get("values"))
        eq(escrita["values"][0], p.CRM_COLUNAS, "cabeçalho")
        eq([r[0] for r in escrita["values"][1:]], ["@crmquente", "@crmnovo"], "o mais quente primeiro")
        eq(escrita["values"][1][2], "respondeu", "etapa legível")
        ok("com você" in escrita["values"][1][-1] and escrita["values"][2][-1].startswith("aquecer"), f"próximo passo: {escrita['values']}")
        eq(escrita["values"][1][9], "o Matheus assumiu a conversa", "o que aconteceu por último")
        import datetime as _dt

        fuso = p._tz()
        as_ = lambda h, m=0, d=13: _dt.datetime(2026, 10, d, h, m, tzinfo=fuso)  # noqa: E731
        ok(not crm.na_vez({}, as_(20, 29)) and crm.na_vez({}, as_(20, 30)), "a partir das 20h30")
        feito = {"dia": "2026-10-13", "ok": True, "tentativas": 1, "em": as_(20, 31).timestamp()}
        ok(not crm.na_vez(feito, as_(23)) and crm.na_vez(feito, as_(20, 31, 14)), "uma vez por dia")
        falhou = {**feito, "ok": False}
        ok(not crm.na_vez(falhou, as_(21, 0)) and crm.na_vez(falhou, as_(21, 32)), "falhou: de novo 1 h depois")
        ok(not crm.na_vez({**falhou, "tentativas": crm.TENTATIVAS}, as_(23)), f"no máximo {crm.TENTATIVAS} vezes no dia")
        ok("docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWx0001" in p.painel(LOGIN), "o painel mostra o link")

        chamadas.clear()
        eq(await crm.sincronizar(p, LOGIN, chamar, "conta@x"), (sid, False), "no dia seguinte reescreve a mesma")
        ok(chamadas[0][1].get("clear_values") and not any(f == "create_spreadsheet" for f, _ in chamadas), "limpa e escreve, sem criar")

        fora["no_ar"] = False
        try:
            await crm.sincronizar(p, LOGIN, chamar, "conta@x")
            ok(False, "conector fora deveria falhar")
        except crm.CrmFalhou:
            pass
        eq(p.carregar(LOGIN)["config"]["crm_planilha"], sid, "conector fora: não cria outra (tenta de novo depois)")
        fora["no_ar"] = True

        apagadas.add(sid)
        sid2, criada2 = await crm.sincronizar(p, LOGIN, chamar, "conta@x")
        ok(criada2 and sid2 == "1AbCdEfGhIjKlMnOpQrStUvWx0002" and p.carregar(LOGIN)["config"]["crm_planilha"] == sid2,
           "apagada: cria outra e guarda o id novo")

    # ------------------------------------------------------------------ 12/10 blind review of the skill
    def t_espaco_variado(self):
        """Item 2: 2 to 6 minutes between actions, different each time, the same for every call about one action."""
        p = self.p
        esperas = [self._espera_real(1_800_000_000.0 + i * 977) for i in range(40)]
        ok(all(p.ESPACO[0] <= e <= p.ESPACO[1] for e in esperas), f"entre 2 e 6 min: {sorted(set(esperas))[:5]}…")
        ok(len(set(esperas)) > 10, "varia de uma ação para outra")
        eq(self._espera_real(1_800_000_000.0), self._espera_real(1_800_000_000.0), "a mesma ação, a mesma espera")
        p._espera = lambda ultima: 300
        self.em(self.hora(10))
        a1, a2 = self._lead("esp1"), self._lead("esp2")
        self._executar(a1, "aquecer", "")
        aid = p.propor(LOGIN, [{"lead_id": a2, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        self.em(self.relogio + 200)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "espaçamento" in motivo, f"antes da espera sorteada, não: {motivo}")
        self.em(self.relogio + 101)
        a, _ = p.proxima(LOGIN, "raizconnect")
        ok(a and a["id"] == aid, "depois dela, sim")

    def t_sem_dm_no_pico(self):
        """Strategy: no first message, reminder or follow-up while food producers are busiest (10h30-14h)."""
        p = self.p
        p.PICO_DM = self._pico_real
        self.em(self.hora(10))
        dm = self._aquecido("pico1")
        aid = p.propor(LOGIN, [{"lead_id": dm, "tipo": "dm_abertura", "texto": DM_A}])["propostas"][0]["id"]
        p.decidir(LOGIN, aid, "aprovar")
        d = p.carregar(LOGIN)
        d["config"]["executar_em_teste"], d["config"]["conta_instagram"] = True, "raizconnect"
        p.salvar(LOGIN, d)
        self.em(self.hora(11))
        a, motivo = p.proxima(LOGIN, "raizconnect", repor=False)
        ok(a is None and "pico" in motivo, f"11h: a primeira mensagem espera o fim do pico: {motivo}")
        q = self._lead("pico2")
        aq = p.propor(LOGIN, [{"lead_id": q, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aq, "aprovar")
        a, _ = p.proxima(LOGIN, "raizconnect", repor=False)
        ok(a and a["id"] == aq, "seguir e curtir podem no pico")
        p.resultado(LOGIN, aq, True, "feito")
        self.em(self.hora(14) + 60)
        a, _ = p.proxima(LOGIN, "raizconnect", repor=False)
        ok(a and a["id"] == aid, "14h01: a mensagem sai")

    def t_resposta_a_comentario_e_interacao(self):
        """Item 3: "obrigada! fazemos sim" under OUR comment is an interaction, not an answer to an offer."""
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("coment1")
        outro = self._aquecido("coment2")
        d = p.carregar(LOGIN)
        p._lead(d, outro)["nota"] = 99  # the better fit... until the other one interacts
        p.salvar(LOGIN, d)
        r = p.interacao_comentario(LOGIN, "@coment1", "Obrigada! Fazemos sim, chama no direct")
        ok(r["novidade"] and r["etapa"] == "aquecido" and r.get("interagiu"), "fica aquecido, marcado como quem interagiu")
        eq(p.interacao_comentario(LOGIN, lid, "Obrigada!  Fazemos sim, chama no direct")["novidade"], False, "a mesma fala, uma vez")
        self.em(self.relogio + 2 * 86400 + 60)
        eq([l["handle"] for l in p.devidos(LOGIN)["dm_abertura"]][:1], ["coment1"], "vai primeiro na fila da 1ª mensagem")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi, pessoal! Obrigado! A calculadora: " + p.LINK_CALCULADORA}])
        ok(r["recusadas"] and "escreveu" in r["recusadas"][0]["motivo"], "não vira resposta com link no Direct")
        m = p.metricas(LOGIN, 7)
        ok(m["geral"]["responderam"] == 0, "não conta como resposta à mensagem")
        self.em(self.hora(18))
        p.interacao_comentario(LOGIN, outro, "Valeu! Montamos tudo no mesmo dia sim")
        resumo = p.resumo_hoje(LOGIN)
        ok("Responderam ao nosso comentário" in resumo and "@coment2" in resumo, f"aparece no resumo das 19h52: {resumo}")

    def t_seguimento_depois_do_link(self):
        """Item 7: one follow-up 2 days after our link, only if the person wrote nothing since."""
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("seg1")
        self._executar(lid, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, lid, "respondeu", "Oi! A gente faz pela concorrência mesmo", "direct")
        self.em(self.relogio + 400)
        resposta = ("Oi, pessoal da Ana! Faz sentido, muita gente começa assim. Fizemos uma calculadora grátis que mostra "
                    "quanto sobra em cada marmita: " + p.LINK_CALCULADORA)
        self._executar(lid, "resposta", resposta)
        eq(p.devidos(LOGIN)["seguimento"], [], "logo depois do link, nada")
        texto = ("E aí, conseguiu fazer a conta da marmita? Se quiser, te mostro em 10 minutos como fica com o cardápio "
                 "inteiro, ou vocês testam o sistema 15 dias grátis, sem cartão.")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "seguimento", "texto": texto}])
        ok(r["recusadas"] and "2 dias" in r["recusadas"][0]["motivo"], "cedo demais")
        self.em(self.relogio + 2 * 86400 + 60)
        eq([l["handle"] for l in p.devidos(LOGIN)["seguimento"]], ["seg1"], "2 dias sem resposta: devido")
        self._executar(lid, "seguimento", texto)
        eq(p.devidos(LOGIN)["seguimento"], [], "uma vez só")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "seguimento", "texto": texto.replace("E aí", "Oi de novo")}])
        ok(r["recusadas"], "nunca um segundo seguimento")
        self.em(self.relogio + 3600)
        p.mudar_etapa(LOGIN, lid, "lead", "Gostei, mas onde vejo o custo da embalagem?", "direct")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Oi! Aqui de novo o link: " + p.LINK_CALCULADORA}])
        ok(r["recusadas"] and "já recebeu o link" in r["recusadas"][0]["motivo"], f"o link não se repete: {r['recusadas']}")
        self.em(self.relogio + 400)
        self._executar(lid, "resposta", "Na calculadora tem um campo só pra embalagem, logo depois dos ingredientes.")
        self.em(self.relogio + 3600)
        p.mudar_etapa(LOGIN, lid, "lead", "Ainda não consegui abrir, manda de novo?", "direct")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Claro! Aqui de novo: " + p.LINK_CALCULADORA}])
        ok(r["propostas"] or r.get("automaticas"), f"pediu de novo ou não conseguiu abrir: vai uma segunda vez ({r['recusadas']})")
        outro = self._aquecido("seg2")
        self._executar(outro, "dm_abertura", TEXTOS[1].format(n="Bia"))
        p.mudar_etapa(LOGIN, outro, "respondeu", "pode mandar!", "direct")
        self.em(self.relogio + 400)
        self._executar(outro, "resposta", "Oi, pessoal da Bia! Aqui está a calculadora grátis: " + p.LINK_CALCULADORA)
        self.em(self.relogio + 3600)
        p.mudar_etapa(LOGIN, outro, "lead", "Vou testar hoje à noite, obrigada!", "direct")
        terceiro = self._aquecido("seg3")
        self._executar(terceiro, "dm_abertura", TEXTOS[2].format(n="Cris") if len(TEXTOS) > 2 else DM_A)
        p.mudar_etapa(LOGIN, terceiro, "respondeu", "pode mandar!", "direct")
        self.em(self.relogio + 400)
        self._executar(terceiro, "resposta", "Cris, essa conta de quanto sobra em cada encomenda fica fácil com a nossa ferramenta: "
                       + p.LINK_CALCULADORA)
        self.em(self.relogio + 3600)
        p.mudar_etapa(LOGIN, terceiro, "lead", "E se eu vender por quilo, como faço a conta da embalagem?", "direct")
        self.em(self.relogio + 3 * 86400)
        devidos = {l["handle"] for l in p.devidos(LOGIN)["seguimento"]}
        ok("seg2" in devidos, "só agradeceu o link: o seguimento continua valendo")
        ok("seg3" not in devidos, "escreveu de verdade depois do link: é resposta, não seguimento")

    def t_resposta_a_quem_disse_nao(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("nao1")
        self._executar(lid, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, lid, "descartado", "Não tenho interesse, obrigado", "direct")
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Tranquilo! Se mudar de ideia: " + p.LINK_CALCULADORA}])
        ok(r["recusadas"] and "obrigado curto" in r["recusadas"][0]["motivo"], "quem disse não: sem link")

    def t_quem_nao_interagiu_fecha_sem_lembrete(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("fecha1")
        self._executar(lid, "dm_abertura", DM_A)
        self.em(self.relogio + p.DIAS_LEMBRETE * 86400 + 3600)
        eq(p.fechar_vencidos(LOGIN), 0, "ainda no prazo")
        self.em(self.relogio + p.ESPERA_FIM)
        eq(p.fechar_vencidos(LOGIN), 1, "sem lembrete: fecha no mesmo prazo de quem recebeu")
        eq(p._lead(p.carregar(LOGIN), lid)["etapa"], "sem_resposta", "sem resposta")

    def t_teto_de_consultas(self):
        p = self.p
        self.em(self.hora(10))
        eq(p.reservar_consultas(LOGIN, 5), 5, "cabem")
        for _ in range(4):
            p.reservar_consultas(LOGIN, 5)
        eq(p.reservar_consultas(LOGIN, 5), p.CONSULTAS_DIA - 25, "o que sobra até o teto")
        eq(p.reservar_consultas(LOGIN, 5), 0, "teto do dia")
        self.em(self.hora(10, dias=1))
        eq(p.reservar_consultas(LOGIN, 5), 5, "no dia seguinte recomeça")

    def t_nota_quem_le_o_direct(self):
        p = self.p
        base = {"segmento": "marmitaria", "ultimo_post": dt.datetime.fromtimestamp(p.agora(), p._tz()).date().isoformat(),
                "seguidores": "3.000", "cidade": "Recife", "cardapio": True, "link_pedido": True}
        neutro = p.pontuar({**base, "canais": ["encomenda", "whatsapp"]})["nota"]
        direct = p.pontuar({**base, "canais": ["encomenda", "whatsapp", "direct"]})
        so_zap = p.pontuar({**base, "canais": ["whatsapp"]})
        ok(direct["nota"] > neutro and direct["partes"]["le_direct"] == 5, f"pedidos pelo Direct: mais ({direct['nota']} × {neutro})")
        eq(so_zap["partes"]["le_direct"], -5, "pedidos só no WhatsApp: menos")
        ok("direct" in p._evidencia({"handle": "x", "bio": "Encomendas pelo direct 💌", "posts": []})["canais"],
           "\"pelo direct\" na bio vira canal")

    def t_bloqueio_sem_acao_em_maos(self):
        p = self.p
        self.em(self.hora(10))
        p.pausar_por_bloqueio(LOGIN, "verificação pedida ao abrir o Direct")
        d = p.carregar(LOGIN)
        d["config"]["executar_em_teste"], d["config"]["conta_instagram"] = True, "raizconnect"
        p.salvar(LOGIN, d)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "pausado" in motivo, f"pausa tudo por 48 h: {motivo}")

    def t_ler_direct_sem_repassar_json(self):
        p = self.p
        caixa = {"principal": {"erro": "", "linhas": []}, "geral": {"erro": "", "linhas": []}, "pedidos": {"erro": "", "linhas": []}}
        ok(p.json_de_caixa(json.dumps(caixa)) and p.json_de_caixa(caixa), "o JSON da caixa vale")
        for ruim in ("", None, "§§include(/a0/usr/workdir/direct_scan.json)", '{"principal": {"linhas": [', "[]"):
            ok(not p.json_de_caixa(ruim), f"13-15/10: vazio, cortado ou placeholder não vale: {ruim!r}")
        abas = [{"id": 1, "currentUrl": "https://www.instagram.com/marmitas/"},
                {"id": 2, "currentUrl": "https://www.instagram.com/direct/inbox/"}]
        eq(p.aba_direct(abas)["id"], 2, "a ferramenta lê a aba do Direct")
        ok(p.aba_direct(abas[:1]) is None, "sem a aba do Direct: pede para abrir")
        fonte = (RAIZ / "tools" / "prospeccao.py").read_text(encoding="utf-8")
        ok("_ler_direct_da_tela(self.agent.context.id)" in fonte and "p.SCRIPT_DIRECT" not in fonte.split("acao == \"direct_script\"")[1][:400],
           "sem `dados` válidos a ferramenta roda o script na aba; direct_script não manda mais copiar o JSON")
        # 30/10-04/11 (11×): navigate na caixa -> ler_direct (o script troca Principal/Geral/Solicitações e rola a lista)
        # -> browser_click na ref de antes: "Could not locate element with role=button name=user-profile-picture
        # CostaFit | Comida Saudável Congelada 4 minutes ago Unread"; só a 2ª tentativa, depois de ler a tela, acertava
        ok("leia a tela de novo" in p.LISTA_REFEITA and "browser_snapshot" not in p.LISTA_REFEITA and "refs" in p.LISTA_REFEITA and "Geral" in p.LISTA_REFEITA,
           f"o aviso diz que a lista foi refeita e manda ler a tela de novo: {p.LISTA_REFEITA}")
        trecho = fonte.split('if acao == "ler_direct":')[1].split('if acao == "falha":')[0]
        ok("refeita = p.LISTA_REFEITA" in trecho.split("_ler_direct_da_tela")[0] and trecho.count("refeita") >= 4,
           "as respostas que seguem a rodada levam o aviso quando o script rodou (com `dados` válidos, não)")

    def t_varredura_do_direct(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("var1")
        self._executar(lid, "dm_abertura", DM_A)
        ok("VARREDURA COMPLETA" in p.resumo_contexto(LOGIN), "sem varredura recente: abrir todas")
        p.conferido(LOGIN, "1 conversa conferida: sem resposta", "Notificações: nada novo do registro hoje à tarde.", [], True)
        ctx = p.resumo_contexto(LOGIN)
        ok("Direct nesta rodada" in ctx and "VARREDURA COMPLETA" not in ctx and "@var1" in ctx
           and "ler_direct" in ctx and "SEM `dados`" in ctx, f"logo depois: a lista lida pelo script e as conversas recentes: {ctx[-400:]}")
        ok("Todas as conversas em andamento (1): @var1" in ctx, "e a lista inteira das conversas em andamento")
        self.em(self.relogio + p.VARREDURA_H * 3600 + 60)
        ok("VARREDURA COMPLETA" in p.resumo_contexto(LOGIN), "4 h depois: de novo")

    # ------------------------------------------------------------------ blind review, second pass
    def t_comentario_so_em_post_recente(self):
        """Blind review 2, item 5: comments only on posts up to 7 days old, with the post's date in `base`."""
        p = self.p
        self.em(self.hora(10))
        hoje = dt.datetime.fromtimestamp(self.relogio, p._tz()).date()
        for base, dias in ((f"\"Kit fit da semana\", {(hoje - dt.timedelta(days=3)).isoformat()}", 3),
                           (f"post de {(hoje - dt.timedelta(days=2)).strftime('%d/%m')}", 2), ("post de ontem", 1),
                           ("post de hoje", 0), ("há 2 semanas", 14), ("4 d", 4), ("postado há 3 h", 0),
                           ("legenda: kit de 10 marmitas", None), ("", None)):
            eq(p.idade_post(base), dias, f"idade de {base!r}")
        self._revisor(reprovar=())
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        self._lead("recente1")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["tipo"] == "aquecer", f"visita em andamento ({motivo})")
        texto = "Kit de 10 com duas proteínas resolve a semana de quem congela. Vocês montam tudo no mesmo dia?"
        r, m = p.comentar(LOGIN, a["id"], texto, "\"Kit fit da semana\"")
        ok(not r and m.startswith("REESCREVA") and "data" in m, f"sem a data do post: pede a base de novo: {m}")
        velho = (hoje - dt.timedelta(days=20)).isoformat()
        r, m = p.comentar(LOGIN, a["id"], texto, f"\"Kit fit da semana\", {velho}")
        ok(not r and "até 7 dias" in m and not m.startswith("REESCREVA"), f"post de 20 dias: não comente: {m}")
        x = next(y for y in p.carregar(LOGIN)["acoes"] if y["id"] == a["id"])
        ok(not (x.get("comentario") or {}).get("tentativas"), "nenhuma das duas gasta versão do revisor")
        r, m = p.comentar(LOGIN, a["id"], texto, f"\"Kit fit da semana\", {(hoje - dt.timedelta(days=2)).isoformat()}")
        ok(r, f"post de 2 dias com o trecho: vai ao revisor e passa: {m}")
        p.revisor = None

    def t_acoes_documentadas_existem(self):
        """What the agent reads (tool prompt) and what the tool handles stay in step; every action type has its how-to."""
        import ast
        p = self.p
        fonte = (RAIZ / "tools" / "prospeccao.py").read_text(encoding="utf-8")
        tratadas = set(re.findall(r'acao == "([a-z_]+)"', fonte))
        for grupo in re.findall(r"acao in \(([^)]*)\)", fonte):
            tratadas |= set(re.findall(r'"([a-z_]+)"', grupo))
        prompt = (RAIZ / "prompts" / "agent.system.tool.prospeccao.md").read_text(encoding="utf-8")
        documentadas = set()
        for cabeca in re.findall(r'^- ((?:"[a-z_]+"(?: / )?)+):', prompt, re.M):
            documentadas |= set(re.findall(r'"([a-z_]+)"', cabeca))
        ok(len(documentadas) >= 25, f"o prompt lista as ações: {sorted(documentadas)}")
        eq(sorted(documentadas - tratadas), [], "toda ação do prompt existe na ferramenta")
        for nova, velha in (("caixa_lida", "conferido"), ("estoque_conferido", "conferidos")):
            ok(nova in tratadas and f'"{velha}": "{nova}"' in fonte, f"{nova} existe e {velha} continua valendo")
            ok(f'"{velha}"' not in prompt, f"o prompt só ensina o nome novo ({nova})")
        arvore = ast.parse(fonte)
        como = next(n.value for n in ast.walk(arvore) if isinstance(n, ast.Assign)
                    and any(getattr(x, "id", "") == "COMO_EXECUTAR" for x in n.targets))
        chaves = {k.value for k in como.keys}
        eq(sorted(set(p.TIPOS) - chaves), [], "toda ação que a proxima entrega tem o como fazer (seguimento quebrava)")

    def t_teto_de_comentarios(self):
        """Blind review 3, item 7: comments are public and among what Instagram blocks most: a daily ceiling."""
        p = self.p
        self.em(self.hora(10))
        self._revisor(reprovar=())
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        for i in range(p.LIMITE_COMENTARIOS):  # comments already approved today
            d["acoes"].append({"id": f"cm-{i}", "lead_id": "x", "tipo": "aquecer", "texto": "", "estado": "executada",
                               "criada": p.agora(), "executada_em": p.agora() - 2 * 86400,  # warm-ups of other days
                               "comentario": {"estado": "publicado", "em": p.agora() - 60, "texto": "x"}})
        p.salvar(LOGIN, d)
        self._lead("teto1")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["tipo"] == "aquecer", f"visita em andamento ({motivo})")
        ontem = dt.datetime.fromtimestamp(self.relogio - 86400, p._tz()).date().isoformat()
        texto = "Kit de 10 com duas proteínas resolve a semana de quem congela, capricho na montagem!"
        r, m = p.comentar(LOGIN, a["id"], texto, f"\"Kit fit da semana\", {ontem}")
        ok(not r and "teto" in m and not m.startswith("REESCREVA"), f"passou do teto do dia, não sai: {m}")
        d = p.carregar(LOGIN)
        d["acoes"] = [x for x in d["acoes"] if not x["id"].startswith("cm-") or int(x["id"][3:]) < p.LIMITE_COMENTARIOS // 2]
        d["bloqueios"] = [{"em": p.agora() - 86400}]
        p.salvar(LOGIN, d)
        r, m = p.comentar(LOGIN, a["id"], texto, f"\"Kit fit da semana\", {ontem}")
        ok(not r and f"teto {p.LIMITE_COMENTARIOS // 2}" in m, f"depois de um bloqueio, metade: {m}")
        p.revisor = None

    def t_scripts_com_a_conta_desligados(self):
        """Blind reviews 2 and 3: searches and profile reads by script use the brand's own logged-in account, off unless
        the person turns them on."""
        p = self.p
        ok(not p.scripts_conta(LOGIN), "desligados por padrão")
        p.definir_scripts_conta(LOGIN, True)
        ok(p.scripts_conta(LOGIN), "o Matheus pode ligar")
        p.definir_scripts_conta(LOGIN, False)
        fonte = (RAIZ / "tools" / "prospeccao.py").read_text(encoding="utf-8")
        for acao in ("buscar_script", "perfis_script", "conferir_estoque"):
            trecho = fonte[fonte.index(f'if acao == "{acao}"'):]
            trecho = trecho[:trecho.index("p.montar_")]
            ok("p.scripts_conta(login)" in trecho, f"{acao} confere a chave antes de entregar um script")

    def t_interacao_relida_nao_duplica(self):
        """12/10 18h: each round re-read the same answer to our comment in other words and added it again."""
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("zen2")
        r1 = p.interacao_comentario(LOGIN, lid, "Respondeu ao comentário: “@raiz.connect oieeee….entra sim!!!!”")
        r2 = p.interacao_comentario(LOGIN, lid, "Respondeu ao nosso comentário: “oieeee….entra sim!!!”; também curtiu o nosso comentário")
        r3 = p.interacao_comentario(LOGIN, lid, "Respondeu ao comentário: “obrigada, vou dar uma olhada!”")
        eq((r1["novidade"], r2["novidade"], r3["novidade"]), (True, False, True), "a mesma fala relida não é nova; outra fala é")
        eq(sum(1 for h in p._lead(p.carregar(LOGIN), lid)["historico"] if h["tipo"] == "interagiu"), 2, "duas entradas, não três")

    def t_vai_passar_pro_dono(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("dono1")
        self._executar(lid, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, lid, "respondeu", "Oi! Vou passar pro dono, ele que vê isso", "direct")
        self.em(self.relogio + 400)
        self._executar(lid, "resposta", "Obrigado! Fico no aguardo por aqui.")
        self.em(self.relogio + 86400)
        eq(p.devidos(LOGIN)["seguimento"], [], "no dia seguinte, ainda não")
        self.em(self.relogio + p.DIAS_VAI_PASSAR * 86400)
        d = p.carregar(LOGIN)
        eq(p.motivo_seguimento(d, p._lead(d, lid)), "vai_passar", "2 dias depois: pergunte se conseguiu falar")

    def t_entrada_de_quem_escreveu_sozinho(self):
        """Blind review 4, item 3: someone outside the registry writes to @raiz.connect."""
        p = self.p
        self.em(self.hora(10))
        ok(p.entrou_aviso(LOGIN, "@fornecedor_x", "Oi, vendemos embalagens, posso mandar o catálogo?"), "primeira vez: avisa")
        ok(not p.entrou_aviso(LOGIN, "fornecedor_x", "Vendemos embalagens, posso mandar o catálogo??"), "relido: não avisa de novo")
        out = p.registrar_entrada(LOGIN, "@doceria_nova", "Vi o comentário de vocês, quanto custa o sistema?")
        ok(out.get("lead_id") and not out.get("existia"), f"quem falou da Raiz entra no registro: {out}")
        r = p.mudar_etapa(LOGIN, out["lead_id"], "respondeu", "Vi o comentário de vocês, quanto custa o sistema?", "direct")
        ok(r and r["novidade"], "a fala dela é uma resposta como outra qualquer")
        d = p.carregar(LOGIN)
        ok(all(l["id"] != out["lead_id"] for l in p.devidos(LOGIN)["aquecer"]), "não vai para o aquecimento")
        eq(p.registrar_entrada(LOGIN, "doceria_nova", "de novo")["existia"], True, "não duplica")
        self._revisor(reprovar=())
        r = p.propor(LOGIN, [{"lead_id": out["lead_id"], "tipo": "resposta",
                              "texto": "Oi! Aqui é o Matheus, da Raiz Connect. O básico é R$ 97 por mês, com 15 dias grátis sem cartão."}])
        ok(r["propostas"] or r.get("automaticas"), f"e a resposta pode ser proposta: {r['recusadas']}")
        p.revisor = None

    def t_stories_contam_como_ativo(self):
        p = self.p
        self.em(self.hora(10))
        base = {"segmento": "marmitaria", "cidade": "Salvador", "seguidores": "2k", "canais": ["whatsapp"], "sinais": [],
                "ultimo_post": dt.datetime.fromtimestamp(self.relogio - 45 * 86400, p._tz()).date().isoformat()}
        ok(p.pontuar(base).get("rejeitado"), "feed parado há 45 dias e sem stories: fora")
        r = p.pontuar({**base, "stories": True})
        ok(not r.get("rejeitado") and r["partes"]["atividade"] == 15, f"com stories no ar, está ativo: {r}")

    def t_resumo_lista_o_que_espera_o_matheus(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("pend1")
        self._executar(lid, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, lid, "respondeu", "pendente: perguntou se funciona no celular", "direct")
        self.em(self.relogio + 86400)
        texto = p.resumo_hoje(LOGIN)
        ok("Esperando você" in texto and "funciona no celular" in texto, f"a promessa feita em nome dele aparece à noite: {texto}")
        self.em(self.relogio + 2 * 86400)
        ok("Esperando você" not in (p.resumo_hoje(LOGIN) or ""), "depois de 2 dias sai da lista")

    def t_pico_por_segmento(self):
        """Blind review 5: marmitarias cook from 7h; their first message waits until 14h, a confeitaria's does not."""
        p = self.p
        p.PICO_SEGMENTO = dict(self._pico_seg_real)
        self.em(self.hora(9) + 1800)
        d = p.carregar(LOGIN)
        d["config"]["executar_em_teste"], d["config"]["conta_instagram"] = True, "raizconnect"
        p.salvar(LOGIN, d)
        marm = self._aquecido("seg_marm")
        doce = self._aquecido("seg_doce")
        d = p.carregar(LOGIN)
        p._lead(d, doce)["segmento"] = "confeitaria"
        p.salvar(LOGIN, d)
        for lid in (marm, doce):
            aid = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": DM_A if lid == marm else TEXTOS[0].format(n="Lu")}])["propostas"][0]["id"]
            p.decidir(LOGIN, aid, "aprovar")
        a, motivo = p.proxima(LOGIN, "raizconnect", repor=False)
        ok(a and a["lead_id"] == doce, f"9h30: a confeitaria recebe, a marmitaria espera ({motivo})")
        p.resultado(LOGIN, a["id"], True, "enviada")
        self.em(self.relogio + 600)
        a, motivo = p.proxima(LOGIN, "raizconnect", repor=False)
        ok(a is None and "14:00" in motivo, f"a da marmitaria espera as 14h: {motivo}")

    def t_segundo_bloqueio_para_ate_liberar(self):
        p = self.p
        self.em(self.hora(10))
        ok(not p.pausar_por_bloqueio(LOGIN, "ação bloqueada ao seguir"), "primeiro bloqueio: 48 h")
        self.em(self.relogio + 3 * 86400)
        ok(p.pausar_por_bloqueio(LOGIN, "ação bloqueada de novo"), "segundo em 30 dias")
        self.em(self.relogio + 30 * 86400)
        d = p.carregar(LOGIN)
        d["config"]["executar_em_teste"], d["config"]["conta_instagram"] = True, "raizconnect"
        p.salvar(LOGIN, d)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "pausado" in motivo, f"um mês depois, ainda parado: {motivo}")
        ok("até o Matheus liberar" in p.resumo_contexto(LOGIN), "o contexto diz que só ele libera")
        p.liberar_bloqueio(LOGIN)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok("pausado" not in motivo, f"liberado: {motivo}")

    def t_comentario_em_todo_aquecido(self):
        # 15/10 Matheus: "todos aquecidos devem receber comentários, inclusive dos outros dias" (was hot leads only)
        p = self.p
        self.em(self.hora(10))
        self._revisor(reprovar=())
        p.definir_auto(LOGIN, True)
        d = p.carregar(LOGIN)
        d["config"].update({"executar_em_teste": True, "conta_instagram": "raizconnect"})
        p.salvar(LOGIN, d)
        frio = self._lead("frio1", canais=["whatsapp"], sinais=[], cardapio=False, seguidores="25k")
        d = p.carregar(LOGIN)
        ok((p._lead(d, frio)["nota"] or 0) < p.NOTA_QUENTE, f"lead morno: {p._lead(d, frio)['nota']}")
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a and a["lead_id"] == frio, f"visita ao morno ({motivo})")
        ontem = dt.datetime.fromtimestamp(self.relogio - 86400, p._tz()).date().isoformat()
        r, m = p.comentar(LOGIN, a["id"], "Kit de 10 com duas proteínas resolve a semana de quem congela!", f"\"Kit\", {ontem}")
        ok(r, f"lead morno também recebe comentário: {m}")
        p.resultado(LOGIN, a["id"], True, "seguiu, curtiu e comentou")
        p.comentado(LOGIN, a["id"], True, "apareceu")
        # an earlier warm-up (10 days ago) with no comment: the round is told to comment it when there is nothing else
        velho = self._lead("velho1")
        d = p.carregar(LOGIN)
        d["acoes"].append({"id": "aqvelho", "tipo": "aquecer", "lead_id": velho, "estado": "executada", "texto": "",
                           "executada_em": self.relogio - 10 * 86400, "historico": []})
        for x in d["leads"]:
            if x["id"] == velho:
                x["etapa"] = "aquecido"
        d["config"]["fila_repor"] = []
        p.salvar(LOGIN, d)
        ok([x["acao_id"] for x in p.sem_comentario(LOGIN)] == ["aqvelho"], f"aquecido de 10 dias na lista: {p.sem_comentario(LOGIN)}")
        aviso = p.aviso_comentarios_pendentes(LOGIN, "nenhuma ação aprovada esperando")
        ok("aqvelho" in aviso and "comentar" in aviso and f"até {p.ATRASADOS_POR_RODADA}" in aviso,
           f"a rodada sem ação comenta até {p.ATRASADOS_POR_RODADA} atrasados: {aviso}")
        ok("pular_comentario" in aviso and "espaçamento" in aviso, "diz como pular e como esperar entre um e outro")
        ok(p.aviso_comentarios_pendentes(LOGIN, "espaçamento: próxima a partir de 10:30") == "", "na espera, não")
        self.em(self.hora(22))
        ok(p.aviso_comentarios_pendentes(LOGIN, "nenhuma ação aprovada esperando") == "", "fora do horário, não")
        self.em(self.hora(11))
        r, m = p.comentar(LOGIN, "aqvelho", "Esse kit de marmitas da semana ficou caprichado! Sai mais de frango ou de carne?",
                          f"\"Kit da semana\", {ontem}")
        ok(r, f"comentário atrasado de aquecido antigo aprovado: {m}")
        # a catch-up profile whose last post is old, or skipped by the round, leaves the list (no loop on it)
        velho2, velho3 = self._lead("velho2"), self._lead("velho3")
        d = p.carregar(LOGIN)
        for aid, lid in (("aqvelho2", velho2), ("aqvelho3", velho3)):
            d["acoes"].append({"id": aid, "tipo": "aquecer", "lead_id": lid, "estado": "executada", "texto": "",
                               "executada_em": self.relogio - 5 * 86400, "historico": []})
        p.salvar(LOGIN, d)
        self.em(self.relogio + 7 * 60)
        antigo = dt.datetime.fromtimestamp(self.relogio - 20 * 86400, p._tz()).date().isoformat()
        r, m = p.comentar(LOGIN, "aqvelho2", "Que capricho nesse bolo de aniversário de vocês!", f"\"Bolo\", {antigo}")
        ok(not r and "dias atrás" in m, f"post antigo: não comenta ({m})")
        ok(p.pular_comentario(LOGIN, "aqvelho3", "sem nada escrito"), "a rodada pula o perfil sem post bom")
        ids = [x["acao_id"] for x in p.sem_comentario(LOGIN)]
        ok("aqvelho2" not in ids and "aqvelho3" not in ids, f"os dois saem da lista de atrasados: {ids}")
        p.revisor = None

    def t_datas_de_pico(self):
        p = self.p
        eq(p._pascoa(2026), dt.date(2026, 4, 5), "Páscoa 2026")
        eq(p._pascoa(2027), dt.date(2027, 3, 28), "Páscoa 2027")
        eq(p.data_de_pico("confeitaria", dt.date(2027, 3, 20)), "Páscoa", "8 dias antes da Páscoa")
        eq(p.data_de_pico("doces", dt.date(2026, 5, 2)), "Dia das Mães", "Dia das Mães (10/5/2026)")
        eq(p.data_de_pico("confeitaria", dt.date(2026, 12, 3)), "dezembro (Natal)", "dezembro inteiro")
        eq(p.data_de_pico("marmitaria", dt.date(2026, 12, 3)), "", "marmitaria não para")
        eq(p.data_de_pico("confeitaria", dt.date(2026, 11, 3)), "", "novembro: nada")
        self.em(dt.datetime(2026, 12, 3, 10, tzinfo=p._tz()).timestamp())
        lid = self._lead("natal1", segmento="confeitaria")
        d = p.carregar(LOGIN)
        l = p._lead(d, lid)
        l["etapa"], l["atualizado"] = "aquecido", p.agora() - 3 * 86400
        p.salvar(LOGIN, d)
        ok(lid not in [x["id"] for x in p.devidos(LOGIN)["dm_abertura"]], "confeitaria em dezembro: a 1ª mensagem espera")

    def t_textos_de_hoje_no_contexto(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("txt1")
        self._executar(lid, "dm_abertura", DM_A)
        ok("## Textos de hoje" in p.resumo_contexto(LOGIN) and DM_A[:40] in p.resumo_contexto(LOGIN),
           "o contexto mostra o começo das aberturas do dia")

    def t_link_do_cadastro_e_links_marcados(self):
        """Matheus, 12/10: the signup link goes to who wants to test (once, only in a reply); the calculator link carries
        the first message's variant."""
        p = self.p
        self.em(self.hora(10))
        self._revisor(reprovar=())
        lid = self._aquecido("cad1")
        self._executar(lid, "dm_abertura", DM_A, "A")
        p.mudar_etapa(LOGIN, lid, "lead", "quero testar o sistema!", "direct")
        self.em(self.relogio + 400)
        r = p.propor(LOGIN, [{"lead_id": lid, "tipo": "resposta", "texto": "Fechado! É só criar a conta aqui, 15 dias grátis: " + p.LINK_CADASTRO}])
        ok(r["propostas"] or r.get("automaticas"), f"o cadastro vai na resposta: {r['recusadas']}")
        r = p.propor(LOGIN, [{"lead_id": self._aquecido("cad2"), "tipo": "dm_abertura", "texto": DM_A + " " + p.LINK_CADASTRO}])
        ok(r["recusadas"], "nunca na primeira mensagem")
        d = p.carregar(LOGIN)
        eq(p.marcar_links("Aqui: " + p.LINK_CALCULADORA, d, lid), "Aqui: " + p.LINK_CALCULADORA + "?o=ig-a", "marca a variante")
        eq(p.marcar_links("Aqui: " + p.LINK_CALCULADORA + "?o=ig-b", d, lid), "Aqui: " + p.LINK_CALCULADORA + "?o=ig-b", "não marca duas vezes")
        ok(p.CALCULADORA.search(p.LINK_CALCULADORA + "?o=ig-a"), "o link marcado continua sendo o da calculadora")
        p.revisor = None

    def t_aviso_na_hora_so_do_que_importa(self):
        p = self.p
        eq([p.avisar_agora(e, n) for e, n in (("respondeu", "oi"), ("respondeu", "pendente: pergunta: tem app?"),
                                               ("lead", "quero o link"), ("demo", "me liga"))],
           [False, True, True, True], "oi vai no resumo; lead, demo e pendência tocam na hora")

    def t_script_abre_conversa_pelo_texto(self):
        p = self.p
        ok("Mensagem|Message" in p.SCRIPT_ABRIR_CONVERSA and "[role=\"button\"]" in p.SCRIPT_ABRIR_CONVERSA,
           "acha o botão pelo texto, em qualquer elemento clicável (12/10: a referência sumia e não era <button>)")
        fonte = (RAIZ / "tools" / "prospeccao.py").read_text(encoding="utf-8")
        ok("p.SCRIPT_ABRIR_CONVERSA" in fonte, "a proxima entrega o script para toda ação no Direct")

    def t_marca_429_nao_e_perfil(self):
        p = self.p
        achados = json.dumps([{"handle": "doces_da_lu", "termo": "doces bh"}, {"handle": "__429__", "termo": "http 429"}])
        eq(p.novos_handles(LOGIN, achados), ["doces_da_lu"], "a marca de 429 da busca não vira perfil a avaliar")

    def t_espera_com_comando_que_funciona(self):
        # 28/10 10:14:09, rodada do Hermes: "ESPERE ... a partir de 10:15" mandava o laço do A0 (3 min) pelo
        # "code_execution_tool"; o agente improvisou `sleep 70` sem timeout e o terminal do Hermes cortou em 60 s
        p = self.p
        self.em(self.hora(10) + 14 * 60 + 9)
        aviso = p.aviso_sem_acao("espaçamento: próxima a partir de 10:15")
        ok(aviso.startswith("ESPERE") and "`terminal`" in aviso and "code_execution_tool" not in aviso
           and '"command": "sleep 51"' in aviso and '"timeout": 81' in aviso, f"o comando certo, com o timeout: {aviso}")
        self.em(self.hora(10))
        aviso = p.aviso_sem_acao("espaçamento: próxima a partir de 10:30")
        ok('"command": "sleep 570"' in aviso and '"timeout": 600' in aviso and "de novo" in aviso,
           f"espera longa: timeout no máximo do terminal (600 s) e repetir: {aviso}")
        for minutos in range(1, 31):  # nenhuma espera passa do teto do terminal do Hermes
            t = int(re.search(r'"timeout": (\d+)', p.aviso_sem_acao(f"espaçamento: próxima a partir de 10:{minutos:02d}")).group(1))
            ok(t <= 600, f"timeout {t} > 600 para 10:{minutos:02d}")
        self.em(self.hora(10) + 31 * 60)
        ok(p.aviso_sem_acao("espaçamento: próxima a partir de 10:30") == "ESPERE: espaçamento: próxima a partir de 10:30. "
           "Esse horário já passou: chame `proxima` agora.", "horário já passou")
        aviso = p.aviso_sem_acao("espaçamento: aguarde")
        ok(aviso.startswith("ESPERE") and "`terminal`" in aviso and "timeout" in aviso, f"sem horário: {aviso}")

    def t_folga_e_noite(self):
        """Replies until 22h; after 20h and on the rest day, only replies."""
        p = self.p
        self.em(self.hora(10))
        q, r_ = self._lead("noite1"), self._aquecido("noite2")
        self._executar(r_, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, r_, "respondeu", "Oi! A gente calcula pelo concorrente", "direct")
        aq = p.propor(LOGIN, [{"lead_id": q, "tipo": "aquecer", "texto": ""}])["propostas"][0]["id"]
        p.decidir(LOGIN, aq, "aprovar")
        resp = p.propor(LOGIN, [{"lead_id": r_, "tipo": "resposta",
                                 "texto": "Faz sentido, muita gente começa assim. Fizemos uma calculadora grátis: " + p.LINK_CALCULADORA}])
        rid = resp["propostas"][0]["id"]
        p.decidir(LOGIN, rid, "aprovar")
        self.em(self.hora(21))
        a, _ = p.proxima(LOGIN, "raizconnect")
        ok(a and a["id"] == rid, "21h: a resposta sai")
        p.resultado(LOGIN, rid, True, "enviada")
        self.em(self.relogio + 400)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "só respostas" in motivo, f"21h: seguir e curtir não: {motivo}")
        self.em(self.hora(22) + 60)
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "fora do horário" in motivo, "depois das 22h, nada")
        amanha = dt.datetime.fromtimestamp(self.hora(10, dias=1), p._tz())
        p.FOLGA = amanha.weekday()
        self.em(self.hora(10, dias=1))
        a, motivo = p.proxima(LOGIN, "raizconnect")
        ok(a is None and "folga" in motivo, f"dia de folga: só respostas: {motivo}")

    def t_rampa_das_primeiras_mensagens(self):
        p = self.p
        d = p.carregar(LOGIN)
        d["config"]["inicio"] = p.agora() - 3 * 86400
        eq(p.limites(d)["dm_abertura"], 5, "semana 1: piloto")
        for semana, esperado in ((1, 8), (2, 10), (3, 12), (9, 12)):
            d["config"]["inicio"] = p.agora() - semana * 7 * 86400 - 3600
            eq(p.limites(d)["dm_abertura"], esperado, f"semana {semana + 1}")
        d["config"]["inicio"] = p.agora() - 2 * 7 * 86400 - 3600
        d["bloqueios"] = [{"em": p.agora() - 2 * 86400}]
        lim = p.limites(d)
        eq((lim["dm_abertura"], lim["aquecer"], lim["resposta"]), (5, 10, 15),
           "bloqueio nos últimos 7 dias: metade de tudo, menos as respostas a quem escreveu")
        d["bloqueios"] = [{"em": p.agora() - 8 * 86400}]
        eq(p.limites(d)["dm_abertura"], 10, "uma semana depois do bloqueio, o ritmo volta")

    def t_descarte_na_visita_volta_em_60_dias(self):
        p = self.p
        self.em(self.hora(10))
        parado, outro, nao = self._lead("vis1"), self._lead("vis2"), self._aquecido("vis3")
        pequeno, rede = self._lead("vis4"), self._lead("vis5")
        p.mudar_etapa(LOGIN, parado, "descartado", "parado há 45 dias")
        p.mudar_etapa(LOGIN, outro, "descartado", "perfil de outro negócio")
        p.mudar_etapa(LOGIN, pequeno, "descartado", "280 seguidores")
        p.mudar_etapa(LOGIN, rede, "descartado", "é rede/franquia")
        self._executar(nao, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, nao, "descartado", "Não tenho interesse")
        self.em(self.relogio + (p.REAVALIAR_DIAS + 1) * 86400)
        p.fechar_vencidos(LOGIN)
        d = p.carregar(LOGIN)
        eq([p._lead(d, x)["etapa"] for x in (parado, outro, nao, pequeno, rede)],
           ["novo", "descartado", "descartado", "novo", "descartado"],
           "só o parado ou pequeno volta; outro negócio, rede e quem disse não, nunca")
        ok(p._lead(d, parado).get("conferir_atividade"), "volta para ser conferido na visita")
        ok(parado in {l["id"] for l in p.devidos(LOGIN)["aquecer"]}, "e entra de novo no estoque")

    def t_caixa_lida_pela_lista_da_pagina(self):
        """13/10: the inbox list is not in the page text; a round saw "Primary vazio" with six conversations on screen,
        one of them an answer, and stopped asking Matheus. The script reads the list; the helper matches each row."""
        p = self.p
        self.em(self.hora(10))
        ids = {}
        textos = {
            "ginis.industria": "Oi, pessoal da Gini's! Vi que vocês fazem salgados congelados para atacado e varejo. Quanto sobra em cada cento depois da massa, do óleo e da embalagem? Se quiser, eu faço essa conta de graça.\nMatheus, da Raiz Connect",
            "habitusmarmitas": "Oi, Habitus! Vi o kit de marmitas fit da semana com acompanhamento de nutricionista. Vocês sabem o custo real de cada uma com a entrega? Posso calcular isso com vocês, sem custo.\nMatheus, da Raiz Connect",
            "soul.cozinha": "Olá, Soul Cozinha! O cardápio personalizado chamou atenção. Fica difícil precificar prato sob medida? Tenho uma calculadora que ajuda nisso e posso mostrar.\nMatheus, da Raiz Connect",
            "leal.salg": "Oi, Leal Salgados! Gostei das opções diferentes no freezer para cada cliente. Já pararam para ver qual sabor dá mais lucro? Faço essa conta com vocês de graça.\nMatheus, da Raiz Connect",
            "sumida": "Oi, Sumida! Vi a lasanha congelada no último post. O preço cobre a embalagem e a taxa do aplicativo? Se quiser, a gente faz a conta junto.\nMatheus, da Raiz Connect"}
        for h, nome in (("ginis.industria", "Gini's Salgateria e Doceria"), ("habitusmarmitas", "Habitus | Marmitas Congeladas"),
                        ("soul.cozinha", "Soul Cozinha"), ("leal.salg", "Leal Salgados"), ("sumida", "Sumida Marmitas")):
            texto = textos[h]
            ids[h] = self._aquecido(h)
            d = p.carregar(LOGIN); p._lead(d, ids[h])["nome"] = nome; p.salvar(LOGIN, d)
            self._executar(ids[h], "dm_abertura", texto)
            self.em(self.relogio + 400)
        self.em(self.relogio + 3600)
        caixa = {"principal": {"erro": "", "linhas": [
            {"nome": "GINIS", "previa": "You: " + textos["ginis.industria"].replace("\n", " "), "quando": "2h", "nao_lida": False},
            {"nome": "Habitus | Marmitas Congeladas Fit Salvador", "quando": "1h", "nao_lida": True,
             "previa": "Olá, Tudo bem? É um prazer te receber aqui na Habitus! 🤩 Fico super feliz que você tenha nos encontrado"},
            {"nome": "Soul Cozinha | Marmitas Congeladas", "previa": "Quanto custa o sistema?", "quando": "5m", "nao_lida": True},
            {"nome": "Leal Salgados", "previa": "Reacted ❤️ to your message", "quando": "10m", "nao_lida": False},
            {"nome": "Fulano Desconhecido", "previa": "oi, vi o post de vocês", "quando": "3h", "nao_lida": True},
            {"nome": "Conversa Antiga", "previa": "valeu!", "quando": "3w", "nao_lida": False}]},
                 "geral": {"erro": "", "linhas": []}, "pedidos": {"erro": "", "linhas": []}}
        out = p.processar_direct(LOGIN, json.dumps(caixa))
        eq([n["handle"] for n in out["novas"]], ["soul.cozinha"], f"só quem escreveu de verdade é resposta: {out}")
        eq(p._lead(p.carregar(LOGIN), ids["soul.cozinha"])["etapa"], "respondeu", "virou respondeu")
        eq(p._lead(p.carregar(LOGIN), ids["habitusmarmitas"])["etapa"], "abordado", "boas-vindas automática não é resposta")
        eq(sorted(a["nome_na_caixa"] for a in out["abrir"]), ["Fulano Desconhecido", "Leal Salgados"],
           f"reação de lead e quem não está no registro (recente) são abertos; conversa de 3 semanas, não: {out['abrir']}")
        eq([x["handle"] for x in out["nao_achadas"]], ["sumida"], "lead em conversa que não está na lista: abrir pelo perfil")
        ok(out["varredura"] and p.carregar(LOGIN)["varredura_em"] == self.relogio, "a lista lida registra a varredura")
        ok("VARREDURA COMPLETA" not in p.resumo_contexto(LOGIN), "e o contexto não pede outra")
        eq(p.carregar(LOGIN)["nomes_direct"].get("ginis"), ids["ginis.industria"],
           "\"GINIS\" reconhecido pela nossa mensagem e guardado para quando ela responder")
        caixa["principal"]["linhas"][0]["previa"] = "Oi! Como funciona?"
        out2 = p.processar_direct(LOGIN, json.dumps(caixa))
        eq([n["handle"] for n in out2["novas"]], ["ginis.industria"], f"a resposta da GINIS cai no lead certo: {out2}")
        eq(out2["abrir"], [], "o que já mandou abrir não volta")
        sem_lista = {"principal": {"erro": "lista de conversas não apareceu", "linhas": []}, "geral": {"linhas": []}, "pedidos": {"linhas": []}}
        self.em(self.relogio + p.VARREDURA_H * 3600 + 60)
        out3 = p.processar_direct(LOGIN, json.dumps(sem_lista))
        ok(out3["erros"] and not out3["varredura"] and "VARREDURA COMPLETA" in p.resumo_contexto(LOGIN),
           "sem a lista, a varredura não conta")

    def t_falha_vai_ao_operador_nao_ao_matheus(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("falha1")
        self._executar(lid, "dm_abertura", DM_A)
        p.registrar_falha(LOGIN, "conversa da @x não abriu pela busca")
        linhas = (p.PASTA / f"{p._login(LOGIN)}_falhas.jsonl").read_text().splitlines()
        ok(json.loads(linhas[-1])["texto"] == "conversa da @x não abriu pela busca", "vai para o registro do operador")
        ctx = p.resumo_contexto(LOGIN)
        ok("PRECISA DE VOCÊ só para o que só o Matheus resolve" in ctx and "Nunca desfaça um seguir" in ctx,
           "o contexto de toda rodada diz quando chamar o Matheus")

    def t_robo_no_direct_nao_e_resposta(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("robo1")
        self._executar(lid, "dm_abertura", DM_A)
        caixa = {"principal": {"threads": [{"usuarios": ["robo1"], "itens": [
            {"de_mim": False, "tipo": "text", "texto": "Olá! Recebemos sua mensagem e em breve retornaremos 😊", "ts": 1}]}]},
                 "pedidos": {"threads": []}}
        out = p.processar_direct(LOGIN, json.dumps(caixa))
        eq(out["novas"], [], "resposta automática não é resposta")
        eq(p._lead(p.carregar(LOGIN), lid)["etapa"], "abordado", "continua abordado")

    def t_agora_nao_sem_seguimento(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("agora1")
        self._executar(lid, "dm_abertura", DM_A)
        p.mudar_etapa(LOGIN, lid, "respondeu", "Agora não dá, tô sem tempo essa semana", "direct")
        self.em(self.relogio + 400)
        self._executar(lid, "resposta", "Tranquilo! Deixo o link e você abre quando der: " + p.LINK_CALCULADORA)
        self.em(self.relogio + 3 * 86400)
        eq(p.devidos(LOGIN)["seguimento"], [], "\"agora não\" não recebe seguimento logo")
        self.em(self.relogio + p.RETORNO_AGORA_NAO * 86400)
        d = p.carregar(LOGIN)
        eq(p.motivo_seguimento(d, p._lead(d, lid)), "agora_nao", "30 dias depois: um retorno")
        ok("30 dias depois do «agora não»" in p.resumo_contexto(LOGIN), "o contexto diz por que o seguimento é devido")
        self._executar(lid, "seguimento", "Oi de novo! Passando só pra saber se a correria deu uma trégua e se a calculadora ajudou.")
        eq(p.devidos(LOGIN)["seguimento"], [], "uma vez só")

    def t_variante_dita_pela_ferramenta(self):
        p = self.p
        self.em(self.hora(10))
        lid = self._aquecido("var9")
        self.em(self.relogio + 2 * 86400 + 60)
        d = p.carregar(LOGIN)
        v = p.variante_sugerida(d, p._lead(d, lid))
        ok(f"ESCREVA A VARIANTE {v}" in p.resumo_contexto(LOGIN), "o contexto diz qual variante escrever")
        a = p.propor(LOGIN, [{"lead_id": lid, "tipo": "dm_abertura", "texto": DM_A}])["propostas"][0]
        eq(a["variante"], v, "sem variante na proposta, vale a dita pela ferramenta")
        variantes = {p.variante_sugerida(d, {"id": f"x{i}"}) for i in range(20)}
        eq(variantes, {"A", "B"}, "metade e metade")

    def t_interagiu_recebe_no_dia_seguinte(self):
        p = self.p
        self.em(self.hora(10))
        a, b = self._lead("dia1"), self._lead("dia2")
        self._executar(a, "aquecer", "")
        self.em(self.relogio + 400)
        self._executar(b, "aquecer", "")
        p.interacao_comentario(LOGIN, a, "Obrigada! Montamos no mesmo dia")
        self.em(self.hora(10, dias=1))
        eq([l["handle"] for l in p.devidos(LOGIN)["dm_abertura"]], ["dia1"], "quem interagiu: no dia seguinte; o outro, em 2 dias")

    def t_direct_em_ingles(self):
        """30/11, Luffy: "a tela do Instagram agora aparece em inglês, com a aba 'Request (1)' no lugar de 'Solicitações'.
        A ferramenta procura pelo nome em português e falha." As três abas, nas duas línguas, com ou sem contador."""
        import re as _re
        rx = {nome: _re.compile(m.replace("\\\\", "\\")) for nome, m in
              zip(("geral", "pedidos", "principal"), _re.findall(r"aba\(/(\^.*?\$)/\)", self.p.SCRIPT_DIRECT))}
        ok(set(rx) == {"geral", "pedidos", "principal"}, f"as três abas no script: {rx}")
        for texto in ("Request (1)", "Requests", "Requests (12)", "Solicitações", "Solicitações (3)", "Solicitacoes"):
            ok(rx["pedidos"].match(texto), f"aba de pedidos: {texto!r}")
        for texto in ("General", "Geral", "General (2)"):
            ok(rx["geral"].match(texto), f"aba geral: {texto!r}")
        for texto in ("Primary", "Principal", "Primary (5)"):
            ok(rx["principal"].match(texto), f"aba principal: {texto!r}")
        ok(not rx["pedidos"].match("Request a feature") and not rx["geral"].match("Generalidades"), "nada além das abas")
        # 01/12: logo depois de abrir a caixa a lista vinha vazia; o script espera as conversas aparecerem
        ok("i < 25 && !comConversa(lista)" in self.p.SCRIPT_DIRECT and "lista = document.querySelector('[aria-label=\"Thread list\"]') || lista" in self.p.SCRIPT_DIRECT,
           "o script espera as conversas da lista (procurando a lista de novo: ela é trocada ao carregar)")

    def t_painel(self):
        """/painel (12/10 review §7 item 11): funnel by who reached each stage, stock, the week and today."""
        p = self.p
        eq(p.painel(LOGIN), "", "sem leads, nada no painel")
        self.em(self.hora(10))
        um, dois = self._aquecido("painel1"), self._aquecido("painel2")
        self._lead("painel3")
        self._executar(um, "dm_abertura", TEXTOS[0].format(n="Pessoa 0"), "A")
        self.em(self.relogio + 200)
        self._executar(dois, "dm_abertura", TEXTOS[1].format(n="Pessoa 1"), "B")
        p.mudar_etapa(LOGIN, dois, "lead", "")
        p.assumir_lead(LOGIN, dois)
        t = p.painel(LOGIN)
        ok("2 aquecidos → 2 abordados → 1 responderam → 1 leads → 0 demos → 0 clientes" in t, f"funil: {t}")
        ok("Estoque: 1/" in t, f"estoque: {t}")
        ok("Semana: 2 abordados, 1 responderam (50%)" in t, f"semana: {t}")
        ok("Hoje: 2 primeiras mensagens" in t, f"hoje: {t}")
        ok("@painel2" in t and "@painel1" not in t.split("Com você")[-1], f"só quem está com ele: {t}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--json"]
    r = asyncio.run(Suite().rodar(args[0] if args else ""))
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, default=str))
    else:
        for x in r["resultados"]:
            print("ok   " if x["ok"] else "FALHA", x["teste"], x.get("erro", ""), *(x.get("onde") or []) if not x["ok"] else "")
        print("TESTES", r["passou"], r["total"])
