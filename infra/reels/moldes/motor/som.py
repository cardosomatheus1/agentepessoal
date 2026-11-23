"""O som dos vídeos (23/11, Matheus: "os vídeos não são ruins, mas a sonoplastia tem sido PÉSSIMA, PRECISA MELHORAR").

Antes: o vídeo narrado saía só com a voz, crua e com silêncio morto entre as falas; o sem narração saía com uma faixa
de jogo grátis cortada do segundo zero, sempre a mesma por clima, sem nenhum efeito. Agora toda peça tem:
- música de verdade (Mixkit, licença comercial), escolhida no clima do molde e variando de peça para peça; no vídeo
  narrado, só faixa que deixa a faixa da voz livre;
- a música começa num compasso com o arranjo já cheio, na posição em que as trocas de cena caem mais perto da batida,
  e termina num fade de verdade;
- voz tratada (corta o grave embolado, dá presença, controla o "s", comprime) e a música abaixando sozinha sob a voz
  (ducking) e voltando entre as frases, em vez de silêncio;
- um whoosh discreto em cada troca de cena e um brilho no fecho;
- loudness de Reels medido em duas passadas (-14 LUFS, pico -1,5 dBTP).
"""
import hashlib
import json
import re
import subprocess
from pathlib import Path

PASTA = Path(__file__).resolve().parent
MUSICA = PASTA / "musica"
EFEITOS = PASTA / "efeitos"
WHOOSH = ["mk166.ogg", "mk1490.ogg", "mk1492.ogg", "mk175.ogg"]  # pico em 0,34 / 0,73 / 1,08 / 0,46 s
PICO_WHOOSH = {"mk166.ogg": 0.34, "mk1490.ogg": 0.73, "mk1492.ogg": 1.08, "mk175.ogg": 0.46}
FECHO = "mk2350.ogg"
VOZ_LIVRE = 0.29  # parte da energia da faixa entre 1 e 4 kHz: acima disso a música briga com a narração
ALVO_LUFS, ALVO_PICO = -14.0, -1.5
# cada faixa é igualada pelo seu loudness medido ("lufs" em licencas.json): sozinha fica em -14; sob a narração, a
# cama fica ~9 dB abaixo da voz nas pausas e o ducking tira mais ~6 dB enquanto ela fala
MUSICA_SOZINHA, MUSICA_SOB_VOZ = -14.0, -16.0
CADEIA_VOZ = ("aresample=48000,highpass=f=85,equalizer=f=250:t=q:w=1:g=-2.5,equalizer=f=3200:t=q:w=1.2:g=3,"
              "deesser=i=0.35,acompressor=threshold=-21dB:ratio=3:attack=6:release=90:makeup=3")


def biblioteca() -> dict:
    return json.loads((MUSICA / "licencas.json").read_text(encoding="utf-8"))


def semente_de(texto: str) -> int:
    return int(hashlib.sha1(str(texto).encode()).hexdigest()[:8], 16)


def escolher(nome: str | None, semente: int = 0, com_voz: bool = False, lib: dict | None = None) -> dict | None:
    """A faixa: `nome` é um clima (animada, leve...) ou o id de uma faixa. No clima, varia pela semente (cada peça a
    sua); com narração, só faixas que deixam a voz livre, e se o clima não tem nenhuma, as do clima leve."""
    lib = lib or biblioteca()
    faixas, climas = lib["faixas"], lib["climas"]
    if nome in faixas:
        return dict(faixas[nome], id=nome)
    pool = list(climas.get(nome) or climas.get("animada") or [])
    if com_voz:
        livres = [i for i in pool if faixas[i]["voz_ratio"] <= VOZ_LIVRE]
        pool = livres or [i for i in climas.get("leve", []) if faixas[i]["voz_ratio"] <= VOZ_LIVRE] or pool
    if not pool:
        return None
    i = pool[semente % len(pool)]
    return dict(faixas[i], id=i)


def inicio(faixa: dict, cortes: list, dur: float) -> float:
    """Onde a música começa: na cabeça de um compasso com o arranjo cheio, que caiba o vídeo inteiro, e entre as
    candidatas a que põe as trocas de cena mais perto de uma batida."""
    bar, um, cheio = faixa["compasso_s"], faixa["um_s"], faixa["cheio_s"]
    beat = bar / 4
    k0 = max(0, round((cheio - um) / bar))
    cands = [um + k * bar for k in range(k0, k0 + 8) if um + k * bar + dur <= faixa["dur"] - 0.3]
    if not cands:  # vídeo mais longo que o resto da faixa: começa no primeiro "um" que caiba, ou no começo
        cands = [um + k * bar for k in range(0, k0 + 1) if um + k * bar + dur <= faixa["dur"] - 0.3] or [0.0]

    def erro(o):
        return sum(min((c + o - um) % beat, beat - (c + o - um) % beat) for c in cortes) / max(1, len(cortes))
    return round(min(cands, key=lambda o: (round(erro(o), 3), o)), 3)


def efeitos(cortes: list, dur: float, com_voz: bool) -> list:
    """[(arquivo, momento de início, ganho)]: um whoosh por troca de cena (o pico na troca), nunca dois em menos de
    1,2 s, e o brilho no fecho (a última cena)."""
    lista, ultimo = [], -9.0
    g = 0.22 if com_voz else 0.32
    for n, c in enumerate(cortes):
        if c - ultimo < 1.2 or c < 0.5 or c > dur - 0.3:
            continue
        w = WHOOSH[n % len(WHOOSH)]
        lista.append((w, max(0.0, round(c - PICO_WHOOSH[w], 3)), g))
        ultimo = c
    if cortes and cortes[-1] < dur - 1.0:
        lista.append((FECHO, round(cortes[-1] + 0.15, 3), 0.18 if com_voz else 0.25))
    return lista


def grafo(voz: str | None, musica: Path, ini: float, dur: float, sfx: list, ganho_db: float = 0.0) -> tuple[list, str]:
    """(entradas do ffmpeg, filter_complex) da mistura, antes do loudness."""
    ins = ["-i", str(musica)]
    fo = max(0.0, dur - 1.8)
    f = [f"[0:a]atrim=start={ini:.3f}:duration={dur:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
         f"afade=t=in:d=0.06,afade=t=out:st={fo:.3f}:d=1.8,volume={ganho_db:.2f}dB[m]"]
    mix = []
    n = 1
    if voz:
        ins += ["-i", str(voz)]
        f.append(f"[1:a]{CADEIA_VOZ},apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},asplit=2[v][vk]")
        # a música abaixa ~6 dB sob a voz e volta em ~0,45 s quando a frase acaba
        f.append("[m][vk]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=450:knee=3[md]")
        mix += ["[md]", "[v]"]
        n = 2
    else:
        mix.append("[m]")
    for j, (arq, t, g) in enumerate(sfx):
        ins += ["-i", str(EFEITOS / arq)]
        ms = int(t * 1000)
        f.append(f"[{n + j}:a]aresample=48000,adelay={ms}|{ms},volume={g}[s{j}]")
        mix.append(f"[s{j}]")
    f.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0,atrim=0:{dur:.3f}[o]")
    return ins, ";".join(f)


def _medir(arq: str) -> dict:
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", arq, "-af", f"loudnorm=I={ALVO_LUFS}:TP={ALVO_PICO}:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    return json.loads(re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)[-1])


def trilha(voz: str | None, musica: Path | None, dur: float, cortes: list, saida: str, semente_ini: float | None = None,
           ini: float | None = None, sfx: list | None = None, ganho_db: float = 0.0) -> str:
    """Monta o áudio final (wav 48 kHz): mistura e normaliza em duas passadas."""
    bruto = str(Path(saida).with_suffix(".bruto.wav"))
    if musica is None:  # sem biblioteca: só a voz tratada
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(voz), "-af", f"{CADEIA_VOZ},apad=whole_dur={dur:.3f}", "-t", f"{dur:.3f}", bruto]
    else:
        ins, fc = grafo(voz, musica, ini or 0.0, dur, sfx if sfx is not None else [], ganho_db)
        cmd = ["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", fc, "-map", "[o]", "-ar", "48000", bruto]
    subprocess.run(cmd, check=True)
    m = _medir(bruto)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", bruto, "-af",
                    f"loudnorm=I={ALVO_LUFS}:TP={ALVO_PICO}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                    f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
                    "-ar", "48000", saida], check=True)
    Path(bruto).unlink(missing_ok=True)
    return saida


def montar(voz: str | None, nome: str | None, semente: int, dur: float, cortes: list, saida: str) -> dict:
    """O que o render chama: escolhe a faixa, acha o início, põe os efeitos e mistura. Devolve o que foi usado."""
    faixa = escolher(nome, semente, com_voz=bool(voz)) if nome else None
    cortes = [float(c) for c in cortes]
    if not faixa:
        if not voz:
            raise ValueError("sem voz e sem música: nada para o áudio")
        trilha(voz, None, dur, cortes, saida)
        return {"musica": None}
    ini = inicio(faixa, cortes, dur)
    sfx = efeitos(cortes, dur, bool(voz))
    ganho = (MUSICA_SOB_VOZ if voz else MUSICA_SOZINHA) - faixa.get("lufs", -14.0)
    trilha(voz, MUSICA / faixa["arquivo"], dur, cortes, saida, ini=ini, sfx=sfx, ganho_db=ganho)
    return {"musica": faixa["id"], "nome": faixa["nome"], "inicio": ini, "efeitos": len(sfx)}
