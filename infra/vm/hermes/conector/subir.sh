#!/bin/bash
# Sobe (ou atualiza) o conector do Claude (conector.py): servidor MCP em 127.0.0.1:8660, com a imagem do Hermes e os
# dados do agente, como o portal. Chamado pelo hermes/subir.sh depois do portal, só na virada. O segredo do caminho
# nasce uma vez (/opt/hermes/conector/segredo, 600) e o endereço completo (o fixo da AWS + o segredo) vai para o cofre do
# Matheus (CLAUDE_CONECTOR), de onde ele copia para as configurações do Claude. Nada é impresso com o segredo.
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
IMAGEM="${1:?imagem do Hermes}"
B=/opt/hermes/conector
mkdir -p "$B/app"; chmod 700 "$B"
install -m 644 "$AQUI/conector.py" "$B/app/conector.py"
[ -s "$B/segredo" ] || { umask 077; openssl rand -hex 32 > "$B/segredo"; }
chmod 600 "$B/segredo"
install -m 600 /opt/hermes/api_key "$B/hermes_api_key"
docker rm -f hermes-conector >/dev/null 2>&1 || true
docker run -d --name hermes-conector --restart unless-stopped --network host --user 0 --memory 512m --memory-swap 512m \
  -v /opt/a0/usr:/a0/usr -v "$B:/conector" \
  -e CONECTOR_PORTA=8660 -e HERMES_URL=http://127.0.0.1:8642 \
  --entrypoint python3 "$IMAGEM" /conector/app/conector.py >/dev/null
for i in $(seq 1 30); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8660/conector/x/mcp)" = 404 ] && break; sleep 1
done
[ "$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:8660/conector/x/mcp)" = 404 ] \
  || { docker logs --tail 20 hermes-conector; echo "CONECTOR_FALHOU"; exit 1; }
# o endereço fixo (Lambda de repasse, criada pelo operador: infra/operador/conector_aws.py) + o segredo → cofre
FIXO=$(aws ssm get-parameter --region us-east-1 --name /agentepessoal/conector-url-fixa --query Parameter.Value --output text 2>/dev/null || true)
if [ -n "$FIXO" ] && [ "$FIXO" != None ]; then
  docker exec -i hermes-conector python3 - "${FIXO%/}" <<'PY'
import importlib.util as u, sys
s = u.spec_from_file_location("cofre", "/a0/usr/plugins/cofre/helpers/cofre.py"); c = u.module_from_spec(s); s.loader.exec_module(c)
url = f"{sys.argv[1]}/conector/{open('/conector/segredo').read().strip()}/mcp"
if c.carregar("matheus").get("CLAUDE_CONECTOR") != url:
    c.salvar("matheus", "CLAUDE_CONECTOR", url)
    c.descrever("matheus", "CLAUDE_CONECTOR", "endereço do conector do Claude (Claude Duet): colar em Configurações > Conectores > Adicionar conector personalizado")
print("CONECTOR_NO_COFRE")
PY
fi
echo "CONECTOR_OK"
