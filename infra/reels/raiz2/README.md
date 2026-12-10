# Campanha Raiz 2.0 (11 a 15/12/2026)

Pedido do Matheus (10/12): os próximos 5 dias do @raiz.connect com um Reels e um story por dia sobre a atualização do
Raiz 2.0, artes feitas pelo operador (o Hermes só publica), Reels de imagem, sem os moldes de sempre, e "Raiz 2.0"
escrito nas artes. Cada dia é uma frente inteira, com todas as novidades dela, e diz "Novidades · dia N de 5".

Base: o documento "Raiz Connect: tudo o que é novo" (10/12). Ficaram de fora só os itens da seção "Ainda não
anunciar" (WhatsApp oficial no robô, iFood, loja virtual, pagamento pelo banco, Open Finance, CNAB, Domínio, NFS-e,
maquininha). 75 novidades no total: dia 1 Produção e Qualidade (17), dia 2 Lucro e gestão (9), dia 3 Nota, contador
e bancos (12), dia 4 Vendas para empresas e rede de lojas (17), dia 5 Fernanda, segurança, menu e integrações (20).

- `dados.js`: o texto de cada dia. `arte.html?d=N&s=capa|l0..|fecho|story`: as telas (identidade de
  `marketing/brand-system.md` do erp-saas: cores, Manrope + Instrument Serif, logos do app).
- `node fotos.cjs`: todas as telas em `png/`, avisando texto fora da área segura ou sobreposto.
- `node trilha.cjs <segundos>`: trilha sintetizada (sem amostra de terceiros) em `audio/trilha-<s>.wav`; normalizar
  com `ffmpeg -af loudnorm=I=-14:TP=-1.5`.
- Vídeo: capa 3,4 s, cada lista 4,4 s, fecho 3,4 s, `xfade` de 0,4 s, H.264 + AAC 1080x1920 30 fps.
- Arquivos no S3: `conteudo/raiz2/v2/`. Agenda: `infra/vm/plugins/conteudo/agendas/raiz2-dez.json` (Reels e story às
  19h, dia e hora fixados e reservados pelo operador: o gestor e o agente não mexem).
- Valores da nota, do custo, da Fernanda e do portal são de exemplo e a arte diz isso. IBS 0,1% e CBS 0,9% são as
  alíquotas de teste de 2026.
