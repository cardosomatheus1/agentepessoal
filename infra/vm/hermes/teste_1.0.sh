#!/bin/bash
# O Hermes 1.0 de teste (migração de 18/12, da 0.22.2): um segundo Hermes ("hermes-teste") na imagem nova
# (imagem-1.0/), ao lado do de verdade, que não muda. Roda numa CÓPIA dos dados (o agente: /opt/a0/usr sem cofre, chave
# da ponte, tokens, perfis, celular, caixas e conversas; o Hermes: config, alma, skills curadas e o banco das conversas,
# para ver a 1.0 migrar o banco), com os nossos plugins DESTA pasta (os novos), no ENSAIO (nada vai ao celular nem se
# publica; o navegador só lê) e com as rotinas criadas PAUSADAS. Navegador próprio (hermes-navegador-teste) numa
# cópia do perfil logado; sem os conectores do Google/GitHub (são os do Hermes de verdade). API em 127.0.0.1:8644.
#   teste_1.0.sh iniciar     constrói a imagem, copia os dados e sobe
#   teste_1.0.sh plugins     troca os nossos plugins pelos desta pasta e reinicia
#   teste_1.0.sh conferir    estado, ferramentas carregadas e erros do log
#   teste_1.0.sh parar       para e apaga os containers de teste (a cópia dos dados fica para conferir)
#   teste_1.0.sh apagar      parar + apaga a cópia dos dados
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
T=/opt/hermes-teste
IMAGEM="agentepessoal/hermes-teste:$(cd "$AQUI/imagem-1.0" && cat Dockerfile patches/*.patch | sha256sum | cut -c1-12)"
# firewall.sh deixa a rede hermes falar só com o navegador de verdade (.250): enquanto o teste existe, uma regra a mais,
# só do container hermes-teste para o navegador de teste (.240:9223) e a volta; `parar` tira.
liberar_cdp() {
  local sub nav ip
  sub=$(docker network inspect hermes -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}'); nav="${sub%.*.*}.0.240"
  ip=$(cat "$T/ip" 2>/dev/null || true)
  for r in "-s $ip/32 -d $nav/32 -p tcp --dport 9223 -j ACCEPT" "-s $nav/32 -d $ip/32 -m state --state ESTABLISHED,RELATED -j ACCEPT"; do
    [ -n "$ip" ] || break
    iptables -C DOCKER-USER $r 2>/dev/null && iptables -D DOCKER-USER $r
  done
  [ "$1" = 1 ] || { rm -f "$T/ip"; return 0; }
  ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "hermes").IPAddress}}' hermes-teste)
  echo "$ip" > "$T/ip"
  iptables -I DOCKER-USER -s "$ip/32" -d "$nav/32" -p tcp --dport 9223 -j ACCEPT
  iptables -I DOCKER-USER -s "$nav/32" -d "$ip/32" -m state --state ESTABLISHED,RELATED -j ACCEPT
}
sobrepor_skills() {  # skills-1.0/<nome> por cima de skills/agentepessoal/<nome> da cópia
  mkdir -p "$T/data/skills/agentepessoal"
  for s in "$AQUI"/skills-1.0/*/; do
    n=$(basename "$s"); rm -rf "$T/data/skills/agentepessoal/$n"; cp -r "$s" "$T/data/skills/agentepessoal/$n"
  done
}

case "${1:-}" in
iniciar)
  docker image inspect "$IMAGEM" >/dev/null 2>&1 || docker build -q -t "$IMAGEM" "$AQUI/imagem-1.0" >/dev/null
  docker rm -f hermes-teste >/dev/null 2>&1 || true
  mkdir -p "$T"; chmod 700 "$T"
  rm -rf "$T/a0usr" "$T/data"
  rsync -a --exclude /workdir --exclude /chats_arquivo --exclude /downloads --exclude /moldes.anterior \
    --exclude /.time_travel --exclude /.tmp --exclude /caixa --exclude /chats \
    --exclude /navegador --exclude /navegador_visual --exclude /segredos --exclude /whatsapp/.chave --exclude /mcp \
    --exclude /.aws --exclude /celular --exclude /delegados --exclude /.env --exclude /secrets.env \
    --exclude /settings.json --exclude '/usuarios.json*' /opt/a0/usr/ "$T/a0usr/"
  mkdir -p "$T/a0usr/segredos" "$T/a0usr/mcp" "$T/a0usr/navegador" "$T/a0usr/workdir" "$T/a0usr/chats"
  chown -R 10000:10000 "$T/a0usr"
  D=/opt/hermes/data
  mkdir -p "$T/data/agentepessoal" "$T/data/plugins" "$T/data/scripts"
  # sem os conectores: o hermes-mcp é o do Hermes de verdade, que na virada escreve no Drive/Docs/Planilhas
  python3 -c "import yaml,sys; c=yaml.safe_load(open(sys.argv[1])); c.pop('mcp_servers', None); yaml.safe_dump(c, open(sys.argv[2], 'w'), allow_unicode=True, sort_keys=False)" \
    "$AQUI/config.yaml" "$T/data/config.yaml"
  install -m 644 "$AQUI/SOUL.md" "$T/data/SOUL.md"
  cp -r "$AQUI"/plugins/* "$T/data/plugins/"
  cp -a "$D/skills" "$T/data/skills"  # as curadas de hoje, por cima as reescritas para o browser_exec (skills-1.0)
  sobrepor_skills
  [ -d "$D/memories" ] && cp -a "$D/memories" "$T/data/memories"
  python3 -c "import sqlite3,sys; a=sqlite3.connect(sys.argv[1]); b=sqlite3.connect(sys.argv[2]); a.backup(b); b.close()" \
    "$D/state.db" "$T/data/state.db"  # cópia consistente com o Hermes rodando
  cp -a "$D/scripts/." "$T/data/scripts/"
  rm -rf "$T/data/agentepessoal/rotinas_fonte"; cp -r "$AQUI/rotinas" "$T/data/agentepessoal/rotinas_fonte"
  cp "$AQUI"/rotinas-1.0/*.json "$T/data/agentepessoal/rotinas_fonte/"  # as reescritas para o browser_exec
  install -m 755 "$AQUI/rotinas_aplicar.py" "$AQUI/rotina_rodar.py" "$T/data/agentepessoal/"
  chown -R 10000:10000 "$T/data"
  CDP=$(bash "$AQUI/navegador.sh" "$IMAGEM" --nome hermes-navegador-teste --ip-final 240 --renovar-perfil \
        | sed -n 's/^NAVEGADOR_CDP=//p')
  [ -n "$CDP" ] || { echo "TESTE_SEM_NAVEGADOR"; exit 1; }
  docker run -d --name hermes-teste --restart no --network hermes --memory 3g --memory-swap 3g \
    --add-host host.docker.internal:host-gateway \
    -v "$T/data":/opt/data -v "$T/a0usr":/a0/usr \
    -v /opt/hermes/navegador/chromium-1228:/a0/tmp/playwright/chromium-1228:ro \
    -e AWS_ENDPOINT_URL_BEDROCK_RUNTIME=http://host.docker.internal:8787/hermes/bedrock \
    -e ANTHROPIC_BEDROCK_BASE_URL=http://host.docker.internal:8787/hermes/bedrock \
    -e AWS_ACCESS_KEY_ID=proxy -e AWS_SECRET_ACCESS_KEY=proxy -e AWS_REGION=us-east-1 -e AWS_EC2_METADATA_DISABLED=true \
    -e API_SERVER_ENABLED=true -e API_SERVER_HOST=0.0.0.0 -e API_SERVER_KEY="$(cat /opt/hermes/api_key)" \
    -e HERMES_TIMEZONE=America/Bahia -e HF_HOME=/opt/data/cache/hf -e AGENTEPESSOAL_ENSAIO=1 \
    -e BROWSER_CDP_URL="$CDP" -p 127.0.0.1:8644:8642 "$IMAGEM" gateway run >/dev/null
  liberar_cdp 1
  for i in $(seq 1 90); do curl -fsS -m 3 http://127.0.0.1:8644/health >/dev/null 2>&1 && break; sleep 2; done
  curl -fsS -m 3 http://127.0.0.1:8644/health >/dev/null || { echo "TESTE_NAO_SUBIU"; docker logs --tail 40 hermes-teste; exit 1; }
  docker exec hermes-teste python3 /opt/data/agentepessoal/rotinas_aplicar.py | grep "^ROTINAS_OK" || echo "TESTE_SEM_ROTINAS"
  chown -R 10000:10000 "$T/data/cron"  # o docker exec roda como root: a trava do cron tem de ser do Hermes
  echo "TESTE_OK $IMAGEM cdp=$CDP"
  ;;
plugins)  # troca os nossos plugins, as skills e as rotinas reescritas (desta pasta) e reinicia o Hermes de teste
  rm -rf "$T/data/plugins"; mkdir -p "$T/data/plugins"; cp -r "$AQUI"/plugins/* "$T/data/plugins/"
  sobrepor_skills
  cp "$AQUI"/rotinas-1.0/*.json "$T/data/agentepessoal/rotinas_fonte/"
  chown -R 10000:10000 "$T/data/plugins" "$T/data/skills" "$T/data/agentepessoal"
  docker restart hermes-teste >/dev/null
  liberar_cdp 1  # o IP pode mudar no reinício
  for i in $(seq 1 90); do curl -fsS -m 3 http://127.0.0.1:8644/health >/dev/null 2>&1 && break; sleep 2; done
  docker exec hermes-teste sh -c 'grep -h "ferramentas registradas" /opt/data/logs/agent.log | tail -1'
  docker exec hermes-teste python3 /opt/data/agentepessoal/rotinas_aplicar.py | grep "^ROTINAS_OK" || echo "TESTE_SEM_ROTINAS"
  chown -R 10000:10000 "$T/data/cron"
  ;;
conferir)
  echo "container: $(docker inspect -f '{{.State.Status}} {{.Config.Image}}' hermes-teste 2>/dev/null || echo 'não existe')"
  docker exec hermes-teste python3 -c '
import json, sys
sys.path.insert(0, "/opt/hermes")
from cron import jobs
js = jobs.list_jobs(include_disabled=True)
print("rotinas:", len(js), "ligadas:", sum(1 for j in js if j.get("enabled")))' 2>&1 | tail -3
  docker exec hermes-teste sh -c 'grep -h -iE "agentepessoal|plugin|error|traceback" /opt/data/logs/*.log 2>/dev/null | tail -40'
  ;;
parar)
  liberar_cdp 0
  docker rm -f hermes-teste hermes-navegador-teste >/dev/null 2>&1 || true
  echo "TESTE_PARADO"
  ;;
apagar)
  liberar_cdp 0
  docker rm -f hermes-teste hermes-navegador-teste >/dev/null 2>&1 || true
  rm -rf "$T"
  echo "TESTE_APAGADO"
  ;;
*)
  echo "uso: teste_1.0.sh iniciar|plugins|conferir|parar|apagar"; exit 2 ;;
esac
