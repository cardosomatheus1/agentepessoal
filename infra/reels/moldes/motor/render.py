#!/usr/bin/env python3
"""Renders a template (molde) with a ficha and a brand.

    render.py <molde> <ficha.json> [--formato reel|story|carrossel] [--saida DIR] [--previa] [--area] [--sem-conferir]

--previa: only the check (at the middle and the end of every scene, or every slide), a contact sheet prev.jpg and, when
the template is narrated, the narration alone in narracao.m4a (approved by ear before the video, decision #39);
without it: the finished video (video.mp4, 1080x1920, 30 fps, audio at -14 LUFS) or the slides (slide1.jpg…).
Exit codes: 0 ok, 2 ficha or template error, 3 the check found problems (text cut, small letters, outside the area
Instagram covers). The report goes to <saida>/relatorio.json.
"""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile, unicodedata, urllib.parse
from multiprocessing import Pool
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "motor"))
from validar import palavras_novas, validar  # noqa: E402
import som  # noqa: E402

FPS = 30
# Produto: a mídia de reserva e as marcas podem morar fora do motor (MOLDES_MIDIA, MOLDES_MARCAS: a pasta do pedido).
# Sem elas vale a pasta ao lado do motor, como na origem.
MIDIA = Path(os.environ.get("MOLDES_MIDIA") or (RAIZ / "midia"))
MARCAS = Path(os.environ.get("MOLDES_MARCAS") or (RAIZ / "marcas"))
# Produto: com MOLDES_VOZ_SO_CACHE=1 a voz vem só do cache preparado antes; o render nunca chama a rede (saída 4).
SO_CACHE_DE_VOZ = os.environ.get("MOLDES_VOZ_SO_CACHE") == "1"
# Produto: com MOLDES_PREVIA_SEM_VOZ=1 a prévia não pede voz (custo zero): as cenas ficam no tempo de um molde sem narração.
PREVIA_SEM_VOZ = os.environ.get("MOLDES_PREVIA_SEM_VOZ") == "1"
CACHE_VOZ = Path(os.environ.get("MOLDES_CACHE", Path.home() / ".cache" / "moldes")) / "voz"
# Produto (ROS-F9-096): o codificador H.264 do vídeo. Na imagem do worker o ffmpeg é build LGPL (HUM-255) e o H.264
# sai pelo OpenH264 (BSD-2-Clause): MOLDES_CODEC_VIDEO=libopenh264. Sem a variável, o libx264 da origem.
CODEC_VIDEO = os.environ.get("MOLDES_CODEC_VIDEO") or "libx264"


def argumentos_do_video():
    """Os argumentos do codificador de vídeo: o libx264 com CRF (origem); o OpenH264 não tem CRF, vai por taxa."""
    if CODEC_VIDEO == "libopenh264":
        return ["-c:v", "libopenh264", "-profile:v", "high", "-b:v", "8M", "-pix_fmt", "yuv420p"]
    return ["-c:v", CODEC_VIDEO, "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium"]
# Matheus, 14/10: "sempre usar Carolina, voz feminina em português do Brasil do Amazon Nova 2 Sonic, como padrão".
VOZ_PADRAO = {"id": "carolina", "motor": "nova-sonic"}
# On the agent VM (22/10) there is no playwright, only patchright (same API), and Agent Zero's own Chromium
CHROMES = ("/a0/tmp/playwright/chromium-1228/chrome-linux/chrome",)


def sync_playwright():
    try:
        from playwright.sync_api import sync_playwright as sp
    except ImportError:
        from patchright.sync_api import Page, sync_playwright as sp
        _mundo_da_pagina(Page)
    return sp()


def _mundo_da_pagina(Page):
    """patchright evaluates in an isolated world by default (22/10: the motor never saw window.MOTOR_PRONTO and every
    render on the VM stopped at 60 s); the templates live in the page's own world, so evaluate there."""
    if getattr(Page.evaluate, "_mundo_da_pagina", False):
        return
    original = Page.evaluate

    def evaluate(self, expression, arg=None, *, isolated_context=False):
        return original(self, expression, arg, isolated_context=isolated_context)
    evaluate._mundo_da_pagina = True
    Page.evaluate = evaluate


def chrome():
    return os.environ.get("CHROME") or next((c for c in CHROMES if Path(c).exists()), None)


def carregar(molde, ficha_path, formato=None):
    pasta = RAIZ / molde
    if not (pasta / "molde.html").exists():
        raise SystemExit(f"molde não existe: {molde}")
    esquema = json.loads((pasta / "esquema.json").read_text())
    ficha = json.loads(Path(ficha_path).read_text())
    erros = validar(esquema, ficha)
    marca_id = ficha.get("_marca", "raiz")
    marca_dir = MARCAS / marca_id
    if not (marca_dir / "marca.json").exists():
        erros.append(f"_marca: marca {marca_id} não existe")
        marca = {}
    else:
        marca = json.loads((marca_dir / "marca.json").read_text())
    formato = formato or ficha.get("_formato") or esquema.get("formatos", ["reel"])[0]
    # every photo needs a record of what it shows (AR Board 13/10: "a imagem tem de ser do que o texto fala")
    idx_p = MIDIA / "fotos" / "indice.json"
    indice = json.loads(idx_p.read_text()) if idx_p.exists() else {}
    def _fotos(x):
        if isinstance(x, str) and x.startswith("fotos/"):
            yield x
        elif isinstance(x, dict):
            for k, v in x.items():
                if not k.startswith("_"): yield from _fotos(v)
        elif isinstance(x, list):
            for v in x: yield from _fotos(v)
    for f in _fotos(ficha):
        if f.split("/", 1)[1] not in indice:
            erros.append(f"{f}: foto sem registro do que mostra (midia/fotos/indice.json)")
    if formato not in esquema.get("formatos", []):
        erros.append(f"formato {formato} não é deste molde")
    return pasta, esquema, ficha, marca, marca_dir, formato, erros


def _palavras(t):
    t = unicodedata.normalize("NFC", t or "").lower()
    return re.findall(r"[\w$%]+", t)


def mesma_fala(texto, transcricao):
    """The voice said exactly the text (same words, same order; punctuation and case do not count). Spaces do not
    count either: Sonic's transcript sometimes glues two words it spoke apart ("quemmora", "raspaspor", 14/10)."""
    a, b = "".join(_palavras(texto)), "".join(_palavras(transcricao))
    return bool(a) and a == b


def narrar_sonic(fala, voz_id, destino, tentativas=3, rodar=subprocess.run):
    """Nova 2 Sonic is a conversation model told to read the text aloud: the transcript of what it said is checked
    word by word, and a reading that adds, drops or changes a word is redone (up to `tentativas`), never used."""
    ultima = ""
    env = dict(os.environ)
    if not env.get("NODE_EXTRA_CA_CERTS") and env.get("AWS_CA_BUNDLE"):  # behind a TLS-terminating proxy (cloud session)
        env["NODE_EXTRA_CA_CERTS"] = env["AWS_CA_BUNDLE"]
    for _ in range(tentativas):
        bruto = destino.with_suffix(".bruto.wav")
        r = rodar(["node", str(RAIZ / "motor" / "voz_sonic.mjs"), str(bruto), fala, voz_id], capture_output=True, text=True,
                  timeout=150, env=env)
        if r.returncode != 0:
            linhas = (r.stderr or r.stdout or "").strip().splitlines()
            ultima = (linhas[-1] if linhas else "erro")[:200]
            continue
        ultima = json.loads(r.stdout.strip().splitlines()[-1]).get("transcricao", "")
        if mesma_fala(fala, ultima):
            # trims the silence the model leaves before and after the reading
            rodar(["ffmpeg", "-v", "error", "-y", "-i", str(bruto), "-af",
                   "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse",
                   str(destino)], check=True)
            bruto.unlink(missing_ok=True)
            return destino
    raise RuntimeError(f"a voz {voz_id} não leu a fala certa depois de {tentativas} tentativas: {fala!r} (ouvido: {ultima!r})")


def voz(ficha, esquema, marca):
    modo = esquema.get("voz", "nao")
    falas = ficha.get("falas")
    if modo == "nao" or not falas or (modo == "opcional" and not ficha.get("_voz", True)):
        return None, None
    v = marca.get("voz") or VOZ_PADRAO
    CACHE_VOZ.mkdir(parents=True, exist_ok=True)
    arqs, dur = [], []
    for f in falas:
        h = hashlib.sha1(f"{v['id']}|{v.get('motor', 'generative')}|{f}".encode()).hexdigest()[:16]
        if v.get("motor") == "nova-sonic":
            mp = CACHE_VOZ / f"{h}.wav"
            if not mp.exists():
                if SO_CACHE_DE_VOZ:
                    raise VozNaoPreparada(f"a fala não foi narrada antes do render: {f!r}")
                narrar_sonic(f, v["id"], mp)
        else:  # Polly (generative/neural): only when a brand asks for it explicitly
            mp = CACHE_VOZ / f"{h}.mp3"
            if not mp.exists() and SO_CACHE_DE_VOZ:
                raise VozNaoPreparada(f"voz {v['id']} ({v.get('motor')}) não foi narrada antes do render")
            if not mp.exists():
                subprocess.run(["aws", "polly", "synthesize-speech", "--region", "us-east-1", "--engine", v.get("motor", "generative"),
                                "--voice-id", v["id"], "--output-format", "mp3", "--sample-rate", "24000", "--text", f, str(mp)],
                               check=True, capture_output=True)
        d = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp)]))
        arqs.append(mp); dur.append(d + esquema.get("pausa_fala", 0.25))  # long commercials breathe more between lines
    dur[-1] += 1.4
    tempos = [0.0]
    for x in dur: tempos.append(round(tempos[-1] + x, 3))
    return tempos, list(zip(arqs, dur))


def filmagens():
    base = MIDIA / "filmagem"
    return {d.name: len(list(d.glob("q*.jpg"))) for d in base.iterdir() if d.is_dir()} if base.exists() else {}


def init_script(ficha, marca, marca_dir, formato, tempos):
    dados = {"FICHA": ficha, "MARCA": marca, "FORMATO": formato, "TEMPOS": tempos,
             "MIDIA": url_do_pedido(MIDIA) + "/", "MARCA_BASE": url_do_pedido(marca_dir) + "/", "FILMAGENS": filmagens()}
    return "".join(f"window.{k}={json.dumps(v, ensure_ascii=False)};" for k, v in dados.items())


class VozNaoPreparada(Exception):
    """Produto: a fala não está no cache preparado antes; o render não narra sozinho."""


# Produto (ROS-F9-098, GAP-23410): a página do Molde não abre por file:// nem com a segurança do Chromium afrouxada (sem
# --disable-web-security nem --allow-file-access-from-files). Ela abre numa origem só do render, que nenhuma rede resolve,
# e cada pedido a essa origem é servido pela rota do Playwright SÓ se o arquivo mora numa das pastas do pedido: o motor
# (código, Moldes, fontes), a mídia (MOLDES_MIDIA, e o destino dos atalhos que a mídia do pedido faz para a de reserva), a
# Marca do pedido e a pasta da mídia do cliente (MOLDES_PEDIDO). O caminho da URL é o caminho absoluto do arquivo; fora
# dessas pastas — outro pedido, /etc, um atalho que sai — é recusado com o motivo e nunca servido.
ORIGEM_DO_PEDIDO = "http://motor-do-pedido.invalid"
PEDIDO = os.environ.get("MOLDES_PEDIDO")
# Pedidos que o próprio Chromium faz sozinho, sem o Molde pedir: não são do Molde, respondem 404 sem virar recusa.
PEDIDOS_DO_NAVEGADOR = ("/favicon.ico",)


def url_do_pedido(caminho):
    """A URL, na origem do render, de um arquivo ou pasta (o caminho absoluto dele, sem resolver atalho)."""
    return ORIGEM_DO_PEDIDO + urllib.parse.quote(os.path.abspath(str(caminho)))


def pastas_do_pedido(marca_dir, midia=None, pedido=None):
    """As pastas reais (atalhos resolvidos) de onde a página pode ler: o motor, a mídia, a Marca e a mídia do cliente.
    A mídia do pedido com filmagem do cliente traz a de reserva por atalho (src/motor-local.ts): o destino de cada atalho
    da mídia (e da pasta de filmagens dela) entra também, e nada além dele."""
    midia = Path(midia if midia is not None else MIDIA)
    pedido = pedido if pedido is not None else PEDIDO
    pastas = [RAIZ, midia, Path(marca_dir)] + ([Path(pedido)] if pedido else [])
    reais = {Path(os.path.realpath(p)) for p in pastas}
    for d in (midia, midia / "filmagem"):
        if d.is_dir():
            reais |= {Path(os.path.realpath(e)) for e in d.iterdir() if e.is_symlink()}
    return sorted(str(r) for r in reais)


def arquivo_do_pedido(url, pastas):
    """O arquivo real que a URL pede, quando ele mora numa das `pastas` (reais); senão None. O caminho é resolvido de
    verdade (`..`, %2e%2e, atalhos) antes de conferir: nada sai da pasta por um caminho torto."""
    partes = urllib.parse.urlsplit(url)
    if f"{partes.scheme}://{partes.netloc}" != ORIGEM_DO_PEDIDO:
        return None
    caminho = urllib.parse.unquote(partes.path)
    if not caminho.startswith("/") or "\x00" in caminho:
        return None
    real = os.path.realpath(caminho)
    if any(real == p or real.startswith(p.rstrip("/") + "/") for p in pastas):
        return Path(real)
    return None


def servir_o_pedido(pg, pastas, fora, recusados):
    """Produto: o render só lê os arquivos do pedido. A origem do render é servida por `arquivo_do_pedido`; o caminho
    fora das pastas vai para `recusados` (vira problema da conferência) e é abortado, nunca servido; file:// também. Pedido
    a outro endereço é abortado e anotado em `fora` (a ficha vem de terceiros: nada nela pode fazer a máquina buscar algo
    na rede)."""
    def rota(route):
        url = route.request.url
        if url.startswith(ORIGEM_DO_PEDIDO + "/"):
            arquivo = arquivo_do_pedido(url, pastas)
            if arquivo is None:
                caminho = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
                if caminho in PEDIDOS_DO_NAVEGADOR:
                    route.fulfill(status=404, body="")
                    return
                recusados.append(caminho[:200]); route.abort("accessdenied")
            elif arquivo.is_file():
                route.fulfill(path=str(arquivo))
            else:
                route.fulfill(status=404, body="")
        elif url.startswith("file:"):
            recusados.append(urllib.parse.unquote(url)[:200]); route.abort("accessdenied")
        elif url.startswith(("data:", "blob:", "about:")):
            route.continue_()
        else:
            fora.append(url[:200]); route.abort()
    pg.route("**/*", rota)


def abrir(pw, pasta, script, formato, pastas):
    # 12/11: the Hermes points TMPDIR at its scratch volume; Chromium keeps its shared memory there and hangs or crashes
    b = pw.chromium.launch(executable_path=chrome(), env={**os.environ, "TMPDIR": "/tmp"})
    pg = b.new_page(viewport={"width": 1080, "height": 1350 if formato == "carrossel" else 1920})
    pg.rede_fora = []
    pg.recusados = []
    servir_o_pedido(pg, pastas, pg.rede_fora, pg.recusados)
    pg.add_init_script(script)
    falhas = []
    pg.on("pageerror", lambda e: falhas.append(str(e)))
    pg.goto(url_do_pedido(pasta / "molde.html"))
    for _ in range(600):  # up to 60 s, but a script error in the template stops at once with the message
        if falhas: b.close(); raise ErroMolde("erro de JavaScript no molde: " + falhas[0][:400])
        if pg.evaluate("window.MOTOR_PRONTO === true"): return b, pg
        pg.wait_for_timeout(100)
    b.close(); raise ErroMolde("o molde não ficou pronto em 60 s")


class ErroMolde(Exception):
    pass


def _trabalho(args):
    pasta, script, formato, quadros, saida, pastas = args
    with sync_playwright() as pw:
        b, pg = abrir(pw, Path(pasta), script, formato, pastas)
        for i, t in quadros:
            pg.evaluate(f"render({t})"); pg.screenshot(path=saida.format(i), type="jpeg", quality=94)
        b.close()


def folha(imagens, destino, largura=270, por_linha=6):
    if not imagens: return
    ins = sum([["-i", str(i)] for i in imagens], [])
    n = len(imagens); linhas = (n + por_linha - 1) // por_linha
    filtros = [f"[{i}:v]scale={largura}:-1[s{i}]" for i in range(n)]
    pad = por_linha * linhas - n
    blocos = []
    for r in range(linhas):
        idx = list(range(r * por_linha, min(n, (r + 1) * por_linha)))
        entradas = "".join(f"[s{i}]" for i in idx)
        if len(idx) == 1 and linhas > 1:
            filtros.append(f"{entradas}pad={largura * por_linha}:ih:0:0:black[l{r}]")
        elif len(idx) < por_linha and linhas > 1:
            filtros.append(f"{entradas}hstack={len(idx)},pad={largura * por_linha}:ih:0:0:black[l{r}]")
        elif len(idx) > 1:
            filtros.append(f"{entradas}hstack={len(idx)}[l{r}]")
        else:
            filtros.append(f"{entradas}null[l{r}]")
        blocos.append(f"[l{r}]")
    filtros.append("".join(blocos) + (f"vstack={linhas}[o]" if linhas > 1 else "null[o]"))
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", ";".join(filtros), "-map", "[o]", "-q:v", "3", str(destino)], check=True)


def nome_da_musica(ficha, esquema, marca):
    """O clima (ou a faixa) da trilha: a ficha escolhe, senão a marca, senão o molde; som.py escolhe a faixa."""
    return ficha.get("_musica") or marca.get("musica") or esquema.get("musica") or "animada"


def juntar_falas(audios, destino):
    """The narration as one file: each line padded to its scene's length, in order."""
    ins = sum([["-i", str(f)] for f, _ in audios], [])
    af = ";".join(f"[{i}:a]apad=whole_dur={d:.3f}[a{i}]" for i, (_, d) in enumerate(audios)) + ";" + "".join(f"[a{i}]" for i in range(len(audios))) + f"concat=n={len(audios)}:v=0:a=1[o]"
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", af, "-map", "[o]", str(destino)], check=True)
    return str(destino)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("molde"); ap.add_argument("ficha")
    ap.add_argument("--formato"); ap.add_argument("--saida"); ap.add_argument("--previa", action="store_true")
    ap.add_argument("--area", action="store_true"); ap.add_argument("--sem-conferir", action="store_true")
    ap.add_argument("--processos", type=int, default=4)
    a = ap.parse_args()
    pasta, esquema, ficha, marca, marca_dir, formato, erros = carregar(a.molde, a.ficha, a.formato)
    saida = Path(a.saida) if a.saida else pasta / "saida" / f"{Path(a.ficha).stem}-{formato}"
    saida.mkdir(parents=True, exist_ok=True)
    rel = {"molde": a.molde, "ficha": str(a.ficha), "formato": formato, "erros": erros, "problemas": [], "avisos": []}
    # Produto (ROS-F9-094, GAP-23401): a mídia de reserva é conferida ANTES da Ficha — faltando as duas, a parada diz que
    # a máquina não está preparada (saída 5), em vez de mandar o dono corrigir uma Ficha que pode estar certa.
    if not (MIDIA / "fotos" / "indice.json").exists():  # Produto: sem a mídia de reserva, parada clara; nunca vídeo sem mídia
        rel["erros"] = [f"MIDIA_AUSENTE: {MIDIA}"]; (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))
        print("MÍDIA AUSENTE:\n  " + str(MIDIA)); sys.exit(5)
    if erros:
        (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))
        print("FICHA RECUSADA:\n  " + "\n  ".join(erros)); sys.exit(2)
    try:
        sem_voz = formato == "carrossel" or (a.previa and PREVIA_SEM_VOZ)
        # Produto (ROS-F9-094, GAP-23301): a prévia sem voz de um molde NARRADO não confere o tempo de leitura — no vídeo
        # a cena dura o que a fala dura, e os 3 s da prévia não dizem nada sobre isso.
        modo_voz = esquema.get("voz", "nao")
        narrada_sem_voz = (formato != "carrossel" and a.previa and PREVIA_SEM_VOZ and modo_voz != "nao" and bool(ficha.get("falas"))
                           and not (modo_voz == "opcional" and not ficha.get("_voz", True)))
        tempos, audios = (None, None) if sem_voz else voz(ficha, esquema, marca)
    except VozNaoPreparada as e:
        rel["erros"] = [f"VOZ_NAO_PREPARADA: {e}"]; (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))
        print("VOZ NÃO PREPARADA:\n  " + str(e)); sys.exit(4)
    script = init_script(ficha, marca, marca_dir, formato, tempos)
    pastas = pastas_do_pedido(marca_dir)
    with sync_playwright() as pw:
        try:
            b, pg = abrir(pw, pasta, script, formato, pastas)
        except ErroMolde as e:
            rel["erros"] = [str(e)]; (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))
            print("MOLDE RECUSOU:\n  " + str(e)); sys.exit(2)
        info = pg.evaluate("({erros: Motor.erros, avisos: Motor.avisos, S: Motor.S, N: Motor.N, DUR: Motor.DUR, slides: Motor._slides.length, "
                           "foto: Motor.def && Motor.def.foto ? Array.from({length: Motor.N}, (_, i) => Motor.def.foto(i)) : [], "
                           "inteira: Motor.def && Motor.def.inteira ? Array.from({length: Motor.N}, (_, i) => Motor.def.inteira(i)) : []})")
        rel["avisos"] = info["avisos"]
        if info["erros"]:
            # Produto (ROS-F9-098): o Molde que recusou porque um arquivo dele foi recusado diz qual era e por quê.
            rel["erros"] = info["erros"] + [f"CAMINHO_FORA_DO_PEDIDO: {c}" for c in dict.fromkeys(pg.recusados)]
            (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))
            print("MOLDE RECUSOU:\n  " + "\n  ".join(rel["erros"])); b.close(); sys.exit(2)
        if a.area: pg.evaluate("Motor.mostrarArea()")
        imgs = []
        if formato == "carrossel":
            for i in range(info["slides"]):
                pg.evaluate(f"Motor.slide({i})"); pg.wait_for_timeout(60)
                for x in ([] if a.sem_conferir else pg.evaluate("Motor.conferir()")): rel["problemas"].append({"slide": i + 1, "msg": x})
                img = saida / f"slide{i + 1}.jpg"; pg.screenshot(path=str(img), type="jpeg", quality=92); imgs.append(img)
        else:
            S, N = info["S"], info["N"]
            amostras = []
            for i in range(N):
                ini, fim = S[i], S[i + 1]
                # the picture of each scene is its last moment, with everything on screen (22/10: at 60% the Crítico
                # saw a step still sliding in and read it as cut text)
                # 27/10: a molde may name the moment that shows its scene (lanca-app: the zoomed screen; at the end the
                # camera had pulled back and Matheus judged screens he could not read)
                f = (info.get("foto") or [None] * N)[i]
                foto = round(ini + (fim - ini) * f, 3) if isinstance(f, (int, float)) and 0 < f < 1 else round(max(ini, fim - 0.08), 3)
                # 10/11: a scene whose picture is a zoom also gets the whole screen, before the camera moves in (the
                # Crítico saw only the zoomed screen and reproved "tela cortada, sem o menu", decision #85)
                w = (info.get("inteira") or [None] * N)[i]
                if isinstance(w, (int, float)) and 0 < w < fim - ini and foto != round(ini + w, 3):
                    amostras.append((i, round(ini + w, 3), "inteira"))
                amostras += [(i, round(ini + (fim - ini) * 0.6, 3), False), (i, foto, True)]
            antes = set()
            for i, t, foto in amostras:
                pg.evaluate(f"render({t})")
                if not a.sem_conferir:
                    for x in pg.evaluate("Motor.conferir()"): rel["problemas"].append({"cena": i + 1, "t": t, "msg": x})
                    # reading time (AR Board 13/10, 'como pedir': "rápido demais, nem deu pra ler"): without narration,
                    # a scene must last 0.8 s + 0.25 s per word that appeared in it (about 240 words a minute)
                    if foto is True and not tempos and not narrada_sem_voz and i < N - 1:  # the end of the scene
                        agora = set(pg.evaluate("Motor.textosVisiveis()"))
                        palavras = palavras_novas(agora, antes)
                        minimo = 0.8 + 0.25 * palavras
                        if S[i + 1] - S[i] < minimo - 0.05:
                            rel["problemas"].append({"cena": i + 1, "t": t, "msg": f"pouco tempo para ler: {palavras} palavras novas em {S[i + 1] - S[i]:.1f} s (mínimo {minimo:.1f} s)"})
                        antes |= agora
                if foto == "inteira":
                    img = saida / f"p{i + 1:02d}-inteira.jpg"; pg.screenshot(path=str(img), type="jpeg", quality=80); imgs.append(img)
                    rel.setdefault("quadros", []).append({"arquivo": img.name, "cena": i + 1, "tipo": "tela inteira"})
                elif foto:
                    img = saida / f"p{i + 1:02d}.jpg"; pg.screenshot(path=str(img), type="jpeg", quality=80); imgs.append(img)
                    zoom = any(q["cena"] == i + 1 for q in rel.get("quadros", []))
                    rel.setdefault("quadros", []).append({"arquivo": img.name, "cena": i + 1, "tipo": "zoom" if zoom else "cena"})
            rel["duracao"] = info["DUR"]
            if tempos:  # 04/12: each line plays exactly during its scene; the Crítico reads these, not the transcript's
                rel["falas_tempos"] = [{"fala": i + 1, "de": round(tempos[i], 1), "ate": round(tempos[i + 1], 1)}
                                       for i in range(len(tempos) - 1)]
        for url in pg.rede_fora: rel["problemas"].append({"msg": f"pedido de rede fora do motor: {url}"})
        # Produto (ROS-F9-098): o arquivo fora das pastas do pedido não foi servido; a conferência diz qual era.
        recusados = list(dict.fromkeys(pg.recusados))
        for c in recusados: rel["problemas"].append({"msg": f"CAMINHO_FORA_DO_PEDIDO: {c}"})
        b.close()
    vistos = set(); unicos = []
    for pr in rel["problemas"]:
        if pr["msg"] not in vistos: vistos.add(pr["msg"]); unicos.append(pr)
    rel["problemas"] = unicos
    folha(imgs, saida / "prev.jpg")
    if a.previa and audios:  # Matheus, decision #39: the narration is approved by ear before the video is made
        rel["narracao"] = juntar_falas(audios, saida / "narracao.m4a")
    if not a.previa and formato != "carrossel" and not recusados:  # um arquivo recusado nunca vira vídeo
        dur = info["DUR"]; n = int(dur * FPS) + 1
        with tempfile.TemporaryDirectory() as tmp:
            k = max(1, a.processos)
            jobs = [(str(pasta), script, formato, [(i, round(i / FPS, 4)) for i in range(j, n, k)], f"{tmp}/f{{:05d}}.jpg", pastas) for j in range(k)]
            with Pool(k) as pl: pl.map(_trabalho, jobs)
            # 23/11, Matheus: "a sonoplastia tem sido PÉSSIMA": música em todo vídeo (sob a narração também, com
            # ducking), whoosh nas trocas de cena, voz tratada e loudness de Reels (som.py). Molde que não quer
            # música sob a voz diz "musica_sob_voz": false.
            voz_arq = juntar_falas(audios, f"{tmp}/voz.wav") if audios else None
            nome = None if (voz_arq and esquema.get("musica_sob_voz") is False) else nome_da_musica(ficha, esquema, marca)
            audio = f"{tmp}/audio.wav"
            semente = som.semente_de(json.dumps(ficha, sort_keys=True, ensure_ascii=False))
            rel["som"] = som.montar(voz_arq, nome, semente, info["DUR"], info["S"][1:info["N"]], audio)
            cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", f"{tmp}/f%05d.jpg"]
            cmd += ["-i", audio, "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-shortest"]  # já normalizado (som.py)
            cmd += argumentos_do_video() + ["-movflags", "+faststart", str(saida / "video.mp4")]
            subprocess.run(cmd, check=True)
        rel["video"] = str(saida / "video.mp4")
    (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))
    if rel["avisos"]: print("avisos: " + "; ".join(rel["avisos"]))
    if rel["problemas"]:
        print(f"CONFERÊNCIA: {len(rel['problemas'])} problema(s)")
        for pr in rel["problemas"][:30]: print("  ", pr)
        sys.exit(3)
    print("ok", saida)


if __name__ == "__main__":
    main()
