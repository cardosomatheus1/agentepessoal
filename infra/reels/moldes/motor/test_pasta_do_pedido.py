"""ROS-F9-098 (GAP-23410, BV-23414): o Chromium do motor abre sem --disable-web-security e sem
--allow-file-access-from-files, e a página do Molde lê só os arquivos do pedido — o motor, a mídia (e o destino dos
atalhos dela), a Marca e a pasta da mídia do cliente (MOLDES_PEDIDO). Um caminho de fora (outro pedido, /etc, um atalho
que sai, `..` escondido na URL, file://) é recusado com o motivo e nunca servido.

Roda com o Python do motor e o Chromium em CHROME (test/motor-portado.test.ts); sem Chromium, FALHA dizendo o que falta.
Sai 0 com tudo verde e 1 quando um caso falha."""
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import render  # noqa: E402

FLAGS_PROIBIDAS = ("--disable-web-security", "--allow-file-access-from-files")
falhas = 0


def caso(nome, cond, detalhe=""):
    global falhas
    print(("ok  " if cond else "FALHOU ") + nome + ("" if cond else f" — {detalhe}"))
    falhas += not cond


def url(caminho_cru):
    return render.ORIGEM_DO_PEDIDO + caminho_cru


def jpeg(destino):
    from PIL import Image
    Image.new("RGB", (64, 64), (136, 102, 68)).save(destino, "JPEG")


def montar(tmp):
    """Uma mídia de reserva, a mídia de um pedido que a traz por atalho, a Marca e a mídia do cliente deste pedido, e a
    mídia do cliente de OUTRO pedido ao lado."""
    reserva = tmp / "reserva"; (reserva / "fotos").mkdir(parents=True); (reserva / "filmagem" / "praia").mkdir(parents=True)
    jpeg(reserva / "fotos" / "a.jpg"); jpeg(reserva / "filmagem" / "praia" / "q0001.jpg")
    (reserva / "fotos" / "indice.json").write_text(json.dumps({"a.jpg": "uma foto"}))
    midia = tmp / "pedido" / "midia"; (midia / "filmagem").mkdir(parents=True)
    os.symlink(reserva / "fotos", midia / "fotos")
    os.symlink(reserva / "filmagem" / "praia", midia / "filmagem" / "praia")
    marca = tmp / "pedido" / "marcas" / "m"; marca.mkdir(parents=True); (marca / "logo.png").write_bytes(b"\x89PNG")
    cliente = tmp / "pedido" / "cliente"; cliente.mkdir(); jpeg(cliente / "foto-1.jpg")
    # um atalho DENTRO do pedido que aponta para fora (o render nunca cria um; se aparecer, não abre a porta)
    os.symlink("/etc", cliente / "atalho-para-fora")
    outro = tmp / "outro-pedido" / "cliente"; outro.mkdir(parents=True); jpeg(outro / "foto-1.jpg")
    return reserva, midia, marca, cliente, outro


def regra_das_pastas(tmp):
    reserva, midia, marca, cliente, outro = montar(tmp)
    pastas = render.pastas_do_pedido(marca, midia=midia, pedido=cliente)
    dentro = lambda p: render.arquivo_do_pedido(render.url_do_pedido(p), pastas) is not None  # noqa: E731
    caso("a foto do cliente deste pedido é servida", dentro(cliente / "foto-1.jpg"))
    caso("a mídia de reserva pelo atalho da mídia do pedido é servida", dentro(midia / "fotos" / "a.jpg"))
    caso("a filmagem de reserva pelo atalho da pasta de filmagens é servida", dentro(midia / "filmagem" / "praia" / "q0001.jpg"))
    caso("o arquivo da Marca do pedido é servido", dentro(marca / "logo.png"))
    caso("o código e as fontes do motor são servidos", dentro(render.RAIZ / "motor" / "motor.css"))
    caso("a foto do cliente de OUTRO pedido é recusada", not dentro(outro / "foto-1.jpg"))
    caso("/etc/hostname é recusado", not dentro(Path("/etc/hostname")))
    caso("a mídia de reserva fora do atalho (a pasta inteira) não é do pedido",
         not dentro(reserva / "fotos" / "indice.json") or (reserva / "fotos") in [Path(p) for p in pastas])
    caso("o atalho dentro do pedido que sai para /etc é recusado", not dentro(cliente / "atalho-para-fora" / "hostname"))
    sobe = render.url_do_pedido(cliente) + "/%2e%2e/%2e%2e/outro-pedido/cliente/foto-1.jpg"
    caso("`..` escondido na URL (%2e%2e) é resolvido antes e recusado", render.arquivo_do_pedido(sobe, pastas) is None)
    caso("outra origem nunca vira arquivo", render.arquivo_do_pedido("http://127.0.0.1" + urllib.parse.quote(str(cliente / "foto-1.jpg")), pastas) is None)
    caso("caminho com NUL é recusado", render.arquivo_do_pedido(url(urllib.parse.quote(str(cliente) + "/foto-1.jpg\x00")), pastas) is None)


def navegador(tmp):
    """O Chromium de verdade: a página na origem do render, a rota servindo só o que é do pedido."""
    if not render.chrome():
        caso("o Chromium do motor está em CHROME", False, "sem CHROME o teste não prova nada"); return
    _r, midia, marca, cliente, outro = montar(tmp)
    pagina = tmp / "pedido" / "pagina"; pagina.mkdir()
    (cliente / "texto.txt").write_text("do pedido")
    (pagina / "molde.html").write_text("""<!doctype html><html><body><img id="dentro" src="%s"><img id="fora" src="%s"><script>
    const ler = (u) => fetch(u).then((r) => r.ok ? r.text() : 'status ' + r.status, (e) => 'falhou');
    Promise.all([ler('%s'), ler('file:///etc/hostname'), ler('/etc/hostname'), ler('%s'), ler('%s')]).then((r) => {
      window.RESULTADO = r; window.MOTOR_PRONTO = true; });
    </script></body></html>""" % (render.url_do_pedido(cliente / "foto-1.jpg"), render.url_do_pedido(outro / "foto-1.jpg"),
                                 render.url_do_pedido(cliente / "texto.txt"), render.url_do_pedido(cliente) + "/%2e%2e/%2e%2e/outro-pedido/cliente/foto-1.jpg",
                                 "https://exemplo.invalid/rastreio.gif"))
    pastas = render.pastas_do_pedido(marca, midia=midia, pedido=tmp / "pedido")
    lancados = []
    with render.sync_playwright() as pw:
        original = type(pw.chromium).launch

        def espiar(self, *a, **k):
            lancados.append(list(k.get("args") or []))
            return original(self, *a, **k)
        type(pw.chromium).launch = espiar
        try:
            b, pg = render.abrir(pw, pagina, "", "reel", pastas)
            res = pg.evaluate("window.RESULTADO")
            imgs = pg.evaluate("[document.getElementById('dentro').naturalWidth, document.getElementById('fora').naturalWidth]")
            origem = pg.evaluate("location.origin")
            recusados, fora = list(pg.recusados), list(pg.rede_fora)
            b.close()
        finally:
            type(pw.chromium).launch = original
    caso("o Chromium abriu uma vez", len(lancados) == 1, str(lancados))
    for f in FLAGS_PROIBIDAS:
        caso(f"o Chromium abre sem {f}", all(f not in a for a in lancados), str(lancados))
    caso("a página está na origem do render, não em file://", origem == render.ORIGEM_DO_PEDIDO, origem)
    caso("o arquivo do pedido chega à página", res[0] == "do pedido", str(res))
    caso("file:///etc/hostname não chega à página", res[1] == "falhou", str(res))
    caso("/etc/hostname na origem do render é recusado", res[2] == "falhou", str(res))
    caso("o `..` escondido para outro pedido é recusado", res[3] == "falhou", str(res))
    caso("a imagem do pedido desenha e a de outro pedido não", imgs[0] == 64 and imgs[1] == 0, str(imgs))
    # file:// a própria página na origem do render nem pede (o Chromium recusa antes da rota); o que a rota recusa fica anotado.
    caso("cada recusa fica anotada com o caminho (motivo da conferência)",
         "/etc/hostname" in recusados and str(outro / "foto-1.jpg") in recusados, str(recusados))
    caso("a rede de fora continua abortada e anotada", any("exemplo.invalid" in u for u in fora), str(fora))


def render_de_verdade(tmp):
    """O render.py inteiro, num Molde de verdade: a foto de outro pedido recusa com o motivo; a deste pedido passa."""
    if not render.chrome():
        return
    _r, midia, _m, cliente, outro = montar(tmp)
    exemplo = json.loads((render.RAIZ / "aviso" / "exemplos" / "bella-agenda.json").read_text(encoding="utf-8"))
    env = {**os.environ, "MOLDES_MIDIA": str(midia), "MOLDES_PEDIDO": str(cliente), "MOLDES_PREVIA_SEM_VOZ": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("MOLDES_MARCAS", None)
    for nome, foto, codigo_esperado, recusa in (("de outro pedido", outro / "foto-1.jpg", 2, True), ("deste pedido", cliente / "foto-1.jpg", 0, False)):
        ficha = tmp / f"ficha-{codigo_esperado}.json"; saida = tmp / f"saida-{codigo_esperado}"
        ficha.write_text(json.dumps({**exemplo, "foto": str(foto)}))
        r = subprocess.run([sys.executable, str(AQUI / "render.py"), "aviso", str(ficha), "--previa", "--saida", str(saida)],
                           env=env, capture_output=True, text=True, timeout=240)
        rel = json.loads((saida / "relatorio.json").read_text(encoding="utf-8")) if (saida / "relatorio.json").exists() else {}
        motivos = [m for m in rel.get("erros", []) + [p["msg"] for p in rel.get("problemas", [])] if m.startswith("CAMINHO_FORA_DO_PEDIDO")]
        caso(f"render com a foto {nome}: sai {codigo_esperado}", r.returncode == codigo_esperado, (r.stdout + r.stderr)[-400:])
        if recusa:
            caso("a recusa diz o caminho de fora no relatório", motivos == [f"CAMINHO_FORA_DO_PEDIDO: {outro / 'foto-1.jpg'}"], str(rel.get("erros")))
        else:
            caso("a foto do pedido não gera recusa", motivos == [], str(motivos))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pasta_do_pedido_") as t:
        tmp = Path(os.path.realpath(t))
        (tmp / "a").mkdir(); regra_das_pastas(tmp / "a")
        (tmp / "b").mkdir(); navegador(tmp / "b")
        (tmp / "c").mkdir(); render_de_verdade(tmp / "c")
    fonte = (AQUI / "render.py").read_text(encoding="utf-8")
    codigo = "\n".join(l for l in fonte.splitlines() if not l.lstrip().startswith("#"))
    for f in FLAGS_PROIBIDAS:
        caso(f"o código do render.py não passa {f}", f not in codigo)
    caso("o render.py não abre o Molde por file://", ".as_uri()" not in fonte)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
