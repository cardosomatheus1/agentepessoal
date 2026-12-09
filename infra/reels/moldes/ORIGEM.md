# De onde vêm os moldes (09/12/2026)

O motor de moldes nasceu aqui e foi copiado em `ecd9d73` (14/11) para o Vortex (`cardosomatheus1/financas`, pasta
`motor/`), que o levou para o NEXOS (`cardosomatheus1/aibusiness`, `packages/adapter-video/motor`). Lá ele cresceu
bastante. Em 09/12 o Matheus pediu: "atualize parte de geração de videos com os novos do nexos, com td q foi
atualizado la".

## O que foi trazido

Fusão de três vias, com base em `ecd9d73` (a cópia comum):

- **NEXOS**: `aibusiness@2605f9b3c` (ponta de `claude/modest-planck-n9au34`; o último commit que mexeu no motor é `44badf3e9`), que é o Vortex `financas@223b5bd` mais as
  mudanças listadas em `packages/adapter-video/ORIGEM.json` de lá. A mídia (`midia/`) veio do Vortex `223b5bd`, que o
  NEXOS guarda fora do git.
- **Agente**: tudo o que mudou aqui depois de `ecd9d73` ficou (som novo com `som.py`, molde `por-dentro`, POV com a
  tela no fim, WhatsApp no fecho, tempo exato de cada fala para o Crítico).

O que chegou do NEXOS:

- de 66 para **101 moldes** (35 novos, ex.: ficha-anuncio, perguntas-frequentes, tabela-precos, calendario-prazos,
  ingresso-evento, simulacao-economia), com exemplos e fichas recusadas;
- o kit de blocos novo (`motor/blocos.js`, `motor/blocos.css`) e os esquemas antigos com `_rotulos` (todo texto fixo
  do molde pode ser trocado pela ficha);
- cenas centralizadas na área livre do Instagram e rótulos em português em vários moldes antigos;
- **segurança do navegador** (ROS-F9-098): o Chromium não abre mais com `--disable-web-security`; a página do molde
  só lê arquivos das pastas do pedido (motor, mídia, marca); caminho fora é recusado (`CAMINHO_FORA_DO_PEDIDO`).
  Teste: `motor/test_pasta_do_pedido.py`;
- variáveis de produto, que sem valor deixam o comportamento como era: `MOLDES_MIDIA`, `MOLDES_MARCAS`,
  `MOLDES_VOZ_SO_CACHE`, `MOLDES_PREVIA_SEM_VOZ`, `MOLDES_CODEC_VIDEO`;
- a mídia de reserva conferida antes da ficha (sem mídia sai 5, não 2) e a prévia sem voz de molde narrado sem a
  conta de tempo de leitura;
- o fecho assinado pelo nome (marca sem logo) cabe na área livre: nome comprido encolhe em vez de quebrar;
- o texto da licença OFL ao lado das fontes Inter, Anton, Bricolage Grotesque e Caveat.

Ajuste feito aqui: `motor/test_selo_exemplo.py` passa as pastas do pedido para `render.abrir` (a assinatura mudou com a
segurança do navegador).

## Para a próxima vez

Comparar `packages/adapter-video/motor` do NEXOS a partir de `44badf3e9` e o `ORIGEM.json` de lá (lista cada mudança
local), e fundir em três vias com este diretório.
