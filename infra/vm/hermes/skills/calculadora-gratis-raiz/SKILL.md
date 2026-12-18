---
name: calculadora-gratis-raiz
description: "Preencher a calculadora grátis de precificação da Raiz (raizconnect.com.br/materiais/precificacao/calculadora) com um exemplo, ler quanto sobra por venda e gravar o print do resultado."
version: 2.0.0
adaptada_hermes: 2026-12-18
ressemear: hermes-1
origem_a0: 1.0.1
origem: aprendizado
atualizada: 2026-12-18
tags: ["aprendizado"]
trigger_patterns:
  - "calculadora grátis"
  - "calculadora da Raiz"
  - "precificação"
  - "quanto sobra por venda"
  - "calculadora.png"
  - "materiais/precificacao"
---

# Calculadora grátis de precificação da Raiz (navegador)

Vale para pedidos de abrir a calculadora pública, preencher um exemplo e reportar "quanto sobra" segundo a própria página, com print. Não precisa de login nem de cadastro. NÃO preencha nome, e-mail e WhatsApp do formulário final (é captação de lead): o diagnóstico com o valor que sobra aparece antes dele.

O navegador é o `browser_exec` (funções e regras na skill navegador-leitura-e-rolagem): primeira linha do código é `# <passo>`, ler e agir em chamadas separadas, e depois de agir ler de novo para conferir.

## Fluxo
1. Abra a URL (`new_tab(url)` ou `goto_url(url)`, depois `wait_for_load()`) e leia o texto inteiro com `js("document.body.innerText")` (em fatias se for longo). A calculadora é um assistente de 6 etapas: Produto, Quanto custa, Onde vende, Negócio e mercado, Promoção, Diagnóstico. Leia de novo a cada etapa: os campos e as posições mudam.
2. Etapas 1 e 2: o nome do produto é obrigatório. Se o pedido não deu, invente um simples (ex.: "Marmita teste") e diga isso na resposta. Para achar os campos, liste-os pelo DOM (leitura), por exemplo
   `js("[...document.querySelectorAll('input,select,textarea')].map((e,i)=>({i, tipo:e.type, nome:e.name, id:e.id, ph:e.placeholder, v:e.value, rotulo:(e.labels?.[0]?.innerText||'').trim()}))")`,
   e preencha cada custo com `fill_input("<seletor do campo>", "3,00")`, no formato brasileiro. Leia de novo e confira o "✓ conferido".
3. Etapa 3 ("Quanto o canal e os impostos levam"):
   - Os campos já vêm com padrões (ex.: Taxa de pagamento 3). Zere o que o pedido não mencionou, senão o resultado sai diferente do exemplo.
   - "Taxa do app" não tem campo próprio: lance o valor fixo em **Outras cobranças por pedido**. Comissão em % só se o pedido deu.
   - "Onde este produto é vendido?" parece select, mas escolher a opção clicando nela falha. Funciona mudar o `<select>` real pelo DOM: numa chamada de ação, `js(...)` com `document.querySelector('select')`, defina `value` com o texto da opção e dispare `input` e `change`. Depois, numa leitura, confira a opção escolhida (`js("document.querySelector('select').value")` e o texto da página).
   - Se o pedido não diz o canal, escolha o mais coerente (app de delivery → iFood) e diga na resposta.
4. Avance só com o botão **Próximo** (e **Ver meu diagnóstico** na etapa 5): leia as coordenadas dele pelo texto (como no guia navegador-leitura-e-rolagem) e clique com `click_at_xy(x, y)` em outra chamada. Não clique nas abas numeradas: não faz nada e dispara o aviso de ação repetida.
5. Etapa Diagnóstico: o texto "No preço atual de R$ X, sobram **R$ Y** por venda (Z%)" é a resposta. Leia dele (`js("document.body.innerText")`), não de conta própria. Se Y não bater com preço − custos − taxas, confira se algum padrão ficou sem zerar.
6. Print: role até o topo do bloco do diagnóstico (`scroll(...)`, ou `js("...scrollIntoView()")` numa chamada de ação, conferindo `page_info()["sy"]`), tire o print com `capture_screenshot()` e use `vision_analyze` no arquivo, perguntando se o texto "sobram R$ …" está visível, antes de entregar. Se não estiver, role e tire de novo. Use o caminho do print que `capture_screenshot()` devolve.
7. Gravar: o print sai em JPEG. Se o pedido manda `.png`, converta de verdade com `terminal` (`python -c "from PIL import Image; Image.open(src).convert('RGB').save(dst,'PNG')"`), não só renomeie com `cp`. Confira com `file` e o tamanho.
8. Resposta curta: valores digitados, resultado literal da página (R$ e %), o que você decidiu sozinho (nome, canal, onde lançou a taxa, padrões zerados), caminho do arquivo.

## Armadilhas
- Repetir o mesmo clique que não funcionou não adianta; leia de novo as coordenadas do elemento certo ou vá pelo botão Próximo.
- Não diga que conferiu o arquivo do print se só listou o diretório: olhe a imagem de fato (`vision_analyze` no arquivo gravado).
- Não registre nem envie nada ao final (e-mail, WhatsApp, planilha): o pedido é só ler o resultado.
