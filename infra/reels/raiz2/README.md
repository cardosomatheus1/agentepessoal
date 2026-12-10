# Campanha Raiz 2.0 (11 a 15/12/2026)

Pedido do Matheus (10/12): os próximos 5 dias do @raiz.connect com um Reels e um story por dia sobre a atualização do
Raiz 2.0, artes feitas pelo operador (o Hermes só publica), "Raiz 2.0" escrito nas artes, cada dia dizendo
"Novidades · dia N de 5" e o dia 1 com as maiores novidades. Na mesma conversa: nada mais posta nesses dias, Reels e
story às 19h. Depois de ver a primeira versão (telas paradas com trilha sintetizada): "Parte de sim ficou horrível, faça
algo mais profissional, melhor ter a narração de sempre, n precisa citar cada coisinha nova, mas da um apanhado geral
em cada video".

Base: o documento "Raiz Connect: tudo o que é novo" (10/12). Ficaram de fora só os itens da seção "Ainda não
anunciar" (WhatsApp oficial no robô, iFood, loja virtual, pagamento pelo banco, Open Finance, CNAB, Domínio, NFS-e,
maquininha). 75 novidades no total: dia 1 Produção e Qualidade (17), dia 2 Lucro e gestão (9), dia 3 Nota, contador
e bancos (12), dia 4 Vendas para empresas e rede de lojas (17), dia 5 Fernanda, segurança, menu e integrações (20).

- Feito no motor dos moldes, com o molde `atualizacao` (`infra/reels/moldes/atualizacao`): abertura com a versão, a
  barra dos 5 dias e as frentes do dia; três destaques com uma tela de exemplo cada; o dia em números (a contagem sai
  da soma das frentes, os nomes das novidades passam na tela, "Amanhã: …"); cena final da marca com a chamada do
  WhatsApp.
- Reels: narração de sempre (Carolina, Nova 2 Sonic, conferida palavra por palavra), música do banco com a voz por
  cima, -14 LUFS. Story: as mesmas cenas, sem voz, com a música.
- Fichas: `fichas/reels-dia<N>.json` e `fichas/story-dia<N>.json`. Gerar, da pasta `infra/reels/moldes`:
  `python3 motor/render.py atualizacao ../raiz2/fichas/reels-dia1.json --saida <pasta>` (vídeo em `<pasta>/video.mp4`).
- Arquivos no S3: `conteudo/raiz2/v3/` (`reels-dia<N>.mp4` com a capa `reels-dia<N>-capa.jpg`, `story-dia<N>.mp4`).
  Agenda: `infra/vm/plugins/conteudo/agendas/raiz2-dez.json` (Reels e story às 19h, dia e hora fixados e reservados
  pelo operador: o gestor e o agente não mexem).
- Os valores das telas são de exemplo, e a arte diz isso. IBS 0,1% e CBS 0,9% são as alíquotas de teste de 2026.
