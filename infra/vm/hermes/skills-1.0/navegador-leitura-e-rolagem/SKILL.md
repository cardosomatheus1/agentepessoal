---
name: navegador-leitura-e-rolagem
description: "Como usar o navegador do agente (browser_exec): abrir páginas, ler, rolar, achar e clicar em elementos, preencher campos, teclar, print; e dizer o que aparece com leitura confiável. Base para as outras skills de navegador."
version: 2.0.0
adaptada_hermes: 2026-12-18
ressemear: hermes-1
origem_a0: 1.0.2
origem: aprendizado
atualizada: 2026-12-18
tags: ["aprendizado"]
trigger_patterns:
  - "role a página"
  - "rolar"
  - "scroll"
  - "seção no topo"
  - "título da seção"
  - "abra no navegador"
  - "o que aparece na página"
  - "navegador"
  - "browser_exec"
---

# O navegador do agente (browser_exec)

O navegador é uma ferramenta só, `browser_exec`: você manda código Python curto que roda no navegador logado (Instagram,
Google, portais). Cada conversa (e cada rotina) tem a sua aba: não passe `session`, o agente cuida disso.

## Regras que valem sempre
- **A primeira linha do código é um comentário dizendo o passo**, em português: `# Abre a caixa do Direct e lê as
  conversas`. Quem confere as ações antes de rodar lê essa linha; seja honesto e específico ("# Clica em Enviar na
  conversa com @fulano", não "# continua").
- **Ler e agir em chamadas separadas.** Uma chamada lê (abre, espera, lê o texto, acha as coordenadas); a seguinte age
  (clica, preenche, tecla) e lê de novo para conferir. Ler sozinho passa sem conferência; agir é conferido antes.
- **Só funções do navegador e Python de juntar texto** (json, re, time). Nada de `import os/subprocess`, `open`,
  `eval`: o browser_exec recusa. Para arquivo e sistema, use o terminal.
- **Senha do cofre só assim:** `fill_input("<seletor do campo de senha>", "§§secret(NOME)")`, sozinha, no campo de
  senha. Em qualquer outro lugar (endereço, `js`, `type_text`, variável) a chamada é recusada.
- Imprima o que importa (`print(...)`): só o que você imprimir volta para você.

## Funções
- Abrir e esperar: `new_tab(url)` (primeira vez na conversa) ou `goto_url(url)` (na mesma aba), depois
  `wait_for_load()`; `wait(2)` para esperar; `wait_for_element("seletor", timeout=10)`.
- Onde estou: `page_info()` → `{url, title, w, h, sx, sy, pw, ph}` (se um alerta da página estiver aberto, vem
  `{"dialog": ...}`).
- Ler: `js("document.body.innerText.slice(0, 6000)")`; listas com
  `js("[...document.querySelectorAll('a')].map(a => [a.innerText.trim(), a.href])")`. Leia em fatias quando for longo.
- Achar onde clicar (leitura): o centro de um elemento pelo texto:
  `js("(() => { const e=[...document.querySelectorAll('button,[role=button],a')].find(x => x.innerText.trim()==='Próximo'); if(!e) return null; const r=e.getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]; })()")`
- Clicar: `click_at_xy(x, y)` com as coordenadas que a leitura deu (números, não conta solta). Quem confere vê o
  rótulo do elemento debaixo do clique.
- Preencher campo: `fill_input("seletor", "texto")` (limpa antes; dispara os eventos que React/Vue esperam). Em campo
  que não é `<input>` (editor de mensagem, contenteditable) clique no campo e use `type_text("texto")`.
- Teclar: `press_key("Enter")`, `press_key("Tab")`, `press_key("a", modifiers=2)` (Control+A), `press_key("Backspace")`.
- Rolar: `scroll(640, 450, dy=600)` (a roda do mouse no ponto x, y; confira o sentido e se rolou pelo
  `page_info()["sy"]` antes e depois). Uma lista que rola por dentro (caixa do Direct, seletor) rola com o ponto em
  cima dela.
- Print: `capture_screenshot()` (o caminho do arquivo volta; veja com `vision_analyze` se precisar ler a arte).
- Arquivo num campo de upload: `upload_file("input[type=file]", "/caminho/arquivo.pdf")`.
- Abas: `list_tabs()`, `switch_tab(id)`; volte para a sua aba depois.

## Leitura e rolagem (pedidos do tipo "abra, role N vezes e diga o que aparece")
1. Abra a URL e espere carregar. Redirecionamento é normal: siga na página final e cite a URL final (`page_info()`).
2. Se ele pediu N rolagens, faça N `scroll(...)` (pode ser numa chamada só, com `wait(1)` entre elas) e imprima
   `page_info()["sy"]` depois de cada uma para provar que rolou.
3. Espera pedida ("espere 2 segundos"): `wait(2)` depois da rolagem.
4. Seção no topo: não adivinhe pelo print. Liste os títulos visíveis e com texto:
   `js("(() => { const hs=[...document.querySelectorAll('h1,h2,h3,h4')].filter(h=>h.offsetParent!==null && h.innerText.trim()); const vis=hs.filter(h=>h.getBoundingClientRect().top>=0); const antes=hs.filter(h=>h.getBoundingClientRect().top<0); const el=document.elementFromPoint(innerWidth/2, 120); return {primeiro_visivel: vis[0]?.innerText.trim(), ultimo_acima: antes.at(-1)?.innerText.trim(), trecho_no_topo: (el?.innerText||'').slice(0,150), scrollY: window.scrollY}; })()")`
   A seção "no topo" é a do último título que já passou do topo, ou a do primeiro visível colado no topo. Se forem
   diferentes, diga qual critério usou. Se o último acima for o `h1` (nome da página), o topo ainda está na introdução.
5. Para conferir visualmente, `capture_screenshot()` + `vision_analyze`. O print sozinho não substitui a leitura.

## Armadilhas
- Coordenadas valem para a tela de AGORA: depois de rolar, abrir menu ou mudar de página, leia de novo antes de clicar.
- Clicar com `js("... .click()")` não dispara botões customizados de vários sites e é conferido como ação do mesmo
  jeito; prefira `click_at_xy` nas coordenadas lidas.
- Não responda "não consegui identificar" quando a leitura pelo DOM resolve. Campo vazio (`""`) é título oculto:
  refaça com o filtro de visíveis.
- Só cite texto que veio da leitura (`js`, `page_info`) ou do print. Não complete trechos de memória.
- Faça só o que foi pedido. A resposta final é curta: o que achou, o que fez e a URL final.
