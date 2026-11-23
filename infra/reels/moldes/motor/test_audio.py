"""O som dos vídeos (som.py, 23/11: "a sonoplastia tem sido PÉSSIMA"): escolha da faixa, início no compasso, efeitos
nas trocas de cena, e a mistura de verdade no ffmpeg (voz sintética de tons, sem navegador)."""
import json, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import som  # noqa: E402
from render import nome_da_musica  # noqa: E402

ok = falhou = 0


def caso(nome, cond):
    global ok, falhou
    if cond: ok += 1
    else: falhou += 1; print("FALHOU:", nome)


def tom(caminho, freq, dur, atraso=0.0):
    """Uma "fala" de mentira: ruído rosa (espectro parecido com o da voz) com volume de narração."""
    f = f"anoisesrc=color=pink:amplitude=0.8:duration={dur}" + (f",adelay={int(atraso * 1000)}" if atraso else "")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f, str(caminho)], check=True)


def volume(caminho, ini, dur):
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(ini), "-t", str(dur), "-i", str(caminho), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    linha = [x for x in r.stderr.splitlines() if "mean_volume" in x]
    return float(linha[0].split("mean_volume:")[1].split("dB")[0]) if linha else -999.0


lib = som.biblioteca()
F = lib["faixas"]
# a biblioteca: toda faixa existe, tem licença comercial e as medidas que o motor usa
for i, f in F.items():
    caso(f"{i}: arquivo existe", (som.MUSICA / f["arquivo"]).exists())
    caso(f"{i}: licença comercial", "Mixkit" in f["licenca"])
    caso(f"{i}: medidas", all(k in f for k in ("bpm", "compasso_s", "um_s", "cheio_s", "dur", "voz_ratio", "lufs")))
for c, ids in lib["climas"].items():
    caso(f"clima {c}: só faixas da biblioteca, duas ou mais", len(ids) >= 2 and all(i in F for i in ids))
caso("os climas dos moldes continuam existindo", {"animada", "engracada", "leve", "tecnologica", "inspiradora", "amanhecer"} <= set(lib["climas"]))
for arq in som.WHOOSH + [som.FECHO]:
    caso(f"efeito {arq} existe", (som.EFEITOS / arq).exists())

# escolha: o clima varia de peça para peça; com narração, só faixa que deixa a voz livre
escolhidas = {som.escolher("animada", s)["id"] for s in range(8)}
caso("o mesmo clima varia entre as peças (não é sempre a mesma faixa)", len(escolhidas) >= 2)
caso("a mesma peça tem sempre a mesma faixa", som.escolher("leve", 5)["id"] == som.escolher("leve", 5)["id"])
for c in lib["climas"]:
    for s in range(4):
        caso(f"{c} com voz: faixa com a voz livre", som.escolher(c, s, com_voz=True)["voz_ratio"] <= som.VOZ_LIVRE)
caso("o nome pode ser uma faixa", som.escolher("mk872")["id"] == "mk872")
caso("clima desconhecido cai na animada", som.escolher("nao-existe", 0)["id"] in lib["climas"]["animada"])
caso("sem nome na ficha, na marca nem no molde: animada", nome_da_musica({}, {}, {}) == "animada")
caso("a ficha manda sobre o molde", nome_da_musica({"_musica": "leve"}, {"musica": "animada"}, {}) == "leve")

# início: na cabeça de um compasso, com o arranjo cheio, e cabendo o vídeo
fx = dict(F["mk872"], id="mk872")
ini = som.inicio(fx, [2.1, 4.3, 7.0], 30.0)
k = (ini - fx["um_s"]) / fx["compasso_s"]
caso("começa na cabeça de um compasso", abs(k - round(k)) < 1e-6)
caso("começa com o arranjo cheio", ini >= fx["cheio_s"] - 0.01)
caso("cabe o vídeo inteiro", ini + 30.0 <= fx["dur"])
caso("vídeo maior que a faixa não quebra", som.inicio(fx, [1.0], fx["dur"] + 10) == 0.0)

# efeitos: um whoosh por troca (o pico na troca), sem amontoar, e o brilho no fecho
ef = som.efeitos([3.0, 3.5, 6.0, 9.0], 12.0, com_voz=False)
whoosh = [e for e in ef if e[0] in som.WHOOSH]
caso("um whoosh por troca, nunca dois em menos de 1,2 s", len(whoosh) == 3)
caso("o pico do whoosh cai na troca", abs(whoosh[0][1] + som.PICO_WHOOSH[whoosh[0][0]] - 3.0) < 0.01)
caso("o brilho no fecho", ef[-1][0] == som.FECHO and abs(ef[-1][1] - 9.15) < 0.01)
caso("com narração os efeitos ficam mais baixos", max(e[2] for e in som.efeitos([3.0], 12.0, True)) < max(e[2] for e in som.efeitos([3.0], 12.0, False)))

if shutil.which("ffmpeg"):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        # voz: 2 s de fala, 3 s de pausa, 2 s de fala
        tom(d / "a.wav", 440, 2); tom(d / "b.wav", 440, 2, atraso=5.0)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(d / "a.wav"), "-i", str(d / "b.wav"), "-filter_complex",
                        "[0:a]apad=whole_dur=7[x];[x][1:a]amix=inputs=2:duration=longest:normalize=0[o]", "-map", "[o]", str(d / "voz.wav")], check=True)
        r = som.montar(str(d / "voz.wav"), "leve", 1, 10.0, [2.5, 5.0], str(d / "o.wav"))
        dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(d / "o.wav")]))
        caso("saída com a duração do vídeo", abs(dur - 10.0) < 0.1)
        caso("o relatório diz a faixa e os efeitos", r["musica"] in lib["climas"]["leve"] and r["efeitos"] >= 2)
        pausa, depois = volume(d / "o.wav", 3.2, 1.0), volume(d / "o.wav", 7.8, 1.0)
        caso(f"a música enche a pausa entre as falas, sem silêncio morto ({pausa:.1f} dB)", pausa > -40)
        caso(f"depois da voz a música continua ({depois:.1f} dB)", depois > -40)
        # a mesma mistura separada: só a música (com o ducking que a voz provoca) e só a voz
        f = som.escolher("leve", 1, com_voz=True)
        ins, fc = som.grafo(str(d / "voz.wav"), som.MUSICA / f["arquivo"], som.inicio(f, [2.5], 10.0), 10.0, [], som.MUSICA_SOB_VOZ - f["lufs"])
        for nome, troca in (("so_mus", "[v]anullsink;[md]amix=inputs=1:"), ("so_voz", "[md]anullsink;[v]amix=inputs=1:")):
            subprocess.run(["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", fc.replace("[md][v]amix=inputs=2:", troca), "-map", "[o]", str(d / f"{nome}.wav")], check=True)
        mus_fala, mus_pausa, voz_fala = volume(d / "so_mus.wav", 0.8, 1.0), volume(d / "so_mus.wav", 3.4, 1.0), volume(d / "so_voz.wav", 0.8, 1.0)
        caso(f"a música abaixa sozinha enquanto a voz fala ({mus_fala:.1f} x {mus_pausa:.1f} dB)", mus_pausa - mus_fala > 4)
        caso(f"a voz fica bem acima da música ({voz_fala:.1f} x {mus_fala:.1f} dB)", voz_fala - mus_fala > 10)
        m = som._medir(str(d / "o.wav"))
        caso(f"loudness de Reels: -14 LUFS ({m['input_i']})", abs(float(m["input_i"]) - som.ALVO_LUFS) < 1.0)
        caso(f"pico abaixo de -1 dBTP ({m['input_tp']})", float(m["input_tp"]) <= -1.0)
        # sem narração: só música e efeitos, no mesmo loudness
        r = som.montar(None, "animada", 2, 8.0, [2.0, 4.0, 6.0], str(d / "m.wav"))
        m = som._medir(str(d / "m.wav"))
        caso("sem narração: música e efeitos em -14 LUFS", r["musica"] and abs(float(m["input_i"]) - som.ALVO_LUFS) < 1.0)
        # molde que recusa música sob a voz: só a voz tratada
        r = som.montar(str(d / "voz.wav"), None, 0, 8.0, [2.0], str(d / "v.wav"))
        caso("sem música: só a voz", r["musica"] is None and volume(d / "v.wav", 3.5, 1.0) < -60)
else:
    print("(sem ffmpeg: só a escolha e os tempos foram testados)")

print(f"{ok} ok, {falhou} falharam")
sys.exit(1 if falhou else 0)
