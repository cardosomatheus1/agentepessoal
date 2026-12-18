---
name: login-sites-navegador
description: "Entrar em sites e painéis (portais de parceiros, 99Food, iFood, Nexos, redes sociais) pelo navegador do agente usando senhas do cofre, ou entregar o navegador ao Matheus (botão \"Resolver aqui\") para ele logar; e o que fazer quando o botão Entrar não responde, a página dá erro, o certificado é recusado ou o site recusa."
version: 2.0.0
adaptada_hermes: 2026-12-18
ressemear: hermes-1
origem_a0: 1.0.5
origem: aprendizado
atualizada: 2026-12-18
tags: ["aprendizado"]
trigger_patterns:
  - "login"
  - "entrar na conta"
  - "senha do cofre"
  - "secret"
  - "99Food"
  - "iFood"
  - "portal iFood"
  - "Nexos"
---

# Login em sites pelo navegador (com o cofre)

O navegador é o `browser_exec` (funções e regras na skill navegador-leitura-e-rolagem): primeira linha do código é `# <passo>`, ler e agir em chamadas separadas, e depois de agir ler de novo para conferir.

## Sites que você já conhece (não são golpe)
- **webmail-seguro.com.br** é o webmail da **Locaweb**: é onde se lê o e-mail de `@raizconnect.com.br` (já usado antes). O
  widget "Verify you are human" (Cloudflare) na entrada é normal: é do Matheus, pelo "Resolver aqui".
- A página **Navegador** do portal (o link do botão "🖥️ Resolver aqui", que abre dentro do Telegram com o nome do bot,
  **Luffy**) é a sua própria ferramenta, mostrando o seu navegador. Nunca diga a ele que parece golpe.

## Fluxo (você faz o login)
1. Abra a URL do painel (`new_tab(url)` ou `goto_url(url)`, depois `wait_for_load()`). Portais costumam redirecionar para uma página de login de outro domínio (ex.: Cognito). Isso é normal, continue nela (`page_info()` mostra a URL final).
2. Leia a página e liste os campos pelo DOM, por exemplo
   `js("[...document.querySelectorAll('input,button')].filter(e=>e.offsetParent!==null).map(e=>({tag:e.tagName, tipo:e.type, id:e.id, nome:e.name, ph:e.placeholder, txt:(e.innerText||'').trim()}))")`.
   Monte o seletor de cada campo a partir dessa leitura (`#id`, `input[name=...]`, `input[type=password]`). Preencha por seletor com `fill_input`, não clicando no campo e digitando: clique fora do lugar faz o texto cair no campo errado.
3. **Escolha o método de login que o Matheus (ou o operador) indicou no pedido.** Se ele disse "Entrar com acesso único" / SSO, clique nesse botão primeiro (coordenadas lidas pelo texto, `click_at_xy`) e preencha na página que abrir. Só use e-mail + senha quando nada foi indicado ou quando ele mandou. Evite SMS, porque exige um código que o agente não tem. Um segredo do cofre pode valer só para um método; usá-lo no formulário errado dá "inválido" sem o segredo estar errado.
4. Preencha o e-mail/usuário como texto normal: `fill_input("<seletor do campo de e-mail>", "<e-mail>")`. A senha entra só assim, sozinha numa chamada e só num campo `type=password`:
   `fill_input("<seletor do campo de senha>", "§§secret(NOME_DO_SEGREDO)")`.
   A trava do navegador recusa `§§secret(...)` em qualquer outro lugar (campo de telefone, e-mail ou nome, `type_text`, `js`, endereço, variável) e nada é digitado. Não contorne por `js` nem por outro campo. Leia de novo, ache o seletor do campo de senha de verdade, ou use o dado certo para aquele campo. Nunca escreva a senha em claro nem a repita na resposta.
5. O campo de senha preenchido pelo cofre pode aparecer vazio na leitura, e a ferramenta confirma que usou o valor. Isso é normal. Só conclua que a senha falhou se o site disser isso.
6. Se o cofre mostrar outro nome de segredo no lugar do esperado, os dois têm o mesmo valor: o cofre exibe o nome do primeiro que bate. Não é erro.
7. Envie o formulário, numa chamada de ação: primeiro clique no botão Entrar (`click_at_xy` nas coordenadas lidas agora) ou `press_key("Enter")` com o foco no campo de senha. Só se nenhum dos dois funcionar, use `js(...)` para enviar.
8. Depois de enviar, leia a página de novo (`wait_for_load()`, `page_info()` e o texto). O login só vale quando a página saiu da tela de login (confira a URL e o conteúdo).

## Fluxo (o Matheus faz o login: "Resolver aqui")
Quando o pedido é mandar o botão "Resolver aqui" com o navegador aberto numa página de login para ELE entrar (conta dele, sem você digitar nada):
1. Abra (ou reabra) a URL e **confirme que a página carregou de verdade**: a leitura deve mostrar o formulário ou os botões de login. Uma página de erro ("Parece que algo deu errado"), em branco ou com spinner infinito NÃO está pronta para entregar.
2. Se vier erro ou página vazia, **recarregue você mesmo**. Espere 3–5 s (`wait(5)`) e abra a URL de novo (`goto_url`). Se persistir, tente outra abordagem, como abrir pela página inicial do site. Faça pelo menos 3 tentativas com abordagens diferentes antes de relatar falha. "Não digite nada nessa página" proíbe preencher campos, não proíbe recarregar ou reabrir.
3. Com a página de login visível, chame **`resolver_aqui`** com `pedido` (o que ele deve fazer, curto: "Entre na sua conta do iFood; o código chega no seu e-mail") e `aba` (o id da aba, de `list_tabs()`, ou um pedaço do endereço; vazio = a aba desta conversa, onde você abriu a página). Ela manda a ele no Telegram o print e o botão "🖥️ Resolver aqui", que abre essa aba no celular dele (link de 30 min). Se ela responder "NÃO FEITO", diga isso com clareza; não troque de canal por conta própria nem dê a tarefa por entregue.
4. Termine a sua resposta dizendo, em uma linha, o que ele precisa fazer e que você espera. Não digite nada, não clique em Entrar, não aceite termos.
5. Quando ele apertar "✅ Terminei", a conversa recebe o aviso: leia a página (`page_info()` e o texto; `capture_screenshot()` + `vision_analyze` se precisar ver). Responda "entrou" se a página saiu da tela de login (cite qual página). Se não, diga o que apareceu (erro, 2FA, captcha, ainda no login) e, se for algo dele de novo, mande outro `resolver_aqui`.

## Se o navegador recusa o certificado ("Your connection is not private", ERR_CERT_*)
Não é erro transitório. Não é motivo para clicar em "Advanced" e prosseguir, nem para digitar senha. Mas também não pare na primeira tentativa. Diagnostique antes de pedir ajuda:
1. No `terminal`, rode `curl -vI https://HOST 2>&1 | grep -iE 'subject|issuer|subjectAltName|expire|SSL'` para ver para quais nomes o certificado vale e se expirou.
2. Procure o endereço exato do portal que o parceiro mandou. Veja o e-mail de aprovação no Gmail (só leitura, conector `mcp__google__`), e também fios, decisões e ficha. Tente esse endereço e as variações que o certificado cobre (com ou sem `www`, subdomínio).
3. Não use `web_search` para achar portal de parceiro: devolve lixo.
4. Se continuar recusando, pare e relate numa mensagem: host, erro exato, o que o certificado cobre e o que já tentou. Peça ao Matheus/operador a decisão. Não conclua sozinho que o site está inseguro sem esse diagnóstico.

## Armadilhas
- **Página de erro não é motivo para desistir na primeira leitura.** Erros de portais costumam ser transitórios: recarregue e reabra antes de avisar o Matheus.
- **Não troque o canal pedido por outro** (pediu Telegram, mandou WhatsApp). Se o canal não funciona, relate o bloqueio.
- Botões de portais modernos costumam ser `div`/`span` customizados. Um `.click()` por `js(...)` neles pode não disparar nada. Clique com `click_at_xy` nas coordenadas lidas ou confira a tela com `capture_screenshot()` + `vision_analyze`.
- Se você repetiu a mesma ação com o mesmo resultado, mude de abordagem. Antes de preencher de novo um campo, leia a página e confira o valor do campo.
- Se o site responder "e-mail ou senha inválidos", confira se usou o método indicado (passo 3).
  - Se não usou, tente o método certo, uma vez.
  - Se já era o certo, faça no máximo uma nova tentativa e pare: repetir pode bloquear a conta.
- Você não vê o valor de um segredo. Não afirme de quem é um e-mail nem que o segredo "está errado" sem evidência. Diga só o que o site respondeu e qual método usou.
- Antes de desistir de um envio, tente o clique no botão e `press_key("Enter")`. Confira com `capture_screenshot()` + `vision_analyze` se a senha foi preenchida e se há erro escondido.
- Pare e chame o Matheus com `resolver_aqui` (print + botão para ele fazer na tela) só nestes casos. Captcha e "segure o botão" são sempre dele: nunca tente resolver você mesmo.
  - captcha;
  - código por SMS/e-mail;
  - 2FA;
  - senha recusada depois do método certo;
  - termos novos;
  - certificado recusado após o diagnóstico.

  Não peça para ele logar só porque um botão não respondeu (exceto quando o pedido já é entregar o login a ele).
- Depois de logar, siga a tarefa: não envie, não aceite termos, não crie nada e não anexe arquivos sem o OK dele (a menos que o pedido mande criar).
