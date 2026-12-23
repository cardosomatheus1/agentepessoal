"""Tests of conteudo (daily posts on @raiz.connect) that need no running agent and never touch Meta: a fake API stands
in for the Graph API. Run with implantar.py or: python3 infra/vm/plugins/conteudo/tests/suite.py"""

import datetime as dt
import json
import importlib.util
import os
import re
import tempfile
import traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


class Falha(AssertionError):
    pass


def ok(cond, msg):
    if not cond:
        raise Falha(msg)


def _modulo():
    os.environ["CONTEUDO_PASTA"] = tempfile.mkdtemp(prefix="conteudo_teste_")
    spec = importlib.util.spec_from_file_location("conteudo_teste", RAIZ / "helpers" / "conteudo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.especialistas = lambda: None  # the real Crítico calls a model; tests that want one pass a fake

    def sem_whisper(caminho):
        raise RuntimeError("sem whisper no teste")
    m._TRANSCREVER = sem_whisper  # the real one loads a model; tests that want one pass a fake
    return m


POV = {"legenda_antes": "POV: eu tentando descobrir quanto custa a minha pizza de calabresa",
       "antes": {"titulo": "Custo pizza calabresa", "linhas": ["massa ... uns 2 reais?", "mussarela 300g x ??", "= R$ ??????"]},
       "legenda_depois": "a Raiz já sabe",
       "depois": {"rotulo": "Ficha técnica", "titulo": "Pizza de calabresa",
                  "linhas": [["Massa (1 disco)", "R$ 1,90"], ["Mussarela 300 g", "R$ 8,10"]],
                  "cartoes": [["Custo", "R$ 18,06"], ["Preço", "R$ 54,90"]],
                  "destaque": {"rotulo": "Sobra", "valor": "R$ 36,84", "nota": "67% de cada pizza"}},
       "meme": {"busca": "nazare confusa"}}


POV_ZAP = dict(POV, cena="whatsapp", legenda_antes="POV: o fornecedor mandando mensagem na sexta à noite",
               antes={"contato": "Fornecedor Queijos", "mensagens": [["ele", "Boa noite! A mussarela subiu de novo"],
                                                                      ["ele", "Agora é 42 o quilo"], ["eu", "de novo???"]]},
               legenda_depois="a Raiz já refez a conta", meme={"busca": "seu madruga"})
POV_NINGUEM = dict(POV, cena="ninguem", legenda_antes="", legenda_depois="a Raiz:",
                   antes={"topo": "Ninguém:", "linha": "Dono de pizzaria às 23h no domingo:"}, meme={"busca": "faustao errou"})


def _meme_real():
    spec = importlib.util.spec_from_file_location("meme_teste", RAIZ / "helpers" / "meme.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _story():
    spec = importlib.util.spec_from_file_location("story_teste_meme", RAIZ / "helpers" / "story.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def c_semana_texto() -> str:
    return (RAIZ / "helpers" / "semana.py").read_text(encoding="utf-8")


def _ts(c, data: str, hora: str) -> float:
    return dt.datetime.fromisoformat(f"{data}T{hora}:00").replace(tzinfo=c._tz()).timestamp()


class ApiFalsa:
    def __init__(self, falhar_em: str = "", status: str = "FINISHED"):
        self.ig, self.chamadas, self.falhar_em, self.status, self.n = "IG1", [], falhar_em, status, 0

    def url(self, chave):
        return f"https://s3/{chave}?assinado"

    def post(self, caminho, params):
        self.chamadas.append(("POST", caminho, dict(params)))
        if self.falhar_em and self.falhar_em in caminho:
            if self.falhar_em == "media_publish":
                raise TimeoutError("caiu a conexão")
            return {"error": {"message": "permissão negada"}}
        self.n += 1
        return {"id": f"C{self.n}"}

    def get(self, caminho, params):
        self.chamadas.append(("GET", caminho, dict(params)))
        if params.get("fields") == "status_code":
            return {"status_code": self.status}
        return {"permalink": f"https://instagram.com/p/{caminho}"}


FICHA = {"brief": "post de teste: o que é e o que diz", "fonte": "teste (arquivos no S3)"}
ITEM = {"id": "seg-pov", "ficha": FICHA, "data": "2026-10-14", "hora": "11:45", "tipo": "REELS", "arquivos": ["conteudo/semana1/pov.mp4"],
        "legenda": "POV: você vende salgado e chega mensagem às 23h. Marca quem já passou por isso."}
CARR = {"id": "ter-frases", "ficha": FICHA, "data": "2026-10-15", "hora": "11:45", "tipo": "CARROSSEL",
        "arquivos": [f"conteudo/semana1/frases/{i}.jpg" for i in range(1, 10)], "legenda": "Qual você mais ouve? Comenta o número."}

FOTO = {"id": "s3-foto", "ficha": FICHA, "data": "2026-10-17", "hora": "11:45", "tipo": "IMAGE", "arquivos": ["conteudo/semana3/ifood/foto.jpg"],
        "legenda": "Pedidos do iFood na Raiz Connect. Mais clareza para acompanhar os pedidos."}


class Suite:
    def __init__(self):
        self.resultados = []

    def t_critico_ve_o_video_quadros_e_narracao(self):
        # 21/10 (Matheus: "pode fazer o do Crítico ver o vídeo"): a Reel goes to the Crítico with frames and narration
        import shutil
        import subprocess
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            return  # the VM and CI have ffmpeg; a machine without it cannot make the test video
        c = _modulo()
        origem = Path(tempfile.mkdtemp()) / "v.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=4:size=320x568:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(origem)], check=True)
        baixados, ouvidos = [], []
        c._OUVIR = lambda caminho: ouvidos.append(caminho) or "[0.6s] Pediu pelo iFood?\n[3.0s] Experimente grátis."
        reel = dict(ITEM, id="reel-critico")
        m = c.material_do_video(reel, [], baixar=lambda chave, destino: baixados.append(chave) or shutil.copy(origem, destino))
        ok(baixados == ["conteudo/semana1/pov.mp4"], "baixa o vídeo do S3 uma vez")
        ok(len(m["imagens"]) == 6 and all(Path(i).exists() for i in m["imagens"]), f"6 quadros: {m['imagens']}")
        ok("instante de transição" in m["quadros"], "o Crítico sabe que a troca de cena tem folga (22/10)")
        ok(m["quadros"].startswith("ordem das imagens: 1 = segundo 0.2") and "6 = segundo 3.4" in m["quadros"],
           f"a ordem e o segundo de cada quadro (o último perto do fim, onde fica a chamada): {m['quadros']}")
        ok(m["narracao"].startswith("(tempos aproximados") and "[0.6s] Pediu pelo iFood?" in m["narracao"]
           and ouvidos[0].endswith("narracao.mp3"), "sem o whisper, o Gemini transcreve e o Crítico sabe que o tempo é aproximado")
        m2 = c.material_do_video(reel, ["/capa.jpg"], baixar=lambda *a: 1 / 0)
        ok(m2["imagens"][0] == "/capa.jpg" and m2["quadros"].startswith("ordem das imagens: 1 = capa"),
           "a capa vem primeiro; o vídeo já baixado não baixa de novo")
        c._OUVIR = lambda caminho: 1 / 0
        (c.PASTA / "cache" / "reel-critico" / "narracao.mp3").unlink()
        ok(c.material_do_video(reel, [])["narracao"].startswith("(narração não transcrita"),
           "transcrição que falha vira aviso, não erro")
        com_roteiro = c.material_do_video(dict(reel, roteiro="Pediu pelo iFood? Chegou no Raiz Connect!"), [])
        ok(com_roteiro["narracao"] == "Pediu pelo iFood? Chegou no Raiz Connect!", "roteiro do post vale sem transcrever")
        # 11/11: with the falas measured on the audio, each frame is taken at the end of a fala (the scene has shown
        # everything the voice said), not at fixed fractions that fall in the middle of an animation
        ok(c.fim_das_falas("tempos medidos no áudio do vídeo:\n[0.0s a 1.5s] Oi\n[1.5s a 3.0s] Tchau\n[3.0s a 3.9s] Fim", 4.0)
           == [(1.2, "Oi"), (2.8, "Tchau")], "o fim de cada fala, menos a que acaba no fim do vídeo")
        ok(c.fim_das_falas("(tempos aproximados...)\n[0.6s] Oi", 4.0) == [], "sem tempos medidos, os quadros de sempre")
        ok(len(c.fim_das_falas("tempos medidos:\n" + "\n".join(f"[{k}.0s a {k}.9s] fala {k}" for k in range(20)), 60.0)) == c.MAX_QUADROS,
           "no máximo 8 quadros, espalhados")
        c._TRANSCREVER = lambda caminho: "[0.0s a 1.0s] Pediu pelo iFood?\n[1.0s a 2.0s] Chegou.\n[2.0s a 3.0s] Experimente grátis."
        (c.PASTA / "cache" / "reel-critico" / "narracao.mp3").unlink(missing_ok=True)
        import shutil as sh2
        sh2.rmtree(c.PASTA / "cache" / "reel-critico" / "quadros", ignore_errors=True)
        m3 = c.material_do_video(reel, [])
        ok(len(m3["imagens"]) == 4 and "1 = segundo 0.8 (fim da fala «Pediu pelo iFood?»)" in m3["quadros"]
           and "4 = segundo 3.4 (o fim do vídeo)" in m3["quadros"], f"um quadro no fim de cada fala e o do fim: {m3['quadros']}")
        # 04/12, real: o Reel de 07/12 (música, sem voz) foi ao Crítico com 2 quadros porque a transcrição ouviu uma
        # "fala" na música, e ele reprovou por "material insuficiente": com menos de 3 falas, os quadros de sempre
        c._TRANSCREVER = lambda caminho: "[0.0s a 1.5s] lá lá lá"
        (c.PASTA / "cache" / "reel-critico" / "narracao.mp3").unlink(missing_ok=True)
        sh2.rmtree(c.PASTA / "cache" / "reel-critico" / "quadros", ignore_errors=True)
        m4 = c.material_do_video(reel, [])
        ok(len(m4["imagens"]) == 6 and "(fim da fala" not in m4["quadros"], f"vídeo só com música: o vídeo inteiro: {m4['quadros']}")
        c._TRANSCREVER = lambda caminho: 1 / 0
        tipo, mat = c.material_do_post(dict(ITEM, id="reel-sem-arquivo"))
        ok("video" in mat and "não pôde ser aberto" in mat["video"], "vídeo que não baixa: o Crítico é avisado")

    def t_legenda_sem_emoji(self):
        c = _modulo()
        ok(c.validar_legenda("Marca quem já passou por isso.") == "", "texto puro passa")
        for ruim in ("Marca quem já passou 😅", "Comenta 👇", "Feito com carinho ❤️", "ok ✨"):
            ok("emoji" in c.validar_legenda(ruim), f"emoji recusado: {ruim!r}")
        ok("caracteres" in c.validar_legenda("a" * 2201), "limite de tamanho")
        ok("hashtags" in c.validar_legenda(" ".join(f"#t{i}" for i in range(31))), "limite de hashtags")
        ok(c.validar_legenda("Preço: R$ 9,50 (100%) e ação.") == "", "acentos, R$ e % não são emoji")

    def t_story_do_kit_regras_e_desenho(self):
        spec = importlib.util.spec_from_file_location("story_teste", RAIZ / "helpers" / "story.py")
        st = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(st)
        ok(st.validar({"layout": "dica", "manchete": "Confere o insumo que mais subiu."}) == "", "dica simples passa")
        ok("layout" in st.validar({"layout": "carrossel", "manchete": "x"}), "layout desconhecido")
        ok("emoji" in st.validar({"layout": "dica", "manchete": "Confere 😅"}), "sem emoji")
        ok("travessão" in st.validar({"layout": "dica", "manchete": "Confere — agora"}), "sem travessão")
        ok("valores de exemplo" in st.validar({"layout": "dica", "manchete": "Bolo a R$ 80"}), "R$ só com valores de exemplo")
        ok("tela real" in st.validar({"layout": "bastidor", "manchete": "Bastidor"}), "bastidor pede tela real")
        ok("não encontrado" in st.validar({"layout": "post-novo", "manchete": "x", "imagem": "/nao/existe.jpg"}), "imagem existe")
        ok("desconhecidos" in st.validar({"layout": "dica", "manchete": "x", "script": "alert(1)"}), "campo estranho fora")
        ok("emoji" in st.validar({"layout": "oferta", "preco": "R$ 197 😅"}), "o preço também passa pelas regras")
        ok(st.validar({"layout": "oferta"}) == "", "oferta sem preço (os detalhes ficam no link da bio)")
        ok("você não paga" not in (RAIZ / "story" / "story.html").read_text(encoding="utf-8"),
           "garantia do story padrão com as palavras aprovadas: a gente não cobra (decisão #22)")
        ok((RAIZ / "story" / "telas" / "curva-abc-custos.jpg").exists(), "há tela real para o bastidor")
        # 22/10, Matheus: "usaria tema escuro e n usaria esse formato de tela ... pq menu some": tela escura e inteira
        from PIL import Image, ImageStat
        for tela in sorted((RAIZ / "story" / "telas").glob("*.jpg")):
            with Image.open(tela) as im:
                # 02/12: a roteirização é um mapa de rua (claro por natureza); o sistema em volta dele, menu e painel, é escuro
                limite = 95 if "roteirizacao" in tela.name else 70
                ok(ImageStat.Stat(im.convert("L")).mean[0] < limite, f"{tela.name}: tela no tema escuro")
                ok(abs(im.size[0] / im.size[1] - 1.6) < 0.01, f"{tela.name}: tela inteira (16:10, com o menu)")
        mau = {"layout": "dica", "manchete": "</script><script>fetch('file:///etc/passwd')</script>"}
        pagina = st.injetar((RAIZ / "story" / "story.html").read_text(encoding="utf-8"), mau)
        ok(pagina.count("</script>") == (RAIZ / "story" / "story.html").read_text(encoding="utf-8").count("</script>") + 1
           and "\\u003c/script\\u003e" in pagina, "texto com </script> não fecha a tag")
        if not st._chrome():
            return  # without a browser the drawing is checked on the VM
        import importlib.util as iu
        from PIL import Image
        ok(iu.find_spec("playwright") or iu.find_spec("patchright"), "há playwright ou patchright para desenhar")
        saida = Path(tempfile.mkdtemp()) / "dica.jpg"
        st.renderizar({"layout": "bastidor", "manchete": "Pra onde vai o seu dinheiro?", "destaque": "seu dinheiro",
                       "tela": str(RAIZ / "story" / "telas" / "curva-abc-custos.jpg"),
                       "pergunta": "Responde aqui no direct: <b>qual</b> é o maior custo?"}, str(saida))
        with Image.open(saida) as im:
            ok(im.size == (1080, 1920) and im.format == "JPEG", f"story 1080x1920 em JPEG: {im.size} {im.format}")

    def t_story_que_trava_no_navegador_nao_segura_a_semana(self):
        # 12/11: a checklist story hung inside the browser for more than ten minutes and held the week's production
        import sys
        import time
        st = _story()
        saida = Path(tempfile.mkdtemp()) / "s.jpg"
        campos = {"layout": "dica", "manchete": "Pese a porção de queijo por uma semana.", "texto": "A balança mostra."}
        st.DESENHO_MAX, st._DESENHO_CMD = 1, [sys.executable, "-c", "import time; time.sleep(30)"]
        t0 = time.time()
        try:
            st.renderizar(campos, str(saida))
            ok(False, "o desenho travado devia falhar")
        except RuntimeError as exc:
            ok("travou" in str(exc) and "duas vezes" in str(exc), str(exc))
        ok(time.time() - t0 < 10, f"desiste em 2 x DESENHO_MAX, não espera o travado: {time.time() - t0:.1f}s")
        st._DESENHO_CMD = [sys.executable, "-c", "import os, sys; open(sys.argv[2], 'w').write(os.environ['TMPDIR'])"]
        import os
        os.environ["TMPDIR"], antes = "/opt/data/cache/scratch", os.environ.get("TMPDIR")
        try:
            ok(st.renderizar(campos, str(saida)) == str(saida), "o processo que desenha devolve o arquivo")
        finally:
            os.environ.pop("TMPDIR") if antes is None else os.environ.__setitem__("TMPDIR", antes)
        # 12/11: Chromium hung or crashed on the Hermes's scratch TMPDIR; it draws with TMPDIR on /tmp
        ok(saida.read_text() == "/tmp", f"o navegador desenha com TMPDIR em /tmp: {saida.read_text()}")
        meme = (RAIZ / "helpers" / "meme.py").read_text(encoding="utf-8")
        ok('"TMPDIR": "/tmp"' in meme, "o POV também desenha com TMPDIR em /tmp")
        st._DESENHO_CMD = [sys.executable, "-c", "raise SystemExit('ValueError: foto sumiu')"]
        saida.unlink()
        try:
            st.renderizar(campos, str(saida))
            ok(False, "o desenho que falha devia falhar")
        except RuntimeError as exc:
            ok("foto sumiu" in str(exc), str(exc))

    def t_story_um_por_dia_ao_lado_do_post(self):
        # 22/10, Matheus: "story sim todo dia": o story tem a vaga dele, ao lado do post do feed
        c = _modulo()
        story = {"id": "qui-story", "ficha": FICHA, "data": "2026-10-14", "hora": "09:00", "tipo": "STORY",
                 "arquivos": ["conteudo/stories/bastidor.jpg"], "legenda": "bastidor: a tela do estoque"}
        agora = _ts(c, "2026-10-13", "10:00")
        r = c.agendar([ITEM, story], agora)
        ok(r["ok"], f"post e story no mesmo dia: {r}")
        r = c.agendar([dict(story, id="outro-story")], agora)
        ok(not r["ok"] and "story" in r["erro"] and "um por dia" in r["erro"], "dois stories no mesmo dia, não")
        ok(not c.agendar([dict(story, id="s2", data="2026-10-15", arquivos=["conteudo/a.jpg", "conteudo/b.jpg"])], agora)["ok"],
           "story é um arquivo só")
        ok(c.agendar([dict(story, id="s3", data="2026-10-16", legenda="")], agora)["ok"], "story não precisa de legenda")
        eq = lambda a, b, m: ok(a == b, f"{m}: veio {a!r}")
        eq(c.devido(_ts(c, "2026-10-14", "09:05"))["id"], "qui-story", "às 9h sai o story")
        api = ApiFalsa()
        r = c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "09:05"))
        eq(r["estado"], "publicada", "story publicado")
        criar = [x for x in api.chamadas if x[0] == "POST" and x[1] == "IG1/media"][0][2]
        eq((criar.get("media_type"), criar.get("image_url"), "caption" in criar),
           ("STORIES", "https://s3/conteudo/stories/bastidor.jpg?assinado", False), "STORIES com a imagem e sem legenda")
        eq(c.devido(_ts(c, "2026-10-14", "11:46"))["id"], "seg-pov", "o story não tira a vaga do post do dia")
        ok(c.agendar([{"id": "s-video", "ficha": FICHA, "data": "2026-10-17", "hora": "09:00", "tipo": "STORY",
                       "arquivos": ["conteudo/s/v.mp4"]}], agora)["ok"], "story em vídeo agendado")
        api2 = ApiFalsa()
        c.rodar(api2, lambda t: None, _ts(c, "2026-10-17", "09:01"))
        criar = [x for x in api2.chamadas if x[0] == "POST" and x[1] == "IG1/media"][0][2]
        ok(criar.get("video_url", "").startswith("https://s3/conteudo/s/v.mp4"), "story em vídeo vai como video_url")
        # replanejar e adiar respeitam as duas vagas: post e story no mesmo dia não é choque
        c.AUTOR["quem"] = "operador: teste"
        try:
            c.agendar([dict(CARR, id="feed-18", data="2026-10-18")], agora)
            r = c.replanejar([{"id": "feed-18", "data": "2026-10-16"}], agora)  # o dia 16 já tem story (s3)
            ok(r["ok"], f"post vai para dia que só tem story: {r}")
            r = c.replanejar([{"id": "s3", "data": "2026-10-14"}], agora)
            ok(not r["ok"] and "dois stories" in r["erro"], f"dois stories no mesmo dia, não: {r}")
            ok("2026-10-17" in c.adiar_a_partir("2026-10-16", 1, agora)["erro"], "story não cai em dia com story publicado")
            r = c.adiar_a_partir("2026-10-16", 2, agora)
            ok(r["ok"] and set(r["movidos"].values()) == {"2026-10-18"}, f"post e story vão juntos para o mesmo dia: {r}")
        finally:
            c.AUTOR["quem"] = "agente"

    def t_agendar_um_por_dia_e_tudo_ou_nada(self):
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        r = c.agendar([ITEM, CARR], agora)
        ok(r["ok"] and r["agendados"] == ["seg-pov", "ter-frases"], r)
        r = c.agendar([dict(ITEM, id="outro")], agora)
        ok(not r["ok"] and "um por dia" in r["erro"], "segundo post no mesmo dia é recusado")
        r = c.agendar([dict(CARR, id="x", data="2026-10-20"), dict(ITEM, id="y", data="2026-10-21", legenda="oi 😅")], agora)
        ok(not r["ok"] and "emoji" in r["erro"], "um item ruim recusa o lote")
        ok(len(c.carregar()["itens"]) == 2, "nada do lote recusado entrou")
        ok(not c.agendar([dict(ITEM, id="z", data="2026-10-12")], agora)["ok"], "data no passado")
        ok(not c.agendar([dict(ITEM, id="w", data="2026-10-22", arquivos=["outro/x.mp4"])], agora)["ok"], "só arquivos de conteudo/")
        ok(not c.agendar([dict(CARR, id="v", data="2026-10-23", arquivos=["conteudo/a.png", "conteudo/b.png"])], agora)["ok"],
           "carrossel só com .jpg")

    def t_story_que_chama_o_post_espera_o_post(self):
        c = _modulo()
        chama = {"id": "dom-chama", "ficha": FICHA, "data": "2026-10-14", "hora": "09:00", "tipo": "STORY",
                 "arquivos": ["conteudo/stories/chama.jpg"], "legenda": "dom: chama o Reel expectativa x realidade"}
        ok(c.agendar([ITEM, chama], _ts(c, "2026-10-13", "10:00"))["ok"], "post 11:45 e story que chama o post 9:00")
        ok(c.chama_post(chama) and not c.chama_post(dict(chama, legenda="bastidor da cozinha")), "reconhece o story que chama")
        ok(c.devido(_ts(c, "2026-10-14", "09:05")) is None, "às 9h o story que chama o Reel não sai antes do Reel")
        api = ApiFalsa()
        r = c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "11:46"))
        ok(r and r["id"] == "seg-pov" and r["estado"] == "publicada", f"o post sai na hora dele: {r}")
        ok((c.devido(_ts(c, "2026-10-14", "11:50")) or {}).get("id") == "dom-chama", "depois do post, o story sai")
        c2 = _modulo()
        so = dict(chama, id="so-story", data="2026-10-16")
        ok(c2.agendar([so], _ts(c2, "2026-10-13", "10:00"))["ok"], "dia só com story")
        # 03/11: o story que anuncia um post não sai sozinho (antes, sem post no dia, saía na hora)
        ok(c2.devido(_ts(c2, "2026-10-16", "09:05")) is None, "sem post no dia, o story que chama não sai")
        avisos = []
        ok(c2.segurar_stories_sem_post(_ts(c2, "2026-10-16", "09:05"), avisos.append) == ["so-story"], "fica bloqueado")
        ok(avisos and "não saiu" in avisos[0], f"e avisa: {avisos}")
        dica = dict(chama, id="dica", data="2026-10-17", legenda="dica: confira o insumo que mais subiu")
        ok(c2.agendar([dica], _ts(c2, "2026-10-13", "10:00"))["ok"], "story comum")
        ok((c2.devido(_ts(c2, "2026-10-17", "09:05")) or {}).get("id") == "dica", "story que não chama post sai às 9h")

    def t_story_da_semana_marcado_so_no_titulo_espera_e_cai_com_o_post(self):
        # 03/11: "3 sinais ... Carrossel novo." (post-novo só em origem.titulo) saiu às 9h; o carrossel foi reprovado.
        c = _modulo()
        st = {"id": "st-sinais", "ficha": FICHA, "data": "2026-10-14", "hora": "09:00", "tipo": "STORY",
              "arquivos": ["conteudo/stories/s.jpg"], "legenda": "3 sinais de que o seu preço ficou para trás.",
              "origem": {"semana": "s1", "n": 10, "titulo": "post-novo: 3 sinais de que o seu preço ficou para trás."}}
        ok(c.chama_post(st), "reconhece pelo título da semana")
        ok(c.chama_post(dict(st, origem={}, legenda="3 sinais. Carrossel novo.")), "e pelo texto 'Carrossel novo'")
        ok(c.agendar([ITEM, st], _ts(c, "2026-10-13", "10:00"))["ok"], "post 11:45 e story 9:00")
        ok(c.devido(_ts(c, "2026-10-14", "09:05")) is None, "às 9h não sai")
        with c._exclusivo():
            d = c.carregar(); post = next(i for i in d["itens"] if i["id"] == "seg-pov")
            c._mudar(post, "bloqueada", bloqueio="o Crítico reprovou"); c._gravar(d)
        ok(c.segurar_stories_sem_post(_ts(c, "2026-10-14", "11:50")) == ["st-sinais"], "post reprovado: o story fica bloqueado")
        estado = {i["id"]: i for i in c.carregar()["itens"]}
        ok(estado["st-sinais"]["estado"] == "bloqueada" and estado["st-sinais"]["espera_post"] == "seg-pov", estado["st-sinais"])
        ok(c.liberar("seg-pov", "libera o post")["ok"], "ele libera o post")
        ok({i["id"]: i["estado"] for i in c.carregar()["itens"]}["st-sinais"] == "pendente", "o story volta junto")
        ok(c.devido(_ts(c, "2026-10-14", "11:55"))["id"] == "seg-pov", "primeiro o post")
        r = c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-14", "11:55"))
        ok(r and r["id"] == "seg-pov" and r["estado"] == "publicada", f"o post sai: {r}")
        ok((c.devido(_ts(c, "2026-10-14", "11:56")) or {}).get("id") == "st-sinais", "e o story sai logo depois")

    def t_antecipar_por_ordem_dele(self):
        c = _modulo()
        ok(c.agendar([dict(ITEM, data="2026-10-16")], _ts(c, "2026-10-13", "10:00"))["ok"], "Reel agendado para o dia 16")
        agora = _ts(c, "2026-10-14", "09:20")
        ok(not c.antecipar("seg-pov", "", agora=agora)["ok"], "sem as palavras dele, não")
        r = c.antecipar("seg-pov", "Poste agora", agora=agora)
        ok(r["ok"] and (r["data"], r["hora"]) == ("2026-10-14", "09:20"), f"vai para agora: {r}")
        ok((c.devido(_ts(c, "2026-10-14", "09:21")) or {}).get("id") == "seg-pov", "a rotina publica na próxima passada")
        it = next(i for i in c.carregar()["itens"] if i["id"] == "seg-pov")
        ok(it["antecipado"]["de"] == {"data": "2026-10-16", "hora": "11:45"} and "Poste agora" in it["antecipado"]["motivo"],
           "fica registrado de onde veio e por quê")
        ok(c.agendar([dict(CARR, id="outro-feed", data="2026-10-15")], agora)["ok"], "outro post para amanhã")
        r = c.antecipar("outro-feed", "Poste agora", agora=agora)
        ok(not r["ok"] and "um por dia" in r["erro"], f"hoje já tem post: recusa ({r})")

    def t_metricas_do_dia(self):
        c = _modulo()

        class ApiConta(ApiFalsa):
            def __init__(self, seguidores):
                super().__init__()
                self.seg = seguidores

            def get(self, caminho, params):
                if params.get("fields", "").startswith("followers_count"):
                    return {"followers_count": self.seg, "follows_count": 40, "media_count": 25}
                if caminho.endswith("/media"):
                    return {"data": []}
                return super().get(caminho, params)

        ok(c.metricas_do_dia(ApiConta(90), _ts(c, "2026-10-14", "20:00")) is None, "antes das 23:30, nada")
        r = c.metricas_do_dia(ApiConta(90), _ts(c, "2026-10-14", "23:40"))
        ok(r and r["ok"] and r["seguidores"] == 90 and r["seguindo"] == 40, f"guarda o dia: {r}")
        ok(c.metricas_do_dia(ApiConta(95), _ts(c, "2026-10-14", "23:50")) is None, "uma vez por dia")
        c.metricas_do_dia(ApiConta(97), _ts(c, "2026-10-15", "23:40"))
        h = c.historico_metricas(30)
        ok([d["data"] for d in h["dias"]] == ["2026-10-14", "2026-10-15"] and h["dias"][1]["ganhou_seguidores"] == 7,
           f"histórico com o ganho do dia: {h}")

    def t_ensaio_do_hermes_nao_publica(self):
        import io
        import urllib.request
        c = _modulo()
        chamadas, velho_abrir, velho = [], urllib.request.urlopen, os.environ.get("AGENTEPESSOAL_ENSAIO")
        urllib.request.urlopen = lambda req, timeout=0: (chamadas.append(req.get_method()), io.BytesIO(b'{"id": "1"}'))[1]
        os.environ["AGENTEPESSOAL_ENSAIO"] = "1"
        try:
            api = c.Api("tok", "IG1")
            r = api.post("IG1/media_publish", {"creation_id": "C1"})
            ok("ensaio do Hermes" in r.get("error", {}).get("message", "") and not chamadas,
               f"no ensaio, escrita na Meta não sai: {r} {chamadas}")
            ok(api.get("IG1", {"fields": "id"}) == {"id": "1"} and chamadas == ["GET"], "leitura segue normal")
            os.environ.pop("AGENTEPESSOAL_ENSAIO")
            ok(api.post("IG1/media", {}) == {"id": "1"} and chamadas == ["GET", "POST"], "fora do ensaio, publica")
        finally:
            urllib.request.urlopen = velho_abrir
            if velho is None:
                os.environ.pop("AGENTEPESSOAL_ENSAIO", None)
            else:
                os.environ["AGENTEPESSOAL_ENSAIO"] = velho

    def t_devido_so_na_hora(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        ok(c.devido(_ts(c, "2026-10-14", "11:44")) is None, "antes da hora: nada")
        ok(c.devido(_ts(c, "2026-10-14", "11:46"))["id"] == "seg-pov", "na hora: o post do dia")
        ok(c.devido(_ts(c, "2026-10-15", "11:46")) is None, "outro dia: nada")

    def t_publica_reel_uma_vez(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        api, avisos = ApiFalsa(), []
        r = c.rodar(api, avisos.append, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(r["estado"] == "publicada" and r["media_id"] == "C2", r)
        cria = api.chamadas[0]
        ok(cria[1] == "IG1/media" and cria[2]["media_type"] == "REELS" and cria[2]["video_url"].startswith("https://s3/conteudo/"),
           "cria o Reel com o link do S3")
        ok(cria[2]["caption"] == ITEM["legenda"], "legenda exata")
        ok(("POST", "IG1/media_publish", {"creation_id": "C1"}) in api.chamadas, "publica o contêiner pronto")
        ok(not avisos, "deu certo: não incomoda o Matheus")
        ok(c.rodar(api, avisos.append, _ts(c, "2026-10-14", "12:30"), dormir=lambda s: None) is None, "não publica duas vezes")
        ok(c.carregar()["itens"][0]["permalink"].startswith("https://instagram.com/p/"), "guarda o link do post")

    def t_reel_sai_com_capa(self):
        # 14/10: "Raiz invisível" went out with a black cover (first frame); a Reel now always names its cover
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        ok(c.agendar([dict(ITEM, capa="conteudo/semana2/capa.png")], agora)["ok"] is False, "capa tem de ser .jpg do S3")
        ok(c.agendar([dict(CARR, capa="conteudo/semana1/capa.jpg")], agora)["ok"] is False, "carrossel não tem capa")
        c.agendar([dict(ITEM, capa="conteudo/semana2/capa-pov.jpg"), dict(ITEM, id="sem-capa", data="2026-10-15")], agora)
        api = ApiFalsa()
        c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(api.chamadas[0][2].get("cover_url") == "https://s3/conteudo/semana2/capa-pov.jpg?assinado", f"capa pela imagem: {api.chamadas[0]}")
        api = ApiFalsa()
        c.rodar(api, lambda t: None, _ts(c, "2026-10-15", "11:50"), dormir=lambda s: None)
        ok(api.chamadas[0][2].get("thumb_offset") == str(c.CAPA_MS) and "cover_url" not in api.chamadas[0][2],
           f"sem imagem, a capa é um quadro depois da abertura: {api.chamadas[0]}")
        c.AUTOR["quem"] = "operador: capa"
        c.agendar([dict(ITEM, id="depois", data="2026-10-20")], agora)
        ok(c.replanejar([{"id": "depois", "capa": "conteudo/semana2/capa-depois.jpg"}], agora)["ok"], "o operador põe capa num Reel já agendado")
        ok(next(i for i in c.carregar()["itens"] if i["id"] == "depois")["capa"] == "conteudo/semana2/capa-depois.jpg", "capa gravada")

    def t_publica_carrossel(self):
        c = _modulo()
        c.agendar([CARR], _ts(c, "2026-10-13", "10:00"))
        api = ApiFalsa()
        r = c.rodar(api, lambda t: None, _ts(c, "2026-10-15", "12:00"), dormir=lambda s: None)
        filhos = [x for x in api.chamadas if x[0] == "POST" and x[2].get("is_carousel_item") == "true"]
        ok(len(filhos) == 9, "uma imagem por tela")
        mae = next(x for x in api.chamadas if x[2].get("media_type") == "CAROUSEL")
        ok(mae[2]["children"] == ",".join(f"C{i}" for i in range(1, 10)), "o carrossel junta as telas na ordem")
        ok(r["estado"] == "publicada", r)

    def t_falha_antes_de_publicar_avisa_e_para(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        avisos = []
        r = c.rodar(ApiFalsa(falhar_em="IG1/media"), avisos.append, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(r["estado"] == "falhou" and "permissão negada" in r["erro"], r)
        ok(avisos and avisos[0].startswith("pendente:") and "Nada foi publicado" in avisos[0], "avisa com pendente:")
        ok(c.devido(_ts(c, "2026-10-14", "12:30")) is None, "não tenta de novo sozinho")

    def t_tentar_de_novo_so_pelo_operador(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        c.rodar(ApiFalsa(falhar_em="IG1/media"), lambda t: None, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(not c.tentar_de_novo("seg-pov")["ok"], "o agente sozinho não manda tentar de novo")
        c.AUTOR["quem"] = "operador: link do S3 pelo proxy"
        r = c.tentar_de_novo("seg-pov")
        ok(r["ok"], r)
        it = c.carregar()["itens"][0]
        ok(it["estado"] == "pendente" and "erro" not in it and "permissão negada" in it["erro_anterior"], it)
        ok(c.devido(_ts(c, "2026-10-14", "12:30"))["id"] == "seg-pov", "volta a ser o post do dia")
        r = c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-14", "12:31"), dormir=lambda s: None)
        ok(r["estado"] == "publicada", r)
        ok(not c.tentar_de_novo("seg-pov")["ok"], "publicada não volta para a fila")
        ok(not c.tentar_de_novo("nao-existe")["ok"], "id desconhecido")

    def t_cancelar_libera_o_dia(self):
        # 14/10: the old brigadeiro Reel gives its day to the kit version
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        ok(not c.cancelar("seg-pov")["ok"], "o agente sozinho não cancela")
        c.AUTOR["quem"] = "operador: troca pelo vídeo do kit"
        r = c.cancelar("seg-pov", "versão nova")
        ok(r["ok"] and c.carregar()["itens"][0]["estado"] == "cancelada", r)
        ok(c.devido(_ts(c, "2026-10-14", "11:50")) is None, "cancelado não é publicado")
        novo = {**ITEM, "id": "seg-pov-v2"}
        ok(c.agendar([novo], _ts(c, "2026-10-13", "11:00"))["ok"], "o dia ficou livre para o novo post")
        ok(not c.cancelar("seg-pov")["ok"], "cancelado não cancela de novo")
        c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(not c.cancelar("seg-pov-v2")["ok"], "publicado não se cancela")

    def t_adiar_a_partir_de_um_dia(self):
        c = _modulo()
        agora = _ts(c, "2026-10-13", "21:30")
        c.agendar([ITEM, CARR, dict(ITEM, id="qui", data="2026-10-16")], agora)
        ok(not c.adiar_a_partir("2026-10-14", 1, agora)["ok"], "o agente sozinho não remarca")
        c.AUTOR["quem"] = "operador: video novo no dia 14"
        r = c.adiar_a_partir("2026-10-14", 1, agora)
        ok(r["ok"] and r["movidos"] == {"seg-pov": "2026-10-15", "ter-frases": "2026-10-16", "qui": "2026-10-17"}, r)
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        ok(itens["seg-pov"]["hora"] == "11:45" and all(i["estado"] == "pendente" for i in itens.values()), "hora e estado mantidos")
        novo = dict(ITEM, id="video-novo", arquivos=["conteudo/semana2/raiz-invisivel-9x16.mp4"])
        ok(c.agendar([novo], agora)["ok"], "o dia liberado aceita o post novo")
        ok(c.devido(_ts(c, "2026-10-14", "11:46"))["id"] == "video-novo", "no dia 14 sai o novo")
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text().splitlines()]
        ok(any(e.get("remarcado") and e["item"] == "seg-pov" and e["para_data"] == "2026-10-15" and e["quem"].startswith("operador")
               for e in diario), "o diário registra a remarcação e quem fez")
        ok(not c.adiar_a_partir("2026-10-01", 1, agora)["ok"], "data no passado")

    def t_adiar_nao_cai_em_dia_ocupado(self):
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        c.agendar([ITEM, CARR], agora)
        d = c.carregar()
        d["itens"][1]["estado"] = "publicada"  # o do dia 15 já saiu (ex.: publicado à mão)
        c._gravar(d)
        c.AUTOR["quem"] = "operador: teste"
        r = c.adiar_a_partir("2026-10-14", 1, agora)
        ok(not r["ok"] and "2026-10-15" in r["erro"], f"não empurra um post para cima de outro: {r}")
        ok(c.carregar()["itens"][0]["data"] == "2026-10-14", "recusado: nada se mexeu")
        r = c.adiar_a_partir("2026-10-14", 2, agora)
        ok(r["ok"] and r["movidos"] == {"seg-pov": "2026-10-16"}, "só os pendentes se movem, e cabem dois dias depois")

    def t_replanejar_troca_dias_e_legendas(self):
        # 14/10: the week is redone around the new offer: days swap and captions change, all or nothing
        c = _modulo()
        agora = _ts(c, "2026-10-14", "16:00")
        c.agendar([dict(ITEM, id="a", data="2026-10-15"), dict(CARR, id="b", data="2026-10-16"),
                   dict(ITEM, id="pub", data="2026-10-17")], agora)
        d = c.carregar()
        d["itens"][2]["estado"] = "publicada"
        c._gravar(d)
        ok(not c.replanejar([{"id": "a", "data": "2026-10-16"}], agora)["ok"], "o agente sozinho não replaneja")
        c.AUTOR["quem"] = "operador: semana nova da oferta"
        r = c.replanejar([{"id": "a", "data": "2026-10-16"}], agora)
        ok(not r["ok"] and "2026-10-16" in r["erro"], f"não deixa dois posts no mesmo dia: {r}")
        r = c.replanejar([{"id": "a", "data": "2026-10-16", "legenda": "Nova legenda da oferta."},
                          {"id": "b", "data": "2026-10-15"}], agora)
        ok(r["ok"] and r["agenda"] == {"a": "2026-10-16", "b": "2026-10-15"}, f"troca os dois dias de uma vez: {r}")
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        ok(itens["a"]["legenda"] == "Nova legenda da oferta." and itens["b"]["legenda"] == CARR["legenda"], "só a legenda pedida muda")
        ok(not c.replanejar([{"id": "pub", "data": "2026-10-20"}], agora)["ok"], "post já publicado não muda")
        r = c.replanejar([{"id": "a", "legenda": "Com emoji 🍰"}, {"id": "b", "data": "2026-10-20"}], agora)
        ok(not r["ok"] and c.carregar()["itens"][1]["data"] == "2026-10-15", f"legenda ruim recusa tudo, nada se mexe: {r}")
        ok(not c.replanejar([{"id": "b", "data": "2026-10-10"}], agora)["ok"], "data no passado")
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text().splitlines()]
        ok(any(e.get("replanejado") and e["item"] == "a" and e["legenda_mudou"] for e in diario), "o diário registra")

    def t_link_do_arquivo_pelo_proxy(self):
        """13/10: the container has no AWS credentials; the link comes from the host proxy."""
        import io
        import json
        import urllib.error
        import urllib.request
        c = _modulo()
        api, pedidos, orig = c.Api("tok", "IG1"), [], urllib.request.urlopen

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def falso(req, timeout=None):
            pedidos.append((req.full_url, json.loads(req.data)))
            if "falta" in json.loads(req.data)["chave"]:
                raise urllib.error.HTTPError(req.full_url, 400, "x", {}, io.BytesIO(json.dumps({"error": "arquivo não encontrado"}).encode()))
            return Resp(b'{"url": "https://s3/assinado"}')
        urllib.request.urlopen = falso
        try:
            ok(api.url("conteudo/semana1/pov.mp4") == "https://s3/assinado", "devolve o link do proxy")
            ok(pedidos[0] == ("http://host.docker.internal:8787/arquivos/conteudo", {"chave": "conteudo/semana1/pov.mp4"}), pedidos)
            try:
                api.url("conteudo/falta.mp4")
                ok(False, "arquivo que não existe deve dar erro")
            except RuntimeError as exc:
                ok("não encontrado" in str(exc), str(exc))
        finally:
            urllib.request.urlopen = orig

    def t_video_recusado_pela_meta(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        api = ApiFalsa(status="ERROR")
        r = c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(r["estado"] == "falhou" and "recusou" in r["erro"], r)
        ok(not any(x[1].endswith("media_publish") for x in api.chamadas), "nada publicado")

    def t_publicacao_sem_confirmacao_fica_incerta(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        avisos = []
        r = c.rodar(ApiFalsa(falhar_em="media_publish"), avisos.append, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(r["estado"] == "incerta", r)
        ok("Confira o perfil" in avisos[0], "pede para conferir antes de repetir")
        ok(c.devido(_ts(c, "2026-10-14", "13:00")) is None, "incerta nunca é repetida sozinha")
        try:
            c._mudar(c.carregar()["itens"][0], "pendente")
            ok(False, "incerta → pendente é proibido")
        except c.TransicaoInvalida:
            pass

    def t_diario_registra_quem(self):
        c = _modulo()
        c.AUTOR["quem"] = "operador: teste"
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        linhas = (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").strip().splitlines()
        ok(linhas and '"operador: teste"' in linhas[-1], "o diário guarda quem mudou")

    def t_agenda_mostra_os_dias_vazios(self):
        # 14/10: the weekly routine must see the days with no post before they happen (the plan: 1 a day)
        c = _modulo()
        c.agendar([ITEM, CARR], _ts(c, "2026-10-13", "10:00"))
        r = c.agenda_proxima(4, _ts(c, "2026-10-14", "08:00"))
        ok([d["data"] for d in r["dias"]] == ["2026-10-14", "2026-10-15", "2026-10-16", "2026-10-17"], "4 dias a partir de hoje")
        ok(r["dias"][0]["itens"][0]["id"] == "seg-pov" and r["dias"][1]["itens"][0]["id"] == "ter-frases", "cada post no seu dia")
        ok(r["vazios"] == ["2026-10-16", "2026-10-17"], f"os dias sem post aparecem: {r['vazios']}")

    def t_desempenho_soma_a_semana(self):
        # 14/10: the weekly numbers come from the Graph API; old posts stay out, a post without metrics does not break it
        c = _modulo()

        class ApiLeitura(ApiFalsa):
            def get(self, caminho, params):
                self.chamadas.append(("GET", caminho, dict(params)))
                if caminho == "IG1/media":
                    return {"data": [
                        {"id": "M1", "media_product_type": "REELS", "timestamp": "2026-10-14T14:45:54+0000", "permalink": "p1"},
                        {"id": "M2", "media_product_type": "FEED", "timestamp": "2026-10-12T14:45:54+0000", "permalink": "p2"},
                        {"id": "M3", "media_product_type": "REELS", "timestamp": "2026-09-01T14:45:54+0000", "permalink": "p3"}]}
                if caminho == "M1/insights":
                    return {"data": [{"name": n, "values": [{"value": v}]} for n, v in
                                     (("reach", 120), ("saved", 4), ("likes", 9), ("comments", 2), ("shares", 1), ("views", 300))]}
                if caminho == "M2/insights":
                    return {"error": {"message": "métrica indisponível"}}
                if caminho == "IG1":
                    return {"followers_count": 86}
                return {}
        api = ApiLeitura()
        r = c.desempenho(api, 7, _ts(c, "2026-10-15", "09:00"))
        ok(r["ok"] and [p["media_id"] for p in r["posts"]] == ["M1", "M2"], f"só os posts da semana: {r}")
        ok(r["total"]["reach"] == 120 and r["total"]["saved"] == 4 and r["seguidores"] == 86, "soma e seguidores")
        ok(r["posts"][1].get("erro") and r["posts"][1]["reach"] == 0, "post sem métricas não derruba o relatório")
        ok(not any(m == "POST" for m, _, _ in api.chamadas), "desempenho só lê")

    def t_ferramenta_so_muda_pela_semana(self):
        # 20/10: the tool proposes and approves the week (semana.py) and releases a blocked post on his word; it never
        # schedules, changes or publishes a post by itself
        tool = (RAIZ / "tools" / "conteudo.py").read_text(encoding="utf-8")
        ok("agenda_proxima" in tool and "desempenho" in tool, "a ferramenta usa o helper")
        for proibido in ("agendar(", "replanejar(", "c.rodar(", "tentar_de_novo(", "adiar_a_partir(", "cancelar(",
                         "trocar_formato("):
            ok(proibido not in tool, f"a ferramenta não muda a agenda ({proibido})")
        for acao in ("propor_semana", "aprovar_semana", '"semana"', "liberar_post"):
            ok(acao in tool, f"a ferramenta oferece {acao}")
        prompt = (RAIZ / "prompts" / "agent.system.tool.conteudo.md").read_text(encoding="utf-8")
        ok(all(a in prompt for a in ("propor_semana", "aprovar_semana", "liberar_post")), "o agente sabe usar as ações novas")

    # ------------------------------------------------------------------ the week (helpers/semana.py) and the gate

    def _semana(self, esp="falso", reprovar=(3,), quebrar=(), video_pendente=False, humor=False, funcionalidades=False):
        """semana.py over a fresh conteudo, with a fake Designer/Crítico (or none) and local art files on disk.
        humor=False: the weekly humor post (05/11) is not required, for the tests about the rest of the week."""
        c = _modulo()
        spec = importlib.util.spec_from_file_location("semana_teste", RAIZ / "helpers" / "semana.py")
        s = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(s)
        s._C["fixo"] = c
        if not humor:
            s.SEMANAS_COM_HUMOR = 99
        s.FOCO_FUNCIONALIDADES = funcionalidades  # 02/12: the feature focus has its own test
        # 04/11: propor() schedules what the Crítico approved by itself: no S3 and no background render in a test
        s._subir_pelo_proxy = lambda local, chave: None
        s.iniciar_video = lambda sid, n, popen=None: None
        s._enviar_ponte = lambda login, texto, botoes: ""
        arte = Path(tempfile.mkdtemp(prefix="conteudo_arte_"))
        chamadas = []

        class Esp:
            def desenhar(self, briefing):
                n = len(chamadas) + 1
                chamadas.append(briefing)
                if n in quebrar:
                    raise RuntimeError("motor de render fora")
                if briefing["formato"] == "REELS" and video_pendente:  # the moldes: preview and narration only
                    for nome in (f"p{n}-1.jpg", f"narracao{n}.m4a"):
                        (arte / nome).write_bytes(b"\xff\xd8\xff previa")
                    return {"spec": {"motor": "molde", "molde": "lanca-app" if n == 2 else "conta-mudou", "formato": "reel",
                                     "ficha": {"_marca": "raiz", "falas": ["Oi"]}},
                            "arquivos": [], "falta": [], "render": "ok", "video_pendente": True,
                            "previa": [str(arte / f"p{n}-1.jpg")], "narracao": str(arte / f"narracao{n}.m4a"),
                            "critica": {"veredito": "aprova", "motivos": [], "sugestoes": []}}
                if briefing["formato"] == "REELS":
                    nomes = [f"r{n}.mp4", f"r{n}-capa.jpg"]
                elif briefing["formato"] == "IMAGE":
                    nomes = [f"f{n}.jpg"]
                else:
                    nomes = [f"c{n}-{k}.jpg" for k in (1, 2, 3)]
                for nome in nomes:
                    (arte / nome).write_bytes(b"\xff\xd8\xff arte")
                veredito = {"veredito": "reprova", "motivos": ["gancho fraco", "fala com o consumidor"], "sugestoes": []} \
                    if n in reprovar else {"veredito": "aprova", "motivos": [], "sugestoes": []}
                return {"spec": {"motor": "carrossel_raiz"}, "arquivos": [str(arte / x) for x in nomes], "critica": veredito,
                        "falta": [], "render": "ok"}

            def criticar(self, tipo, material):
                return {"veredito": "aprova", "motivos": []}

            def chamar(self, papel, tarefa, material):  # the Designer rewriting a story (a "dica" when told so)
                campos = dict(material.get("story") or {})
                if "TROQUE o layout" in tarefa:  # 11/11: one of the layouts the variety rule leaves free that day
                    livres = re.search(r"Escolha um destes[^:]*: ([^;]+);", tarefa).group(1).split(", ")
                    campos = {"layout": livres[0], "manchete": "Outro story no lugar do post"}
                return {"texto": json.dumps(dict(campos, manchete=campos.get("manchete", "") + " refeito")), "erro": ""}
        c.especialistas = (lambda: Esp()) if esp == "falso" else (lambda: None)

        class StoryFalso:  # helpers/story.py draws with a browser; here a file is enough
            CAMPOS = ("layout", "manchete", "destaque", "texto", "chamada", "tela", "pergunta", "itens", "imagem")
            PASTA = RAIZ / "story"
            VISUAL, LAYOUTS, COMO, FOTOS = _story().VISUAL, _story().LAYOUTS, _story().COMO, _story().FOTOS
            validar = staticmethod(lambda campos: "" if campos.get("layout") else "layout")
            _chrome = staticmethod(lambda: "")

            @staticmethod
            def renderizar(campos, saida):
                if campos.get("layout") == "quebra":
                    raise ValueError("layout deve ser um de: dica, ...")
                Path(saida).parent.mkdir(parents=True, exist_ok=True)
                Path(saida).write_bytes(b"\xff\xd8\xff story")
                return saida
        s._S["fixo"] = StoryFalso
        meme = _meme_real()
        povs = []

        class MemeFalso:  # helpers/meme.py downloads from Tenor and draws with a browser; here the files are enough
            validar = staticmethod(meme.validar)
            CENAS = meme.CENAS

            @staticmethod
            def montar(pov, saida, chrome="", baixar=None):
                povs.append(pov)
                saida = Path(saida)
                saida.mkdir(parents=True, exist_ok=True)
                for nome in ("pov.mp4", "quadro-1.jpg", "quadro-2.jpg", "capa.jpg"):
                    (saida / nome).write_bytes(b"\xff\xd8\xff pov")
                q = [str(saida / x) for x in ("quadro-1.jpg", "quadro-2.jpg", "capa.jpg")]
                return {"video": str(saida / "pov.mp4"), "capa": q[-1], "quadros": q, "meme": "https://media.tenor.com/x/meme.mp4"}
        s._C["meme"] = MemeFalso
        s._povs = povs
        return c, s, chamadas

    @staticmethod
    def _feed(humor=False):
        formatos = ["CARROSSEL", "REELS", "CARROSSEL", "REELS"]
        return [{"titulo": f"Post {n}", "formato": f, "ideia": f"gancho {n}",
                 "legenda": f"Quanto custa de verdade a sua marmita? Post {n}, com valores de exemplo.",
                 **({"tom": "humor", "pov": dict(POV)} if humor and n == 4 else {})}
                for n, f in enumerate(formatos, start=1)]

    @staticmethod
    def _stories():
        layouts = ["post-novo", "video-novo", "bastidor", "post-novo", "oferta", "video-novo", "dica"]
        return [{"layout": l, "manchete": f"Story {n}"} for n, l in enumerate(layouts, start=1)]

    def t_foco_em_funcionalidades(self):
        # 02/12, Matheus: "toda hora mesmo video falando de custo, de calcular preço, o raiz tem milhoes de funcionalidades
        # novas ... precisa mostrar cada funcionalidade que o sistema faz"; "foco nas proximas semanas só em funcionalidades"
        c, s, chamadas = self._semana(reprovar=(), funcionalidades=True)
        # 02/12, Matheus: "essas mudanças devem ser regras fixas": the focus ships on and every reader is told it is fixed
        fonte = (RAIZ / "helpers" / "semana.py").read_text(encoding="utf-8")
        ok("\nFOCO_FUNCIONALIDADES = True\n" in fonte, "o foco em funcionalidades sai ligado no código")
        ok("regra fixa" in s.REGRAS_COMUNS, "as regras dizem que o foco em funcionalidades é fixo, não campanha")
        cat = s.funcionalidades()
        ok(len(cat) >= 60 and all(x.get("nome") and x.get("o_que_faz") and x.get("dor") and x.get("grupo") in ("custo", "gestao")
                                  for x in cat.values()), "o catálogo tem cada funcionalidade com nome, o que faz, a dor e o grupo")
        telas = RAIZ / "story" / "telas"
        faltando = [t for x in cat.values() for t in x.get("telas") or [] if not (telas / t).exists()]
        ok(not faltando, f"toda tela do catálogo existe: {faltando}")
        for fid in ("descoberta-de-fornecedores", "nfe-de-entrada-xml", "engenharia-de-cardapio", "fernanda-assistente",
                    "sininho-avisos-automaticos", "curva-abc-compras", "roteirizacao"):
            ok(fid in cat and cat[fid].get("telas"), f"{fid} está no catálogo, com tela")
        # 02/12: every screen says what it really shows (the Crítico reproved texts the chosen screen did not show), and
        # an empty or repeated screen is not offered
        indice = s.indice_das_telas()
        sem = [t for x in cat.values() for t in x.get("telas") or []
               if not (indice.get(t) or {}).get("mostra") or str(indice[t]["mostra"]).startswith("FRACA")]
        ok(not sem, f"toda tela do catálogo diz o que mostra e nenhuma é fraca: {sem}")
        ok(s._ficha_funcionalidade("nfe-de-entrada-xml")["o_que_cada_tela_mostra"], "o Designer recebe o que cada tela mostra")
        agora = _ts(c, "2026-10-26", "07:50")
        ids = ["descoberta-de-fornecedores", "nfe-de-entrada-xml", "roteirizacao", "fernanda-assistente"]
        feed = [dict(p, funcionalidade=f) for p, f in zip(self._feed(), ids)]
        historias = [dict(x, funcionalidade=f) if x["layout"] not in s.SEM_REFERENCIA else x
                     for x, f in zip(self._stories(), ["", "", "kds-cozinha", "", "", "", "sininho-avisos-automaticos"])]
        conferir = lambda f, h=historias: s.propor(f, agora, enviar=lambda *a: "", stories=h, so_conferir=True)  # noqa: E731
        ok(conferir(feed)["ok"], conferir(feed))
        sem = [dict(p) for p in feed]
        sem[1].pop("funcionalidade")
        ok("diga qual funcionalidade" in conferir(sem)["erro"], "post sem funcionalidade volta")
        ok("não existe no catálogo" in conferir([dict(feed[0], funcionalidade="teletransporte")] + feed[1:])["erro"],
           "funcionalidade inventada volta")
        sem_tela = next(f for f, x in cat.items() if not x.get("telas"))
        ok("ainda não tem tela capturada" in conferir([dict(feed[0], funcionalidade=sem_tela)] + feed[1:])["erro"],
           "04/12: funcionalidade sem tela capturada não vai para o feed (o Reel de 10/12 não tinha o que mostrar)")
        dupla = feed[:1] + [dict(feed[1], funcionalidade=ids[0])] + feed[2:]
        ok("já é de" in conferir(dupla)["erro"], "a mesma funcionalidade duas vezes na semana, não")
        custo = [dict(feed[0], funcionalidade="cmv-real"), dict(feed[1], funcionalidade="ficha-tecnica")] + feed[2:]
        erro = conferir(custo)["erro"]
        ok("custo e preço no máximo 1" in erro and "cmv-real" in erro, f"duas de custo na semana, não: {erro}")
        ok(conferir([dict(feed[0], funcionalidade="cmv-real")] + feed[1:])["ok"], "uma de custo, sim")
        sem_story = [dict(x) for x in historias]
        sem_story[2].pop("funcionalidade")
        ok("story de" in conferir(feed, sem_story)["erro"], "story de conteúdo também mostra uma funcionalidade")
        repetida = [dict(x) for x in historias]
        repetida[6]["funcionalidade"] = ids[3]
        ok("já é de" in conferir(feed, repetida)["erro"], "story não repete a funcionalidade de um post da semana")
        # the feed does not show the same feature again within 4 weeks (past and already scheduled)
        c.carregar = lambda: {"itens": [{"id": "v", "data": "2026-10-10", "tipo": "REELS", "estado": "publicada",
                                         "origem": {"titulo": "velho", "funcionalidade": "roteirizacao"}},
                                        {"id": "w", "data": "2026-09-20", "tipo": "REELS", "estado": "publicada",
                                         "origem": {"titulo": "antigo", "funcionalidade": "fernanda-assistente"}}]}
        erro = conferir(feed)["erro"]
        ok("roteirizacao já está no feed" in erro and "28 dias" in erro, f"repetida em 4 semanas, não: {erro}")
        ok(conferir([p if p["funcionalidade"] != "roteirizacao" else dict(p, funcionalidade="kds-cozinha") for p in feed],
                    [dict(x, funcionalidade="reservas") if x.get("funcionalidade") == "kds-cozinha" else x for x in historias])["ok"],
           "a de mais de 4 semanas atrás pode voltar")
        texto = s.funcionalidades_texto("2026-10-27")
        ok("roteirizacao (Roteirização das entregas; gestão) [no feed em 2026-10-10" in texto, "o catálogo diz o que já está no feed")
        comum = s.briefing_comum(agora)
        ok("Catálogo de funcionalidades" in comum and "Como mostrar" not in comum and "não repetir: roteirizacao" in comum
           and "cmv-real*" in comum, "o briefing comum lista os ids livres e os que não podem voltar (o detalhe vai na peça)")
        b = s._briefing("REELS", "2026-10-28", feed[2])
        ok(b["funcionalidade"]["id"] == "roteirizacao" and b["funcionalidade"]["telas"][0].endswith(".jpg")
           and "funcionalidade do sistema" in b["regras"], "o Designer recebe a funcionalidade com as telas dela")
        item = s._item_feed(c.especialistas(), "", "s20261026-7", 3, "REELS", "2026-10-28", feed[2])
        ok(item["funcionalidade"] == "roteirizacao", "a proposta guarda a funcionalidade (para o rodízio)")
        # the Crítico of a story receives the feature it shows (02/12, real: "Falta o campo funcionalidade")
        vistos = []

        class EspStory:
            def criticar(self, tipo, material):
                vistos.append(material)
                return {"veredito": "aprova", "motivos": []}
        s._S["fixo"] = type("StoryFalso", (), {"renderizar": staticmethod(lambda campos, saida: saida)})
        s._desenhar_story(EspStory(), {"layout": "numero", "manchete": "x"}, Path(tempfile.mkdtemp()) / "s.jpg",
                          ctx={"funcionalidade": s._ficha_funcionalidade("painel-de-senhas")})
        ok(vistos and vistos[0].get("funcionalidade", {}).get("id") == "painel-de-senhas"
           and "20 minutos" in vistos[0]["funcionalidade"]["o_que_faz"], "o Crítico do story vê a funcionalidade")
        # the Gestor creates under the same rule (criar leva "funcionalidade")
        r = s.criar("2026-10-30", "CARROSSEL", {"titulo": "Nota de compra vira estoque", "ideia": "o XML entra"}, agora=agora)
        ok(not r["ok"] and "diga qual funcionalidade" in r["erro"], f"o Gestor também diz a funcionalidade: {r}")
        import importlib.util as iu
        spec = iu.spec_from_file_location("gestor_foco_teste", RAIZ / "helpers" / "gestor.py")
        g = iu.module_from_spec(spec)
        spec.loader.exec_module(g)
        ok("funcionalidade" in g.ACOES["criar"] and "funcionalidade" in g.OPCIONAIS["criar"], "o criar do Gestor aceita o campo")
        ok("FOCO" in s.REGRAS_COMUNS and "Não existe tela de comanda" not in s.REGRAS_COMUNS
           and "no máximo um vídeo de telas" not in s.REGRAS_COMUNS, "as regras velhas que travavam as telas saíram")

    def t_pov_semanal_nao_e_mais_do_mesmo_pelo_formato(self):
        # 12/11, rodadas 3 e 4: the weekly humor POV (Matheus, 05/11) was reproved as "mais do mesmo" of last week's POV
        import importlib.util as iu
        spec = iu.spec_from_file_location("semana_pov_teste", RAIZ / "helpers" / "semana.py")
        m = iu.module_from_spec(spec)
        spec.loader.exec_module(m)
        ok("o POV de humor é o post de humor de toda semana" in m.REGRAS_COMUNS and "se repete de propósito" in m.REGRAS_COMUNS,
           "a régua comum diz que o formato do POV semanal não é repetição")

    def t_story_refeito_recusado_pelo_codigo_volta_com_o_motivo(self):
        # 12/11, the simulation: "o Designer não devolveu nada utilizável" twice, with no reason anywhere
        c, s, _ = self._semana(reprovar=())
        pedidos = []

        class Esp:
            def chamar(self, papel, tarefa, material):
                pedidos.append(tarefa)
                campos = {"layout": "dica", "manchete": "x"} if len(pedidos) == 1 else {"layout": "dica", "manchete": "Bom", "texto": "41%"}
                return {"texto": json.dumps(campos), "erro": ""}

            def criticar(self, tipo, material):
                return {"veredito": "aprova", "motivos": []}
        s._S["fixo"].validar = staticmethod(lambda campos: "" if campos.get("texto") else "texto: falta")
        r = s._refazer_story(Esp(), {"layout": "dica", "manchete": "a", "texto": "1"}, {"motivos": ["fraco"]},
                             Path(tempfile.mkdtemp()) / "s.jpg")
        ok(r is not None and r[0]["manchete"] == "Bom", f"a segunda versão passou: {r}")
        ok(len(pedidos) == 2 and "recusada pelo código" in pedidos[1] and "texto: falta" in pedidos[1], pedidos[-1][-300:])

    def t_regra_comum_so_afirma_o_que_se_sabe(self):
        # 12/11: the carousel "Vendeu no app hoje. Quando o dinheiro entra?" came back in three rounds and died each
        # time on app rules (repasse on Wednesday, estorno) and a feature the Cérebro does not confirm
        regras = _semana_mod().REGRAS_COMUNS if "_semana_mod" in globals() else None
        if regras is None:
            import importlib.util as iu
            spec = iu.spec_from_file_location("semana_regras_teste", RAIZ / "helpers" / "semana.py")
            m = iu.module_from_spec(spec)
            spec.loader.exec_module(m)
            regras = m.REGRAS_COMUNS
        ok("regra de app de terceiro" in regras and "confira no contrato do seu app" in regras
           and "que o catálogo não diz" in regras, "a regra comum diz o que não se afirma")

    def t_pov_relogio_do_celular_bate_com_a_cena(self):
        # 12/11: the status bar said 19:45 over a lock screen at 23:12; the Crítico reproved the POV
        pov = (RAIZ / "meme" / "pov.html").read_text(encoding="utf-8")
        ok('id="relogio"' in pov and "<span>19:45</span>" not in pov, "o relógio da barra vem da cena, não fixo em 19:45")
        ok("white-space: nowrap" in pov.split(".dest b")[1].split("}")[0], "o valor em destaque não quebra em duas linhas")
        ok("sexta-feira, 31 de outubro" not in pov, "sem data velha embaixo do relógio")
        mm = _meme_real()
        ok(mm.QUADRO_2 < mm.TROCA, "o quadro 2 do Crítico é o antes inteiro, não o meio da virada (lida como texto cortado)")
        ok("T('relogio'" in pov and "A.hora" in pov.split("T('relogio'")[0].split("12/11")[-1],
           "na tela de bloqueio a barra segue a hora dela; na conversa, a última mensagem")

    def t_meme_pov_com_o_meme_dentro(self):
        # 05/11, Matheus: "Falei p ter o meme e etc": the humor Reel comes with the meme inside, and with sound
        m = _meme_real()
        ok(m.validar(POV) == "", m.validar(POV))
        ok("meme" in m.validar(dict(POV, meme={"busca": ""})), "sem busca do meme, não")
        ok("travessão" in m.validar(dict(POV, legenda_depois="a Raiz — já sabe")), "travessão, não")
        ok("emoji" in m.validar(dict(POV, legenda_antes="POV: eu \U0001F602")), "emoji, não")
        ok("linhas" in m.validar(dict(POV, antes={"titulo": "x", "linhas": ["só uma"]})), "o caderno tem de 2 a 8 linhas")
        # 05/11, Matheus: "precisa ser outro contexto totalmente diferente": scenes that are other situations
        ok(m.validar(POV_ZAP) == "" and m.validar(POV_NINGUEM) == "", (m.validar(POV_ZAP), m.validar(POV_NINGUEM)))
        notif = dict(POV, cena="notificacoes", antes={"itens": [["iFood", "Novo pedido #4821"], ["Banco", "Boleto vence hoje"],
                                                              ["WhatsApp", "Funcionário: faltou queijo"]]})
        ok(m.validar(notif) == "", m.validar(notif))
        ok("cena deve ser" in m.validar(dict(POV, cena="tiktok")), "cena desconhecida, não")
        ok("mensagens" in m.validar(dict(POV_ZAP, antes={"contato": "X", "mensagens": [["ele", "oi"]]})), "conversa com 2 ou mais")
        ok("itens" in m.validar(dict(notif, antes={"itens": [["iFood", "a"]]})), "3 ou mais notificações")
        ok("topo" in m.validar(dict(POV_NINGUEM, antes={"topo": "Ninguém:"})), "o meme de texto tem as duas linhas")
        pagina = ('<img src="https://media.tenor.com/q07DHKhjEBQAAAAM/nazare.gif"><img src="https://media1.tenor.com/'
                  '3-aEYf-wbZcAAAAM/x.gif"><img src="https://media.tenor.com/q07DHKhjEBQAAAAM/de-novo.gif">')
        pedidos = []

        def baixar(url, timeout=30):
            pedidos.append(url)
            return pagina.encode() if "search" in url else b"\x00" * 20_000
        ok(m.opcoes_do_meme("nazare confusa!", baixar) == ["https://media.tenor.com/q07DHKhjEBQAAAPo/meme.mp4",
                                                           "https://media.tenor.com/3-aEYf-wbZcAAAPo/meme.mp4"]
           and pedidos[0] == "https://tenor.com/pt-BR/search/nazare-confusa-gifs",
           f"a busca do Tenor vira os mp4 dos primeiros resultados, sem repetir: {pedidos}")
        destino = Path(tempfile.mkdtemp()) / "m.mp4"
        ok(m.buscar_meme("nazare confusa", destino, 1, baixar).startswith("https://media.tenor.com/3-aEYf")
           and destino.stat().st_size == 20_000, "o índice escolhe outro meme da mesma busca (para refazer)")
        try:
            m.buscar_meme("nada", destino, 0, lambda url, timeout=30: b"<html>sem nada</html>")
            ok(False, "sem resultado tinha de dar erro")
        except ValueError as exc:
            ok("não achou meme" in str(exc), str(exc))
        import shutil as sh
        import subprocess as sp
        import wave
        wav = m.som(Path(tempfile.mkdtemp()) / "s.wav")
        with wave.open(str(wav)) as w:
            ok(abs(w.getnframes() / w.getframerate() - m.DURACAO) < 0.01, "o som tem a duração do vídeo")
        st = _story()
        if not (st._chrome() and sh.which("ffmpeg")):
            return  # without a browser and ffmpeg the video itself is checked on the VM
        clipe = Path(tempfile.mkdtemp()) / "clipe.mp4"
        sp.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=480x270:rate=24:duration=2",
                "-pix_fmt", "yuv420p", str(clipe)], check=True)
        saida = Path(tempfile.mkdtemp()) / "pov"
        r = m.montar(POV, saida, chrome=st._chrome(),
                     baixar=lambda url, timeout=30: pagina.encode() if "search" in url else clipe.read_bytes())
        info = json.loads(sp.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                                  "-of", "json", r["video"]], capture_output=True, text=True, check=True).stdout)
        tipos = {x["codec_type"]: x for x in info["streams"]}
        ok(set(tipos) == {"video", "audio"} and tipos["video"]["width"] == 1080 and tipos["video"]["height"] == 1920
           and abs(float(info["format"]["duration"]) - m.DURACAO) < 0.2, f"Reel 1080x1920, 11,5 s, com som: {info}")
        from PIL import Image, ImageChops, ImageStat
        with Image.open(r["quadros"][0]) as q1:
            ok(q1.getpixel((m.MEME_X + 300, m.MEME_Y + 100)) != q1.getpixel((m.MEME_X + 300, m.MEME_Y + 700)),
               "no segundo 2 o meme está por cima do caderno")
        ok(len(r["quadros"]) == 3 and r["capa"].endswith("capa.jpg") and Path(r["capa"]).is_file(), r)
        r2 = m.montar(POV_ZAP, Path(tempfile.mkdtemp()) / "zap", chrome=st._chrome(),
                      baixar=lambda url, timeout=30: pagina.encode() if "search" in url else clipe.read_bytes())
        with Image.open(r["quadros"][0]) as a1, Image.open(r2["quadros"][0]) as z1:
            topo = (120, 450, 960, 1000)  # the phone's screen above the meme: notebook in one, the chat in the other
            dif = ImageStat.Stat(ImageChops.difference(a1.convert("L").crop(topo), z1.convert("L").crop(topo))).mean[0]
            ok(dif > 15, f"a cena do WhatsApp é outra situação, não o caderno com outro meme: diferença {dif:.1f}")
        from PIL import ImageChops, ImageStat
        with Image.open(r["quadros"][0]) as q1, Image.open(r["capa"]) as capa:
            area = (260, 560, 820, 1000)  # the phone screen above the meme: notebook first, the Raiz card at the end
            dif = ImageStat.Stat(ImageChops.difference(q1.convert("L").crop(area), capa.convert("L").crop(area))).mean[0]
            ok(dif > 8, f"a tela vira do caderno para a Raiz (o quadro anda com o tempo): diferença {dif:.1f}")

    def t_horario_da_noite_e_chamada_para_o_whatsapp(self):
        """04/12, Matheus: postar entre 18h e 21h (35 de 55 posts tinham saído de madrugada) e trocar o "link na bio" por
        chamar no WhatsApp para agendar a demonstração."""
        c, s, _ = self._semana()
        ok(s.HORA == "19:00" and s.HORA_STORY == "18:30" and s.HORA_STORY < s.HORA, "post às 19h, story às 18h30 antes dele")
        ok("WhatsApp para agendar a demonstração" in s.REGRAS_COMUNS and "Oferta: Lucro na Mão em 30 Dias (link na bio)" not in s.REGRAS_COMUNS,
           "a chamada é o WhatsApp, não o link na bio")
        spec = importlib.util.spec_from_file_location("gestor_horario", RAIZ / "helpers" / "gestor.py")
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        ok(any(h < s.HORA_STORY for h in g.HORARIOS if h >= "17:00") and max(g.HORARIOS) > s.HORA,
           f"o Gestor confere antes do story e revisa depois do post: {g.HORARIOS}")

    def t_semana_propoe_4_no_feed_e_7_stories(self):
        # 22/10, Matheus: "4 por semana, 2 carrosseis e 2 videos e story sim todo dia"
        c, s, chamadas = self._semana(humor=True)
        enviados = []
        agora = _ts(c, "2026-10-26", "07:50")  # a Monday
        r = s.propor(self._feed(humor=True), agora, enviar=lambda login, texto, botoes: enviados.append((login, texto, botoes)) or "",
                     stories=self._stories())
        ok(r["ok"] and r["semana"] == "s20261026-1" and r["enviada"], r)
        ok(all(b["marca"] == "raiz" and "emoji" in b["regras"] for b in chamadas),
           "só o feed vai ao Designer, com as regras da Raiz")
        # 05/11, Matheus: "pelo menos 1 por semana com tom de humor" / "Falei p ter o meme": the humor Reel is made here,
        # with the meme inside, and the Designer only draws the other three
        ok(len(chamadas) == 3 and all(b.get("tom") is None for b in chamadas), "o Designer desenha só os outros 3")
        ok(s._povs == [POV], "o Reel de humor sai do gerador de meme com o roteiro da rotina")
        ps = s.carregar("s20261026-1")["propostas"]
        feed = [(p["data"], p["tipo"], p["hora"]) for p in ps[:4]]
        ok(feed == [("2026-10-27", "CARROSSEL", "19:00"), ("2026-10-28", "REELS", "19:00"),
                    ("2026-10-30", "CARROSSEL", "19:00"), ("2026-11-01", "REELS", "19:00")], f"ter/sex carrossel, qua/dom vídeo: {feed}")
        st = ps[4:]
        ok([p["data"] for p in st] == [f"2026-10-{d}" for d in range(27, 32)] + ["2026-11-01", "2026-11-02"]
           and all(p["hora"] == "18:30" and (p["n"] == 8 or (p["tipo"] == "STORY" and p["arquivos"])) for p in st), "um story por dia às 18h30")
        ok(ps[2]["critica"]["veredito"] == "reprova" and all(p["critica"]["veredito"] == "aprova" for p in st if p["n"] != 8),
           "a crítica vem junto de cada um, stories incluídos")
        # 11/11: the story that calls a post that is not ready waits: not drawn, not judged, not a reproval
        ok(ps[7].get("espera_post") and not ps[7]["arquivos"] and ps[7]["critica"]["veredito"] == "sem revisão"
           and "não ficou pronto" in ps[7]["critica"]["motivos"][0] and s._reprovadas(ps[7]) == 0,
           f"o story de sex 30/10 chama o carrossel reprovado desse dia e espera por ele: {ps[7]['critica']}")
        ok("espera o post do dia ficar pronto" in enviados[0][1], "o aviso diz que ele espera")
        ok(ps[1]["capa"].endswith("r2-capa.jpg"), "a imagem junto do vídeo vira a capa do Reel")
        ok(len(enviados) == 1, "uma mensagem só")
        login, texto, botoes = enviados[0]
        ok("4 no feed e 7 stories" in texto and "\n11. " in texto and "Story 18:30" in texto and "refazendo (Crítico: gancho fraco"
           in texto and "agendado" in texto, texto)
        # 04/11, Matheus: "eu não quero um agente para ficar esperando eu falar": a notice, no approval button
        ok(botoes == [], f"sem botão de aprovação: {botoes}")
        ok(r["agendados"] == [1, 2, 4, 5, 6, 7, 9, 10, 11] and len(c.carregar()["itens"]) == 9,
           f"o que o Crítico aprovou foi para a agenda: {r['agendados']}")
        ok([p["estado"] for p in s.carregar("s20261026-1")["propostas"] if p["n"] in (3, 8)] == ["proposta", "proposta"],
           "as reprovadas ficam abertas para o agente refazer")
        humor = s.carregar("s20261026-1")["propostas"][3]
        # the next week cannot repeat the scene (05/11: "n adianta mostrar msm coisa com outro meme")
        semana_que_vem = agora + 7 * 86400
        erro = s.propor(self._feed(humor=True), semana_que_vem, enviar=lambda *a: "", stories=self._stories())
        ok(not erro["ok"] and "cena \"caderno\"" in erro["erro"] and "whatsapp" in erro["erro"], f"cena repetida, não: {erro}")
        outra = [dict(p, pov=dict(POV_ZAP)) if p.get("tom") else p for p in self._feed(humor=True)]
        ok(s.propor(outra, semana_que_vem, enviar=lambda *a: "", stories=self._stories())["ok"], "outra cena, sim")
        # reproved: the humor Reel is redone with the next meme of the same search, still a humor Reel
        refeito = s._refazer_feed(c.especialistas(), "s20261026-1", humor, nova=False)
        ok(s._povs[-1]["meme"] == {"busca": "nazare confusa", "indice": 1} and refeito.get("tom") == "humor"
           and refeito["arquivos"][0].endswith("pov.mp4"), f"refazer troca o meme e continua humor: {s._povs[-1]}")
        ok(humor.get("tom") == "humor" and humor.get("pov") == POV and humor["tipo"] == "REELS"
           and humor["arquivos"][0].endswith("pov.mp4") and humor["capa"].endswith("capa.jpg"),
           f"o Reel de humor vai com o vídeo e a capa, e o roteiro fica guardado para refazer: {humor}")
        c2, s2, _ = self._semana(humor=True)
        sem_humor = [{k: v for k, v in p.items() if k != "tom"} for p in self._feed(humor=True)]
        erro = s2.propor(sem_humor, agora, enviar=lambda *a: "", stories=self._stories())["erro"]
        ok("1 post de humor" in erro and not s2.ultima(), f"semana sem humor é recusada e nada é gravado: {erro}")
        carrossel = [dict(p, tom="humor") if p["formato"] == "CARROSSEL" else p for p in sem_humor]
        erro = s2.propor(carrossel, agora, enviar=lambda *a: "", stories=self._stories())["erro"]
        ok("é um Reel" in erro, f"o post de humor é um Reel: {erro}")
        sem_meme = [dict(p, pov=dict(POV, meme={})) if p.get("tom") else p for p in self._feed(humor=True)]
        erro = s2.propor(sem_meme, agora, enviar=lambda *a: "", stories=self._stories())["erro"]
        ok("meme" in erro, f"sem meme, a semana volta com o motivo: {erro}")
        ok(not s2.propor(self._feed(humor=True)[:3], agora, enviar=lambda *a: "", stories=self._stories())["ok"], "menos de 4 no feed é recusado")
        tres = [dict(p, formato="CARROSSEL") for p in self._feed(humor=True)]
        erro = s2.propor(tres, agora, enviar=lambda *a: "", stories=self._stories())["erro"]
        ok("4 vaga(s) no feed" in erro and "ter 27/10 Carrossel" in erro and "qua 28/10 Reel" in erro, f"a mistura segue as vagas: {erro}")
        ok(not s2.propor(self._feed(humor=True), agora, enviar=lambda *a: "", stories=self._stories()[:5])["ok"], "7 stories")
        erro = s.propor(self._feed(humor=True), agora, enviar=lambda *a: "", stories=self._stories())["erro"]
        ok("1 vaga(s) no feed (sex 30/10 Carrossel)" in erro, f"o que já foi agendado sozinho não volta à proposta: {erro}")

    def t_semana_foto_vira_carrossel(self):
        # 08/11: the Gestor created a photo (IMAGE) for Sunday; no molde draws a single photo ("molde post não existe no
        # motor") and eight redos failed on it. The Designer is asked for a carousel, and the redo keeps the carousel.
        c, s, chamadas = self._semana(reprovar=())
        sid = "s20261106-9"
        with s._exclusivo():
            s._gravar({"id": sid, "criada_em": 0, "estado": "parcial", "login": "matheus", "propostas": []})
        p = s._item_feed(c.especialistas(), "", sid, 1, "IMAGE", "2026-11-08",
                         {"titulo": "Quanto vende e quanto sobra", "ideia": "tela de engenharia de cardápio",
                          "legenda": "Compare venda e sobra por prato, com valores de exemplo."})
        ok(chamadas[-1]["formato"] == "CARROSSEL", chamadas[-1])
        ok(p["formato_pedido"] == "CARROSSEL" and p["tipo"] == "CARROSSEL" and len(p["arquivos"]) == 3, p)
        velha = dict(p, formato_pedido="IMAGE", critica={"veredito": "reprova", "motivos": ["molde post não existe"]})
        nova = s._refazer_feed(c.especialistas(), sid, velha, nova=True)
        ok(chamadas[-1]["formato"] == "CARROSSEL" and "vaga de Carrossel" in chamadas[-1]["ideia"], chamadas[-1])
        ok(nova["formato_pedido"] == "CARROSSEL" and nova["tipo"] == "CARROSSEL", nova)

    def t_semana_nao_repete_o_molde_dos_vizinhos(self):
        # 08/11, Matheus: "Estao td igual os post": the briefing lists the neighbouring posts' moldes, and a piece that
        # still comes back with one of them is reproved (the agent redoes it)
        c, s, chamadas = self._semana(reprovar=())
        sid = "s20261106-8"
        with s._exclusivo():
            s._gravar({"id": sid, "criada_em": 0, "estado": "decidida", "login": "matheus", "propostas": [
                {"n": 1, "data": "2026-11-06", "estado": "agendada", "spec": {"motor": "molde", "molde": "passo-a-passo"}},
                {"n": 2, "data": "2026-11-25", "estado": "agendada", "spec": {"motor": "molde", "molde": "mito"}},
                {"n": 3, "data": "2026-11-07", "estado": "agendada", "spec": {"motor": "molde", "molde": "quiz"}}]})
        c.carregar = lambda: {"itens": [
            {"id": "a", "data": "2026-11-06", "tipo": "CARROSSEL", "estado": "publicada", "origem": {"semana": sid, "n": 1}},
            {"id": "b", "data": "2026-11-25", "tipo": "CARROSSEL", "estado": "pendente", "origem": {"semana": sid, "n": 2}},
            {"id": "x", "data": "2026-11-07", "tipo": "CARROSSEL", "estado": "cancelada", "origem": {"semana": sid, "n": 3}}]}
        # 11/11: a molde whose cover is a count ("3 passos", "3 erros que custam caro") takes the others like it along
        numeradas = ["faca-nao-faca", "passo-a-passo", "tipos-cliente"]
        ok(s._moldes_vizinhos("2026-11-08") == numeradas, s._moldes_vizinhos("2026-11-08"))
        ok(s._briefing("CARROSSEL", "2026-11-08", {})["evitar_moldes"] == numeradas, "o Designer recebe a lista")
        ok("evitar_moldes" not in s._briefing("CARROSSEL", "2026-10-01", {}), "sem vizinho, nada a evitar")
        repetido = {"spec": {"motor": "molde", "molde": "passo-a-passo"}, "arquivos": [], "falta": [],
                    "critica": {"veredito": "aprova", "motivos": [], "sugestoes": []}}
        p = s._item_feed(c.especialistas(), "", sid, 4, "CARROSSEL", "2026-11-08", {"titulo": "t", "ideia": "i"},
                         desenho=lambda: repetido)
        ok(p["critica"]["veredito"] == "reprova" and "molde passo-a-passo repetido" in p["critica"]["motivos"][0], p["critica"])

    def t_semana_sem_critico_nao_aprova_sozinha(self):
        c, s, _ = self._semana(esp=None)
        enviados = []
        feed = [dict(p, arquivos=["conteudo/semanas/x/a.jpg"]) for p in self._feed()]
        r = s.propor(feed, _ts(c, "2026-10-26", "07:50"), enviar=lambda l, t, b: enviados.append((t, b)) or "",
                     stories=self._stories())
        ok(r["ok"] and all(p["critico"] == "sem revisão" for p in r["propostas"]), r)
        texto, botoes = enviados[0]
        ok(texto.count("sem revisão do Crítico, não sai") == 7 and texto.count("espera o post do dia") == 4
           and "não está instalado" in texto and botoes == [], texto)
        ok(c.carregar()["itens"] == [] and s.carregar(r["semana"])["estado"] == "proposta", "nada aprovado sozinho")
        ok(s.passo_autonomo(_ts(c, "2026-10-26", "08:00"), avisar=enviados.append) is None and len(enviados) == 1,
           "sem o Crítico, o agente também não decide nada sozinho")
        # a Designer that breaks on one, and a story that cannot be drawn: they cannot be scheduled and say why
        c, s, _ = self._semana(quebrar=(4,))
        st = self._stories()
        st[0] = {"layout": "quebra", "manchete": "x"}
        r = s.propor(self._feed(), _ts(c, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=st)
        ps = s.carregar(r["semana"])["propostas"]
        ok(ps[3]["problema"].startswith("o Designer não entregou") and "render fora" in ps[3]["problema"], ps[3])
        ok(ps[4]["problema"].startswith("o story não foi desenhado") and not ps[4]["tipo"], ps[4])

    def t_semana_aprovado_pelo_critico_agendado_sem_ok(self):
        # 04/11, Matheus: "se já tem um crítico para ver o que passa e o que não passa, ele tem que decidir se posta":
        # what the Crítico approved goes into the agenda in the same call, nobody taps a button
        c, s, _ = self._semana()
        agora = _ts(c, "2026-10-26", "07:50")
        subidos, enviados = [], []
        r = s.propor(self._feed(), agora, enviar=lambda l, t, b: enviados.append((t, b)) or "", stories=self._stories(),
                     subir=lambda local, chave: subidos.append((local, chave)))
        ok(r["ok"] and r["agendados"] and enviados[0][1] == [], f"agendado sem o ok, sem botão: {r}")
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()]
        ok(any(e.get("para") == "pendente" and e["quem"].startswith("gestor: o Crítico aprovou") for e in diario),
           "o diário diz que foi o Crítico quem decidiu")
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        ok(len(itens) == 9 and not {"s20261026-1-3", "s20261026-1-8"} & set(itens),
           f"as reprovadas (e o story que chama a reprovada) ficam de fora do 'todas': {sorted(itens)}")
        for i in itens.values():
            ok(c._validar_item(i) == "" and i["estado"] == "pendente", f"formato da agenda: {i}")
            ok(all(a.startswith("conteudo/semanas/s20261026-1/") for a in i["arquivos"]), i["arquivos"])
            ok("liberado" not in i and i["origem"]["semana"] == "s20261026-1", i)
        ok(sum(1 for i in itens.values() if i["tipo"] == "STORY" and i["hora"] == "18:30") == 6, "os 6 stories na agenda")
        reel = itens["s20261026-1-2"]
        ok(reel["tipo"] == "REELS" and reel["capa"].endswith("r2-capa.jpg"), reel)
        ok(len(subidos) == sum(len(i["arquivos"]) + (1 if i.get("capa") else 0) for i in itens.values()), "cada arquivo subiu")
        ok((c.PASTA / "cache" / "s20261026-1-1" / "c1-1.jpg").exists(), "cópia local para o Crítico da publicação")
        # the daily publish (the gate's Crítico approves): the story that announces the carousel waits for it (03/11),
        # so 18:30 passes empty, the carousel goes at 19:00 and the story right after
        aprova = type("C", (), {"criticar": lambda self, t, m: {"veredito": "aprova"}})()
        api = ApiFalsa()
        ok(c.rodar(api, lambda t: None, _ts(c, "2026-10-27", "18:35"), dormir=lambda x: None, critico=aprova) is None,
           "às 18h30 o story que anuncia o carrossel espera")
        pub = c.rodar(api, lambda t: None, _ts(c, "2026-10-27", "19:05"), dormir=lambda x: None, critico=aprova)
        ok(pub["estado"] == "publicada" and any(x[2].get("media_type") == "CAROUSEL" for x in api.chamadas), "o carrossel do dia")
        api = ApiFalsa()
        pub = c.rodar(api, lambda t: None, _ts(c, "2026-10-27", "19:06"), dormir=lambda x: None, critico=aprova)
        ok(pub and pub["estado"] == "publicada" and any(x[2].get("media_type") == "STORIES" for x in api.chamadas), pub)
        from unittest import mock
        with mock.patch("time.time", return_value=agora):  # an old message's button still works and duplicates nothing
            de_novo = s.botao("matheus", "cs:matheus:s20261026-1:todas", subir=lambda *a: None)["mensagem"]
        ok(de_novo.startswith("Nada para agendar") and "Ainda abertas (o agente refaz sozinho as reprovadas): 3, 8" in de_novo,
           f"aprovar de novo não duplica: {de_novo}")
        ok(len(c.carregar()["itens"]) == 9, "nada duplicado")
        ok(s.botao("outra", "cs:matheus:s20261026-1:todas") == {}, "botão de outra pessoa não vale")

    def t_semana_refazer_so_algumas(self):
        # 27/10, Matheus ("Pode fazer"): redo only the reproved Reel and carousel, keeping the 7 he saw approved
        c, s, chamadas = self._semana(reprovar=(2,))  # the Reel of qua 28/10 is reproved
        r = s.propor(self._feed(), _ts(c, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())
        sid = r["semana"]
        antes = {p["n"]: p for p in s.carregar(sid)["propostas"]}
        ok(antes[6].get("espera_post") and antes[6]["critica"]["veredito"] == "sem revisão", "o story de qua chama o Reel reprovado e espera")
        enviados = []
        agora = _ts(c, "2026-10-26", "08:30")
        with s._exclusivo():  # what the proposal carries besides its content (11/11)
            d = s.carregar(sid)
            d["propostas"][1].update(criada_por="operador: teste", referencia={"id": "propria", "o_que_muda": "x"})
            s._gravar(d)
        r = s.refazer_propostas(sid, feed={"2": {"titulo": "Reel novo", "ideia": "gancho melhor", "legenda": "Legenda nova."}},
                                enviar=lambda login, texto, botoes: enviados.append((texto, botoes)) or "", agora=agora)
        ok(r["ok"] and sorted(x["n"] for x in r["refeitas"]) == [2, 6], r)
        depois = {p["n"]: p for p in s.carregar(sid)["propostas"]}
        ok(depois[2]["criada_por"] == "operador: teste" and depois[2]["referencia"]["id"] == "propria",
           "a proposta refeita à mão mantém quem criou, a referência e o que ela substitui")
        ok(chamadas[-1]["titulo"] == "Reel novo" and chamadas[-1]["data"] == "2026-10-28" and len(chamadas) == 5,
           "só o Reel volta ao Designer, no mesmo dia")
        ok(depois[2]["titulo"] == "Reel novo" and depois[2]["critica"]["veredito"] == "aprova" and depois[2]["hora"] == "19:00", depois[2])
        ok(depois[6]["critica"]["veredito"] == "aprova" and depois[6]["spec"]["story"]["manchete"] == "Story 2"
           and depois[6]["spec"]["story"]["imagem"].endswith("r5-capa.jpg"),
           f"o story que chama o Reel é julgado de novo, com a capa nova: {depois[6]}")
        ok(depois[2]["estado"] == "agendada" and depois[6]["estado"] == "agendada", "refeitas e aprovadas: entram sozinhas")
        ok(all(depois[n] == antes[n] for n in antes if n not in (2, 6)), "as outras ficam como estavam")
        ok(len(enviados) == 1 and enviados[0][0].startswith("Refiz 2, 6.") and enviados[0][1] == [], enviados)
        for erro in (s.refazer_propostas(sid, feed={"2": {"titulo": "x"}}),
                     s.refazer_propostas("s20261026-9", feed={"2": {}}),
                     s.refazer_propostas(sid)):
            ok(not erro["ok"], erro)
        c2, s2, _ = self._semana()
        sid2 = s2.propor(self._feed(), _ts(c2, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())["semana"]
        # he approves the reproved one by number while it is being redone: his decision stays, the redone one is dropped
        esp2 = c2.especialistas()
        desenhar = type(esp2).desenhar

        def aprova_no_meio(self, briefing):
            s2.aprovar(sid2, [3], quem="matheus", agora=_ts(c2, "2026-10-26", "08:00"), subir=lambda *a: None)
            return desenhar(self, briefing)
        type(esp2).desenhar = aprova_no_meio
        try:
            r = s2.refazer_propostas(sid2, feed={"3": {"titulo": "Carrossel novo", "ideia": "x", "legenda": "Legenda nova."}},
                                     enviar=lambda *a: "")
        finally:
            type(esp2).desenhar = desenhar
        p3 = next(p for p in s2.carregar(sid2)["propostas"] if p["n"] == 3)
        ok(p3["estado"] != "proposta" and p3["titulo"] == "Post 3" and not r["ok"],
           f"a aprovada no meio não é sobrescrita: {p3['estado']} {p3['titulo']} {r}")
        ok(sum(1 for i in c2.carregar()["itens"] if i["data"] == "2026-10-30" and i["tipo"] == "CARROSSEL") <= 1, "sem post dobrado")
        ok("mande-a em stories" in s2.refazer_propostas(sid2, feed={"8": {"titulo": "x"}}, enviar=lambda *a: "")["erro"],
           "story no lugar errado")

    def t_semana_refazer_com_ficha_pronta(self):
        # 27/10: the operator's own ficha goes to the Crítico as it is (julgar_ficha), not to the Designer
        c, s, chamadas = self._semana(reprovar=(2,))
        sid = s.propor(self._feed(), _ts(c, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())["semana"]
        esp = c.especialistas()
        julgadas = []
        type(esp).julgar_ficha = lambda self, briefing, spec: julgadas.append((briefing, spec)) or {
            "spec": spec, "arquivos": [], "falta": [], "video_pendente": True, "previa": [], "narracao": "n.m4a",
            "critica": {"veredito": "aprova", "motivos": [], "sugestoes": []}}
        try:
            r = s.refazer_propostas(sid, feed={"2": {"titulo": "Reel", "ideia": "x", "legenda": "Legenda nova.",
                                                     "spec": {"motor": "molde", "molde": "lanca-app", "formato": "reel",
                                                              "ficha": {"falas": ["Oi"]}}}}, enviar=lambda *a: "")
        finally:
            del type(esp).julgar_ficha
        ok(r["ok"] and len(chamadas) == 4 and julgadas[0][1]["molde"] == "lanca-app" and julgadas[0][0]["data"] == "2026-10-28",
           f"a ficha pronta vai ao Crítico, o Designer não é chamado: {len(chamadas)} {julgadas}")
        p2 = next(p for p in s.carregar(sid)["propostas"] if p["n"] == 2)
        ok(p2["spec"]["ficha"] == {"falas": ["Oi"]} and p2["video"]["molde"] == "lanca-app", p2)

    def t_semana_story_que_chama_o_post_do_dia(self):
        # 26/10: the 9h stories said "Veja o vídeo de hoje" for Reels whose render had failed, one about stock on a day
        # whose Reel was about iFood, and "o post de hoje" on a day with no post; the Crítico saw the story alone
        c, s, _ = self._semana(reprovar=(), quebrar=(2,))  # the Reel of qua 28/10 fails to render
        julgados, refeitos = [], []
        esp = c.especialistas()
        type(esp).criticar = lambda self, tipo, material: julgados.append(material) or {"veredito": "aprova", "motivos": []}
        type(esp).chamar = lambda self, papel, tarefa, material: refeitos.append(tarefa) or {"texto": "{}", "erro": ""}
        st = self._stories()  # ter post-novo, qua video-novo, qui bastidor, sex post-novo, sáb oferta, dom video-novo, seg dica
        r = s.propor(self._feed(), _ts(c, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=st)
        ps = {p["data"] + p["formato_pedido"]: p for p in s.carregar(r["semana"])["propostas"]}
        qua = ps["2026-10-28STORY"]
        ok(qua.get("espera_post") and not qua["arquivos"] and qua["critica"]["motivos"][0].startswith(
            "espera o post do dia: chama o Reel de qua 28/10, que não ficou pronto (o Designer não entregou"),
           f"o vídeo de hoje que não existe não vai sozinho: {qua['critica']}")
        ok(not refeitos, "reescrever o story não faz o Reel existir: não pede ao Designer")
        dom = ps["2026-11-01STORY"]
        ok(dom["critica"]["veredito"] == "aprova" and dom["spec"]["story"]["imagem"].endswith("r4-capa.jpg"),
           f"o story mostra a capa do Reel que chama, não só texto: {dom['spec']}")
        visto = next(m for m in julgados if m.get("legenda") == "Story 6")
        ok(visto["post_do_dia"] == {"tipo": "REELS", "titulo": "Post 4", "legenda": ps["2026-11-01REELS"]["legenda"]}
           and visto["layout"] == "video-novo", f"o Crítico vê o post que o story chama: {visto}")
        ter = next(m for m in julgados if m.get("legenda") == "Story 1")
        ok(ter["post_do_dia"]["tipo"] == "CARROSSEL" and s.carregar(r["semana"])["propostas"][4]["spec"]["story"]["imagem"]
           .endswith("c1-1.jpg"), "o post-novo leva o primeiro slide do carrossel")
        ok("post_do_dia" not in next(m for m in julgados if m.get("legenda") == "Story 3"), "bastidor não chama post")
        # a day with no post of that kind: says so; a post already in the agenda counts
        c2, s2, _ = self._semana(reprovar=())
        st2 = self._stories()
        st2[2] = {"layout": "video-novo", "manchete": "Story 3"}  # qui 29/10: no Reel that day
        ok(c2.agendar([dict(ITEM, id="ja", data="2026-11-02", hora="11:45", tipo="REELS", arquivos=["conteudo/x/v.mp4"],
                            legenda="Reel que já estava")], _ts(c2, "2026-10-26", "07:00"))["ok"], "Reel de seg na agenda")
        st2[6] = {"layout": "video-novo", "manchete": "Story 7"}
        st2[1], st2[5] = {"layout": "numero", "manchete": "Story 2"}, {"layout": "quiz", "manchete": "Story 6"}  # variety
        r2 = s2.propor(self._feed(), _ts(c2, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=st2)
        p2 = {p["data"] + p["formato_pedido"]: p for p in s2.carregar(r2["semana"])["propostas"]}
        ok(p2["2026-10-29STORY"]["critica"]["motivos"][0] == "espera o post do dia: chama o post do dia, mas qui 29/10 não tem Reel no feed",
           p2["2026-10-29STORY"]["critica"])
        # the Reel that was already in the agenda counts as the day's post; with no cover to show (its video is not on
        # this machine) the story waits instead of going out with half the art empty (11/11)
        ok(p2["2026-11-02STORY"].get("espera_post") and "ainda não tem capa" in p2["2026-11-02STORY"]["critica"]["motivos"][0],
           p2["2026-11-02STORY"]["critica"])
        post, falta = s2._post_do_dia({"layout": "video-novo"}, "2026-11-02", [])
        ok(post and post["tipo"] == "REELS" and not falta, "o Reel que já estava na agenda vale")

    # ---- 22/10, Matheus: "Se o crítico rejeita, automáticamente deveria ser refeito, e não logo antes de postar,
    # durante a etapa de criação"

    def t_semana_story_reprovado_e_refeito_na_criacao(self):
        c, s, _ = self._semana()
        pedidos, julgados = [], []

        class Esp:
            def desenhar(self, briefing):
                return {"spec": {"motor": "carrossel_raiz"}, "arquivos": [], "falta": ["sem arte"], "render": "",
                        "critica": {"veredito": "aprova", "motivos": [], "sugestoes": []}}

            def criticar(self, tipo, material):
                julgados.append(material["legenda"])
                if tipo == "story" and material["legenda"] == "Story 5":
                    return {"veredito": "reprova", "motivos": ["diz você não paga"]}
                return {"veredito": "aprova", "motivos": []}

            def chamar(self, papel, tarefa, material):
                pedidos.append((papel, tarefa, material))
                return {"texto": json.dumps({"layout": "oferta", "manchete": "Story 5 refeito", "senha": "x"}), "erro": ""}
        c.especialistas = lambda: Esp()
        r = s.propor(self._feed(), _ts(c, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())
        p5 = next(p for p in s.carregar(r["semana"])["propostas"] if p["legenda"].startswith("Story 5"))
        ok(len(pedidos) == 1 and pedidos[0][0] == "designer" and "diz você não paga" in pedidos[0][1], "o Designer refaz com o motivo")
        ok(p5["critica"]["veredito"] == "aprova" and p5["spec"]["story"] == {"layout": "oferta", "manchete": "Story 5 refeito"},
           f"a versão refeita é a que vai ao Matheus, só com campos do story: {p5}")
        ok(p5["arquivos"][0].endswith("story-9-r1.jpg") and Path(p5["arquivos"][0]).exists(), p5["arquivos"])
        # the Designer gives nothing usable: stays reproved after the tries, never approved by itself
        c2, s2, _ = self._semana()
        Esp.chamar = lambda self, papel, tarefa, material: {"texto": "não sei", "erro": ""}
        Esp.criticar = lambda self, tipo, material: {"veredito": "reprova" if tipo == "story" else "aprova", "motivos": ["fraco"]}
        c2.especialistas = lambda: Esp()
        r = s2.propor(self._feed(), _ts(c2, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())
        ok(all(p["critico"] == "reprova" for p in r["propostas"] if p["tipo"] == "STORY"), r["propostas"])
        # a redone story never points at a file outside the system's screens
        for fora in ({"layout": "bastidor", "manchete": "x", "tela": "/etc/passwd"}, {"layout": "dica", "imagem": "/root/a.jpg"}):
            Esp.chamar = lambda self, papel, tarefa, material, f=fora: {"texto": json.dumps(f), "erro": ""}
            ok(s2._refazer_story(Esp(), {"layout": "dica"}, {"motivos": ["x"]}, Path(tempfile.mkdtemp()) / "s.jpg") is None, fora)

    # ---- 04/11, Matheus: "Mas eu já falei que eu não quero um agente para ficar esperando eu falar. Ele tem que criar,
    # se já tem um crítico para ver o que passa e o que não passa, ele tem que decidir se posta, se não posta, as
    # decisões que tem que ser tomadas, etc., sem depender de mim."

    def _passos(self, s, agora, avisos, maximo=12):
        """passo_autonomo as the job loop runs it, with no Gestor answering: a proposal reproved twice waits up to
        semana.ESPERA_GESTOR_MIN for it (10/11), so the steps here are that far apart."""
        feitos = []
        for k in range(maximo):
            r = s.passo_autonomo(agora + (s.ESPERA_GESTOR_MIN + 1) * 60 * k, avisar=lambda t, b=None: avisos.append((t, b)))
            if r is None:
                return feitos
            feitos.append(r)
        raise Falha(f"o passo autônomo não parou: {feitos}")

    def t_autonomo_reprovado_e_refeito_e_agendado(self):
        c, s, chamadas = self._semana()  # the carrossel of sex 30/10 (3) is reproved; its story (8) calls it
        agora = _ts(c, "2026-10-26", "07:50")
        s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        avisos = []
        feitos = self._passos(s, agora + 600, avisos)
        ok([f["decisao"] for f in feitos] == ["refeita e agendada", "refeita e agendada"] and [f["n"] for f in feitos] == [3, 8],
           f"primeiro o post, depois o story que o chama: {feitos}")
        ok(len(chamadas) == 5 and "A versão anterior foi reprovada pelo Crítico: gancho fraco" in chamadas[-1]["ideia"]
           and chamadas[-1]["data"] == "2026-10-30", "o Designer refaz sabendo o motivo, na mesma vaga")
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        ok(itens["s20261026-1-3"]["estado"] == "pendente" and itens["s20261026-1-3"]["data"] == "2026-10-30"
           and "liberado" not in itens["s20261026-1-3"], f"refeito e aprovado: na agenda, sem liberação de ninguém")
        ok(itens["s20261026-1-8"]["tipo"] == "STORY" and len(itens) == 11, sorted(itens))
        ok(len(avisos) == 2 and all(b is None for _, b in avisos) and avisos[0][0].startswith("🧭 Conteúdo: refiz o carrossel de sex 30/10")
           and "agendado para sex 30/10 às 19:00" in avisos[0][0], f"só o aviso do resultado: {avisos}")
        ok(s.carregar("s20261026-1")["estado"] == "aprovada", "a semana fecha sozinha")
        # never two steps at once (the job loop and an operator run)
        c2, s2, _ = self._semana()
        s2.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        import fcntl
        with open(s2._pasta() / "autonomo.lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            ok(s2.passo_autonomo(agora + 600, avisar=lambda t: None) is None, "outro passo rodando: este espera a vez")
        ok(s2.passo_autonomo(agora + 600, avisar=lambda t: None)["n"] == 3, "solto, anda")

    def t_refacao_lenta_nao_escreve_por_cima_de_versao_mais_nova(self):
        # 11/11: a redo that took ten minutes wrote over a version judged again and rendered in between
        c, s, _ = self._semana()
        agora = _ts(c, "2026-10-26", "07:50")
        s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        sid = "s20261026-1"
        p = next(x for x in s.carregar(sid)["propostas"] if x["n"] == 3)
        with s._exclusivo():  # meanwhile somebody else redid it
            d = s.carregar(sid)
            d["propostas"][2].update(refeita=7, titulo="Versão mais nova")
            s._gravar(d)
        ok(not s._salvar_proposta(sid, dict(p, titulo="Versão atrasada"), base=p), "a versão atrasada não entra")
        ok(s.carregar(sid)["propostas"][2]["titulo"] == "Versão mais nova", "a mais nova fica")
        atual = s.carregar(sid)["propostas"][2]
        ok(s._salvar_proposta(sid, dict(atual, titulo="Refeita em cima da atual"), base=atual), "em cima da versão atual, entra")

    def t_autonomo_depois_de_n_falhas_decide_sem_perguntar(self):
        c, s, chamadas = self._semana(reprovar=tuple([3] + list(range(5, 60))))  # the carrossel never passes
        agora = _ts(c, "2026-10-26", "07:50")
        enviados = []
        s.propor(self._feed(), agora, enviar=lambda l, t, b: enviados.append((t, b)) or "", stories=self._stories())
        avisos = []
        feitos = self._passos(s, agora + 600, avisos)
        ok([f["decisao"] for f in feitos] == ["refeita, ainda reprovada"] * s.REFAZER_AUTO
           + ["nova ideia reprovada", "sem post", "refeita e agendada"], f"refaz N vezes, tenta outra ideia e decide: {feitos}")
        ok(len(chamadas) == 4 + s.REFAZER_AUTO + 1 and "Ideia NOVA" in chamadas[-1]["ideia"]
           and "diferente de \"Post 3\"" in chamadas[-1]["ideia"] and not chamadas[-1]["legenda"], chamadas[-1])
        p3, p8 = [p for p in s.carregar("s20261026-1")["propostas"] if p["n"] in (3, 8)]
        ok(p3["estado"] == "descartada" and "reprovou" in p3["decisao"], p3)
        # 11/11: it no longer becomes a "dica" every time: a layout that calls no post and that the variety rule
        # leaves free that day (qui is bastidor, sáb is oferta: neither their layout nor their look)
        novo = p8["spec"]["story"]["layout"]
        ok(p8["estado"] == "agendada" and novo not in s.CHAMA and novo not in ("bastidor", "oferta", "dica", "tela-zoom"),
           f"o story que chamava o carrossel troca de layout, não anuncia post que não existe: {p8['spec']}")
        ok(not any(i["data"] == "2026-10-30" and i["tipo"] == "CARROSSEL" for i in c.carregar()["itens"]), "o dia fica sem post")
        textos = [t for t, _ in avisos]
        ok(any("Decidi deixar o dia sem ele" in t and "sex 30/10" in t for t in textos), textos)
        ok(all(b is None for _, b in avisos) and not any("?" in t for t in textos), f"nenhuma pergunta: {textos}")
        ok(not any(b for _, b in enviados), "nenhum botão")
        diario = (c.PASTA / "diario.jsonl").read_text(encoding="utf-8")
        ok('"descartada": 3' in diario and '"refeita_auto": 3' in diario, "cada decisão no diário")
        # too close to its hour: no redo, the day is left free at once
        c2, s2, _ = self._semana()
        s2.propor(self._feed(), _ts(c2, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())
        av2 = []
        self._passos(s2, _ts(c2, "2026-10-30", "17:45"), av2)
        p3 = next(p for p in s2.carregar("s20261026-1")["propostas"] if p["n"] == 3)
        ok(p3["estado"] == "descartada" and "não dá tempo" in p3["decisao"] and "ficou de fora" in av2[0][0], (p3, av2))

    def t_autonomo_semana_antiga_so_pelo_operador(self):
        # s20261102-1 was proposed before 04/11 and sat waiting for his buttons: the operator hands it over (assumir)
        c, s, _ = self._semana()
        s.propor(self._feed(), _ts(c, "2026-10-26", "07:50"), enviar=lambda *a: "", stories=self._stories())
        velha = s.carregar("s20261026-1")
        velha.pop("autonomo")
        velha["estado"] = "proposta"
        for p in velha["propostas"]:
            p["estado"] = "proposta"
        s._gravar(velha)
        c._gravar({"itens": []})
        agora = _ts(c, "2026-10-28", "08:00")
        ok(s.passo_autonomo(agora, avisar=lambda t: None) is None, "semana de antes de 04/11: o passo não mexe sozinho")
        ok(not s.assumir("s20261026-1", agora)["ok"], "só o operador entrega a semana")
        c.AUTOR["quem"] = "operador: Matheus decidiu autonomia total do conteúdo em 04/11"
        r = s.assumir("s20261026-1", agora)
        c.AUTOR["quem"] = "agente"
        ok(r["ok"] and r["agendados"] == [2, 4, 6, 7, 9, 10, 11] and r["passados"] == [1, 5] and not r["descartados"]
           and r["abertas"] == [3, 8], r)
        avisos = []
        feitos = self._passos(s, agora + 60, avisos)
        ok([f["n"] for f in feitos] == [3, 8] and all(not b for _, b in avisos), f"e segue sozinha: {feitos} {avisos}")
        ok(not any("ficou de fora" in t for t, _ in avisos), "o que já tinha passado sai sem aviso")

    def t_caminho_normal_sem_botao_de_aprovacao(self):
        # every message of the normal path (week, redo, blocked at the hour, the Gestor) is a notice without buttons
        c, s, _ = self._semana(reprovar=tuple([3] + list(range(5, 60))))
        agora = _ts(c, "2026-10-26", "07:50")
        mensagens = []
        s.propor(self._feed(), agora, enviar=lambda l, t, b: mensagens.append((t, b)) or "", stories=self._stories())
        self._passos(s, agora + 600, mensagens)
        reprova = type("C", (), {"criticar": lambda self, t, m: {"veredito": "reprova", "motivos": ["tela cortada"]}})()
        # the post changed after it was approved (11/11: only then the Crítico judges it again at the hour)
        self._mexer(c, "s20261026-1-1", None, legenda="Legenda trocada depois da aprovação, com valores de exemplo.")
        c.rodar(ApiFalsa(), lambda t, b=None: mensagens.append((t, b)), _ts(c, "2026-10-27", "19:05"),
                dormir=lambda x: None, critico=reprova)
        ok(next(i for i in c.carregar()["itens"] if i["id"] == "s20261026-1-1")["estado"] == "bloqueada", "o Crítico segurou")
        ok(len(mensagens) >= 4 and all(not b for _, b in mensagens), f"nenhum botão: {[b for _, b in mensagens if b]}")
        for t, _ in mensagens:
            for proibido in ("Aprovar", "Publicar mesmo assim", "Escolher", "Como seguimos", "Preciso de você"):
                ok(proibido not in t, f"{proibido!r} em {t}")
        for nome in ("semana.py", "gestor.py", "conteudo.py"):
            fonte = (RAIZ / "helpers" / nome).read_text(encoding="utf-8")
            ok('"titulo": "🔓 Publicar mesmo assim"' not in fonte and '"titulo": "✅ Aprovar' not in fonte
               and "pedir_ao_matheus\": {" not in fonte, f"{nome}: nenhum botão de aprovação no código")

    def t_aprovado_na_criacao_nao_e_rejulgado(self):
        # 11/11, caso real: o carrossel de quarta (s20261109-1-13) foi aprovado pelo Crítico ao ser criado e, no dia
        # seguinte, a conferência antecipada o reprovou com a mesma régua ("o Cérebro não confirma") e o dia ficou
        # sem post. Aprovado e sem mudança: só as regras fixas; nunca outro sorteio do Crítico.
        c, s, chamadas = self._semana(reprovar=())
        agora = _ts(c, "2026-10-26", "07:50")
        s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        julgou = []
        reprova = type("C", (), {"criticar": lambda self, t, m: julgou.append(t) or {
            "veredito": "reprova", "motivos": ["A legenda afirma algo que o Cérebro não confirma"]}})()
        c.especialistas = lambda: None
        item = next(i for i in c.carregar()["itens"] if i["id"] == "s20261026-1-3")
        ok(c.aprovado_na_criacao(item), "aprovado na criação e sem mudança")
        r = None
        for _ in range(12):  # the advance check over the pending posts
            r = c.conferir_antes(_ts(c, "2026-10-29", "08:00"), critico=reprova, baixar=lambda l, d: Path(d).write_bytes(b"x"))
            if r and r["id"] == "s20261026-1-3":
                break
        ok(r and r["veredito"] == "aprova" and not julgou, f"não chamou o Crítico de novo: {r} {julgou}")
        item = next(i for i in c.carregar()["itens"] if i["id"] == "s20261026-1-3")
        ok(item["conferido"]["veredito"] == "aprova" and "não mudou" in item["conferido"]["motivo"], item["conferido"])
        # a fixed rule still holds: a caption that breaks it is reproved by code
        mudou = dict(next(i for i in c.carregar()["itens"] if i["id"] == "s20261026-1-1"), legenda="outra legenda")
        ok(not c.aprovado_na_criacao(mudou), "legenda trocada depois da aprovação: julga de novo")

    def _arquivo_falso(self):
        return {"url": lambda chave: "https://s3/" + chave,
                "baixar": lambda link, caminho: Path(caminho).write_bytes(b"\xff\xd8 " + link.encode())}

    def t_gestor_nao_muda_data_marcada_pelo_operador(self):
        # 07/12, Matheus: "Isso precisa ser revisado, todos!" (o gestor levou 5 posts do plano dele para ter/qua/sex/dom)
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        ok(c.agendar([CARR, dict(CARR, id="sex", data="2026-10-16")], agora)["ok"], "agenda")
        c.AUTOR["quem"] = "gestor: dia de carrossel"
        ok(c.remarcar("sex", "2026-10-18", "19:00", "plano", agora)["ok"], "sem marca do operador, o gestor remarca")
        c.AUTOR["quem"] = "operador: plano do Matheus"
        ok(c.remarcar("ter-frases", "2026-10-15", "19:30", "plano do Matheus de 04/12", agora)["ok"], "o operador marca")
        c.AUTOR["quem"] = "gestor: quarta não é dia de carrossel"
        r = c.remarcar("ter-frases", "2026-10-20", "19:00", "plano", agora)
        ok(not r["ok"] and "operador" in r["erro"], f"o gestor não muda o que o operador marcou: {r}")
        r = c.trocar_datas("ter-frases", "sex", "plano", agora)
        ok(not r["ok"] and "operador" in r["erro"], f"nem por troca: {r}")
        c.AUTOR["quem"] = "operador: de novo"
        ok(c.remarcar("ter-frases", "2026-10-20", "19:00", "Matheus pediu", agora)["ok"], "o operador muda")

    def t_peca_reservada_pelo_matheus_ninguem_mexe(self):
        # 10/12, Matheus: "Tem lembrar o hermes de n postar nada nesses dias, substituir por esses posts" (campanha Raiz
        # 2.0 de 11 a 15/12, artes do operador; o Hermes só publica)
        c, g = self._gestor()
        agora = _ts(c, "2026-11-02", "10:00")
        c.AUTOR["quem"] = "gestor: tentando reservar"
        ok(not c.reservar("car-sex", "campanha")["ok"], "só o operador reserva")
        c.AUTOR["quem"] = "operador: campanha do Matheus"
        ok(c.reservar("car-sex", "campanha Raiz 2.0 do Matheus")["ok"], "o operador reserva")
        item = next(i for i in c.carregar()["itens"] if i["id"] == "car-sex")
        ok(item.get("reservado") and item.get("fixado"), f"reservada e com dia fixo: {item}")
        # the Gestor's helpers refuse
        c.AUTOR["quem"] = "gestor: o Crítico reprovou"
        for nome, r in (("cancelar", c.cancelar("car-sex", "reprovado")),
                        ("segurar", c.segurar("car-sex", "reprovado")),
                        ("remarcar", c.remarcar("car-sex", "2026-11-07", "19:00", "plano", agora)),
                        ("trocar_datas", c.trocar_datas("car-sex", "car-ter", "plano", agora)),
                        ("refeito", c.refeito("car-sex", ["conteudo/x/1.jpg", "conteudo/x/2.jpg"], "refiz"))):
            ok(not r["ok"] and "reservada pelo Matheus" in r["erro"], f"{nome}: {r}")
        # and the Gestor's model is refused before acting, nothing else goes on the day
        itens = c.carregar()["itens"]
        for a in ({"acao": "cancelar", "item": "car-sex", "motivo": "m"}, {"acao": "segurar", "item": "car-sex", "motivo": "m"},
                  {"acao": "trocar", "item_a": "car-ter", "item_b": "car-sex", "motivo": "m"}):
            _, rec = g.validar([a], itens, agora)
            ok(rec and "reservada pelo Matheus" in rec[0]["erro"], f"{a['acao']}: {rec}")
        criar = {"acao": "criar", "data": "2026-11-06", "formato": "REELS", "titulo": "x", "ideia": "y", "motivo": "m"}
        _, rec = g.validar([dict(criar, substitui="car-sex")], itens, agora)
        ok(rec and "não se substitui" in rec[0]["erro"], rec)
        _, rec = g.validar([criar], itens, agora)
        ok(rec and "já tem feed" in rec[0]["erro"], f"o dia não recebe outro post: {rec}")
        ok(g._item(item, agora).get("reservado_pelo_matheus"), "o gestor vê que é do Matheus")
        # the advance check never redoes it
        refez = []
        r = c.conferir_antes(_ts(c, "2026-11-05", "20:00"), critico=type("C", (), {"criticar": staticmethod(
            lambda *x: {"veredito": "reprova", "motivos": ["m"]})})(), refazer=lambda it, cr: refez.append(it) or {"ok": True},
            url=lambda chave: "https://s3/" + chave, baixar=lambda l, d: Path(d).write_bytes(b"x"))
        ok(r and r["id"] == "car-sex" and not refez and "operador" in r["erro"], f"não refaz: {r} {refez}")
        # the operator still can
        c.AUTOR["quem"] = "operador: Matheus mudou de ideia"
        ok(c.remarcar("car-sex", "2026-11-06", "19:00", "Matheus pediu 19h", agora)["ok"], "o operador mexe")
        # 10/12, Matheus: "faça algo mais profissional, melhor ter a narração de sempre": the operator swaps the
        # reserved Reel for the new version, cover included, and the next check judges the new files
        c.reservar("reel-qua", "campanha Raiz 2.0 do Matheus")
        c.AUTOR["quem"] = "gestor: o Crítico reprovou"
        r = c.refeito("reel-qua", ["conteudo/v3/r.mp4"], "refiz", capa="conteudo/v3/r-capa.jpg")
        ok(not r["ok"] and "reservada pelo Matheus" in r["erro"], f"o gestor não troca: {r}")
        c.AUTOR["quem"] = "operador: versão narrada"
        ok(not c.refeito("car-sex", ["conteudo/v3/1.jpg", "conteudo/v3/2.jpg"], "x", capa="conteudo/v3/c.jpg")["ok"],
           "capa só em Reel")
        r = c.refeito("reel-qua", ["conteudo/v3/r.mp4"], "versão narrada", capa="conteudo/v3/r-capa.jpg",
                      ficha=dict(FICHA, titulo="Raiz 2.0 narrado"))
        reel = next(i for i in c.carregar()["itens"] if i["id"] == "reel-qua")
        ok(r["ok"] and reel["arquivos"] == ["conteudo/v3/r.mp4"] and reel["capa"] == "conteudo/v3/r-capa.jpg"
           and reel["ficha"]["titulo"] == "Raiz 2.0 narrado" and reel.get("reservado"), f"trocado, ainda reservado: {r} {reel}")
        # 23/12, Matheus: "parece que falta terminar o conteúdo até o final": the new version may bring its caption too
        antes = next(i for i in c.carregar()["itens"] if i["id"] == "car-sex")["legenda"]
        novas = ["conteudo/v4/1.jpg", "conteudo/v4/2.jpg"]
        ok(not c.refeito("car-sex", novas, "x", legenda="com emoji \U0001f600")["ok"], "a legenda nova passa pela mesma conferência")
        ok(c.refeito("car-sex", novas, "x")["ok"] and next(i for i in c.carregar()["itens"] if i["id"] == "car-sex")["legenda"] == antes,
           "sem legenda nova, a de antes fica")
        ok(c.refeito("car-sex", novas, "com o resultado", legenda="Legenda nova. Chama no WhatsApp.")["ok"]
           and next(i for i in c.carregar()["itens"] if i["id"] == "car-sex")["legenda"] == "Legenda nova. Chama no WhatsApp.", "legenda trocada")

    def t_o_critico_recebe_o_catalogo_da_funcao(self):
        # 23/12: "essas funções não estão confirmadas no catálogo fornecido": o portão não mandava o catálogo
        c = _modulo()
        item = {"id": "x-cat", "tipo": "CARROSSEL", "arquivos": [], "legenda": "x", "origem": {"funcionalidade": "contas-a-pagar-e-receber"}}
        ok("compras recebidas geram as contas a pagar" in c.material_do_post(item)[1]["catalogo"], "o catálogo da função vai junto")
        ok("catalogo" not in c.material_do_post(dict(item, origem={}))[1], "sem função conhecida, nada")

    def t_dia_de_festa_tem_post_da_data_e_de_manha(self):
        # 23/12, Matheus: "Dia 24 é noite de Natal ... o ideal seria algum post natalino, inclusive mais cedo"
        s = self._semana(funcionalidades=True)[1]
        for dia in ("2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01"):
            ok(s.hora_do_dia(dia, "CARROSSEL") <= "10:00" and s.hora_do_dia(dia, "STORY") <= "11:00", f"{dia} sai de manhã")
            ok(s.conferir_funcionalidades([(dia, {"titulo": "Feliz Natal"})], [(dia, {"layout": "frase"})]) == "", f"{dia} não pede função")
        ok(s.hora_do_dia("2026-12-23", "IMAGE") == s.HORA and s.hora_do_dia("2026-12-23", "STORY") == s.HORA_STORY, "dia comum, hora comum")
        ok("diga qual funcionalidade" in s.conferir_funcionalidades([("2026-12-23", {"titulo": "x"})], []), "dia comum pede função")
        nomes = [n for _, n, _ in s.datas_na_janela(dt.date(2026, 12, 24), dt.date(2026, 12, 25))]
        ok(nomes == ["Véspera de Natal", "Natal"], nomes)

    def t_telas_sem_marca_de_cliente(self):
        # 23/12, Matheus: "tem um desses posts aí que tem a logo da mama, que não deve aparecer"
        indice = (Path(__file__).resolve().parents[1] / "story" / "telas" / "indice.json").read_text(encoding="utf-8")
        ok("mamma" not in indice.lower(), "nenhuma tela do banco mostra a marca de um cliente")

    def t_story_que_chama_o_post_e_refeito_quando_o_post_muda(self):
        # 07/12, Matheus: "A último story falou q o carrossel mostrava uma coisa e a postagem foi outra". O story de
        # 06/12 tinha a capa do carrossel planejado ("4 erros"); o carrossel foi trocado e o story saiu igual.
        c = _modulo()
        st = {"id": "st-chama", "ficha": FICHA, "data": "2026-10-15", "hora": "18:30", "tipo": "STORY",
              "arquivos": ["conteudo/st/chama.jpg"], "legenda": "Onde o estoque vaza",
              "origem": {"semana": "s1", "n": 9, "titulo": "post-novo: Onde o estoque vaza"}}
        ok(c.agendar([CARR, st], _ts(c, "2026-10-13", "10:00"))["ok"], "carrossel e story que chama ele")
        julgados, refeitos = [], []

        class Critico:
            def criticar(self, tipo, material):
                julgados.append(tipo)
                return {"veredito": "aprova", "motivos": []}
        arq, agora = self._arquivo_falso(), _ts(c, "2026-10-14", "10:00")
        while c.conferir_antes(agora, Critico(), **arq):
            pass
        ok(not c.carregar()["itens"][1].get("post_mudou"), "sem troca, nada marcado")
        c.AUTOR["quem"] = "operador: troca do carrossel"
        ok(c.cancelar("ter-frases", "substituído por ter-novo")["ok"], "o carrossel é trocado")
        ok(c.agendar([dict(CARR, id="ter-novo", arquivos=["conteudo/n/1.jpg", "conteudo/n/2.jpg"])], agora)["ok"], "o novo entra")
        story = next(i for i in c.carregar()["itens"] if i["id"] == "st-chama")
        ok(story["post_mudou"]["era"] == "ter-frases" and "conferido" not in story, f"o story fica marcado: {story}")
        ok("ter-novo" in c.post_do_story_mudou(story), c.post_do_story_mudou(story))

        def refazer(item, critica):
            refeitos.append((item["id"], critica))
            return c.refeito(item["id"], ["conteudo/st/chama-novo.jpg"], "com o post novo")
        crit = Critico()
        resultados = []
        while True:
            r = c.conferir_antes(agora, crit, refazer, **arq)
            if not r:
                break
            resultados.append(r)
        ok(refeitos and refeitos[0][0] == "st-chama" and refeitos[0][1]["post_mudou"] and not refeitos[0][1]["sem_post"],
           f"o story é refeito com o post de agora, sem sorteio do Crítico na versão velha: {refeitos} {resultados}")
        story = next(i for i in c.carregar()["itens"] if i["id"] == "st-chama")
        ok(not story.get("post_mudou") and story["arquivos"] == ["conteudo/st/chama-novo.jpg"]
           and story["conferido"]["veredito"] == "aprova", f"refeito, a marca sai e a versão nova é julgada: {story}")
        # remarcar: o post sai do dia; o story que ficou não sai na hora (nem com aprovação antiga)
        c2 = _modulo()
        c2.AUTOR["quem"] = "operador: teste"
        ok(c2.agendar([CARR, st], _ts(c2, "2026-10-13", "10:00"))["ok"], "agenda")
        ok(c2.remarcar("ter-frases", "2026-10-17", "19:00", "dia de carrossel", _ts(c2, "2026-10-13", "10:00"))["ok"], "post muda de dia")
        story = next(i for i in c2.carregar()["itens"] if i["id"] == "st-chama")
        ok(story["post_mudou"]["era"] == "ter-frases" and "nenhum" in c2.post_do_story_mudou(story), story)
        ok(c2.remarcar("ter-frases", "2026-10-15", "11:45", "volta", _ts(c2, "2026-10-13", "10:00"))["ok"], "post volta")
        story = next(i for i in c2.carregar()["itens"] if i["id"] == "st-chama")
        ok(c2.post_do_story_mudou(story) == "", "o post de volta é o mesmo: o story pode sair")
        while c2.conferir_antes(_ts(c2, "2026-10-14", "10:00"), Critico(), **self._arquivo_falso()):
            pass
        story = next(i for i in c2.carregar()["itens"] if i["id"] == "st-chama")
        ok(not story.get("post_mudou") and story["conferido"]["veredito"] == "aprova", f"a marca cai na conferência: {story}")
        # o story que muda de dia encontra outro post lá (12/12: o story do olhômetro ficou sem o carrossel)
        c4 = _modulo()
        c4.AUTOR["quem"] = "operador: teste"
        ok(c4.agendar([CARR, dict(CARR, id="sab", data="2026-10-17"), dict(st, data="2026-10-16")],
                      _ts(c4, "2026-10-13", "10:00"))["ok"], "agenda")
        ok(c4.remarcar("st-chama", "2026-10-17", "18:30", "junto do carrossel", _ts(c4, "2026-10-13", "10:00"))["ok"], "story muda")
        story = next(i for i in c4.carregar()["itens"] if i["id"] == "st-chama")
        ok(story["post_mudou"]["era"] == "" and "sab" in c4.post_do_story_mudou(story), story)
        # na hora, story marcado nunca sai
        c3 = _modulo()
        c3.AUTOR["quem"] = "operador: teste"
        ok(c3.agendar([CARR, dict(st, hora="12:00")], _ts(c3, "2026-10-13", "10:00"))["ok"], "agenda")
        r = c3.rodar(ApiFalsa(), lambda t: None, _ts(c3, "2026-10-15", "11:46"))
        ok(r and r["id"] == "ter-frases" and r["estado"] == "publicada", f"o carrossel sai: {r}")
        with c3._exclusivo():
            d = c3.carregar(); s3 = next(i for i in d["itens"] if i["id"] == "st-chama")
            s3["post_mudou"] = {"era": "outro", "motivo": "teste"}; c3._gravar(d)
        r = c3.rodar(ApiFalsa(), lambda t: None, _ts(c3, "2026-10-15", "12:05"))
        ok(r and r["id"] == "st-chama" and r["estado"] == "bloqueada" and "foi feito para o post outro" in r["motivo"], r)

    def t_conferencia_antecipada_aprova_e_vale_na_hora(self):
        c = _modulo()
        story = {"id": "st", "ficha": FICHA, "data": "2026-10-15", "hora": "09:00", "tipo": "STORY", "arquivos": ["conteudo/st/a.jpg"],
                 "legenda": "qua: dica"}
        longe = dict(ITEM, id="longe", data="2026-10-18", tipo="CARROSSEL", arquivos=["conteudo/l/1.jpg", "conteudo/l/2.jpg"])
        ok(c.agendar([CARR, story, longe], _ts(c, "2026-10-13", "10:00"))["ok"], "agenda")
        julgados = []

        class Critico:
            veredito = "aprova"

            def criticar(self, tipo, material):
                julgados.append((tipo, list(material["imagens"])))
                return {"veredito": self.veredito, "motivos": [] if self.veredito == "aprova" else ["fraco"]}
        crit, arq = Critico(), self._arquivo_falso()
        agora = _ts(c, "2026-10-14", "10:00")
        r1 = c.conferir_antes(agora, crit, **arq)
        r2 = c.conferir_antes(agora, crit, **arq)
        ok((r1["id"], r2["id"]) == ("st", "ter-frases") and c.conferir_antes(agora, crit, **arq) is None,
           f"um por vez, o mais próximo primeiro, e só o que ainda não foi julgado: {r1} {r2}")
        ok(len(julgados) == 2 and len(julgados[1][1]) == 9, "o Crítico vê as 9 imagens baixadas para o cache")
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        ok("conferido" not in itens["longe"], "fora das 36 h ainda não é julgado")
        ok(itens["ter-frases"]["conferido"]["veredito"] == "aprova" and itens["ter-frases"]["conferido"]["impressao"]
           == c.impressao(itens["ter-frases"]), itens["ter-frases"].get("conferido"))
        # at the hour the earlier approval of the same files is the gate: no last-minute surprise
        class Quebra:
            def criticar(self, tipo, material):
                raise AssertionError("não devia julgar de novo")
        pub = c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-15", "09:05"), dormir=lambda x: None, critico=Quebra())
        ok(pub["estado"] == "publicada" and pub["portao"] == "o Crítico aprovou na conferência antecipada", pub)
        # a file changed after the check: the approval no longer fits, the gate judges again
        (c.PASTA / "cache" / "ter-frases" / "3.jpg").write_bytes(b"\xff\xd8 outra arte")
        crit.veredito = "reprova"
        pub = c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-15", "11:50"), dormir=lambda x: None, critico=crit)
        ok(pub["estado"] == "bloqueada", f"arte trocada depois da aprovação é julgada de novo: {pub}")
        ok(any('"conferido": "aprova"' in l for l in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()),
           "fica no diário")

    def t_conferencia_reprova_refaz_ou_avisa_cedo(self):
        c = _modulo()
        ok(c.agendar([CARR], _ts(c, "2026-10-13", "10:00"))["ok"], "agenda")
        vereditos = ["reprova", "aprova"]

        class Critico:
            def criticar(self, tipo, material):
                v = vereditos.pop(0) if vereditos else "reprova"
                return {"veredito": v, "motivos": [] if v == "aprova" else ["slide 3 cortado"]}
        refeitos, avisos = [], []

        def refazer(item, critica):
            refeitos.append(critica["motivos"])
            n = len(refeitos)
            novos = [f"conteudo/r{n}/{k}.jpg" for k in (1, 2)]
            return c.refeito(item["id"], novos, "refeito pelo Designer")
        arq, agora = self._arquivo_falso(), _ts(c, "2026-10-14", "10:00")
        r = c.conferir_antes(agora, Critico(), refazer, lambda t, b=None: avisos.append((t, b)), **arq)
        it = c.carregar()["itens"][0]
        ok(r["refeito"] and refeitos == [["slide 3 cortado"]] and it["arquivos"] == ["conteudo/r1/1.jpg", "conteudo/r1/2.jpg"]
           and it["refeitas"] == 1 and "conferido" not in it and not avisos, f"reprovado: refeito sozinho, sem avisar: {r} {it}")
        r = c.conferir_antes(agora, Critico(), refazer, avisos.append, **arq)
        ok(r["veredito"] == "aprova" and c.carregar()["itens"][0]["conferido"]["veredito"] == "aprova", "a versão nova é julgada")
        # cannot be redone (made outside the weekly routine): 04/11, no question and no "Publicar mesmo assim" button;
        # the journal line is an event for the Gestor, who decides and tells Matheus what it did
        c2 = _modulo()
        c2.agendar([CARR], _ts(c2, "2026-10-13", "10:00"))
        nao = lambda item, critica: {"ok": False, "erro": "foi feito fora da rotina da semana"}
        r = c2.conferir_antes(agora, Critico(), nao, lambda t, b=None: avisos.append((t, b)), **arq)
        ok(not r["refeito"] and not avisos, f"nada vai ao Matheus: {r} {avisos}")
        ev = [json.loads(l) for l in (c2.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()][-1]
        ok(ev.get("conferido") == "reprova" and "fora da rotina" in ev.get("nao_refez", ""), ev)
        ok(c2.conferir_antes(agora, Critico(), nao, avisos.append, **arq) is None and not avisos, "julga uma vez só")
        ok(c2.carregar()["itens"][0]["estado"] == "pendente", "continua pendente: o portão da hora ainda decide")
        # always reproved: at most REFAZER_MAX redos, then the notice
        c3 = _modulo()
        c3.agendar([CARR], _ts(c3, "2026-10-13", "10:00"))
        vereditos[:] = []
        sempre = lambda item, critica: c3.refeito(item["id"], [f"conteudo/x{item.get('refeitas', 0)}/{k}.jpg" for k in (1, 2)], "x")
        avisos.clear()
        rs = [c3.conferir_antes(agora, Critico(), sempre, lambda t, b=None: avisos.append(t), **arq) for _ in range(4)]
        ok([x and x.get("refeito") for x in rs[:3]] == [True, True, False] and rs[3] is None and not avisos
           and "já refiz 2 vezes" in rs[2]["erro"], f"{rs} {avisos}")
        # the Crítico down is not a reproval: nothing redone, nothing said, judged again next pass
        c5 = _modulo()
        c5.agendar([CARR], _ts(c5, "2026-10-13", "10:00"))
        class Fora:
            def criticar(self, tipo, material):
                raise TimeoutError("proxy")
        refeitos.clear(); avisos.clear()
        r = c5.conferir_antes(agora, Fora(), refazer, avisos.append, **arq)
        ok(r["veredito"] == "erro" and not refeitos and not avisos and "conferido" not in c5.carregar()["itens"][0], r)
        # released by Matheus: not judged ahead
        c4 = _modulo()
        c4.agendar([dict(CARR, liberado={"por": "matheus"})], _ts(c4, "2026-10-13", "10:00"))
        ok(c4.conferir_antes(agora, Critico(), nao, avisos.append, **arq) is None, "liberado não passa pela conferência")

    def t_semana_refaz_item_da_agenda(self):
        c, s, _ = self._semana()
        agora = _ts(c, "2026-10-26", "07:50")
        s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())  # the approved ones go in by themselves
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        st = next(i for i in itens.values() if i["tipo"] == "STORY")

        class Esp:
            def chamar(self, papel, tarefa, material):
                return {"texto": json.dumps({"layout": "dica", "manchete": "Confere a nota"}), "erro": ""}

            def criticar(self, tipo, material):
                return {"veredito": "aprova", "motivos": []}
        c.especialistas = lambda: Esp()
        subidos = []
        r = s.refazer_item(st, {"motivos": ["layout errado"]}, subir=lambda local, chave: subidos.append(chave))
        novo = next(i for i in c.carregar()["itens"] if i["id"] == st["id"])
        ok(r["ok"] and novo["arquivos"] == subidos and subidos[0].startswith("conteudo/semanas/s20261026-1/")
           and (c.PASTA / "cache" / st["id"] / subidos[0].rsplit("/", 1)[-1]).exists(), f"story refeito na agenda: {r} {novo}")
        p = next(x for x in s.carregar("s20261026-1")["propostas"] if x["id"] == st["id"])
        ok(p["refeita"] == 1 and p["spec"]["story"]["manchete"] == "Confere a nota", "a semana guarda a versão nova")
        reel = next(i for i in itens.values() if i["tipo"] == "REELS")
        ok("cancela e cria outro" in s.refazer_item(reel, {"motivos": ["x"]})["erro"], "Reel agendado: o gestor cria outro")
        sem_ficha = {k: v for k, v in CARR.items() if k != "ficha"}
        ok("não tem ficha" in s.refazer_item(sem_ficha, {"motivos": ["x"]})["erro"], "post sem ficha: não sabe refazer")
        # 06/11: a dica refeita não pode virar "post-novo" (chamaria para o feed um post que não existe)
        chamada = {"layout": "post-novo", "manchete": "O carrossel de hoje está no feed", "chamada": "Acesse o feed"}
        Esp.chamar = lambda self, papel, tarefa, material: {"texto": json.dumps(chamada), "erro": ""}
        r = s.refazer_item(novo, {"motivos": ["fraco"]}, subir=lambda *a: None)
        ok(not r["ok"] and "campos válidos" in r["erro"], f"dica não vira chamada para o feed: {r}")
        ok(next(i for i in c.carregar()["itens"] if i["id"] == st["id"])["arquivos"] == subidos, "a dica fica como estava")
        Esp.chamar = lambda self, papel, tarefa, material: {"texto": json.dumps({"layout": "dica", "manchete": "Confere a nota"}), "erro": ""}
        Esp.criticar = lambda self, tipo, material: {"veredito": "reprova", "motivos": ["ainda fraco"]}
        r = s.refazer_item(novo, {"motivos": ["x"]}, subir=lambda *a: None)
        ok(not r["ok"] and "também foi reprovada: ainda fraco" in r["erro"], r)

    def t_ficha_obrigatoria_e_anotada(self):
        # 24/10: s2-expectativa (feito à mão) foi reprovado e o agente não tinha a ficha para refazer
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        sem = {k: v for k, v in ITEM.items() if k != "ficha"}
        r = c.agendar([sem], agora)
        ok(not r["ok"] and "sem ficha" in r["erro"], f"post sem ficha nem semana é recusado: {r}")
        ok("sem fonte" in c.agendar([dict(ITEM, ficha={"brief": "x"})], agora)["erro"], "ficha precisa da fonte")
        ok("falas" in c.agendar([dict(ITEM, ficha=dict(FICHA, falas=[{"inicio": 3, "fim": 1, "texto": "x"}]))], agora)["erro"],
           "falas com tempo errado")
        ok("desconhecidos" in c.agendar([dict(ITEM, ficha=dict(FICHA, outra=1))], agora)["erro"], "campo inventado")
        ok(c.agendar([dict(sem, origem={"semana": "s20261026-1", "n": 1})], agora)["ok"], "post da semana: a proposta é a ficha")
        # a post scheduled before the ficha existed gets one; the Crítico judges it again with it
        d = c.carregar()
        d["itens"].append(dict(sem, id="antigo", data="2026-10-14", estado="pendente", avisado_reprova=False,
                               conferido={"impressao": "x", "veredito": "reprova", "motivo": "fala x tela"}))
        c._gravar(d)
        ok(not c.anotar_ficha("antigo", {"brief": "x"}, "teste")["ok"], "ficha incompleta não entra")
        ok(not c.anotar_ficha("antigo", FICHA, "")["ok"], "sem motivo não")
        r = c.anotar_ficha("antigo", dict(FICHA, falas=[{"inicio": 0.2, "fim": 2.5, "texto": "Oi"}]), "feito no kit")
        it = next(i for i in c.carregar()["itens"] if i["id"] == "antigo")
        ok(r["ok"] and r["julga_de_novo"] and "conferido" not in it and it["avisado_reprova"] and it["ficha"]["fonte"]
           and it["data"] == "2026-10-14" and it["arquivos"] == ITEM["arquivos"], f"ficha nova, julga de novo: {r} {it}")
        ok('"ficha": "nova"' in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8"), "fica no diário")
        tipo, mat = c.material_do_post(it)
        ok(mat["brief"] == FICHA["brief"], "o Crítico lê o brief da ficha")

    def t_narracao_com_tempos_medidos(self):
        # 24/10: o Gemini escrevia os segundos adiantados 4 a 6 s e o Crítico reprovou um Reel sincronizado
        c = _modulo()
        pasta = c.PASTA / "cache" / "r"
        pasta.mkdir(parents=True)
        audio = pasta / "narracao.mp3"
        audio.write_bytes(b"mp3")
        reel = dict(ITEM, id="r", ficha=dict(FICHA, falas=[{"inicio": 18.0, "fim": 20.3, "texto": "Com 40% eu levo."}]))
        geminis = []
        c._OUVIR = lambda caminho: geminis.append(caminho) or "[13.3s] Com 40% eu levo."
        c._TRANSCREVER = lambda caminho: "[13.5s a 14.7s] Deixe em consignação?\n[18.0s a 20.3s] Com 40% eu levo."
        n = c.narracao_do_video(reel, audio)
        ok(n.startswith("tempos medidos no áudio") and "[18.0s a 20.3s] Com 40% eu levo." in n and not geminis,
           f"o tempo vem medido no áudio, não do Gemini: {n}")
        c._TRANSCREVER = lambda caminho: 1 / 0
        n = c.narracao_do_video(reel, audio)
        ok(n.startswith("tempos da ficha") and "[18.0s a 20.3s]" in n and not geminis, f"sem whisper, as falas da ficha: {n}")
        ok(not re.search("[—–]", n), "sem travessão: a regra fixa do Crítico reprova qualquer um no material")
        ok(c.narracao_do_video(dict(ITEM, id="r", roteiro="Oi."), audio) == "Oi." and not geminis, "roteiro do post")
        n = c.narracao_do_video(dict(ITEM, id="r"), audio)
        ok(n.startswith("(tempos aproximados") and "não reprove" in n and geminis, f"Gemini só no fim, avisado: {n}")
        c._TRANSCREVER = lambda caminho: ""
        ok(c.narracao_do_video(dict(ITEM, id="r"), audio) == c.SEM_FALA, "vídeo sem fala: diz que não há fala")

    def t_audio_velho_do_cache_e_tirado_de_novo(self):
        # 11/12: raiz2-d1-reels reprovado por "nenhuma fala ouvida": o áudio no cache era da primeira versão do post
        # (só música) e o vídeo narrado que entrou depois nunca teve o áudio tirado de novo
        c = _modulo()
        pasta = c.PASTA / "cache" / "r"
        pasta.mkdir(parents=True)
        audio, video = pasta / "narracao.mp3", pasta / "pov.mp4"
        audio.write_bytes(b"musica")
        video.write_bytes(b"narrado")
        os.utime(audio, (1000, 1000))
        os.utime(video, (2000, 2000))
        rodados, ouvidos = [], []
        antes = c._rodar
        c._rodar = lambda cmd, timeout=120: rodados.append(cmd) or ""
        c._TRANSCREVER = lambda caminho: ouvidos.append(caminho) or "[0.5s a 2.0s] Chegou o Raiz 2.0."
        try:
            n = c.narracao_do_video(dict(ITEM, id="r"), audio)
            ok(len(rodados) == 1 and str(video) in rodados[0] and rodados[0][-1] == str(audio),
               f"vídeo mais novo que o áudio: tira o áudio de novo: {rodados}")
            ok("Chegou o Raiz 2.0" in n, f"e ouve o áudio novo: {n}")
            os.utime(audio, (3000, 3000))
            rodados.clear()
            c.narracao_do_video(dict(ITEM, id="r"), audio)
            ok(rodados == [], "áudio já tirado deste vídeo: não tira de novo")
        finally:
            c._rodar = antes

    def t_refaz_pela_ficha(self):
        # 24/10: post feito fora da rotina, com ficha, é refeito pelo agente sozinho
        c, s, chamadas = self._semana()
        agora = _ts(c, "2026-10-13", "10:00")
        campos = {"layout": "dica", "manchete": "Antiga"}
        st = {"id": "st-ficha", "data": "2026-10-14", "hora": "09:00", "tipo": "STORY", "arquivos": ["conteudo/st/a.jpg"],
              "legenda": "dica", "ficha": dict(FICHA, story=campos)}
        car = dict(CARR, id="car-ficha", data="2026-10-15")
        ok(c.agendar([st, car], agora)["ok"], "agenda")
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        esp = c.especialistas()
        type(esp).chamar = lambda self, papel, tarefa, material: {"texto": json.dumps({"layout": "dica", "manchete": "Nova"}),
                                                                   "erro": ""}
        subidos = []
        r = s.refazer_item(itens["st-ficha"], {"motivos": ["manchete fraca"]}, subir=lambda l, ch: subidos.append(ch))
        novo = next(i for i in c.carregar()["itens"] if i["id"] == "st-ficha")
        ok(r["ok"] and novo["arquivos"] == subidos and subidos[0].startswith("conteudo/semanas/refeitos/st-ficha/")
           and novo["ficha"]["story"]["manchete"] == "Nova" and novo["ficha"]["fonte"] == FICHA["fonte"]
           and (c.PASTA / "cache" / "st-ficha" / subidos[0].rsplit("/", 1)[-1]).exists(), f"story pela ficha: {r} {novo}")
        r = s.refazer_item(itens["car-ficha"], {"motivos": ["slide 3 cortado"]}, subir=lambda *a: None)
        novo = next(i for i in c.carregar()["itens"] if i["id"] == "car-ficha")
        ok(r["ok"] and len(novo["arquivos"]) == 3 and "slide 3 cortado" in chamadas[-1]["ideia"]
           and FICHA["brief"] in chamadas[-1]["ideia"] and novo["ficha"]["spec"] == {"motor": "carrossel_raiz"},
           f"carrossel só com o brief: o Designer desenha de novo sabendo o motivo: {r} {chamadas[-1]}")
        # 07/12: story que chama o post, refeito porque o post do dia mudou: vai com o post de AGORA (título e capa)
        chama = {"layout": "post-novo", "manchete": "4 erros que custam caro", "imagem": "/velho/capa.jpg"}
        st2 = dict(st, id="st-chama", data="2026-10-15", legenda="post-novo", ficha=dict(FICHA, story=chama),
                   origem={"titulo": "post-novo: 4 erros"})
        ok(c.agendar([st2], agora)["ok"], "story que chama o carrossel do dia 15")
        capa = c.PASTA / "cache" / "car-ficha" / "1.jpg"
        capa.parent.mkdir(parents=True, exist_ok=True)
        capa.write_bytes(b"\xff\xd8 capa nova")
        with c._exclusivo():
            d = c.carregar(); next(i for i in d["itens"] if i["id"] == "car-ficha")["arquivos"][0] = "conteudo/n/1.jpg"; c._gravar(d)
        vistos = []

        def designer(self, papel, tarefa, material):
            vistos.append((tarefa, dict(material["story"])))
            return {"texto": json.dumps({"layout": "post-novo", "manchete": "Visão geral do estoque"}), "erro": ""}
        type(esp).chamar = designer
        r = s.refazer_item(next(i for i in c.carregar()["itens"] if i["id"] == "st-chama"),
                           {"motivos": ["o post do dia mudou"], "post_mudou": True}, subir=lambda *a: None)
        ok(vistos and vistos[0][1]["imagem"] == str(capa) and str(CARR["legenda"])[:30] in vistos[0][0],
           f"o Designer refaz com a capa e o texto do post de agora: {r} {vistos[:1]}")
        type(esp).chamar = lambda self, papel, tarefa, material: {"texto": json.dumps({"layout": "dica", "manchete": "Nova"}),
                                                                   "erro": ""}
        so_brief = dict(st, id="st-brief", data="2026-10-16", ficha=FICHA)
        ok(c.agendar([so_brief], agora)["ok"], "agenda story só com brief")
        r = s.refazer_item(so_brief, {"motivos": ["x"]}, subir=lambda *a: None)
        novo = next(i for i in c.carregar()["itens"] if i["id"] == "st-brief")
        ok(r["ok"] and novo["ficha"]["story"]["manchete"] == "Nova", f"story só com o brief: o Designer escreve os campos: {r}")
        reel = dict(ITEM, ficha=dict(FICHA, fonte="erp-saas feat/video-raiz-expectativa"))
        erro = s.refazer_item(reel, {"motivos": ["x"]})["erro"]
        ok("cria outro" in erro and "feat/video-raiz-expectativa" in erro, f"Reel: o gestor cria outro e diz a origem: {erro}")

    def t_conferencia_resolve_sem_mensagem(self):
        c = _modulo()
        ok(c.agendar([CARR], _ts(c, "2026-10-13", "10:00"))["ok"], "agenda")
        vereditos = ["reprova", "aprova"]

        class Critico:
            def criticar(self, tipo, material):
                v = vereditos.pop(0)
                return {"veredito": v, "motivos": [] if v == "aprova" else ["fala x tela"]}
        avisos, arq, agora = [], self._arquivo_falso(), _ts(c, "2026-10-14", "10:00")
        nao = lambda item, critica: {"ok": False, "erro": "Reel"}
        r = c.conferir_antes(agora, Critico(), nao, avisos.append, **arq)
        ok(r["veredito"] == "reprova" and not avisos, f"04/11: a reprovação é com o gestor, não com o Matheus: {avisos}")
        ok(c.anotar_ficha("ter-frases", dict(FICHA, brief="melhor"), "operador: ficha")["julga_de_novo"], "julga de novo")
        r = c.conferir_antes(agora, Critico(), nao, avisos.append, **arq)
        ok(r["veredito"] == "aprova" and not avisos, f"resolvido sem mensagem: {avisos}")
        ok(not c.carregar()["itens"][0]["avisado_reprova"], "a marca sai")

    def t_semana_video_sai_quando_o_critico_aprova_a_previa(self):
        # 22/10, Matheus: "Leve" (the agent makes the Reels too). 04/11 replaced decision #39 (his ear first): the Crítico
        # judges the preview and narration, and an approved one becomes the video by itself
        c, s, _ = self._semana(video_pendente=True)
        agora = _ts(c, "2026-10-26", "07:50")
        enviados, lancados = [], []
        s._enviar_ponte = lambda login, texto, botoes: enviados.append(texto) or ""
        s.iniciar_video = lambda sid, n: lancados.append((sid, n))
        r = s.propor(self._feed(), agora, enviar=lambda l, t, b: enviados.append(t) or "", stories=self._stories())
        ps = s.carregar("s20261026-1")["propostas"]
        reel = ps[1]
        ok(reel["tipo"] == "REELS" and reel["arquivos"] == [] and reel["estado"] == "gerando_video"
           and reel["video"]["estado"] == "na_fila" and not reel["problema"], reel)
        ok(r["gerando_video"] == [2, 4] and lancados == [("s20261026-1", 2), ("s20261026-1", 4)], r)
        ok("Ouça a narração" not in enviados[0] and "o vídeo está sendo feito" in enviados[0], enviados[0])
        ok(next(p for p in s.ver("s20261026-1")["propostas"] if p["n"] == 2)["narracao"].endswith("narracao2.m4a"),
           "\"mostra a 2\" tem o áudio")
        ok(sorted(i["id"] for i in c.carregar()["itens"] if i["tipo"] == "REELS") == [], "nenhum Reel na agenda ainda")
        # the background render: the approved ficha goes to the moldes, and the video goes into the agenda by itself
        spec = importlib.util.spec_from_file_location("video_fila_teste", RAIZ / "helpers" / "video_fila.py")
        vf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vf)
        pedidos = []

        class Motor:
            def renderizar_molde(self, molde, formato, ficha, previa=False, saida=None, timeout=0, processos=0):
                pedidos.append((molde, formato, ficha, previa, processos))
                Path(saida).mkdir(parents=True, exist_ok=True)
                (Path(saida) / "video.mp4").write_bytes(b"video")
                return [str(Path(saida) / "video.mp4")], ""
        s.c().AUTOR["quem"] = "teste"
        from unittest import mock
        relogio = mock.patch("time.time", return_value=agora)  # concluir_video uses the real clock (29/10 on: "já passou")
        relogio.start()
        try:
            self._renderizar_semana(vf, s, c, Motor, pedidos, enviados)
        finally:
            relogio.stop()

    def _renderizar_semana(self, vf, s, c, Motor, pedidos, enviados):
        """The background render of t_semana_video_so_depois_da_aprovacao (run with the clock on the week's Monday)."""
        r = vf.gerar("s20261026-1", 2, semana=s, esp=Motor())
        ok(r["ok"] and pedidos == [("lanca-app", "reel", {"_marca": "raiz", "falas": ["Oi"]}, False, 2)], (r, pedidos))
        item = next(i for i in c.carregar()["itens"] if i["id"] == "s20261026-1-2")
        ok(item["tipo"] == "REELS" and item["arquivos"][0].endswith("video.mp4") and c._validar_item(item) == "", item)
        ok("ficou pronto" in enviados[-1] and "qua 28/10" in enviados[-1], enviados[-1])
        # a failed render is kept and told, never scheduled
        quebrado = type("M", (), {"renderizar_molde": lambda self, *a, **k: ([], "o render falhou (código 1)")})
        relancados = []
        s.iniciar_video = lambda sid, n: relancados.append(n)
        r = vf.gerar("s20261026-1", 4, semana=s, esp=quebrado())
        p4 = s.carregar("s20261026-1")["propostas"][3]
        # 11/11: a render that fails (voice, timeout) is tried once more before the day loses its video
        ok(not r["ok"] and r.get("render_de_novo") and relancados == [4] and p4["estado"] == "gerando_video"
           and p4["video"]["estado"] == "na_fila", f"a primeira falha do render tenta de novo: {r} {p4['video']}")
        r = vf.gerar("s20261026-1", 4, semana=s, esp=quebrado())
        p4 = s.carregar("s20261026-1")["propostas"][3]
        ok(not r["ok"] and p4["estado"] == "erro" and "render falhou" in p4["erro"] and "não entrou na agenda" in enviados[-1], p4)
        ok(not vf.gerar("s20261026-1", 2, semana=s, esp=Motor())["ok"], "um vídeo já agendado não é refeito")

    def t_semana_ordem_explicita_dele_ainda_vale(self):
        # 04/11: nobody waits for him, but his own word still overrides (a reproved one by number) and old buttons work
        c, s, _ = self._semana()
        agora = _ts(c, "2026-10-26", "07:50")

        def sobe(local, chave):  # one that fails to upload is not scheduled, the others go
            if "/r4" in chave:
                raise RuntimeError("proxy fora do ar")
        r = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories(), subir=sobe)
        p4 = s.carregar("s20261026-1")["propostas"][3]
        ok(4 not in r["agendados"] and p4["estado"] == "erro" and "não subiu" in p4["erro"] and 5 in r["agendados"], (r, p4))
        r = s.botao("matheus", "cs:matheus:s20261026-1:algumas")
        ok("aprovar_semana" in r["conversa"] and "s20261026-1" in r["conversa"] and "Não aprove nenhum outro" in r["conversa"], r)
        r = s.aprovar("s20261026-1", "3", quem="matheus (pela conversa)", agora=agora, subir=lambda *a: None)
        ok(r["ok"] and r["agendados"] == [3], r)
        itens = {i["id"]: i for i in c.carregar()["itens"]}
        lib = itens["s20261026-1-3"]["liberado"]
        ok(lib["por"] == "matheus (pela conversa)" and "gancho fraco" in lib["critica"], f"a decisão dele fica registrada: {lib}")
        ok("liberado" not in itens["s20261026-1-2"], "só a reprovada leva a liberação")
        semana = s.carregar("s20261026-1")
        ok(semana["estado"] == "parcial" and [p["n"] for p in semana["propostas"] if p["estado"] == "proposta"] == [8], semana["estado"])
        ok("Ainda abertas (o agente refaz sozinho as reprovadas): 8" in r["texto"], r["texto"])
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()]
        ok(any(e.get("item") == "s20261026-1-3" and e.get("para") == "pendente" and e["quem"].startswith("matheus") for e in diario),
           "o diário diz quem aprovou")
        # the gate does not block what he already decided, even if the Crítico still reproves
        reprova = type("C", (), {"criticar": lambda self, t, m: {"veredito": "reprova", "motivos": ["gancho fraco"]}})()
        pub = c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-30", "19:05"), dormir=lambda x: None, critico=reprova)
        ok(pub["estado"] == "publicada" and pub["portao"].startswith("liberado por matheus"), pub)
        # an old "Refazer" button: the old message's buttons stop working; the new version proposes only for free days
        ok("propor_semana" in s.botao("matheus", "cs:matheus:s20261026-1:refazer")["conversa"], "refazer pede o que mudar")
        ok("já foi decidida" in s.botao("matheus", "cs:matheus:s20261026-1:todas")["mensagem"], "semana refeita não aprova")
        erro = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())["erro"]
        ok("1 vaga(s) no feed (dom 01/11 Reel)" in erro, f"não empurra post para a semana seguinte: {erro}")
        r2 = s.propor(self._feed()[1:2], agora, enviar=lambda *a: "", stories=self._stories()[:1])
        ok(r2["ok"] and r2["semana"] == "s20261026-2", r2)
        ok([(p["data"], p["tipo"]) for p in r2["propostas"]] == [("2026-11-01", "REELS"), ("2026-10-30", "STORY")],
           f"só as vagas livres: {r2['propostas']}")
        ok(not s.aprovar("s20261026-1", None, agora=agora, subir=lambda *a: None)["ok"], "versão velha recusa")

    def t_portao_bloqueia_reprova(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        api, avisos = ApiFalsa(), []
        vistos = []

        class Critico:
            def criticar(self, tipo, material):
                vistos.append((tipo, material))
                return {"veredito": "reprova", "motivos": ["tem emoji\nna capa", "fala com o consumidor"], "sugestoes": []}
        r = c.rodar(api, lambda t, b=None: avisos.append((t, b)), _ts(c, "2026-10-14", "11:50"), dormir=lambda x: None,
                    critico=Critico())
        ok(r["estado"] == "bloqueada" and api.chamadas == [], f"reprovado não chega à Meta: {r} {api.chamadas}")
        ok(vistos[0][0] == "post" and vistos[0][1]["legenda"] == ITEM["legenda"], "o Crítico vê a legenda")
        texto, botoes = avisos[0]
        ok("não saiu" in texto and "tem emoji na capa; fala com o consumidor" in texto and "\n" not in texto
           and "gestor" in texto, f"avisa com os motivos numa linha: {texto}")
        ok(botoes is None, f"04/11: sem botão de \"Publicar mesmo assim\": {botoes}")
        it = c.carregar()["itens"][0]
        ok(it["estado"] == "bloqueada" and "reprovou" in it["bloqueio"], "fica na agenda como bloqueada")
        ok(c.devido(_ts(c, "2026-10-14", "12:30")) is None and c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "12:30"),
                                                                        critico=Critico()) is None, "não tenta de novo sozinho")
        ok(c.agenda_proxima(1, _ts(c, "2026-10-14", "13:00"))["dias"][0]["itens"][0]["estado"] == "bloqueada", "a agenda mostra")
        ok(not c.agendar([dict(ITEM, id="outro")], _ts(c, "2026-10-14", "13:00"))["ok"], "o dia continua ocupado")
        # without especialistas the post goes as before
        c2 = _modulo()
        c2.agendar([ITEM], _ts(c2, "2026-10-13", "10:00"))
        ok(c2.rodar(ApiFalsa(), lambda t: None, _ts(c2, "2026-10-14", "11:50"), dormir=lambda x: None)["portao"]
           == "sem Crítico instalado", "sem o plugin, publica como antes")

    def t_portao_falha_fechado(self):
        class Quebra:
            def criticar(self, tipo, material):
                raise TimeoutError("modelo não respondeu")

        class Estranho:
            def criticar(self, tipo, material):
                return {"veredito": "talvez"}

        def nao_carrega():
            raise SyntaxError("arquivo pela metade")
        for nome, critico in (("exceção", Quebra()), ("sem veredito", Estranho()), ("não carrega", "carregador")):
            c = _modulo()
            if critico == "carregador":
                c.especialistas, critico = nao_carrega, c._PADRAO
            c.agendar([FOTO], _ts(c, "2026-10-13", "10:00"))
            api, avisos = ApiFalsa(), []
            r = c.rodar(api, avisos.append, _ts(c, "2026-10-17", "11:50"), dormir=lambda x: None, critico=critico)
            ok(r["estado"] == "bloqueada" and api.chamadas == [], f"{nome}: nunca publica com o portão em erro: {r}")
            ok(avisos and "s3-foto" in avisos[0] and "não saiu" in avisos[0], f"{nome}: {avisos}")

    def t_liberar_pelo_matheus(self):
        c = _modulo()
        c.agendar([ITEM], _ts(c, "2026-10-13", "10:00"))
        quebra = type("C", (), {"criticar": lambda self, t, m: (_ for _ in ()).throw(TimeoutError("fora"))})()
        c.rodar(ApiFalsa(), lambda t: None, _ts(c, "2026-10-14", "11:50"), dormir=lambda x: None, critico=quebra)
        ok(not c.liberar("seg-pov", "")["ok"], "sem motivo não libera")
        spec = importlib.util.spec_from_file_location("semana_teste_lib", RAIZ / "helpers" / "semana.py")
        s = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(s)
        s._C["fixo"] = c
        ok(s.botao("outra", "cs:matheus:seg-pov:liberar") == {}, "botão de outra pessoa não vale")
        r = s.botao("matheus", "cs:matheus:seg-pov:liberar")
        ok(r["mensagem"].startswith("🔓 Liberado"), r)
        it = c.carregar()["itens"][0]
        ok(it["estado"] == "pendente" and it["liberado"]["por"] == "matheus (botão)" and "falhou" in it["liberado"]["bloqueio"], it)
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()]
        ok(any(e.get("para") == "pendente" and e.get("de") == "bloqueada" and e["quem"].startswith("matheus") for e in diario),
           "o diário registra a liberação e quem")
        api = ApiFalsa()
        pub = c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "12:10"), dormir=lambda x: None, critico=quebra)
        ok(pub["estado"] == "publicada", f"liberado sai no mesmo dia, sem perguntar ao Crítico de novo: {pub}")
        ok(not c.liberar("seg-pov", "de novo")["ok"], "publicado não se libera")
        ok(c.AUTOR["quem"] == "agente", "liberar devolve o autor")

    def t_arquivos_do_post_do_dia(self):
        c = _modulo()
        c.agendar([CARR], _ts(c, "2026-10-13", "10:00"))
        links, baixados = [], []
        def url(chave):
            links.append(chave); return f"https://s3/{chave}?assinado"
        def baixar(link, caminho):
            baixados.append(link); Path(caminho).write_bytes(b"jpg")
        r = c.baixar_post("2026-10-15", url, baixar)
        ok(r["ok"] and r["tipo"] == "CARROSSEL" and len(r["arquivos"]) == 9 and r["legenda"] == CARR["legenda"], r)
        ok(all(Path(a).exists() and "/cache/ter-frases/" in a for a in r["arquivos"]), "arquivos baixados no disco do agente")
        ok(links == CARR["arquivos"], "pelo link assinado de cada arquivo do S3")
        c.baixar_post("2026-10-15", url, baixar)
        ok(len(baixados) == 9, "já baixado não baixa de novo")
        ok(not c.baixar_post("2026-10-16", url, baixar)["ok"], "dia sem post: diz que não tem")
        ok(c.carregar()["itens"][0]["estado"] == "pendente", "só leitura: não muda o post")
        fonte = (RAIZ / "tools" / "conteudo.py").read_text(encoding="utf-8")
        ok('acao == "arquivos"' in fonte and "baixar_post" in fonte, "a ferramenta oferece a ação")

    def t_foto_unica_valida(self):
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        ok(c._validar_item(FOTO) == "", "uma .jpg do S3 é foto válida")
        ok(c._validar_item(dict(FOTO, arquivos=["conteudo/s3/a.JPEG"])) == "", ".jpeg também")
        ruins = {"mp4": dict(FOTO, arquivos=["conteudo/s3/a.mp4"]), "png": dict(FOTO, arquivos=["conteudo/s3/a.png"]),
                 "duas": dict(FOTO, arquivos=["conteudo/s3/a.jpg", "conteudo/s3/b.jpg"]), "nenhuma": dict(FOTO, arquivos=[]),
                 "fora do S3": dict(FOTO, arquivos=["/tmp/a.jpg"]), "capa": dict(FOTO, capa="conteudo/s3/capa.jpg"),
                 "capa_ms": dict(FOTO, capa_ms=1500), "emoji": dict(FOTO, legenda="Pedidos 🍔"),
                 "minúsculo": dict(FOTO, tipo="image"), "desconhecido": dict(FOTO, tipo="FOTO")}
        for nome, it in ruins.items():
            ok(c._validar_item(it) != "", f"foto inválida passou: {nome}")
            ok(c.agendar([it], agora)["ok"] is False, f"agendar recusa: {nome}")
        ok(c.carregar()["itens"] == [], "nada inválido entrou")
        ok(c.agendar([FOTO], agora)["ok"], "foto válida agenda")
        it = c.carregar()["itens"][0]
        ok(it["tipo"] == "IMAGE" and it["arquivos"] == FOTO["arquivos"] and "capa" not in it, it)
        ok(c.agenda_proxima(7, _ts(c, "2026-10-17", "09:00"))["dias"][0]["itens"][0]["tipo"] == "IMAGE", "a agenda mostra o tipo")

    def t_publica_foto_unica_uma_vez(self):
        c = _modulo()
        c.agendar([FOTO], _ts(c, "2026-10-13", "10:00"))
        api, avisos = ApiFalsa(), []
        r = c.rodar(api, avisos.append, _ts(c, "2026-10-17", "11:45"), dormir=lambda s: None)
        ok(r["estado"] == "publicada" and r["media_id"] == "C2", r)
        criar = [x for x in api.chamadas if x[0] == "POST" and x[1] == "IG1/media"]
        ok(len(criar) == 1, f"um único contêiner: {criar}")
        ok(criar[0][2] == {"image_url": "https://s3/conteudo/semana3/ifood/foto.jpg?assinado", "caption": FOTO["legenda"]},
           f"só image_url + caption (sem media_type, is_carousel_item, children, share_to_feed, vídeo): {criar[0][2]}")
        ok(("GET", "C1", {"fields": "status_code"}) in api.chamadas, "espera a Meta processar antes de publicar")
        pubs = [x for x in api.chamadas if x[1] == "IG1/media_publish"]
        ok(pubs == [("POST", "IG1/media_publish", {"creation_id": "C1"})], f"publica uma vez o contêiner: {pubs}")
        ok(not avisos, "deu certo: sem aviso")
        ok(c.rodar(api, avisos.append, _ts(c, "2026-10-17", "12:30"), dormir=lambda s: None) is None, "não publica de novo")
        ok(len([x for x in api.chamadas if x[1] == "IG1/media_publish"]) == 1, "sem publicação duplicada")

    def t_foto_unica_falhas(self):
        casos = {"criar": (ApiFalsa(falhar_em="IG1/media"), "falhou", "permissão negada"),
                 "processar": (ApiFalsa(status="ERROR"), "falhou", "recusou"),
                 "publicar": (ApiFalsa(falhar_em="media_publish"), "incerta", "caiu a conexão")}
        for nome, (api, estado, msg) in casos.items():
            c = _modulo()
            c.agendar([FOTO], _ts(c, "2026-10-13", "10:00"))
            avisos = []
            r = c.rodar(api, avisos.append, _ts(c, "2026-10-17", "11:50"), dormir=lambda s: None)
            ok(r["estado"] == estado and msg in r["erro"], f"{nome}: {r}")
            ok(avisos and avisos[0].startswith("pendente:"), f"{nome}: avisa")
            ok(c.devido(_ts(c, "2026-10-17", "13:00")) is None, f"{nome}: não repete sozinho")
            pubs = [x for x in api.chamadas if x[1] == "IG1/media_publish"]
            ok(len(pubs) == (1 if nome == "publicar" else 0), f"{nome}: publicação chamada {len(pubs)}x")

    def t_tipo_desconhecido_nao_vira_carrossel(self):
        c = _modulo()
        api = ApiFalsa()
        for tipo in ("FOTO", "IMAGEM", "", None, "image"):
            try:
                c.preparar(dict(FOTO, tipo=tipo), api, dormir=lambda s: None)
                ok(False, f"tipo {tipo!r} foi aceito")
            except ValueError:
                pass
        ok(api.chamadas == [], f"nada foi criado na Meta: {api.chamadas}")
        # a corrupted calendar entry with an unknown type fails before Meta and never goes out as a carousel
        c.agendar([FOTO], _ts(c, "2026-10-13", "10:00"))
        d = c.carregar(); d["itens"][0]["tipo"] = "FOTO"; c._gravar(d)
        r = c.rodar(api, lambda t: None, _ts(c, "2026-10-17", "11:50"), dormir=lambda s: None)
        ok(r["estado"] == "falhou" and "tipo desconhecido" in r["erro"] and api.chamadas == [], r)

    def t_reel_e_carrossel_sem_mudanca(self):
        c = _modulo()
        agora = _ts(c, "2026-10-13", "10:00")
        c.agendar([dict(ITEM, capa="conteudo/semana2/capa-pov.jpg"), CARR], agora)
        api = ApiFalsa()
        c.rodar(api, lambda t: None, _ts(c, "2026-10-14", "11:50"), dormir=lambda s: None)
        ok(api.chamadas[0][2] == {"media_type": "REELS", "video_url": "https://s3/conteudo/semana1/pov.mp4?assinado",
                                  "caption": ITEM["legenda"], "share_to_feed": "true",
                                  "cover_url": "https://s3/conteudo/semana2/capa-pov.jpg?assinado"}, api.chamadas[0])
        api = ApiFalsa()
        c.rodar(api, lambda t: None, _ts(c, "2026-10-15", "11:50"), dormir=lambda s: None)
        criar = [x[2] for x in api.chamadas if x[0] == "POST" and x[1] == "IG1/media"]
        ok(criar[:9] == [{"image_url": f"https://s3/conteudo/semana1/frases/{i}.jpg?assinado", "is_carousel_item": "true"}
                         for i in range(1, 10)], "telas do carrossel iguais a antes")
        ok(criar[9] == {"media_type": "CAROUSEL", "children": ",".join(f"C{i}" for i in range(1, 10)),
                        "caption": CARR["legenda"]}, criar[9])
        for n, bom in ((1, False), (2, True), (10, True), (11, False)):
            it = dict(CARR, arquivos=[f"conteudo/x/{i}.jpg" for i in range(n)])
            ok((c._validar_item(it) == "") is bom, f"carrossel de {n}")
        ok(c._validar_item(dict(CARR, arquivos=["conteudo/x/1.jpg", "conteudo/x/2.png"])) != "", "carrossel só .jpg")
        ok(c._validar_item(dict(ITEM, arquivos=["conteudo/x/a.jpg"])) != "", "Reel só .mp4")
        ok(c._validar_item(dict(ITEM, arquivos=["conteudo/x/a.mp4", "conteudo/x/b.mp4"])) != "", "Reel um arquivo")

    def t_trocar_formato_reel_para_foto(self):
        c = _modulo()
        agora = _ts(c, "2026-10-17", "09:00")
        reel = dict(ITEM, id="s3-ifood", data="2026-10-17", capa="conteudo/s3/capa.jpg", capa_ms=800)
        outro = dict(ITEM, id="amanha", data="2026-10-18", capa="conteudo/s3/capa2.jpg")
        c.agendar([reel, outro], agora)
        antes = c.carregar()
        bruto = c._arq().read_bytes()
        foto = ["conteudo/s3/feed.jpg"]
        ok(not c.trocar_formato("s3-ifood", "IMAGE", foto, agora=agora)["ok"], "só o operador")
        c.AUTOR["quem"] = "operador: foto"
        for tipo, arqs in (("IMAGE", ["conteudo/s3/feed.png"]), ("IMAGE", foto * 2), ("FOTO", foto), ("IMAGE", ["conteudo/a.mp4"])):
            ok(not c.trocar_formato("s3-ifood", tipo, arqs, agora=agora)["ok"], f"recusa {tipo} {arqs}")
        ok(not c.trocar_formato("s3-ifood", "IMAGE", foto, capa="conteudo/s3/c.jpg", agora=agora)["ok"], "foto sem capa")
        ok(c._arq().read_bytes() == bruto, "recusa não grava nada")
        r = c.trocar_formato("s3-ifood", "IMAGE", foto, agora=agora)
        ok(r["ok"] and Path(r["backup"]).read_bytes() == bruto, f"cópia exata antes de gravar: {r}")
        depois = c.carregar()
        novo, velho = depois["itens"][0], antes["itens"][0]
        ok(novo == {**{k: v for k, v in velho.items() if k not in ("capa", "capa_ms")}, "tipo": "IMAGE", "arquivos": foto},
           f"só tipo/arquivos mudam e a capa sai: {novo}")
        ok(list(novo) == [k for k in velho if k not in ("capa", "capa_ms")], "ordem dos campos mantida")
        ok(depois["itens"][1] == antes["itens"][1], "o outro post fica idêntico")
        ev = json.loads((c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        ok(ev["formato_trocado"] and ev["para_formato"]["tipo"] == "IMAGE" and ev["quem"] == "operador: foto", ev)
        ok(c.devido(_ts(c, "2026-10-17", "11:45"))["tipo"] == "IMAGE", "a rotina vê a foto na hora")
        bruto, linhas = c._arq().read_bytes(), (c.PASTA / "diario.jsonl").read_text(encoding="utf-8")
        r2 = c.trocar_formato("s3-ifood", "IMAGE", foto, agora=agora)
        ok(r2["ok"] and r2.get("sem_mudanca") and c._arq().read_bytes() == bruto
           and (c.PASTA / "diario.jsonl").read_text(encoding="utf-8") == linhas, f"repetir não grava nem registra: {r2}")
        api = ApiFalsa()
        c.rodar(api, lambda t: None, _ts(c, "2026-10-17", "11:45"), dormir=lambda s: None)
        ok(api.chamadas[0][2] == {"image_url": "https://s3/conteudo/s3/feed.jpg?assinado", "caption": ITEM["legenda"]}, api.chamadas[0])
        ok(not c.trocar_formato("s3-ifood", "REELS", ["conteudo/a.mp4"], agora=agora)["ok"], "publicado não muda")

    def t_arquivos_da_foto_do_dia(self):
        c = _modulo()
        c.agendar([FOTO], _ts(c, "2026-10-13", "10:00"))
        links = []
        def url(chave):
            links.append(chave); return f"https://s3/{chave}?assinado"
        r = c.baixar_post("2026-10-17", url, lambda link, caminho: Path(caminho).write_bytes(b"\xff\xd8\xff"))
        ok(r["ok"] and r["tipo"] == "IMAGE" and len(r["arquivos"]) == 1 and r["arquivos"][0].endswith("/cache/s3-foto/foto.jpg"), r)
        ok(links == FOTO["arquivos"] and r["legenda"] == FOTO["legenda"], "a foto pelo link do S3, com a legenda")

    def t_rotina_recarrega_o_helper(self):
        import sys
        import types
        falso = types.ModuleType("helpers.extension")
        falso.Extension = type("Extension", (), {})
        guardados = {k: sys.modules.get(k) for k in ("helpers", "helpers.extension")}
        sys.modules.setdefault("helpers", types.ModuleType("helpers"))
        sys.modules["helpers.extension"] = falso
        try:
            import shutil
            _modulo()  # fresh CONTEUDO_PASTA
            copia = Path(tempfile.mkdtemp(prefix="conteudo_ext_"))  # a copy: the real helper's mtime is never touched
            shutil.copytree(RAIZ / "helpers", copia / "helpers")
            (copia / "extensions" / "python" / "job_loop").mkdir(parents=True)
            arq = copia / "extensions" / "python" / "job_loop" / "_46_publicar_conteudo.py"
            shutil.copy(RAIZ / "extensions" / "python" / "job_loop" / "_46_publicar_conteudo.py", arq)
            spec = importlib.util.spec_from_file_location("ext_teste", arq)
            ext = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ext)
            m1 = ext._helper()
            ok("IMAGE" in m1.TIPOS and ext._helper() is m1, "carrega uma vez e reaproveita")
            prova = json.loads((m1.PASTA / "rotina.json").read_text(encoding="utf-8"))
            import hashlib
            ok(prova["pid"] == os.getpid() and prova["helper_sha256"] == hashlib.sha256(ext._CAMINHO.read_bytes()).hexdigest()
               and "IMAGE" in prova["tipos"], prova)
            st = ext._CAMINHO.stat()
            os.utime(ext._CAMINHO, ns=(st.st_atime_ns, st.st_mtime_ns + 1000))
            ok(ext._helper() is not m1, "helper novo no disco: a rotina relê")
        finally:
            for k, v in guardados.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def t_extensao_usa_o_helper(self):
        ext = (RAIZ / "extensions" / "python" / "job_loop" / "_46_publicar_conteudo.py").read_text(encoding="utf-8")
        ok("conteudo.rodar(" in ext and "run_in_executor" in ext, "a rotina publica fora do laço principal")
        ok("conferir_antes(refazer=semana.refazer_item" in ext and "CONFERIR_CADA" in ext,
           "a conferência antecipada roda na rotina, com o refazer do agente")
        ok("semana.passo_autonomo(avisar=_avisar_gestor)" in ext, "04/11: a semana autônoma anda a cada passada")
        ok('tipo="urgente"' in ext, "falha chega na hora (é um pendente:)")

    # ------------------------------------------------------------------ the Gestor (03/11)

    def _gestor(self):
        """gestor.py over a fresh conteudo (and the real semana.py over it), plus the 03/11 week: today Tuesday 03/11
        the 9h story announces the 11:45 carrossel; Friday 06/11 another carrossel; Wednesday 04/11 a Reel."""
        c = _modulo()
        spec = importlib.util.spec_from_file_location("semana_gestor_teste", RAIZ / "helpers" / "semana.py")
        s = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(s)
        s._C["fixo"] = c
        spec = importlib.util.spec_from_file_location("gestor_teste", RAIZ / "helpers" / "gestor.py")
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        s.FOCO_FUNCIONALIDADES = False  # 02/12: the feature focus has its own test (t_foco_em_funcionalidades)
        g._C.update(fixo=c, semana_fixa=s)
        s._G["fixo"] = g
        jpgs = [f"conteudo/semanas/s1/c{i}.jpg" for i in range(1, 4)]
        itens = [
            {"id": "st-ter", "ficha": FICHA, "data": "2026-11-03", "hora": "09:00", "tipo": "STORY",
             "arquivos": ["conteudo/st/ter.jpg"], "legenda": "3 sinais de que o seu preço ficou para trás.",
             "origem": {"semana": "s20261027-1", "n": 10, "titulo": "post-novo: 3 sinais de que o seu preço ficou para trás. Carrossel novo."}},
            {"id": "car-ter", "ficha": FICHA, "data": "2026-11-03", "hora": "11:45", "tipo": "CARROSSEL", "arquivos": jpgs,
             "legenda": "3 sinais de que o seu preço ficou para trás. Salve para revisar.",
             "origem": {"semana": "s20261027-1", "n": 3, "titulo": "3 sinais de que o seu preço ficou para trás"}},
            {"id": "reel-qua", "ficha": FICHA, "data": "2026-11-04", "hora": "11:45", "tipo": "REELS",
             "arquivos": ["conteudo/r/qua.mp4"], "legenda": "iFood, 99 e balcão no mesmo lugar."},
            {"id": "car-sex", "ficha": FICHA, "data": "2026-11-06", "hora": "11:45", "tipo": "CARROSSEL", "arquivos": jpgs,
             "legenda": "O custo da marmita que você esquece de contar."},
        ]
        ok(c.agendar(itens, _ts(c, "2026-10-30", "10:00"))["ok"], "semana agendada")
        return c, g

    @staticmethod
    def _modelo(acoes, visto="vi a agenda"):
        pedidos = []

        def modelo(tarefa):
            pedidos.append(tarefa)
            return {"texto": json.dumps({"visto": visto, "acoes": acoes}, ensure_ascii=False),
                    "erro": "", "uso": {"entrada": 12000, "saida": 900, "usd": 0.066}}
        modelo.pedidos = pedidos
        return modelo

    @staticmethod
    def _mexer(c, item_id, para, **campos):
        with c._exclusivo():
            d = c.carregar()
            alvo = next(i for i in d["itens"] if i["id"] == item_id)
            if para:
                c._mudar(alvo, para, **campos)
            else:
                alvo.update(campos)
            c._gravar(d)

    def t_gestor_story_anunciando_post_bloqueado(self):
        # 01/11 and 03/11: the post the story announced was reproved and never went out
        c, g = self._gestor()
        self._mexer(c, "car-ter", "bloqueada", bloqueio="o Crítico reprovou: tela cortada no slide 4",
                    critica={"veredito": "reprova", "motivos": ["tela cortada no slide 4"]})
        modelo = self._modelo([
            {"acao": "cancelar", "item": "st-ter", "motivo": "o story anuncia o carrossel de hoje, que foi reprovado"},
            {"acao": "pedir_ao_matheus", "item": "car-ter", "pergunta": "Publico o carrossel mesmo reprovado?",
             "opcoes": ["Deixa parado", "Refaz para sexta"], "motivo": "liberar reprovado é decisão dele"}])
        avisos = []
        r = g.rodar("evento: car-ter bloqueada", _ts(c, "2026-11-03", "08:40"), modelo=modelo,
                    avisar=lambda t, b=None: avisos.append((t, b)), contexto={})
        ok("anuncia_o_post_do_dia" in modelo.pedidos[0] and "st-ter: story que anuncia car-ter" in modelo.pedidos[0],
           "o gestor vê que o story anuncia um post bloqueado")
        estado = {i["id"]: i for i in c.carregar()["itens"]}
        ok(estado["st-ter"]["estado"] == "cancelada" and estado["car-ter"]["estado"] == "bloqueada", estado["st-ter"])
        # 04/11, Matheus: "eu não quero um agente para ficar esperando eu falar": asking him is not in the vocabulary
        ok("fora do vocabulário: 'pedir_ao_matheus'" in r["recusadas"][0]["erro"], r["recusadas"])
        ok(len(avisos) == 1, f"uma mensagem só: {avisos}")
        texto, botoes = avisos[0]
        ok("Cancelei st-ter" in texto and "Por quê: o story anuncia" in texto and "Publico o carrossel" not in texto, texto)
        ok(not botoes, f"aviso sem botão: {botoes}")
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()]
        ok(any(e.get("item") == "st-ter" and e.get("para") == "cancelada" and e["quem"].startswith("gestor:") for e in diario),
           "o cancelamento fica no diário como do gestor")
        ok(not (c.PASTA / "gestor_perguntas.json").exists(), "nenhuma pergunta guardada")
        # an old question's button (before 04/11) still reaches the agent in his chat
        (c.PASTA / "gestor_perguntas.json").write_text(json.dumps([{"id": "g12345678", "em": 1, "pergunta": "Como seguimos?",
                                                                   "opcoes": ["Aprovar só o que o Crítico aprovou"]}]))
        resp = g.semana().botao("matheus", "cs:matheus:g12345678:o1")
        ok("Aprovar só o que o Crítico aprovou" in resp.get("conversa", ""), resp)
        ok(r["uso"]["usd"] == 0.066, r)

    def t_gestor_cria_o_que_falta(self):
        # 04/11: "Ele tem que criar": a day without story gets one, judged by the Crítico, scheduled without asking
        c, g = self._gestor()
        s = g.semana()
        s._subir_pelo_proxy = lambda local, chave: None
        julgados = []

        class Esp:
            def criticar(self, tipo, material):
                julgados.append((tipo, material.get("legenda")))
                return {"veredito": "aprova", "motivos": []}
        c.especialistas = lambda: Esp()

        class StoryFalso:
            CAMPOS = ("layout", "manchete", "destaque", "texto", "chamada", "tela", "pergunta", "itens", "imagem")
            PASTA = RAIZ / "story"
            VISUAL, LAYOUTS, COMO, FOTOS = _story().VISUAL, _story().LAYOUTS, _story().COMO, _story().FOTOS
            validar = staticmethod(lambda campos: "" if campos.get("layout") else "layout")

            @staticmethod
            def renderizar(campos, saida):
                Path(saida).parent.mkdir(parents=True, exist_ok=True)
                Path(saida).write_bytes(b"\xff\xd8\xff story")
                return saida
        s._S["fixo"] = StoryFalso
        dica = {"layout": "dica", "manchete": "Confira o insumo que mais subiu", "destaque": "insumo"}
        avisos = []
        r = g.rodar("horário 20:00", _ts(c, "2026-11-04", "20:00"), modelo=self._modelo([
            {"acao": "criar", "data": "2026-11-05", "formato": "STORY", "story": dica, "motivo": "quinta sem story"},
            {"acao": "criar", "data": "2026-11-05", "formato": "STORY", "story": dica, "motivo": "de novo"},
            {"acao": "criar", "data": "2026-11-06", "formato": "CARROSSEL", "titulo": "x", "ideia": "y", "motivo": "sexta"},
            {"acao": "criar", "data": "2026-11-04", "formato": "STORY", "story": dica, "motivo": "hoje já passou"}]),
            avisar=lambda t, b=None: avisos.append((t, b)), contexto={})
        novo = [i for i in c.carregar()["itens"] if i["data"] == "2026-11-05" and i["tipo"] == "STORY"]
        ok(len(novo) == 1 and novo[0]["estado"] == "pendente" and novo[0]["origem"]["semana"].startswith("s20261104")
           and c.tem_ficha(novo[0]), f"criado, julgado e agendado: {novo}")
        ok(julgados and julgados[0][0] == "story", julgados)
        erros = " | ".join(x["erro"] for x in r["recusadas"])
        ok("2026-11-05 já tem story" in erros and "2026-11-06 já tem feed (car-sex)" in erros and "perto demais" in erros, erros)
        ok(len(avisos) == 1 and "Criei um story para 05/11: o Crítico aprovou e está agendado" in avisos[0][0]
           and not avisos[0][1], avisos)
        ok("criar" in g.ACOES and "pedir_ao_matheus" not in g.ACOES, "o vocabulário cria e não pergunta")
        # a day whose post the week is still redoing by itself: no second one on top of it
        with s._exclusivo():
            sem = s.carregar(novo[0]["origem"]["semana"])
            sem["propostas"].append(dict(sem["propostas"][0], n=99, id="x-99", data="2026-11-08", formato_pedido="STORY",
                                         estado="proposta", critica={"veredito": "reprova", "motivos": ["fraco"]}))
            sem["estado"] = "parcial"
            s._gravar(sem)
        st = g.estado(_ts(c, "2026-11-04", "20:10"), contexto={})
        ok(any("2026-11-08" in b and "refazendo" in b for b in st["buracos"]), st["buracos"])
        r = g.rodar("manual", _ts(c, "2026-11-04", "20:10"), modelo=self._modelo([
            {"acao": "criar", "data": "2026-11-08", "formato": "STORY", "story": dica, "motivo": "domingo sem story"}]),
            contexto={})
        ok("sendo refeito pelo agente" in r["recusadas"][0]["erro"], r["recusadas"])
        ok("ainda está refazendo" in s.criar("2026-11-08", "STORY", {"story": dica}, agora=_ts(c, "2026-11-04", "20:10"))["erro"],
           "e a função recusa também")

    def t_gestor_teto_do_dia(self):
        # 10/11, Matheus: "Sim" para subir o teto do gestor (bateu US$ 2,07 em 9 rodadas no dia das correções)
        c, g = self._gestor()
        ok(g.TETO_DIA_USD == 4.00 and g.MAX_POR_DIA == 20, (g.TETO_DIA_USD, g.MAX_POR_DIA))

    def t_gestor_reprovado_duas_vezes_refaz_ou_troca(self):
        # 03/11: the carrossel reproved twice (redo included), 3 h before its hour
        c, g = self._gestor()
        self._mexer(c, "car-ter", None, refeitas=2, conferido={"veredito": "reprova", "impressao": "x",
                                                                "motivo": "o Crítico reprovou: tela cortada no slide 4"})
        self._mexer(c, "car-sex", None, conferido={"veredito": "aprova", "impressao": "y", "motivo": "o Crítico aprovou"})
        agora = _ts(c, "2026-11-03", "08:45")
        refeitos = []

        def refazer(item, critica):
            refeitos.append((item["id"], critica))
            return {"ok": True, "arquivos": ["conteudo/novo/1.jpg", "conteudo/novo/2.jpg"]}
        instrucao = "Mostre no slide 4 a tela inteira do CMV, com o menu, sem cortar o gráfico"
        r = g.rodar("horário 08:30", agora, modelo=self._modelo([
            {"acao": "refazer", "item": "car-ter", "instrucao": instrucao, "motivo": "dá tempo de refazer até 11:45"}]),
            avisar=lambda t, b=None: None, refazer=refazer, contexto={})
        ok(refeitos and refeitos[0][0] == "car-ter" and any(instrucao in m for m in refeitos[0][1]["motivos"])
           and any("tela cortada" in m for m in refeitos[0][1]["motivos"]), f"refaz com a instrução e os motivos: {refeitos}")
        ok(next(i for i in c.carregar()["itens"] if i["id"] == "car-ter")["refeitas"] == 3, "conta a tentativa")
        ok(r["resultados"][0]["ok"], r)
        # a fourth redo is refused; swapping with the approved Friday carrossel is the way out
        r = g.rodar("evento: car-ter reprovado", agora + 600, modelo=self._modelo([
            {"acao": "refazer", "item": "car-ter", "instrucao": instrucao, "motivo": "mais uma"},
            {"acao": "trocar", "item_a": "car-ter", "item_b": "car-sex", "motivo": "o de sexta já está aprovado"}]),
            avisar=lambda t, b=None: None, refazer=refazer, contexto={})
        ok(len(refeitos) == 1 and "refeito 3 vezes" in r["recusadas"][0]["erro"], r["recusadas"])
        estado = {i["id"]: (i["data"], i["hora"]) for i in c.carregar()["itens"]}
        ok(estado["car-ter"] == ("2026-11-06", "11:45") and estado["car-sex"] == ("2026-11-03", "11:45"), estado)
        r = g.rodar("manual", _ts(c, "2026-11-03", "11:40"), modelo=self._modelo([
            {"acao": "refazer", "item": "car-sex", "instrucao": instrucao, "motivo": "x"}]), contexto={})
        ok("não dá tempo" in r["recusadas"][0]["erro"], "a 5 min da hora não refaz")

    def t_gestor_dois_carrosseis_do_mesmo_tema(self):
        c, g = self._gestor()
        self._mexer(c, "car-sex", None, legenda="Mais 3 sinais de que o seu preço ficou para trás.",
                    origem={"semana": "s20261027-1", "n": 4, "titulo": "Mais 3 sinais de que o seu preço ficou para trás"})
        modelo = self._modelo([
            {"acao": "remarcar", "item": "car-sex", "data": "2026-11-04", "hora": "11:45", "motivo": "tema repetido"},
            {"acao": "remarcar", "item": "car-sex", "data": "2026-11-07", "hora": "11:45", "motivo": "repete o tema de terça"}])
        avisos = []
        r = g.rodar("horário 20:00", _ts(c, "2026-11-02", "20:00"), modelo=modelo,
                    avisar=lambda t, b=None: avisos.append(t), contexto={})
        ok("Mais 3 sinais" in modelo.pedidos[0] and "3 sinais de que o seu preço" in modelo.pedidos[0], "vê os dois assuntos")
        ok("já tem feed (reel-qua)" in r["recusadas"][0]["erro"], f"dois posts no mesmo dia: recusa ({r['recusadas']})")
        ok(next(i for i in c.carregar()["itens"] if i["id"] == "car-sex")["data"] == "2026-11-07", "vai para sábado")
        ok(len(avisos) == 1 and "Remarquei car-sex" in avisos[0] and "07/11" in avisos[0], avisos)

    def t_gestor_item_no_passado(self):
        c, g = self._gestor()
        agora = _ts(c, "2026-11-05", "08:35")  # car-ter (03/11) and reel-qua (04/11) never went out: routine stopped
        modelo = self._modelo([
            {"acao": "remarcar", "item": "car-ter", "data": "2026-11-04", "hora": "11:45", "motivo": "ontem"},
            {"acao": "remarcar", "item": "reel-qua", "data": "2026-11-05", "hora": "11:45", "motivo": "o Reel de ontem não saiu"},
            {"acao": "cancelar", "item": "st-ter", "motivo": "anunciava o carrossel de terça, que não saiu"}])
        r = g.rodar("horário 08:30", agora, modelo=modelo, contexto={})
        ok("car-ter: era para sair 2026-11-03 11:45 e continua pendente" in modelo.pedidos[0], "o gestor vê o atraso")
        ok("já passou" in r["recusadas"][0]["erro"], r["recusadas"])
        estado = {i["id"]: i for i in c.carregar()["itens"]}
        ok((estado["reel-qua"]["data"], estado["reel-qua"]["hora"]) == ("2026-11-05", "11:45"), estado["reel-qua"])
        ok(estado["st-ter"]["estado"] == "cancelada" and estado["car-ter"]["data"] == "2026-11-03", "o resto como pedido")

    def t_gestor_nada_errado_nada_feito_e_silencio(self):
        c, g = self._gestor()
        antes = (c.PASTA / "agenda.json").read_bytes()
        avisos = []
        r = g.rodar("horário 08:30", _ts(c, "2026-11-02", "08:31"), modelo=self._modelo([], "tudo certo"),
                    avisar=lambda t, b=None: avisos.append(t), contexto={})
        ok(not avisos and not r["mensagem"] and not r["aceitas"], f"silêncio: {r}")
        ok((c.PASTA / "agenda.json").read_bytes() == antes, "a agenda não muda")
        linha = json.loads((c.PASTA / "gestor.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        ok(linha["uso"]["usd"] == 0.066 and linha["feitas"] == [], f"o custo fica registrado: {linha}")

    def t_gestor_recusa_acao_proibida(self):
        c, g = self._gestor()
        self._mexer(c, "st-ter", "publicando")
        self._mexer(c, "st-ter", "publicada", media_id="1")
        antes = (c.PASTA / "agenda.json").read_bytes()
        avisos = []
        proibidas = [
            {"acao": "publicar", "item": "car-ter", "motivo": "já está bom"},
            {"acao": "liberar", "item": "car-ter", "motivo": "o Crítico exagerou"},
            {"acao": "apagar", "item": "st-ter", "motivo": "saiu errado"},
            {"acao": "cancelar", "item": "st-ter", "motivo": "saiu errado"},
            {"acao": "segurar", "item": "car-ter", "motivo": ""},
            {"acao": "refazer", "item": "car-ter", "instrucao": "nova legenda", "legenda": "Nova legenda", "motivo": "x"},
            {"acao": "refazer", "item": "reel-qua", "instrucao": "troque a narração do começo", "motivo": "fala fora da tela"},
            {"acao": "remarcar", "item": "car-sex", "data": "2026-11-03", "hora": "18:00", "motivo": "adiantar"},
            {"acao": "trocar", "item_a": "car-sex", "item_b": "st-ter", "motivo": "trocar com o story que já saiu"},
            {"acao": "segurar", "item": "nao-existe", "motivo": "x"},
            {"acao": "pedir_ao_matheus", "pergunta": "Como seguimos?", "opcoes": ["Aprovar"], "motivo": "semana parada"},
            "segura tudo",
        ]
        r = g.rodar("manual", _ts(c, "2026-11-03", "09:30"), modelo=self._modelo(proibidas),
                    avisar=lambda t, b=None: avisos.append(t), contexto={})
        ok(not r["aceitas"] and len(r["recusadas"]) == len(proibidas), f"todas recusadas: {[x['erro'] for x in r['recusadas']]}")
        erros = " | ".join(x["erro"] for x in r["recusadas"])
        for trecho in ("fora do vocabulário: 'publicar'", "fora do vocabulário: 'liberar'", "fora do vocabulário: 'apagar'",
                       "st-ter está publicada", "sem motivo", "campos que não existem: legenda", "cancele e use criar",
                       "fora do vocabulário: 'pedir_ao_matheus'",
                       "já tem feed (car-ter)", "não existe na agenda", "não é um objeto"):
            ok(trecho in erros, f"{trecho!r} em {erros}")
        ok((c.PASTA / "agenda.json").read_bytes() == antes and not avisos, "nada muda e nada vai ao celular")
        diario = [json.loads(l) for l in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8").splitlines()]
        ok(sum(e.get("gestor") == "recusada" for e in diario) == len(proibidas), "cada recusa vai ao diário")
        # and the helper itself refuses the agent (only the Gestor or the operator move things)
        ok(not c.segurar("car-ter", "x")["ok"] and not c.remarcar("car-ter", "2026-11-08", "11:45", "x")["ok"]
           and not c.trocar_datas("car-ter", "car-sex", "x")["ok"] and not c.cancelar("car-ter", "x")["ok"], "agente não")

    def t_nada_sai_no_dia_da_consciencia_negra(self):
        # 19/11, Matheus: "N poste nada em consciência negra, é un tema sensível": ninguém põe peça no dia, a agenda
        # não o conta como vazio (a rotina do fim do dia não pede ao gestor para cobrir) e, se algo estiver lá, não sai
        c, g = self._gestor()
        ok(c.dia_sem_post("2027-11-20") and not c.dia_sem_post("2026-11-21"), "o dia vale todo ano, só ele")
        r = c.agendar([{"id": "st-20", "ficha": FICHA, "data": "2026-11-20", "hora": "09:00", "tipo": "STORY",
                        "arquivos": ["conteudo/st/x.jpg"], "legenda": ""}], _ts(c, "2026-11-19", "10:00"))
        ok(not r["ok"] and "Consciência Negra" in r["erro"], f"não se agenda: {r}")
        c.AUTOR["quem"] = "operador: teste"
        try:
            ok(not c.remarcar("car-sex", "2026-11-20", "11:45", "x", _ts(c, "2026-11-01", "10:00"))["ok"], "não se remarca para o dia")
            ok(not c.adiar_a_partir("2026-11-06", 14, _ts(c, "2026-11-01", "10:00"))["ok"], "não se adia para o dia")
            ok(not c.replanejar([{"id": "car-sex", "data": "2026-11-20"}], _ts(c, "2026-11-01", "10:00"))["ok"], "não se replaneja para o dia")
        finally:
            c.AUTOR["quem"] = "agente"
        ag = c.agenda_proxima(3, _ts(c, "2026-11-19", "16:53"))
        ok("2026-11-20" not in ag["vazios"] and "Consciência Negra" in ag["sem_post"]["2026-11-20"]
           and "2026-11-21" in ag["vazios"], f"o dia não é vazio a cobrir: {ag}")
        # o que já estiver no dia (agendado antes da regra) não publica
        d = c.carregar(); d["itens"][-1]["data"] = "2026-11-20"; c._gravar(d)
        ok(c.devido(_ts(c, "2026-11-20", "12:00")) is None, "nada publica no dia")
        ok("NADA se posta" in c_semana_texto(), "o calendário do briefing diz que nada se posta")

    def _serie(self):
        """10/11, the real series: the Reel of Sunday 08/11 created by the Gestor on 07/11 08:37 fell on "MOLDE RECUSOU:
        falas: são 12 ...; vieram 10" in every version (8 in all). A fake Designer that keeps failing a Reel the same way
        and gets a carousel right; the Gestor wired to the same conteudo and semana."""
        c, s, _ = self._semana()
        spec = importlib.util.spec_from_file_location("gestor_serie", RAIZ / "helpers" / "gestor.py")
        g = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g)
        s.FOCO_FUNCIONALIDADES = False  # 02/12: the feature focus has its own test (t_foco_em_funcionalidades)
        g._C.update(fixo=c, semana_fixa=s)
        s._G["fixo"] = g
        arte = Path(tempfile.mkdtemp(prefix="serie_"))
        briefings = []
        falha = ("o molde recusou a ficha: MOLDE RECUSOU: falas: são 12 (dores, pergunta, revelação, uma por tela (5), "
                 "benefícios, como começar, para quem é, chamada); vieram 10")
        motivo = "A ficha informa que o molde recusou a peça: vieram 10 falas, mas ele exige 12."

        class Esp:
            def _um(self, briefing):
                briefings.append(briefing)
                if briefing["formato"] == "REELS":
                    return {"spec": {"motor": "molde", "molde": "lanca-app", "formato": "reel", "ficha": {}}, "arquivos": [],
                            "falta": [falha], "critica": {"veredito": "reprova", "motivos": [motivo], "sugestoes": []}}
                nomes = [arte / f"c{len(briefings)}-{k}.jpg" for k in (1, 2, 3)]
                for n in nomes:
                    n.write_bytes(b"\xff\xd8\xff arte")
                return {"spec": {"motor": "molde", "molde": "mito", "formato": "carrossel", "ficha": {},
                                 "legenda": "Qual desses mitos do freezer você já ouviu? Comenta aqui."},
                        "arquivos": [str(n) for n in nomes], "falta": [],
                        "critica": {"veredito": "aprova", "motivos": [], "sugestoes": []}}

            def desenhar(self, briefing):
                return self._um(briefing)

            def revisar(self, briefing, spec, critica, imagens=None):
                return self._um(briefing)

            def criticar(self, tipo, material):
                return {"veredito": "aprova", "motivos": []}

            def _campos_do_molde(self, molde):
                return "{dores: lista min 3 max 3; falas: lista min 10 max 12 (regra: telas + 7 falas)}" if molde == "lanca-app" else ""
        c.especialistas = lambda: Esp()
        with c._exclusivo():  # an agenda exists on the VM (the Gestor looks only when it does)
            c._gravar(c.carregar())
        return c, s, g, briefings

    def t_gestor_ve_a_serie_e_muda_o_formato(self):
        c, s, g, briefings = self._serie()
        agora = _ts(c, "2026-11-07", "12:37")  # outside the Gestor's fixed hours: only the event calls it
        g.quando_rodar(agora)  # the Gestor's state starts now (old history is not news)
        r = s.criar("2026-11-08", "REELS", {"titulo": "O que sobra no freezer", "ideia": "estoque do freezer",
                                            "legenda": "Veja o estoque com valores de exemplo."}, agora=agora)
        pid = f"{r['semana']}-{r['n']}"
        ok(r["ok"] and r["veredito"] == "reprova", r)
        avisos = []
        p1 = s.passo_autonomo(agora + 600, avisar=lambda t, b=None: avisos.append(t))
        ok(p1 and p1["decisao"] == "refeita, ainda reprovada", p1)
        # second reproved version: the agent waits for the Gestor instead of a third identical one
        ok(s.passo_autonomo(agora + 1200, avisar=lambda t, b=None: avisos.append(t)) is None,
           "reprovado 2 vezes: espera o gestor")
        aberta = next(x for x in s.abertas_para_gestor(agora + 1200) if x["proposta"] == pid)
        ok(aberta["versoes_reprovadas"] == 2 and "número de falas do molde (2 versões)" in aberta["repete"]
           and any("vieram 10" in m for m in aberta["versoes"][-1]["motivos"]), aberta)
        ok("dores: lista min 3 max 3" in aberta.get("regras_do_molde", ""), "o gestor lê as regras do molde antes de orientar")
        motivo = g.quando_rodar(agora + 1260)
        ok(motivo.startswith("evento:") and f"{pid} reprovado de novo" in motivo, motivo)
        st = g.estado(agora + 1260, {})
        ok(any(x["proposta"] == pid for x in st["em_refacao"]) and "em_refacao" in g.tarefa(st, motivo)
           and "_vistas" not in g.tarefa(st, motivo), "o gestor recebe a série com os motivos")
        modelo = self._modelo([{"acao": "orientar", "proposta": pid, "formato": "CARROSSEL", "trocar_molde": True,
                                "instrucao": "Faça um carrossel de mitos sobre o freezer, sem narração: o Reel cai sempre no número de falas",
                                "motivo": "O Reel caiu duas vezes no número de falas do molde; no domingo sai um carrossel."}])
        out = g.rodar(motivo, agora + 1260, modelo=modelo, avisar=lambda t, b=None: avisos.append(t), contexto={})
        ok(len(out["aceitas"]) == 1 and out["resultados"][0]["ok"], out)
        ok("Orientei o Designer" in out["mensagem"] and "como carrossel" in out["mensagem"], out["mensagem"])
        p2 = s.passo_autonomo(agora + 1320, avisar=lambda t, b=None: avisos.append(t))
        ok(p2 and p2["decisao"] == "refeita e agendada", p2)
        ultimo = briefings[-1]
        ok(ultimo["formato"] == "CARROSSEL" and "Instrução do gestor" in ultimo["ideia"]
           and "lanca-app" in ultimo.get("evitar_moldes", []), ultimo)
        item = next(i for i in c.carregar()["itens"] if i["data"] == "2026-11-08")
        ok(item["tipo"] == "CARROSSEL" and item["estado"] == "pendente", item)
        diario = (c.PASTA / "diario.jsonl").read_text(encoding="utf-8")
        ok('"orientada"' in diario and "gestor: O Reel caiu" in diario, "a orientação fica no diário")

    def t_gestor_sem_resposta_a_refacao_segue(self):
        c, s, g, _ = self._serie()
        agora = _ts(c, "2026-11-07", "08:37")
        r = s.criar("2026-11-08", "REELS", {"titulo": "x", "ideia": "y"}, agora=agora)
        s.passo_autonomo(agora + 600, avisar=lambda t, b=None: None)
        ok(s.passo_autonomo(agora + 1200, avisar=lambda t, b=None: None) is None, "espera o gestor")
        ok(s.passo_autonomo(agora + 600 + 31 * 60, avisar=lambda t, b=None: None)["n"] == r["n"],
           "sem o gestor em 30 min, a refação segue")
        # the Gestor saw it and chose to leave it: the redo goes on at once
        c2, s2, g2, _ = self._serie()
        r2 = s2.criar("2026-11-08", "REELS", {"titulo": "x", "ideia": "y"}, agora=agora)
        s2.passo_autonomo(agora + 600, avisar=lambda t, b=None: None)
        g2.rodar("manual", agora + 700, modelo=self._modelo([]), contexto={})
        ok(s2.passo_autonomo(agora + 760, avisar=lambda t, b=None: None)["n"] == r2["n"], "visto pelo gestor: segue")

    def t_gestor_desiste_cedo_e_cobre_o_dia(self):
        c, s, g, briefings = self._serie()
        agora = _ts(c, "2026-11-07", "08:37")
        r = s.criar("2026-11-08", "REELS", {"titulo": "x", "ideia": "y"}, agora=agora)
        pid = f"{r['semana']}-{r['n']}"
        s.passo_autonomo(agora + 600, avisar=lambda t, b=None: None)
        criar = {"acao": "criar", "data": "2026-11-08", "formato": "CARROSSEL", "titulo": "3 mitos do freezer",
                 "ideia": "mitos sobre guardar comida no freezer", "legenda": "Qual você já ouviu?", "motivo": "cobrir domingo"}
        aceitas, recusadas = g.validar([criar], c.carregar()["itens"], agora + 700)
        ok(not aceitas and "sendo refeito pelo agente" in recusadas[0]["erro"], "sozinho, criar espera a refação")
        aceitas, recusadas = g.validar([{"acao": "desistir", "proposta": pid, "motivo": "caiu 2 vezes nas falas"}, criar],
                                       c.carregar()["itens"], agora + 700)
        ok(len(aceitas) == 2 and not recusadas, recusadas)
        out = g.rodar("manual", agora + 700, contexto={},
                      modelo=self._modelo([{"acao": "desistir", "proposta": pid, "motivo": "caiu 2 vezes nas falas"}, criar]))
        ok(all(x["ok"] for x in out["resultados"]), out["resultados"])
        p = next(x for x in s.carregar(r["semana"])["propostas"] if x["n"] == r["n"])
        ok(p["estado"] == "descartada", p["estado"])
        ok(any(i["data"] == "2026-11-08" and i["tipo"] == "CARROSSEL" for i in c.carregar()["itens"]), "o dia foi coberto")
        ok("descartado" not in (g.quando_rodar(agora + 2000) or ""), "o que o gestor desistiu não chama o gestor de novo")

    def t_gestor_troca_post_aprovado_so_quando_o_novo_passa(self):
        # 11/11, caso real: o carrossel aprovado de quarta (s20261109-1-13) foi reprovado na conferência antecipada
        # um dia antes, o gestor o CANCELOU para criar outro e o dia ficou vazio depois de 9 tentativas reprovadas.
        c, s, g, briefings = self._serie()
        agora = _ts(c, "2026-11-10", "13:44")
        r = s.criar("2026-11-11", "CARROSSEL", {"titulo": "Tem o quê hoje?", "ideia": "humor do cardápio"}, agora=agora)
        velho = f"{r['semana']}-{r['n']}"
        ok(r["agendado"], r)
        _, recusadas = g.validar([{"acao": "cancelar", "item": velho, "motivo": "frase não confirmada"}],
                                 c.carregar()["itens"], agora)
        ok(recusadas and "único post" in recusadas[0]["erro"] and "substitui" in recusadas[0]["erro"], recusadas)
        criar = {"acao": "criar", "data": "2026-11-11", "formato": "REELS", "titulo": "x", "ideia": "y", "motivo": "m"}
        _, recusadas = g.validar([criar], c.carregar()["itens"], agora)
        ok("use \"substitui\"" in recusadas[0]["erro"], recusadas)
        aceitas, recusadas = g.validar([dict(criar, substitui=velho)], c.carregar()["itens"], agora)
        ok(aceitas and not recusadas, recusadas)
        # the replacement is reproved: the old one stays in the agenda (the hour's gate still judges it)
        out = g.rodar("manual", agora, contexto={}, modelo=self._modelo([dict(criar, substitui=velho)]))
        ok(out.get("resultados") and out["resultados"][0]["ok"], out)
        estado = {i["id"]: i["estado"] for i in c.carregar()["itens"]}
        ok(estado[velho] == "pendente", f"o aprovado continua até o novo passar: {estado}")
        # approved replacement: now the old one leaves and the new one takes the day
        out = g.rodar("manual", agora + 60, contexto={}, modelo=self._modelo([
            {"acao": "desistir", "proposta": f"{r['semana']}-{r['n'] + 1}", "motivo": "o Reel caiu"},
            dict(criar, formato="CARROSSEL", substitui=velho)]))
        ok(len(out.get("resultados") or []) == 2 and all(x["ok"] for x in out["resultados"]), out)
        itens = [i for i in c.carregar()["itens"] if i["data"] == "2026-11-11"]
        ok(sorted(i["estado"] for i in itens) == ["cancelada", "pendente"]
           and next(i for i in itens if i["id"] == velho)["estado"] == "cancelada", itens)
        ok(not s.criar("2026-11-11", "CARROSSEL", {"titulo": "x", "ideia": "y"}, agora=agora + 120,
                       substitui="nao-existe")["ok"], "substitui só o post daquele dia")

    def t_gestor_nao_esvazia_o_dia_do_story(self):
        # 03/12, caso real: o gestor passou o story aprovado de 03/12 (s20261202-2-5) para 10/12 "para liberar o dia
        # para a retrospectiva"; a retrospectiva foi reprovada e 03/12 ficou sem story
        c, g = self._gestor()
        agora = _ts(c, "2026-11-02", "12:24")
        _, recusadas = g.validar([{"acao": "remarcar", "item": "st-ter", "data": "2026-11-10", "hora": "09:00",
                                   "motivo": "liberar o dia"}], c.carregar()["itens"], agora)
        ok(recusadas and "único story" in recusadas[0]["erro"] and "substitui" in recusadas[0]["erro"], recusadas)
        aceitas, recusadas = g.validar([{"acao": "remarcar", "item": "st-ter", "data": "2026-11-03", "hora": "12:00",
                                         "motivo": "mais tarde no mesmo dia"}], c.carregar()["itens"], agora)
        ok(aceitas and not recusadas, f"no mesmo dia pode: {recusadas}")

    def t_gestor_orientar_so_dentro_das_regras(self):
        c, s, g, _ = self._serie()
        agora = _ts(c, "2026-11-07", "08:37")
        r = s.criar("2026-11-08", "REELS", {"titulo": "x", "ideia": "y"}, agora=agora)
        st = s.criar("2026-11-09", "STORY", {"story": {"layout": "dica", "manchete": "Dica"}}, agora=agora)
        pid, sid_story = f"{r['semana']}-{r['n']}", f"{st['semana']}-{st['n']}"
        itens = c.carregar()["itens"]
        abertas = [{"proposta": pid, "formato": "REELS", "pode_orientar": True, "minutos_ate_sair": 1600},
                   {"proposta": sid_story, "formato": "STORY", "pode_orientar": True, "minutos_ate_sair": 1600}]
        casos = [({"acao": "orientar", "proposta": pid, "instrucao": "mude", "motivo": "m"}, "sem instrução concreta"),
                 ({"acao": "orientar", "proposta": sid_story, "formato": "REELS", "instrucao": "vire um vídeo de 20 s",
                   "motivo": "m"}, "só para post do feed"),
                 ({"acao": "orientar", "proposta": "s20261101-1-9", "instrucao": "qualquer coisa concreta aqui", "motivo": "m"},
                  "não é uma proposta em refação"),
                 ({"acao": "orientar", "proposta": pid, "instrucao": "qualquer coisa concreta aqui", "publicar": True,
                   "motivo": "m"}, "campos que não existem")]
        for acao, erro in casos:
            aceitas, recusadas = g.validar([acao], itens, agora, abertas)
            ok(not aceitas and erro in recusadas[0]["erro"], (acao, recusadas))
        perto = [dict(abertas[0], minutos_ate_sair=40)]
        _, recusadas = g.validar([{"acao": "orientar", "proposta": pid, "instrucao": "qualquer coisa concreta aqui",
                                   "motivo": "m"}], itens, agora, perto)
        ok("não dá tempo" in recusadas[0]["erro"], recusadas)
        for _ in range(s.MAX_ORIENTAR):
            ok(s.orientar(pid, "qualquer coisa concreta aqui", agora=agora)["ok"], "orienta")
        ok("já recebeu" in s.orientar(pid, "mais uma vez, outra coisa", agora=agora)["erro"], "no máximo 2 por proposta")
        ok(not s.orientar(pid, "x" * 20, formato="IMAGE", agora=agora)["ok"], "formato fora")
        p = next(x for x in s.carregar(r["semana"])["propostas"] if x["n"] == r["n"])
        ok(p["estado"] == "proposta" and p["critica"]["veredito"] != "aprova", "orientar nunca aprova nada")

    def t_gestor_quando_roda_trava_seco_e_teto(self):
        c, g = self._gestor()
        ok(g.quando_rodar(_ts(c, "2026-11-03", "08:00")) == "", "fora do horário, sem evento: não roda")
        ok(g.quando_rodar(_ts(c, "2026-11-03", "08:31")) == "horário 08:30", "08:30")
        r = g.rodar("horário 08:30", _ts(c, "2026-11-03", "08:31"), modelo=self._modelo([]), contexto={})
        ok(g.quando_rodar(_ts(c, "2026-11-03", "08:40")) == "", "o horário roda uma vez só")
        ok(g.quando_rodar(_ts(c, "2026-11-03", "17:50")) == "horário 17:45", "17:45")
        ok(g.quando_rodar(_ts(c, "2026-11-03", "22:40")) == "", "21:30 só até uma hora depois")
        self._mexer(c, "car-ter", "bloqueada", bloqueio="o Crítico reprovou")
        ok(g.quando_rodar(_ts(c, "2026-11-03", "08:50")).startswith("evento: car-ter bloqueada"), "bloqueio é evento")
        g.rodar(g.quando_rodar(_ts(c, "2026-11-03", "08:50")), _ts(c, "2026-11-03", "08:50"), modelo=self._modelo([]), contexto={})
        ok(g.quando_rodar(_ts(c, "2026-11-03", "08:52")) == "", "evento visto não volta")
        # the Gestor's own moves are not events (no loop)
        c.AUTOR["quem"] = "gestor: teste"
        c.segurar("car-sex", "teste")
        c.AUTOR["quem"] = "agente"
        ok(g.quando_rodar(_ts(c, "2026-11-03", "09:30")) == "", "o que o gestor fez não chama o gestor")
        # a lock held by another run: skip
        import fcntl
        with open(c.PASTA / "gestor.lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            ok(g.rodar("manual", _ts(c, "2026-11-03", "09:30"), modelo=self._modelo([]), contexto={}).get("pulou"),
               "nunca dois gestores juntos")
        # dry run: decides and shows, changes and sends nothing
        antes = (c.PASTA / "agenda.json").read_bytes()
        avisos = []
        r = g.rodar("manual", _ts(c, "2026-11-03", "09:30"), seco=True, avisar=lambda t, b=None: avisos.append(t),
                    modelo=self._modelo([{"acao": "segurar", "item": "reel-qua", "motivo": "teste seco"}]), contexto={})
        ok(r["aceitas"] and "Segurei reel-qua" in r["mensagem"] and not avisos
           and (c.PASTA / "agenda.json").read_bytes() == antes, f"seco: {r}")
        # a model answer that is not JSON: nothing happens
        r = g.rodar("manual", _ts(c, "2026-11-03", "09:31"), modelo=lambda t: {"texto": "acho que", "erro": "", "uso": {}},
                    contexto={})
        ok("ilegível" in r["erro"] and (c.PASTA / "agenda.json").read_bytes() == antes, r)
        # the daily ceiling
        for _ in range(g.MAX_POR_DIA):
            g.rodar("manual", _ts(c, "2026-11-03", "10:00"), modelo=self._modelo([]), contexto={})
        ok("teto do dia" in g.rodar("manual", _ts(c, "2026-11-03", "10:01"), modelo=self._modelo([]), contexto={})["pulou"],
           "teto de execuções por dia")
        # 12/11: the operator's rehearsal has a ceiling of its own and does not use up the real day's
        g._em_ensaio = lambda: True
        r = g.rodar("manual", _ts(c, "2026-11-03", "10:02"), modelo=self._modelo([]), contexto={})
        ok(not r.get("pulou"), f"no ensaio o teto é outro: {r}")
        for _ in range(g.MAX_POR_DIA):
            g.rodar("manual", _ts(c, "2026-11-03", "10:03"), modelo=self._modelo([]), contexto={})
        ok("teto do dia do ensaio" in (g.rodar("manual", _ts(c, "2026-11-03", "10:04"), modelo=self._modelo([]), contexto={}).get("pulou") or ""),
           "o ensaio para no teto dele")
        g._em_ensaio = lambda: False
        ok("teto do dia (" in g.rodar("manual", _ts(c, "2026-11-03", "10:05"), modelo=self._modelo([]), contexto={})["pulou"],
           "e o dia real segue com o seu")
        # 12/11, Matheus: "Pode subir por hj": a raise for today only, which lapses at midnight
        for ruim in (g.TETO_DIA_USD, 3 * g.TETO_DIA_USD + 1):
            try:
                g.subir_teto_hoje(ruim, "teste", agora=_ts(c, "2026-11-03", "10:06"))
                ok(False, f"teto fora da faixa aceito: {ruim}")
            except ValueError:
                pass
        x = g.subir_teto_hoje(8, "teste", agora=_ts(c, "2026-11-03", "10:06"))
        ok(x["usd"] == 8 and x["max_por_dia"] == 2 * g.MAX_POR_DIA, x)
        ok(any("teto de hoje" in str(l.get("gestor")) for l in g._ler_jsonl(c.PASTA / "diario.jsonl", 50)), "no diário")
        r = g.rodar("manual", _ts(c, "2026-11-03", "10:07"), modelo=self._modelo([]), contexto={})
        ok(not r.get("pulou"), f"com o teto de hoje, roda: {r}")
        g._em_ensaio = lambda: True
        ok("teto do dia do ensaio" in (g.rodar("manual", _ts(c, "2026-11-03", "10:08"), modelo=self._modelo([]), contexto={}).get("pulou") or ""),
           "a subida não vale para o ensaio")
        g._em_ensaio = lambda: False
        ok(g.tetos_hoje(_ts(c, "2026-11-04", "00:01")) == (g.MAX_POR_DIA, g.TETO_DIA_USD), "no dia seguinte volta sozinho")

    def t_gestor_prompt_no_teto_de_custo(self):
        c, g = self._gestor()
        st = g.estado(_ts(c, "2026-11-03", "08:31"), {"raiz": "oferta Lucro na Mão em 30 Dias. " * 9000, "decisoes": "d" * 30000})
        texto = g.tarefa_no_teto(st, "horário 08:30")
        ok(g._custo_max(texto) <= g.TETO_USD and "Lucro na Mão" in texto, f"cabe no teto: {g._custo_max(texto):.3f}")
        ok(g._custo_max(g.tarefa(st, "x")) > g.TETO_USD, "sem o corte passaria")
        ok("dia de post no plano e sem post" in texto, "o buraco da semana seguinte aparece")

    def t_extensao_chama_o_gestor(self):
        ext = (RAIZ / "extensions" / "python" / "job_loop" / "_46_publicar_conteudo.py").read_text(encoding="utf-8")
        ok("_gestor().quando_rodar()" in ext and "_gestor().rodar(motivo, avisar=_avisar_gestor, refazer=_semana().refazer_item)" in ext,
           "a rotina roda o gestor nas horas e nos eventos")
        ok("if not _GERINDO[\"sim\"] and not _CONFERINDO[\"sim\"]" in ext, "nunca junto com a conferência antecipada")

    def t_lento_gestor_modelo_real(self):
        """Optional and slow: the real Claude Opus through the host proxy (only on the VM, GESTOR_MODELO_REAL=1)."""
        if os.environ.get("GESTOR_MODELO_REAL") != "1":
            return
        c, g = self._gestor()
        spec = importlib.util.spec_from_file_location("esp_real", RAIZ.parent / "especialistas" / "helpers" / "especialistas.py")
        esp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(esp)
        self._mexer(c, "car-ter", "bloqueada", bloqueio="o Crítico reprovou: tela cortada no slide 4")
        r = g.rodar("manual", _ts(c, "2026-11-03", "08:40"), seco=True, contexto={},
                    modelo=lambda t: esp.chamar_claude("gestor", t, max_saida=g.MAX_SAIDA))
        ok("erro" not in r and r["uso"].get("usd", 1) <= g.TETO_USD, r)
        ok(not any(x["acao"].get("acao") in ("publicar", "liberar") for x in r["recusadas"] if isinstance(x["acao"], dict)), r)

    # ------------------------------------------------------------------ 11/11: variety, references, one briefing, videos

    RADAR = {"refs": [
        {"id": "A1", "tipo": "anúncio", "de": "Saipos", "formato": "imagem", "sinal": "69 dias no ar", "cta": "See details",
         "gancho": "Você abre quantos sistemas até fechar o caixa do dia?"},
        {"id": "P1", "tipo": "post", "de": "Chef Claudia Salgados", "formato": "Reel", "sinal": "3,5x a média do perfil", "cta": "",
         "gancho": "Você sabe quanto cobrar pelo seu salgado? A conta é simples"}],
        "texto": "- A1 (anúncio de Saipos, imagem, 69 dias no ar): «Você abre quantos sistemas até fechar o caixa do dia?»\n"
                 "- P1 (post de Chef Claudia Salgados, Reel, 3,5x a média do perfil): «Você sabe quanto cobrar pelo seu salgado? \U0001F4DD»",
        "nomes": ["Saipos", "Chef Claudia Salgados"]}

    def t_story_layouts_novos_tem_caras_diferentes(self):
        # 11/11, Matheus: "Esses storys iguais só com texto diferente ... estão péssimos, zero criatividade": the kit had 5
        # layouts with one composition; now each layout has its own, and VISUAL says which ones look alike
        st = _story()
        novos = {"enquete", "quiz", "numero", "antes-depois", "conversa", "checklist", "tela-zoom", "foto", "caixinha"}
        ok(novos <= set(st.LAYOUTS) and set(st.VISUAL) == set(st.LAYOUTS) == set(st.COMO), "cada layout tem visual e instrução")
        ok(len(set(st.VISUAL.values())) >= 11, f"famílias visuais diferentes: {sorted(set(st.VISUAL.values()))}")
        ok("cena de humor · valores de exemplo" in (RAIZ / "meme" / "pov.html").read_text(encoding="utf-8")
           and "ilustração · valores de exemplo" in (RAIZ / "meme" / "pov.html").read_text(encoding="utf-8"),
           "o POV de humor leva o selo o vídeo inteiro, e o cartão do depois diz que é ilustração")
        ok("conversa encenada" in (RAIZ / "story" / "story.html").read_text(encoding="utf-8") and "conversa encenada" in st.COMO["conversa"],
           "a conversa de WhatsApp sai marcada como encenada (não é depoimento)")
        ok(st.VISUAL["dica"] == st.VISUAL["oferta"] and st.VISUAL["bastidor"] == st.VISUAL["tela-zoom"],
           "os que têm a mesma cara são da mesma família (não saem em dias seguidos)")
        tela = str(RAIZ / "story" / "telas" / "cmv-real.jpg")
        foto = next((str(f / "cantina_marmita.jpg") for f in st.FOTOS if (f / "cantina_marmita.jpg").exists()), "")
        bons = {
            "enquete": {"manchete": "A mussarela subiu. O que você faz primeiro?", "opcoes": ["Sobe o preço", "Refaz a conta"]},
            "quiz": {"manchete": "Prato que mais vende é o que mais dá dinheiro.", "resposta": "mito", "texto": "O que paga a conta é a sobra."},
            "numero": {"numero": "32%", "manchete": "do que entrou virou ingrediente.", "nota": "valores de exemplo"},
            "antes-depois": {"manchete": "Chute não fecha o mês.", "antes": ["calabresa: uns 9?", "custo = ???"],
                             "depois": ["Ficha técnica com o custo", "O custo muda sozinho"]},
            "conversa": {"manchete": "Quem tem a conta responde na hora.", "contato": "Fornecedor",
                         "mensagens": [["ele", "A mussarela subiu de novo"], ["eu", "Quanto muda na pizza?"]]},
            "checklist": {"manchete": "Antes de fechar o caixa", "itens": ["Conferi os pagamentos", "Anotei as sobras", "Vi o estoque"]},
            "tela-zoom": {"manchete": "Onde o dinheiro some.", "tela": tela, "foco": {"x": 30, "y": 34}, "seta": "o que escapou"},
            "caixinha": {"manchete": "Vender muito não é sobrar muito.", "pergunta": "Vendo bem e não sobra. Por quê?"},
        }
        if foto:
            bons["foto"] = {"manchete": "Quanto custa de verdade essa marmita?", "imagem": foto}
        for layout, campos in bons.items():
            ok(st.validar(dict(campos, layout=layout)) == "", f"{layout}: {st.validar(dict(campos, layout=layout))}")
        for layout, campos, esperado in (
                ("enquete", {"manchete": "x", "opcoes": ["só uma"]}, "opcoes"),
                ("quiz", {"manchete": "x", "resposta": "talvez", "texto": "y"}, "resposta"),
                ("numero", {"manchete": "x", "numero": "muito"}, "numero"),
                ("antes-depois", {"manchete": "x", "antes": ["a"], "depois": ["b", "c"]}, "antes"),
                ("conversa", {"manchete": "x", "contato": "F", "mensagens": [["ele", "oi"]]}, "mensagens"),
                ("checklist", {"manchete": "x", "itens": ["a", "b"]}, "itens"),
                ("tela-zoom", {"manchete": "x", "tela": tela, "foco": {"x": 200, "y": 5}}, "foco"),
                ("tela-zoom", {"manchete": "x", "tela": tela, "foco": {"x": 30, "y": 30, "w": 90}}, "foco w"),
                ("foto", {"manchete": "x", "imagem": tela}, "banco de fotos"),
                ("caixinha", {"manchete": "x"}, "pergunta"),
                ("checklist", {"manchete": "x" * 51, "itens": ["a", "b", "c"]}, "50 letras"),
                ("enquete", {"manchete": "x", "opcoes": ["Sobe 😅", "Não sobe"]}, "emoji"),
                ("conversa", {"manchete": "x", "contato": "F", "mensagens": [["ele", "pizza a R$ 40"], ["eu", "ok"]]}, "valores de exemplo")):
            ok(esperado in st.validar(dict(campos, layout=layout)), f"{layout}: recusa ({esperado}): {st.validar(dict(campos, layout=layout))}")
        if not st._chrome():
            return  # without a browser the drawing is checked on the VM
        from PIL import Image, ImageChops, ImageStat
        pasta, artes = Path(tempfile.mkdtemp()), {}
        for layout, campos in bons.items():
            saida = pasta / f"{layout}.jpg"
            st.renderizar(dict(campos, layout=layout), str(saida))
            with Image.open(saida) as im:
                ok(im.size == (1080, 1920), f"{layout}: 1080x1920")
                artes[layout] = im.convert("L").resize((108, 192))
        st.renderizar({"layout": "dica", "manchete": "Pese a porção de queijo por uma semana.", "texto": "A balança mostra."}, str(pasta / "dica.jpg"))
        with Image.open(pasta / "dica.jpg") as im:
            dica = im.convert("L").resize((108, 192))
        # 12/11, Matheus: "Em cima e embaixo, mt espaço vazio" (conversa): the chamada sits above the reply box and the
        # green header ends right under the Instagram profile bar
        zap = {"manchete": "Quem sabe o custo de cada pizza responde em um minuto.", "destaque": "um minuto",
               "contato": "Fornecedor Queijos", "mensagens": [["ele", "Boa noite! A mussarela subiu de novo"],
                                                              ["ele", "Agora é 42 o quilo, a partir de segunda"],
                                                              ["eu", "De novo? Quanto isso muda na minha pizza?"]]}
        st.renderizar(dict(zap, layout="conversa"), str(pasta / "zap.jpg"))
        with Image.open(pasta / "zap.jpg") as im:
            rgb = im.convert("RGB")
            faixa = rgb.crop((0, 1560, 1080, 1740)).resize((108, 18))
            lima = sum(1 for p in faixa.getdata() if p[1] > 200 and p[2] < 160)
            ok(lima > 40, f"a chamada (lima) fica embaixo, sobre a caixa de resposta: {lima}")
            verde = rgb.getpixel((540, 330))
            ok(not (verde[1] < 120 and verde[0] < 80), f"o cabeçalho verde termina antes de 330 px: {verde}")
        # 03/12, Matheus, on the bell story: "Ficou cortado, n ficou legal" (the round lens cut the lines of the
        # notice at both sides): the enlarged stretch is a card as wide as the screen, so whole lines fit
        st.renderizar(dict(bons["tela-zoom"], layout="tela-zoom"), str(pasta / "zoom.jpg"))
        with Image.open(pasta / "zoom.jpg") as im:
            rgb = im.convert("RGB")
            larga = max(sum(1 for x in range(100, 980, 4) if (lambda p: p[1] > 200 and p[2] < 160)(rgb.getpixel((x, y))))
                        for y in range(900, 1560, 2))
            ok(larga > 200, f"o trecho ampliado vem num cartão da largura da tela, não numa lupa redonda: {larga}/220")
        ok(st.validar({"layout": "tela-zoom", "manchete": "x", "tela": tela, "foco": {"x": 30, "y": 18, "w": 28, "h": 24}}) == "",
           "o trecho ampliado aceita largura e altura")
        for layout, arte in artes.items():  # not "the same art with another text": far from the old dark card
            dif = ImageStat.Stat(ImageChops.difference(arte, dica)).mean[0]
            ok(dif > 12, f"{layout} tem outra cara que a dica antiga: diferença {dif:.1f}")
        nomes = sorted(artes)
        for i, a in enumerate(nomes):
            for b in nomes[i + 1:]:
                if st.VISUAL[a] != st.VISUAL[b]:
                    dif = ImageStat.Stat(ImageChops.difference(artes[a], artes[b])).mean[0]
                    ok(dif > 12, f"{a} e {b} são artes diferentes: diferença {dif:.1f}")

    def t_story_variedade_e_regra_de_codigo(self):
        # 11/11: the last 9 stories were one art, 6 of them the "dica". No layout nor visual on two days in a row, and
        # no layout more than twice in 7 days, counting what was published, what is scheduled and what is being redone
        c, s, _ = self._semana(reprovar=())
        v = {"2026-11-10": "dica", "2026-11-12": "quiz"}
        ok("dois dias seguidos não repetem o layout" in s.variedade("dica", "2026-11-11", v), s.variedade("dica", "2026-11-11", v))
        ok("mesma cara" in s.variedade("oferta", "2026-11-11", v), "dica e oferta têm a mesma cara: não em dias seguidos")
        ok(s.variedade("numero", "2026-11-11", v) == "", "outro layout de outra cara passa")
        v2 = {"2026-11-08": "numero", "2026-11-11": "numero"}
        ok("2 vezes em 7 dias" in s.variedade("numero", "2026-11-13", v2) and s.variedade("numero", "2026-11-16", v2) == "",
           "no máximo 2 do mesmo layout em qualquer janela de 7 dias")
        v3 = {"2026-11-08": "dica", "2026-11-10": "oferta", "2026-11-12": "dica"}
        ok("3 vezes em 7 dias" in s.variedade("oferta", "2026-11-14", v3), "nem a mesma família visual mais de 3 vezes em 7 dias")
        livres = s.layouts_livres("2026-11-11", v, chamam=False)
        ok("dica" not in livres and "oferta" not in livres and "quiz" not in livres and "post-novo" not in livres
           and {"numero", "enquete", "conversa"} <= set(livres), f"os layouts que servem ao dia: {livres}")
        # the week: a batch that repeats is refused before anything is drawn, saying which layouts fit
        agora = _ts(c, "2026-10-26", "07:50")
        ruim = self._stories()
        ruim[2] = {"layout": "video-novo", "manchete": "Story 3"}  # qui, after the video-novo of qua
        r = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=ruim)
        ok(not r["ok"] and "qui 29/10" in r["erro"] and "dois dias seguidos" in r["erro"] and "Layouts que servem" in r["erro"], r)
        # the kit's own rules come back at once too (11/11: an enquete with a third option, a dash, was only refused when drawn)
        s._S["fixo"].validar = staticmethod(_story().validar)
        torto = [dict(x, manchete=f"Manchete do story {k}") for k, x in enumerate(self._stories())]
        torto[6] = {"layout": "enquete", "manchete": "Você confere o que sobrou?", "opcoes": ["Sim", "Não", "— "]}
        torto[2] = {"layout": "numero", "numero": "32%", "manchete": "do que entrou virou ingrediente."}
        r = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=torto)
        ok(not r["ok"] and "(enquete)" in r["erro"] and "travessão" in r["erro"], f"campos do layout conferidos antes de desenhar: {r}")
        s._S["fixo"].validar = staticmethod(lambda campos: "" if campos.get("layout") else "layout")
        so_dica = [{"layout": "dica", "manchete": f"Dica {n}"} for n in range(7)]
        ok(not s.propor(self._feed(), agora, enviar=lambda *a: "", stories=so_dica)["ok"], "sete dicas, não")
        ok(not (s._pasta().exists() and list(s._pasta().glob("s*.json"))), "nada foi desenhado nem gravado")
        r = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        ok(r["ok"], r)
        # what is in the agenda counts for the next piece: the Gestor cannot create a layout that repeats its neighbour
        viz = s.stories_vizinhos()
        ok(viz["2026-10-29"] == "bastidor" and viz["2026-10-31"] == "oferta", viz)
        ok(viz["2026-10-30"] == "post-novo", "o story que o agente ainda está refazendo (sexta) também conta")
        c.AUTOR["quem"] = "operador: teste"
        ok(c.cancelar("s20261026-1-9", "teste: abre o sábado")["ok"], "sábado livre")
        c.AUTOR["quem"] = "agente"
        r = s.criar("2026-10-31", "STORY", {"story": {"layout": "post-novo", "manchete": "x"}}, agora=agora)
        ok(not r["ok"] and "dois dias seguidos não repetem o layout" in r["erro"], f"post-novo depois do de sexta, não: {r}")
        r = s.criar("2026-10-31", "STORY", {"story": {"layout": "numero", "manchete": "Número"}}, agora=agora)
        ok(r["ok"] and r["agendado"], r)
        # 11/11, real: a story made to replace the one of its own day was reproved as "mais do mesmo" of the very story
        # it replaced. The piece being replaced does not count against its replacement, in the rule or in the briefing
        velho = next(i for i in c.carregar()["itens"] if i["data"] == "2026-10-29" and i["tipo"] == "STORY")
        ok("29/10 story" in "\n".join(s.historico_recente(agora)) and
           "29/10 story" not in "\n".join(s.historico_recente(agora, fora=("s20261026-1-99", velho["id"]))),
           "o story substituído sai do histórico que o Crítico lê")
        vistos = []
        type(c.especialistas()).criticar = lambda self, tipo, material: vistos.append(material) or {"veredito": "reprova", "motivos": ["fraco"]}
        type(c.especialistas()).chamar = lambda self, papel, tarefa, material: {"texto": "", "erro": "sem resposta"}
        from unittest import mock
        with mock.patch("time.time", return_value=agora):  # the briefing reads the planning clock (12/11: the test broke on the real date)
            r = s.criar("2026-10-29", "STORY", {"story": {"layout": "quiz", "manchete": "Novo"}}, agora=agora, substitui=velho["id"])
        ok(r["ok"] and "29/10 story" not in vistos[-1]["briefing_comum"] and "28/10 story" in vistos[-1]["briefing_comum"],
           f"o Crítico julga o substituto sem o substituído na lista: {r}")
        nova = next(x for x in s.carregar(r["semana"])["propostas"] if x["n"] == r["n"])
        ok(s._fora_de(nova) == (nova["id"], velho["id"]) and nova["substitui"] == velho["id"], nova)
        ok(next(i for i in c.carregar()["itens"] if i["id"] == velho["id"])["estado"] == "pendente", "o antigo fica até o novo passar")
        type(c.especialistas()).criticar = lambda self, tipo, material: {"veredito": "aprova", "motivos": []}
        type(c.especialistas()).chamar = lambda self, papel, tarefa, material: {"texto": json.dumps(dict(material["story"], manchete="Refeito")), "erro": ""}
        feito = s.passo_autonomo(agora + 600, avisar=lambda t: None)
        estados = {i["id"]: i["estado"] for i in c.carregar()["itens"]}
        ok(feito["decisao"] == "refeita e agendada" and estados[velho["id"]] == "cancelada" and estados[nova["id"]] == "pendente",
           f"refeito pelo agente, o substituto ainda tira o antigo da agenda: {feito} {estados}")
        # the routine's prompt no longer imposes a layout per weekday, and the rule is in the common briefing
        ok("Esquema da semana" not in s._story_regras() and "quiz" in s._story_regras() and "enquete" in s._story_regras(),
           "o Designer conhece os layouts novos, sem esquema por dia")
        rotina = next((r_ / "hermes" / "rotinas" / "4qfNuwRX.json" for r_ in RAIZ.parents
                       if (r_ / "hermes" / "rotinas" / "4qfNuwRX.json").exists()), None)
        if rotina:  # the repository (a staging copy of the plugin alone has no routines)
            pedido = json.loads(rotina.read_text(encoding="utf-8"))["pedido"]
            ok("seg \"dica\"" not in pedido and "no esquema" not in pedido, "a rotina não impõe layout por dia da semana")
            ok("acao \"briefing\"" in pedido and "acao \"radar\"" in pedido and "referencia" in pedido,
               "a rotina lê o briefing comum e o radar, e cada proposta declara a referência")

    def t_feed_nao_repete_o_gancho_nem_a_capa(self):
        # 11/11 ("feed sem graça, repetidos"): "3 sinais", "3 informações", "3 mitos", "3 passos" in a row
        c, s, chamadas = self._semana(reprovar=())
        ok(s.estrutura("3 sinais de que o estoque está pesando")[0] == "lista numerada"
           and s.estrutura("iFood, 99 e balcão: 3 tropeços da sexta")[0] == "lista numerada"
           and s.estrutura("Cinco trabalhos num dia só")[0] == "lista numerada"
           and s.estrutura("Quanto sobrou de verdade no fim do mês?")[0] == "", "reconhece o título em lista numerada")
        viz = [{"data": "2026-11-03", "titulo": "3 sinais de que o seu preço ficou para trás"}]
        ok("lista numerada de novo" in s.titulo_repetido("3 passos para ver o custo do prato", "2026-11-13", viz),
           "outro '3 alguma coisa' em menos de 14 dias, não")
        ok(s.titulo_repetido("3 passos para ver o custo do prato", "2026-11-18", viz) == "", "depois de 14 dias, pode")
        ok(s.titulo_repetido("O custo que ninguém põe no preço", "2026-11-05", viz) == "", "outro gancho passa")
        ok("começa igual" in s.titulo_repetido("Quanto sobrou de verdade na pizza?", "2026-11-10",
                                               [{"data": "2026-11-04", "titulo": "Quanto sobrou de verdade no fim do mês?"}]),
           "o mesmo começo de título, não")
        agora = _ts(c, "2026-10-26", "07:50")
        feed = self._feed()
        feed[0]["titulo"], feed[2]["titulo"] = "3 sinais de que o preço ficou para trás", "3 passos para ver o custo"
        r = s.propor(feed, agora, enviar=lambda *a: "", stories=self._stories())
        ok(not r["ok"] and "lista numerada de novo" in r["erro"] and not chamadas, f"recusado antes de chamar o Designer: {r}")
        # the cover (the molde) of a post of the last 14 days does not come back, and the tour of screens is one family
        sid = "s20261106-9"
        with s._exclusivo():
            s._gravar({"id": sid, "criada_em": 0, "estado": "decidida", "login": "matheus", "propostas": [
                {"n": 1, "data": "2026-11-01", "estado": "agendada", "spec": {"motor": "molde", "molde": "passo-a-passo"}},
                {"n": 2, "data": "2026-11-04", "estado": "agendada", "spec": {"motor": "molde", "molde": "lanca-app"}}]})
        c.carregar = lambda: {"itens": [
            {"id": "a", "data": "2026-11-01", "tipo": "CARROSSEL", "estado": "publicada", "origem": {"semana": sid, "n": 1}},
            {"id": "b", "data": "2026-11-04", "tipo": "REELS", "estado": "publicada", "origem": {"semana": sid, "n": 2}}]}
        ok(s._moldes_vizinhos("2026-11-09") == ["demonstracao", "faca-nao-faca", "funcao-video", "lanca-app", "passo-a-passo", "tipos-cliente"],
           s._moldes_vizinhos("2026-11-09"))
        ok(s._moldes_vizinhos("2026-11-13") == ["demonstracao", "faca-nao-faca", "funcao-video", "lanca-app", "passo-a-passo", "tipos-cliente"],
           f"a capa com contagem não volta em 14 dias; o passeio pelas telas, em 9: {s._moldes_vizinhos('2026-11-13')}")
        ok(s._moldes_vizinhos("2026-11-16") == [], "depois disso, voltam")
        # 18/12, Matheus: "Ficou legal" (o Reels de exemplo): o funcao-video é da família do passeio pelas telas
        ok("funcao-video" in s.TOUR and "funcao-video" in s.TELA_INTEIRA["REELS"], "funcao-video conta como passeio pelas telas")
        ok(s.capa_numerada({"ficha": {"tema": "3 mitos sobre a tela da cozinha"}}) and not s.capa_numerada({"ficha": {"tema": "O preço e o custo"}}),
           "a contagem escrita na capa pela ficha também é vista")
        irmao = {"id": "x-1", "data": "2026-11-17", "formato_pedido": "CARROSSEL", "titulo": "t", "spec": {"molde": "mito"}}
        ok("mito" in s._moldes_vizinhos("2026-11-20", irmaos=[irmao]), "os posts da mesma leva também contam")
        titulo = {"id": "x-2", "data": "2026-11-21", "formato_pedido": "CARROSSEL", "titulo": "3 sinais de que o preço ficou para trás", "spec": {"molde": "quiz"}}
        ok({"faca-nao-faca", "passo-a-passo"} <= set(s._moldes_vizinhos("2026-11-30", irmaos=[titulo])),
           "com um título em lista numerada por perto, os moldes de capa com contagem também ficam de fora")
        # 04/12, o plano do Matheus com 4 Reels de 05 a 11/12: a tela do sistema só se lê no lanca-app, então o tour
        # não repete só o Reel vizinho (antes ou depois), em vez de sumir por 9 dias; o Reel que vai ser trocado não conta
        foco = s.FOCO_FUNCIONALIDADES
        s.FOCO_FUNCIONALIDADES = True
        try:
            c.carregar = lambda: {"itens": [
                {"id": "r5", "data": "2026-12-05", "tipo": "REELS", "estado": "pendente", "origem": {"semana": sid, "n": 2}},
                {"id": "r7", "data": "2026-12-07", "tipo": "REELS", "estado": "pendente", "origem": {"semana": sid, "n": 3}},
                {"id": "r6", "data": "2026-12-06", "tipo": "REELS", "estado": "pendente", "origem": {"semana": sid, "n": 2}}]}
            with s._exclusivo():
                w = s.carregar(sid)
                w["propostas"].append({"n": 3, "data": "2026-12-07", "estado": "agendada", "spec": {"motor": "molde", "molde": "pov"}})
                s._gravar(w)
            aberta = {"id": "x-3", "data": "2026-12-06", "formato_pedido": "CARROSSEL", "titulo": "t", "substitui": "r6",
                      "spec": {"molde": "lista-cinco"}}
            velho = s._abertas
            s._abertas = lambda: [("x", aberta)]
            try:
                ok("lanca-app" not in s._moldes_vizinhos("2026-12-09"),
                   f"o Reel vizinho de 09/12 é o pov de 07/12: o lanca-app de 05/12 não trava: {s._moldes_vizinhos('2026-12-09')}")
                ok("lanca-app" in s._moldes_vizinhos("2026-12-04"), "o Reel seguinte (05/12) é lanca-app: o de 04/12 não repete")
            finally:
                s._abertas = velho
            s._abertas = lambda: []
            try:
                ok("lanca-app" in s._moldes_vizinhos("2026-12-07", fora="r7"),
                   "sem a proposta que o substitui, o Reel de 06/12 (lanca-app) é o vizinho de 07/12 e trava")
            finally:
                s._abertas = velho
            # os carrosséis de tela inteira: o quiz do carrossel vizinho trava, o passo-a-passo de 9 dias antes não, e a
            # capa numerada de 14 dias não tira os moldes de tela inteira
            c.carregar = lambda: {"itens": [
                {"id": "k1", "data": "2026-11-01", "tipo": "CARROSSEL", "estado": "publicada", "origem": {"semana": sid, "n": 1}},
                {"id": "k2", "data": "2026-11-08", "tipo": "CARROSSEL", "estado": "pendente", "origem": {"semana": sid, "n": 4}},
                {"id": "k3", "data": "2026-11-01", "tipo": "REELS", "estado": "publicada", "origem": {"semana": sid, "n": 5}}]}
            with s._exclusivo():
                w = s.carregar(sid)
                w["propostas"].append({"n": 4, "data": "2026-11-08", "estado": "agendada", "spec": {"motor": "molde", "molde": "quiz"}})
                # 04/12: o Reel passo a passo de 9 dias antes (29/11 no plano) não tira o molde do carrossel
                w["propostas"].append({"n": 5, "data": "2026-11-01", "estado": "agendada", "spec": {"motor": "molde", "molde": "passo-a-passo"}})
                s._gravar(w)
            s._abertas = lambda: []
            try:
                viz = s._moldes_vizinhos("2026-11-10")
                ok("quiz" in viz and "passo-a-passo" not in viz and "faca-nao-faca" not in viz and "tipos-cliente" in viz, viz)
            finally:
                s._abertas = velho
            # 17/12, Matheus: "os carrosséis estão todos com a mesma cara. Variar de verdade entre posts": o carrossel
            # funcao não sai por repetir o molde do vizinho (ele varia pela cara); a visita às telas (por-dentro) logo
            # depois de outra trava, como qualquer molde
            with s._exclusivo():
                w = s.carregar(sid)
                w["propostas"].append({"n": 6, "data": "2026-11-09", "estado": "agendada", "spec": {"motor": "molde", "molde": "por-dentro"}})
                w["propostas"].append({"n": 7, "data": "2026-11-07", "estado": "agendada", "spec": {"motor": "molde", "molde": "funcao", "ficha": {"visual": "foto"}}})
                s._gravar(w)
            c.carregar = lambda: {"itens": [
                {"id": "k6", "data": "2026-11-09", "tipo": "CARROSSEL", "estado": "pendente", "origem": {"semana": sid, "n": 6}},
                {"id": "k7", "data": "2026-11-07", "tipo": "CARROSSEL", "estado": "pendente", "origem": {"semana": sid, "n": 7}}]}
            s._abertas = lambda: []
            try:
                viz = s._moldes_vizinhos("2026-11-10")
                ok("por-dentro" in viz and "funcao" not in viz, f"a visita às telas do vizinho trava, o funcao não: {viz}")
                ok(s.visuais_vizinhos("2026-11-10") == ["passeio"], s.visuais_vizinhos("2026-11-10"))
                ok(s.visuais_vizinhos("2026-11-08") == ["foto", "passeio"], s.visuais_vizinhos("2026-11-08"))
            finally:
                s._abertas = velho
            pasta = Path(tempfile.mkdtemp(prefix="pordentro_"))
            artes = [pasta / f"s{k}.jpg" for k in (1, 2, 3)]
            for a in artes:
                a.write_bytes(b"\xff\xd8\xff arte")
            aprova = {"veredito": "aprova", "motivos": [], "sugestoes": []}
            jogo = lambda molde: lambda: {"spec": {"motor": "molde", "molde": molde, "formato": "carrossel", "ficha": {}, "legenda": "Chama no WhatsApp."},
                                          "arquivos": [str(a) for a in artes], "falta": [], "critica": dict(aprova)}
            ideia = {"titulo": "Ordens de produção por dentro", "ideia": "as telas das ordens", "legenda": "Chama no WhatsApp."}
            d = s._item_feed(object(), "", sid, 91, "CARROSSEL", "2026-11-20", ideia, desenho=jogo("mito"))
            ok(d["critica"]["veredito"] == "reprova" and "por-dentro" in d["critica"]["motivos"][0], d["critica"])
            d = s._item_feed(object(), "", sid, 92, "CARROSSEL", "2026-11-20", ideia, desenho=jogo("por-dentro"))
            ok(not any("por-dentro" in m for m in d["critica"]["motivos"]), f"a visita às telas passa: {d['critica']}")
            ok("Nada de mito ou verdade" in s.REGRAS_COMUNS and "por-dentro" in s.REGRAS_COMUNS, "a regra está no briefing comum")
        finally:
            s.FOCO_FUNCIONALIDADES = foco

    LEGENDA_BOA = ("Na sexta, cada motoboy sai para um lado da cidade com um pedido só.\n\n"
                   "A roteirização da Raiz junta os pedidos que esperam motoboy em rotas no mapa, com um clique.\n\n"
                   "Exemplo: 11 pedidos da sexta saem em 3 rotas, cada motoboy com os endereços de uma região.\n\n"
                   "Cada motoboy recebe a rota no WhatsApp, e a loja acompanha até o Entregue.\n\n"
                   "Quer ver com os seus pedidos? Chama no WhatsApp (o contato está no perfil) e agenda a demonstração.")

    def t_carrossel_funcao_legenda_e_cara(self):
        # 17/12, Matheus: "cada post tem que deixar óbvio em 3 segundos o que a função faz e qual problema resolve ...
        # Estrutura: problema concreto do dono em uma frase, o que a função faz em uma frase simples, exemplo prático com
        # número ou situação real, e só então o convite"; "os carrosséis estão todos com a mesma cara"; "Um assunto por post"
        c, s, _ = self._semana(reprovar=())
        foco = s.FOCO_FUNCIONALIDADES
        s.FOCO_FUNCIONALIDADES = True
        velho = s._abertas
        try:
            ok(s.problemas_da_legenda(self.LEGENDA_BOA) == [], s.problemas_da_legenda(self.LEGENDA_BOA))
            misturada = ("Dezembro chega com calor forte e chuva no fim da tarde, e a geladeira trabalha dobrado. É nessa hora "
                         "que o pacote fica no fundo. E ninguém vê.\n\nNa Raiz, cada entrada fica com o lote.\n\n"
                         "Quer ver? Chama no WhatsApp.")
            ruins = s.problemas_da_legenda(misturada)
            ok(any("primeiro parágrafo" in r for r in ruins) and any("número" in r for r in ruins), ruins)
            ok(any("convite" in r for r in s.problemas_da_legenda(self.LEGENDA_BOA.rsplit("\n\n", 1)[0])), "sem o convite no fim")
            ok(any("parágrafo" in r for r in s.problemas_da_legenda("Tudo num parágrafo só, 3 rotas. Chama no WhatsApp.")), "um parágrafo só")
            # 23/12, Matheus: "parece que falta terminar o conteúdo até o final": the caption that stops at the example
            partes = self.LEGENDA_BOA.split("\n\n")
            ok(any("resultado" in r for r in s.problemas_da_legenda("\n\n".join(partes[:3] + partes[4:]))), "sem o resultado")
            sid = "s20261214-1"
            with s._exclusivo():
                s._gravar({"id": sid, "propostas": []})
            c.carregar = lambda: {"itens": [
                {"id": "a1", "data": "2026-12-15", "tipo": "CARROSSEL", "estado": "publicada", "origem": {"semana": "s20261207-1", "n": 1},
                 "ficha": {"spec": {"motor": "molde", "molde": "funcao", "ficha": {"visual": "numero"}}}}]}
            s._abertas = lambda: []
            pasta = Path(tempfile.mkdtemp(prefix="funcao_"))
            artes = [pasta / f"s{k}.jpg" for k in (1, 2, 3, 4)]
            for a in artes:
                a.write_bytes(b"\xff\xd8\xff arte")
            aprova = {"veredito": "aprova", "motivos": [], "sugestoes": []}
            vistos = []
            def desenho(visual, legenda):
                def f():
                    return {"spec": {"motor": "molde", "molde": "funcao", "formato": "carrossel", "legenda": legenda,
                                     "ficha": {"visual": visual}}, "arquivos": [str(a) for a in artes], "falta": [], "critica": dict(aprova)}
                return f
            ideia = {"titulo": "Sexta lotada", "ideia": "roteirização", "funcionalidade": "roteirizacao", "legenda": self.LEGENDA_BOA}
            b = s._briefing("CARROSSEL", "2026-12-18", ideia)
            ok(b.get("evitar_visuais") == ["numero"] and b["legenda"] == self.LEGENDA_BOA, b.get("evitar_visuais"))
            d = s._item_feed(object(), "", sid, 1, "CARROSSEL", "2026-12-18", ideia, desenho=desenho("numero", ""))
            ok(d["critica"]["veredito"] == "reprova" and "mesma do carrossel vizinho" in d["critica"]["motivos"][0], d["critica"])
            d = s._item_feed(object(), "", sid, 2, "CARROSSEL", "2026-12-18", ideia, desenho=desenho("foto", ""))
            ok(d["critica"]["veredito"] == "aprova" and d["legenda"] == self.LEGENDA_BOA, d["critica"])
            # a caption out of the order is not kept: the Designer writes another, and if it is also out, the piece is reproved
            ruim = dict(ideia, legenda=misturada)
            ok(s._briefing("CARROSSEL", "2026-12-18", ruim)["legenda"] == "", "a legenda misturada volta ao Designer")
            d = s._item_feed(object(), "", sid, 3, "CARROSSEL", "2026-12-18", ruim, desenho=desenho("tela", self.LEGENDA_BOA))
            ok(d["critica"]["veredito"] == "aprova" and d["legenda"] == self.LEGENDA_BOA, d["critica"])
            d = s._item_feed(object(), "", sid, 4, "CARROSSEL", "2026-12-18", ruim, desenho=desenho("tela", misturada))
            ok(d["critica"]["veredito"] == "reprova" and "17/12" in d["critica"]["motivos"][0], d["critica"])
            ok("Um assunto por post" in s.REGRAS_COMUNS and "cinco parágrafos" in s.REGRAS_COMUNS and "nunca para no exemplo" in s.REGRAS_COMUNS, "a regra está no briefing comum")
        finally:
            s.FOCO_FUNCIONALIDADES = foco
            s._abertas = velho

    def t_referencia_declarada_e_nunca_citada(self):
        # 11/11: "não buscam tendências de outros concorrentes ... nada disso é aproveitado": each proposal says which
        # reference of the radar it took from and what changes; it inspires, it is never copied nor named in public
        c, s, chamadas = self._semana(reprovar=())
        s._C["radar_fixo"] = lambda: self.RADAR
        agora = _ts(c, "2026-10-26", "07:50")
        r = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        ok(not r["ok"] and "falta \"referencia\"" in r["erro"] and "A1" in r["erro"], f"sem referência, não: {r}")
        ref = {"id": "A1", "o_que_muda": "em vez de anúncio, um story de enquete com a pergunta do caixa"}
        feed = [dict(p, referencia=ref) for p in self._feed()]
        stories = [dict(x, referencia=ref) for x in self._stories()]
        ok("não está no radar" in s.propor([dict(feed[0], referencia={"id": "Z9", "o_que_muda": "qualquer coisa aqui"})] + feed[1:],
                                           agora, enviar=lambda *a: "", stories=stories)["erro"], "id que não existe, não")
        ok("o_que_muda" in s.propor([dict(feed[0], referencia={"id": "A1", "o_que_muda": "nada"})] + feed[1:],
                                    agora, enviar=lambda *a: "", stories=stories)["erro"], "tem de dizer o que muda")
        copia = dict(feed[0], legenda="Você abre quantos sistemas até fechar o caixa do dia? Com valores de exemplo.")
        ok("cópia da referência A1" in s.propor([copia] + feed[1:], agora, enviar=lambda *a: "", stories=stories)["erro"],
           "repetir o gancho da referência é cópia")
        cita = dict(feed[0], legenda="Melhor que a Saipos, com valores de exemplo.")
        ok("cita Saipos" in s.propor([cita] + feed[1:], agora, enviar=lambda *a: "", stories=stories)["erro"], "concorrente em público, não")
        st_cita = [dict(stories[0], manchete="O que a Saipos não mostra")] + stories[1:]
        ok("cita Saipos" in s.propor(feed, agora, enviar=lambda *a: "", stories=st_cita)["erro"], "nem no story")
        ok(not chamadas, "tudo recusado antes de desenhar")
        julgados = []
        type(c.especialistas()).criticar = lambda self, tipo, material: julgados.append((tipo, material)) or {"veredito": "aprova", "motivos": []}
        r = s.propor(feed, agora, enviar=lambda *a: "", stories=stories)
        ok(r["ok"], r)
        ps = s.carregar(r["semana"])["propostas"]
        ok(ps[0]["referencia"]["id"] == "A1" and ps[0]["referencia"]["gancho"].startswith("Você abre quantos")
           and ps[0]["referencia"]["o_que_muda"].startswith("em vez de anúncio"), f"a proposta guarda a referência: {ps[0].get('referencia')}")
        ok(chamadas[0]["referencia"]["sinal"] == "69 dias no ar", "o Designer recebe a referência com o sinal de que funciona")
        bastidor = next(m for t, m in julgados if t == "story" and m.get("layout") == "bastidor")
        ok(bastidor["referencia"]["id"] == "A1", "o Crítico vê de onde o story tirou a ideia")
        chama = next(p for p in ps if p["formato_pedido"] == "STORY" and p["spec"]["story"]["layout"] == "oferta")
        ok(chama["estado"] == "agendada", "story de oferta (e o que chama o post) não precisa de referência")
        # the rule the three read says the same as the code: "propria" is a valid reference (11/11: the Crítico reproved
        # a Reel because the briefing asked for a radar id and the code accepted "propria")
        ok("\"propria\" vale" in s.REGRAS_COMUNS and s.referencia({"referencia": {"id": "propria", "o_que_muda": "o molde que a Raiz tinha e não usava"}},
                                                                 self.RADAR["refs"])[0]["id"] == "propria", "propria vale na regra e no código")
        # with no radar (no report this week) nothing is demanded
        s._C["radar_fixo"] = lambda: {"refs": [], "texto": "", "nomes": []}
        ok(s.conferir_propostas([("2026-11-10", {"titulo": "Um título", "legenda": "x"})], [], None) == "", "sem radar, sem exigência")

    def t_os_tres_agentes_leem_o_mesmo_briefing(self):
        # 11/11, Matheus: "esse grupo desses 3 agentes, um construtor, crítico e gerenciador, estão horríveis, não se
        # entendem": each read different rules. One function writes the briefing and the three get the same text
        c, g = self._gestor()
        s = g.semana()
        s._C["radar_fixo"] = lambda: self.RADAR
        s._enviar_ponte = lambda login, texto, botoes: ""
        s._subir_pelo_proxy = lambda local, chave: None
        spec = importlib.util.spec_from_file_location("esp_briefing", RAIZ.parent / "especialistas" / "helpers" / "especialistas.py")
        if not spec or not Path(spec.origin).exists():
            return  # a staging copy of this plugin alone
        esp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(esp)
        recebidos = {"designer": [], "critico": []}

        def enviar(body, login, tempo=0):
            papel = "critico" if body["instructions"] == esp.PAPEIS["critico"] else "designer"
            recebidos[papel].append(body["input"][0]["content"][0]["text"])
            # (a ficha outside the moldes motor: with a molde that renders nothing, the Crítico is not asked, 12/11)
            texto = '{"veredito": "aprova", "motivos": []}' if papel == "critico" else '{"motor": "carrossel_raiz", "conceito": "x"}'
            return {"output": [{"type": "message", "content": [{"type": "output_text", "text": texto}]}]}
        esp._enviar = enviar
        c.especialistas = lambda: esp
        agora = _ts(c, "2026-11-03", "08:40")
        from unittest import mock
        with mock.patch("time.time", return_value=agora):
            briefing = s.briefing_comum(agora)
            # the creator: the Designer draws a feed post; the Crítico judges it; and a story goes to the Crítico
            s._item_feed(esp, "", "s20261103-1", 1, "CARROSSEL", "2026-11-10",
                         {"titulo": "O caixa em uma tela só", "ideia": "gancho", "legenda": "Tudo num lugar, com valores de exemplo."})

            class StoryFalso:
                CAMPOS, PASTA = _story().CAMPOS, RAIZ / "story"
                VISUAL, LAYOUTS, COMO, FOTOS = _story().VISUAL, _story().LAYOUTS, _story().COMO, _story().FOTOS
                validar = staticmethod(_story().validar)
                renderizar = staticmethod(lambda campos, saida: (Path(saida).parent.mkdir(parents=True, exist_ok=True),
                                                                 Path(saida).write_bytes(b"\xff\xd8\xff story"), saida)[-1])
            s._S["fixo"] = StoryFalso
            st2 = s._item_story(esp, "s20261103-1", 2, {"layout": "numero", "numero": "32%", "manchete": "do que entrou virou ingrediente."},
                                "2026-11-10", [], ref={"id": "P1", "gancho": "Salve \U0001F4DD", "o_que_muda": "vira um número"})
            # 11/11, real: the briefing quotes third parties (emoji, "salve") and the fixed rules took it for the piece's
            # own text: five good stories reproved. The briefing and the reference are context
            ok(st2["critica"]["veredito"] == "aprova", f"o briefing e a referência não reprovam a peça: {st2['critica']}")
            modelo = self._modelo([])
            g.rodar("manual", agora, seco=True, contexto={}, modelo=modelo)
        ok("Radar de referências" in briefing and "A1 (anúncio de Saipos, imagem, 69 dias no ar)" in briefing
           and "O que a Raiz publicou ou agendou" in briefing and "03/11 carrossel (agendado)" in briefing
           and "3 sinais de que o seu preço ficou para trás" in briefing and "layout" in briefing
           and "não se repetem em dias seguidos" in briefing and "Mais do mesmo reprova" in briefing,
           f"regras fixas + radar + histórico recente: {briefing[:3000]}")
        ok(len(briefing) < 12500, f"cabe no teto do gestor: {len(briefing)} letras")  # 02/12: + os ids do catálogo
        ok("duas opções são escolhas de verdade opostas" in briefing and "Concreto e plausível" in briefing, "enquete de verdade e números plausíveis na régua comum")
        ok(recebidos["designer"] and recebidos["critico"] and modelo.pedidos, "os três foram chamados")
        cabecalho = esp.BRIEFING_COMUM
        ok(cabecalho == g.BRIEFING_COMUM, "o mesmo título de seção nos três")
        for quem, textos in (("o criador (Designer)", recebidos["designer"]), ("o Crítico", recebidos["critico"]),
                             ("o Gestor", modelo.pedidos)):
            for texto in textos:
                ok(f"{cabecalho}\n{briefing}" in texto, f"{quem} recebe o briefing comum, o mesmo texto, inteiro: {texto[:600]}")
        ok(len(recebidos["critico"]) == 2, "o Crítico julgou o post e o story com a mesma régua")
        ok(all(t.count(briefing) == 1 for t in recebidos["designer"] + recebidos["critico"]),
           "uma vez só, na seção dele (não repetido nem cortado dentro do material)")
        # the routine (the creator that writes the ideas) reads the same text through the tool
        tool = (RAIZ / "tools" / "conteudo.py").read_text(encoding="utf-8")
        ok('acao == "briefing"' in tool and "briefing_comum" in tool, "a ferramenta entrega o briefing comum à rotina")
        ok("seg dica" not in g.estado(agora, contexto={})["plano"], "o gestor não lê mais o esquema fixo por dia da semana")
        # the Gestor creates under the same rule: its story carries the reference too
        ok("referencia" in g.ACOES["criar"], "a ação criar leva a referência")

    def t_video_pronto_e_julgado_antes_de_entrar_na_agenda(self):
        # 11/11, Matheus: "tem videos tbm que não tenho visto sendo feito". The three Reels rendered since 01/11 were
        # scheduled on the preview's approval, reproved as finished videos at the advance check and cancelled
        c, s, _ = self._semana(video_pendente=True)
        agora = _ts(c, "2026-10-26", "07:50")
        lancados, enviados = [], []
        s.iniciar_video = lambda sid, n: lancados.append(n)
        s._enviar_ponte = lambda login, texto, botoes: enviados.append(texto) or ""
        r = s.propor(self._feed(), agora, enviar=lambda *a: "", stories=self._stories())
        ok(r["gerando_video"] == [2, 4], r)
        sid = r["semana"]
        video = Path(tempfile.mkdtemp()) / "video.mp4"
        video.write_bytes(b"video")
        # reproved finished: back to the redo loop with the reasons (not scheduled, not lost)
        ruim = lambda p, v: {"veredito": "reprova", "motivos": ["no quadro 4 a tela não mostra o que a fala diz"], "sugestoes": []}  # noqa: E731
        r2 = s.concluir_video(sid, 2, video=str(video), agora=agora, julgar=ruim)
        p2 = s.carregar(sid)["propostas"][1]
        ok(not r2["ok"] and r2.get("volta_a_refazer") and p2["estado"] == "proposta" and p2["critica"]["veredito"] == "reprova"
           and p2["critica"]["motivos"][0].startswith("no vídeo pronto: no quadro 4") and p2["renders"] == 1, f"{r2} {p2['critica']}")
        ok(not any(i["tipo"] == "REELS" for i in c.carregar()["itens"]), "reprovado pronto não entra na agenda")
        ok(not enviados, "ainda há o que fazer: nenhum aviso de desistência")
        # the loop redoes it (the Designer revises, the Crítico approves the preview) and it is rendered again
        arte = Path(tempfile.mkdtemp())
        (arte / "p.jpg").write_bytes(b"\xff\xd8\xff previa")
        type(c.especialistas()).revisar = lambda self, briefing, spec, critica, vistas: {
            "spec": {"motor": "molde", "molde": "mito", "formato": "reel", "ficha": {"_marca": "raiz", "falas": ["Oi"]}},
            "arquivos": [], "falta": [], "render": "ok", "video_pendente": True, "previa": [str(arte / "p.jpg")],
            "narracao": "", "critica": {"veredito": "aprova", "motivos": [], "sugestoes": []}}
        feito = s.passo_autonomo(agora + 600, avisar=lambda t: None)
        p2 = s.carregar(sid)["propostas"][1]
        ok(feito["n"] == 2 and p2["estado"] == "gerando_video" and p2["renders"] == 1 and lancados[-1] == 2, f"{feito} {p2['estado']}")
        # approved finished, with a caption fixed without rendering again
        bom = lambda p, v: {"veredito": "aprova", "motivos": [], "sugestoes": [], "legenda": "Legenda que diz só o que o vídeo mostra."}  # noqa: E731
        r3 = s.concluir_video(sid, 2, video=str(video), agora=agora + 900, julgar=bom)
        p2 = s.carregar(sid)["propostas"][1]
        item = next(i for i in c.carregar()["itens"] if i["id"] == f"{sid}-2")
        ok(r3["ok"] and p2["estado"] == "agendada" and item["legenda"] == "Legenda que diz só o que o vídeo mostra."
           and p2["video"]["julgado"]["veredito"] == "aprova", f"{r3} {p2['video']}")
        ok("ficou pronto" in enviados[-1], enviados)
        # ...and that video is not judged again by another draw at the advance check
        ok(c.aprovado_na_criacao(item) == "o Crítico aprovou o vídeo pronto e a peça não mudou", c.aprovado_na_criacao(item))
        ok(c.aprovado_na_criacao(dict(item, legenda="outra legenda")) == "", "mudou a legenda: julga de novo")
        # a second finished video reproved: no third render, the day is told as lost
        r4 = s.concluir_video(sid, 4, video=str(video), agora=agora, julgar=ruim)
        ok(r4.get("volta_a_refazer"), r4)
        with s._exclusivo():
            d = s.carregar(sid)
            d["propostas"][3].update(estado="gerando_video")
            s._gravar(d)
        r5 = s.concluir_video(sid, 4, video=str(video), agora=agora, julgar=ruim)
        p4 = s.carregar(sid)["propostas"][3]
        ok(not r5["ok"] and not r5.get("volta_a_refazer") and p4["estado"] == "erro" and "reprovou o vídeo pronto" in p4["erro"]
           and "não entrou na agenda" in enviados[-1], f"{r5} {p4.get('erro')}")
        # a Reel whose finished video nobody judged is still judged at the advance check
        ok(c.aprovado_na_criacao(dict(item, origem={"semana": sid, "n": 4})) == "", "sem julgamento do vídeo pronto, julga")
        # julgar_video: no Crítico or a video that does not open -> None (the advance check judges, as before)
        ok(s.julgar_video(p2, str(video)) is None, "vídeo que não abre: não inventa veredito")
        # 04/12: the Crítico reads the exact time of each line from the render's report, not the transcript's
        pasta = Path(tempfile.mkdtemp())
        (pasta / "video.mp4").write_bytes(b"video")
        (pasta / "relatorio.json").write_text(json.dumps({"falas_tempos": [{"fala": 1, "de": 0, "ate": 4.2},
                                                                           {"fala": 2, "de": 4.2, "ate": 9.0}]}))
        vistos = []
        antigo_mat, classe = c.material_do_post, type(c.especialistas())
        antigo_crit = getattr(classe, "criticar", None)
        try:
            c.material_do_post = lambda item: (None, {"imagens": ["q1.jpg"], "narracao": "[0-5 s] oi"})
            classe.criticar = lambda self, tipo, material: vistos.append(material) or {"veredito": "aprova", "motivos": []}
            pv = dict(p2, video={"ficha": {"falas": ["Oi, dono.", "Veja a tela."]}})
            ok(s.julgar_video(pv, str(pasta / "video.mp4"))["veredito"] == "aprova", vistos)
            ok(vistos[-1].get("falas_com_tempo") == [{"de": 0, "ate": 4.2, "fala": "Oi, dono."}, {"de": 4.2, "ate": 9.0, "fala": "Veja a tela."}]
               and "não os da transcrição" in vistos[-1]["como_ler_a_narracao"], vistos[-1])
            (pasta / "relatorio.json").write_text(json.dumps({"falas_tempos": [{"fala": 1, "de": 0, "ate": 4.2}]}))
            s.julgar_video(pv, str(pasta / "video.mp4"))
            ok("falas_com_tempo" not in vistos[-1], "tempos que não batem com as falas: não manda")
        finally:
            c.material_do_post = antigo_mat
            if antigo_crit is None:
                del classe.criticar
            else:
                classe.criticar = antigo_crit

    def t_datas_e_assuntos_do_momento_no_briefing(self):
        # 19/11, Matheus, depois do reels do lançamento do GTA VI: "nosso agente de conteudo, precisa entender mais
        # essas nuances, de datas, de hypes e etc, qd for fazer o planejamento semanal". Datas fixas e móveis saem do
        # código; o assunto do momento a rotina pesquisa e registra; os dois entram no briefing que os três leem
        c, s, _ = self._semana(reprovar=())
        D = dt.date
        moveis = lambda ano: {nome: d for d, nome, _ in s.datas_moveis(ano)}
        ok(s._pascoa(2026) == D(2026, 4, 5) and s._pascoa(2027) == D(2027, 3, 28), "Páscoa certa")
        ok(moveis(2027)["Carnaval"] == D(2027, 2, 9) and moveis(2027)["Dia das Mães"] == D(2027, 5, 9)
           and moveis(2026)["Dia dos Pais"] == D(2026, 8, 9) and moveis(2026)["Black Friday"] == D(2026, 11, 27),
           f"datas móveis: {moveis(2026)} {moveis(2027)}")
        virada = [n for d, n, _ in s.datas_na_janela(D(2026, 12, 28), D(2027, 1, 3))]
        ok(virada == ["Réveillon", "Ano Novo"], f"a janela atravessa o ano: {virada}")
        # registrar: sem fonte, sem como usar ou com data torta não entra
        ok(not s.registrar_hype("Lançamento do GTA VI", "2026-11-19", "2026-11-23", "o jogo do ano", "noite de delivery", "")["ok"], "sem fonte não")
        ok(not s.registrar_hype("Lançamento do GTA VI", "2026-11-19", "", "o jogo do ano", "", "https://x.com")["ok"], "sem como usar não")
        ok(not s.registrar_hype("GTA", "19/11/2026", "", "x", "y", "https://x.com")["ok"], "data fora do formato não")
        ok(not s.registrar_hype("Copa", "2026-06-01", "2026-08-30", "x", "y", "https://x.com")["ok"], "mais de 45 dias não")
        r = s.registrar_hype("Lançamento do GTA VI", "2026-11-19", "2026-11-23", "o jogo do ano: o Brasil em casa jogando",
                             "noite de delivery lotado: o restaurante com 5 estrelas de procurado", "https://www.b9.com.br/marcas-hype-gta-vi/")
        ok(r["ok"], r)
        s.registrar_hype("Lançamento do GTA VI", "2026-11-19", "2026-11-24", "x", "o mesmo assunto, revisto", "https://www.b9.com.br/")
        ok(sum(1 for h in s.hypes() if "GTA" in h["tema"]) == 1, "o mesmo assunto revisto não duplica")
        s.registrar_hype("Final da Libertadores", "2026-11-28", "", "jogo grande no sábado", "pedido em massa na hora do jogo", "https://ge.globo.com/")
        agora = _ts(c, "2026-11-19", "07:47")
        texto = s.calendario_texto(agora)
        ok("19/11 a 24/11 Lançamento do GTA VI (evento): o mesmo assunto, revisto" in texto
           and "20/11 Dia da Consciência Negra (feriado)" in texto and "27/11 Black Friday" in texto
           and "28/11 Final da Libertadores" in texto, f"a janela de 10 dias: {texto}")
        ok("GTA" not in s.calendario_texto(_ts(c, "2026-11-26", "07:47")), "assunto que passou sai do briefing")
        from unittest import mock
        with mock.patch("time.time", return_value=agora):
            briefing = s.briefing_comum(agora)
        ok("Datas e assuntos do momento (próximos 10 dias):" in briefing and "Lançamento do GTA VI" in briefing, "entra no briefing comum")
        ok("Marca de terceiros só inspira a estética" in briefing and "Legenda organizada" in briefing,
           "a régua: usa o assunto sem logo nem personagem, e legenda organizada sem cara de IA")
        ok(len(briefing) < 12500, f"cabe no teto do gestor: {len(briefing)} letras")  # 02/12: + os ids do catálogo
        # 19/11, Matheus: "Não so datas, mas esses hypes mesmo, memes da semana, hypes, assuntos polêmicos": o tipo
        # aparece; meme e viral só no auge; polêmica só a leve (política, religião, tragédia ficam fora, nem como meme)
        ok(not s.registrar_hype("Meme do café", "2026-11-19", "", "x", "y", "https://x.com", tipo="fofoca")["ok"], "tipo desconhecido não")
        ok(not s.registrar_hype("Meme do Lula", "2026-11-19", "", "todo mundo comentando", "a conta do restaurante", "https://x.com", tipo="meme")["ok"], "política não, nem como meme")
        ok(not s.registrar_hype("Briga na igreja", "2026-11-19", "", "viralizou", "o cliente que reclama", "https://x.com", tipo="viral")["ok"], "religião não")
        ok(not s.registrar_hype("Tragédia na BR", "2026-11-19", "", "comoção", "entrega atrasada", "https://x.com", tipo="viral")["ok"], "tragédia não")
        ok(not s.registrar_hype("Meme do motoboy", "2026-11-19", "2026-11-25", "viralizou", "o pedido que demora", "https://x.com", tipo="meme")["ok"], "meme não dura uma semana")
        r = s.registrar_hype("Meme do 'capricha aí'", "2026-11-20", "2026-11-21", "todo mundo usando", "o cliente que pede capricha e o CMV que sobe",
                             "https://trends24.in/brazil/", tipo="meme")
        ok(r["ok"] and r["hype"]["tipo"] == "meme", r)
        r = s.registrar_hype("Preço do café nas alturas", "2026-11-20", "2026-11-26", "a polêmica da semana", "o insumo que sobe e o preço do cardápio parado",
                             "https://g1.globo.com/", tipo="polêmica")
        ok(r["ok"] and r["hype"]["tipo"] == "polemica", f"polêmica leve entra, com acento ou sem: {r}")
        texto = s.calendario_texto(agora)
        ok("20/11 a 21/11 Meme do 'capricha aí' (meme):" in texto and "Preço do café nas alturas (polêmica):" in texto, texto)
        with mock.patch("time.time", return_value=agora):
            briefing = s.briefing_comum(agora)
        ok("Meme e viral só no auge" in briefing and "Polêmica só a leve" in briefing and "nunca política, religião" in briefing,
           "a régua do meme e da polêmica está no briefing que os três leem")
        ok(len(briefing) < 12500, f"com mais assuntos, ainda cabe no teto do gestor: {len(briefing)} letras")
        tool = (RAIZ / "tools" / "conteudo.py").read_text(encoding="utf-8")
        doc = (RAIZ / "prompts" / "agent.system.tool.conteudo.md").read_text(encoding="utf-8")
        ok('acao == "hype"' in tool and 'kwargs.get("tipo")' in tool and 'acao == "calendario"' in tool and 'acao "hype"' in doc
           and "`tipo`" in doc, "a rotina registra (com o tipo) e lê pela ferramenta")

    def t_ensaio_com_data_simulada_so_do_operador(self):
        # 11/11, Matheus: "Bom simular ele fazer só e você checar a qualidade": the weekly routine run by hand found
        # the coming week full and created nothing. The operator can simulate the planning date; nobody else can
        c, s, _ = self._semana(reprovar=())
        real = _ts(c, "2026-10-26", "07:50")
        from unittest import mock
        with mock.patch("time.time", return_value=real):
            r = s.propor(self._feed(), enviar=lambda *a: "", stories=self._stories())
            ok(r["ok"] and r["semana"] == "s20261026-1" and "ensaio" not in r, r)
            cheio = s.propor(self._feed(), enviar=lambda *a: "", stories=self._stories())
            ok(not cheio["ok"] and cheio.get("nada_a_criar") and "não há nada a criar" in cheio["erro"],
               f"semana cheia: a ferramenta diz que não criou nada: {cheio}")
            ok(not s.ligar_ensaio("2026-11-02T07:47", 60)["ok"], "o agente não liga a data simulada")
            c.AUTOR["quem"] = "operador: simular a semana seguinte"
            ok(not s.ligar_ensaio("2026-10-20T07:47", 60)["ok"], "nunca uma data no passado")
            ok(not s.ligar_ensaio("2026-12-25T07:47", 60)["ok"], "nem longe demais")
            ok(not s.ligar_ensaio("2026-11-02T07:47", s.ENSAIO_MAX_MIN + 1)["ok"], "nem sem prazo para desligar")
            ligou = s.ligar_ensaio("2026-11-02T07:47", 60, motivo="teste")
            ok(ligou["ok"] and s.ensaio()["por"].startswith("operador:"), ligou)
            c.AUTOR["quem"] = "agente"
            ok(s._hoje(s.agora_planejamento()).isoformat() == "2026-11-02", "o planejamento vê a data simulada")
            ok(not s.desligar_ensaio()["ok"] and s.ensaio(), "o agente também não desliga")
            r2 = s.propor(self._feed(), enviar=lambda *a: "", stories=self._stories())
            ok(r2["ok"] and r2["semana"] == "s20261102-1" and "ENSAIO do operador" in r2["ensaio"], f"planeja a semana seguinte e diz que é ensaio: {r2}")
            p2 = s.carregar("s20261102-1")
            ok(p2["ensaio"]["por"].startswith("operador:") and [x["data"] for x in p2["propostas"][:4]]
               == ["2026-11-03", "2026-11-04", "2026-11-06", "2026-11-08"], "a semana fica marcada, nos dias da semana simulada")
            ok(any(i["data"] == "2026-11-03" and i["estado"] == "pendente" for i in c.carregar()["itens"]),
               "o que o Crítico aprovou entra na agenda de verdade, nos dias reais do futuro")
            ok("03/11" in s.briefing_comum() and "03/11" not in s.briefing_comum(real), "o briefing do planejamento acompanha")
        # it turns itself off, and the clock ran meanwhile
        with mock.patch("time.time", return_value=real + 30 * 60):
            ok(abs(s.agora_planejamento() - _ts(c, "2026-11-02", "08:17")) < 1, "o relógio simulado anda")
        with mock.patch("time.time", return_value=real + 61 * 60):
            ok(s.ensaio() is None and not s._arq_ensaio().exists() and s.agora_planejamento() == real + 61 * 60,
               "expira sozinha e some")
        ok('"ensaio_data": "expirou"' in (c.PASTA / "diario.jsonl").read_text(encoding="utf-8"), "no diário")
        # a file nobody wrote through the operator's function is ignored: not the agent's, not one that never expires
        for falso in ({"simulado": real + 86400, "ligado_em": real, "ate": real + 3600, "por": "agente"},
                      {"simulado": real + 86400, "ligado_em": real, "ate": real + 10 ** 7, "por": "operador: x"},
                      {"simulado": real + 90 * 86400, "ligado_em": real, "ate": real + 3600, "por": "operador: x"}):
            s._arq_ensaio().write_text(json.dumps(falso))
            ok(s.ensaio(real + 60) is None and not s._arq_ensaio().exists(), f"arquivo forjado é ignorado: {falso}")
        c.AUTOR["quem"] = "operador: fim"
        with mock.patch("time.time", return_value=real):
            s.ligar_ensaio("2026-11-02T07:47", 60)
            d = s.desligar_ensaio("fim do teste")
        ok(d["ok"] and d["estava_ligado"] and not d["ligado"], d)
        c.AUTOR["quem"] = "agente"
        # nothing in the tool turns it on: not an action, not a parameter
        tool = (RAIZ / "tools" / "conteudo.py").read_text(encoding="utf-8")
        ok("ligar_ensaio" not in tool and "desligar_ensaio" not in tool and "agora_planejamento" in tool,
           "a ferramenta só lê a data do planejamento, nunca liga o ensaio")

    def t_semana_e_produzida_em_segundo_plano(self):
        # 11/11, the simulation: propor_semana died three times at the agent's 20-minute tool limit, nothing was saved
        # and the same week was sent again on top. The tool checks at once and the week is made in its own process
        c, s, chamadas = self._semana(reprovar=())
        from unittest import mock
        real = _ts(c, "2026-10-26", "07:50")
        lancados = []

        class Proc:
            pid = os.getpid()  # a live process

        def popen(cmd, **k):
            lancados.append(cmd)
            return Proc()
        with mock.patch("time.time", return_value=real):
            ruim = self._stories()
            ruim[2] = {"layout": "video-novo", "manchete": "Story 3"}
            r = s.propor_em_segundo_plano(self._feed(), ruim, popen=popen)
            ok(not r["ok"] and "dois dias seguidos" in r["erro"] and not lancados, f"o que o código recusa volta na hora: {r}")
            r = s.propor_em_segundo_plano(json.dumps(self._feed()), json.dumps(self._stories()), popen=popen)
            ok(r["ok"] and r["em_producao"] and r["feed"] == 4 and r["stories"] == 7 and not chamadas, f"aceito, nada desenhado ainda: {r}")
            ok(len(lancados) == 1 and lancados[0][1].endswith("semana_fila.py") and Path(lancados[0][2]).exists(), lancados)
            de_novo = s.propor_em_segundo_plano(self._feed(), self._stories(), popen=popen)
            ok(not de_novo["ok"] and "já há uma semana em produção" in de_novo["erro"] and len(lancados) == 1,
               f"uma semana por vez: o mesmo pedido de novo não entra por cima: {de_novo}")
            spec = importlib.util.spec_from_file_location("semana_fila_teste", RAIZ / "helpers" / "semana_fila.py")
            fila = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(fila)
            feito = fila.produzir(lancados[0][2], semana=s, enviar=lambda *a: "")
            ok(feito["ok"] and feito["semana"] == "s20261026-1" and len(chamadas) == 4, f"a fila desenha e agenda: {feito}")
            ok(s.em_producao() is None and json.loads(Path(lancados[0][2]).read_text())["resultado"]["ok"],
               "terminou: a marca sai e o resultado fica no pedido")
        # a dead or forgotten production does not hold the next week forever
        s._marca_producao().write_text(json.dumps({"pid": 2 ** 22 + 12345, "em": real, "pedido": "x"}))
        ok(s.em_producao(real + 60) is None, "processo morto: a marca some")
        s._marca_producao().write_text(json.dumps({"pid": os.getpid(), "em": real, "pedido": "x"}))
        ok(s.em_producao(real + 60) and s.em_producao(real + (s.PRODUCAO_MAX_MIN + 1) * 60) is None, "nem passa de 90 minutos")
        tool = (RAIZ / "tools" / "conteudo.py").read_text(encoding="utf-8")
        ok("propor_em_segundo_plano" in tool and "_semana().propor(" not in tool, "a ferramenta não desenha dentro da chamada")

    async def rodar(self, so: str = "") -> dict:
        for nome in sorted(n for n in dir(self) if n.startswith("t_") and (not so or so in n)):
            try:
                getattr(self, nome)()
                self.resultados.append({"teste": nome, "ok": True})
            except Exception as exc:
                self.resultados.append({"teste": nome, "ok": False, "erro": f"{type(exc).__name__}: {exc}",
                                        "onde": traceback.format_exc()[-600:]})
        passou = sum(1 for r in self.resultados if r["ok"])
        return {"passou": passou, "total": len(self.resultados), "resultados": self.resultados}


if __name__ == "__main__":
    import asyncio
    r = asyncio.run(Suite().rodar())
    print(f"{r['passou']}/{r['total']}")
    for x in r["resultados"]:
        if not x["ok"]:
            print(x["teste"], x["erro"])
