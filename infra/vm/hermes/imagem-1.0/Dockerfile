# Imagem do Hermes 1.0 (migração de 18/12, da 0.22.2): os mesmos pacotes da imagem/ (ver o cabeçalho dela) sobre a
# oficial v1.0.7. Fica numa pasta à parte até a troca: subir.sh e implantar.py --hermes seguem na imagem/ (0.22.2), e
# só teste_1.0.sh constrói esta (o Hermes de teste, ao lado do de verdade).
# patches/: cloudflare (o mesmo da 0.22.2, nos caminhos novos browser/supervisor_*.py) e sessao_por_conversa (a aba de
# cada conversa no navegador logado, no lugar do abas_por_sessao). Se a oficial mudar e um não encaixar, o build para.
FROM ghcr.io/astral-sh/uv:0.5.11 AS uv
FROM nousresearch/hermes-agent:v1.0.7
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends adb xvfb xdotool \
 && rm -rf /var/lib/apt/lists/*
RUN uv pip install --no-cache --python /opt/hermes/.venv/bin/python3 \
      beautifulsoup4==4.12.3 dnspython==2.7.0 python-docx==1.1.2 openpyxl==3.1.5 pypdf==5.1.0 xlrd==2.0.1 \
      PyYAML==6.0.2 numpy==2.1.3 faster-whisper==1.2.1 ctranslate2==4.8.2 uiautomator2==3.7.0 adbutils==2.12.0 patchright==1.61.2 \
      flask==3.0.3 \
 && rm /usr/local/bin/uv \
 && /opt/hermes/.venv/bin/python3 -c "import bs4, dns.resolver, docx, openpyxl, pypdf, xlrd, yaml, numpy, faster_whisper, uiautomator2, patchright, flask" \
 && adb version && which Xvfb xdotool && /opt/hermes/.venv/bin/python3 -c "import PIL.features as f; assert f.check_feature('xcb')"
COPY patches /tmp/patches
RUN cd /opt/hermes/browser && git apply -p1 /tmp/patches/cloudflare.patch \
 && cd /opt/hermes/tools && git apply -p1 /tmp/patches/sessao_por_conversa.patch \
 && ! grep -q '"Runtime.enable"' /opt/hermes/browser/supervisor_frames.py \
 && grep -q 'challenges' /opt/hermes/browser/supervisor_dialogs.py \
 && grep -q '_hermes_sessao_do_dono' /opt/hermes/tools/browser_use_cli.py \
 && cd /opt/hermes && /opt/hermes/.venv/bin/python3 -c "import tools.browser_use_cli as b, browser.supervisor; assert b._hermes_sessao_do_dono('cron:abc:1') == 'cron-abc'; assert b._hermes_sessao_do_dono('') == ''" \
 && rm -rf /tmp/patches
