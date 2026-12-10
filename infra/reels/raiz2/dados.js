// Conteúdo da campanha Raiz 2.0 (11 a 15/12). Fonte: "Raiz Connect: tudo o que é novo" (10/12).
// Fora de propósito (seção "Ainda não anunciar"): WhatsApp oficial no robô, iFood, loja virtual, pagamento pelo
// banco, Open Finance, CNAB, exportação Domínio, NFS-e, maquininha e balança.
const ENT = '<span class="tag">Enterprise</span>';
window.DIAS = [
 { n: 1, titulo: 'Chegou o <em>Raiz&nbsp;2.0.</em>', sub: 'Dia 1: as maiores novidades, de Produção e Qualidade.',
   frentes: [['Produção', 9], ['Qualidade', 8]], amanha: 'Lucro e gestão',
   listas: [
    ['Produção', [
     ['Plano pelas encomendas', 'Entraram 2.500 pedidos e há 500 prontos? O Raiz sugere produzir 2.000 e lista o que falta comprar.'],
     ['Receita de vários níveis', 'Recheio, massa e cobertura: uma receita dentro da outra, aberta até o último ingrediente.'],
     ['Reserva de ingrediente', 'O que foi separado para uma ordem não some para outra.'],
     ['Planejado × real', 'O consumo de cada ingrediente, com o motivo de cada perda.'],
     ['Ordem concluída em partes', 'Lote grande fecha aos poucos, e a quantidade e o custo batem no fim.'],
    ]],
    ['Produção', [
     ['Custo real da ordem', 'Mão de obra e custos indiretos entram no custo daquele lote.'],
     ['Sobra reaproveitada', 'A sobra vira ingrediente de outra ordem e o rastreio continua.'],
     ['Conversão de unidade com data', 'Mudou a caixa do fornecedor? O histórico das ordens antigas continua certo.'],
     ['Capacidade e mão de obra', 'Horas por dia de cada equipamento e equipe, com aviso de sobrecarga.'],
    ]],
    ['Qualidade', [
     ['Rastreio para trás', 'Do produto pronto até a nota e o fornecedor daquele lote, em vários níveis.'],
     ['Quarentena no recebimento', 'Lote aguardando inspeção não vende, não entra em produção e não é reservado.'],
     ['Inspeção com checklist', 'Limites, laudo anexo e responsável. Aprovou, o lote é liberado.'],
     ['Não conformidade', 'Causa, ação, responsável e prazo. O responsável é avisado no sininho.'],
    ]],
    ['Qualidade', [
     ['Campanha de recall', 'Quem recebeu, quanto voltou, quanto ficou no cliente e quanto se perdeu.'],
     ['Nota do fornecedor', 'Reprovação e não conformidade passam a contar na nota dele.'],
     ['Temperatura', 'Registro por equipamento e no recebimento. Fora da faixa, vira não conformidade.'],
     ['Rótulo sem revelar a receita', 'Mostra os ingredientes sem a proporção.'],
    ], 'Ajuda a ter tudo pronto para a fiscalização.'],
   ] },
 { n: 2, titulo: 'O dono sabe <em>por que</em> o lucro mudou.', sub: 'Dia 2: Lucro e gestão. Não só quanto vendeu, mas quem dá lucro.',
   frentes: [['Lucro e gestão', 9]], amanha: 'Nota fiscal, contador e bancos',
   listas: [
    ['Lucro e gestão', [
     ['Desvio do custo explicado', 'R$ 9 mil de diferença no custo? O Raiz separa preço do insumo, desperdício e mix de vendas.'],
     ['Lucro por cliente e por vendedor', 'Já descontados imposto, comissão, frete e taxas.'],
     ['Aprovação e histórico de preço', 'Quem mudou, quando, de quanto para quanto e por quê. Simular nunca muda a tabela.'],
     ['Rateio entre centros de custo', 'Divida uma despesa por percentual entre os setores. Fecha no centavo.'],
     ['Orçamento × realizado', 'Orçamento por conta e mês ao lado do que aconteceu de verdade.'],
    ]],
    ['Lucro e gestão', [
     ['Capital de giro', 'Prazo médio de receber, de pagar e de estoque, com a conta à mostra.'],
     ['Plano de ação', 'Um alerta vira ação com responsável e prazo. Em 30 dias, o Raiz mostra se funcionou.'],
     ['Fechamento do mês', 'Mês fechado guarda o custo e a margem. Ninguém mexe sem reabrir com motivo.'],
     ['Conferência dos lançamentos', 'Toda semana o sistema confere os lançamentos e aponta o que não bate.'],
    ]],
   ] },
 { n: 3, titulo: 'A sua nota já sai com <em>IBS e CBS?</em>', sub: 'Dia 3: Nota fiscal, contador e bancos.',
   frentes: [['Nota fiscal e contador', 7], ['Bancos e cobrança', 5]], amanha: 'Vendas para empresas e rede de lojas',
   listas: [
    ['Nota fiscal e contador', [
     ['IBS e CBS na NF-e e na NFC-e', 'A reforma tributária chegou e a sua nota já sai com IBS e CBS.'],
     ['Nota contra você', 'Confirme, desconheça ou recuse a nota que emitiram contra você, sem sair do sistema.'],
     ['Bloco K', 'Sai do que já foi apontado na produção.'],
     ['Acesso do contador', 'O contador entra com o login dele, só para ler. Você tira o acesso quando quiser.'],
    ]],
    ['Nota fiscal e contador', [
     ['Carteira do contador', 'Numa tela só, todas as empresas que o convidaram e como está o mês de cada uma.'],
     ['Fechamento do mês', 'Notas pendentes, conciliação e inventário num checklist antes de entregar ao contador.'],
     ['Envio automático', 'Todo mês o pacote de notas chega sozinho no e-mail do contador.'],
    ]],
    ['Bancos e cobrança', [
     ['Pagou, baixou', 'Pagou o boleto ou o Pix? O Raiz dá baixa sozinho, na hora.'],
     ['Régua de cobrança', 'Lembretes antes e depois do vencimento, que param sozinhos quando o cliente paga.'],
     ['Renegociação', 'Renegocie a dívida em parcelas sem perder o histórico.'],
     ['Antecipação de recebíveis', 'Simule a antecipação com a taxa real antes de decidir.'],
     ['Chargeback', 'Contestações de cartão acompanhadas uma a uma.'],
    ]],
   ] },
 { n: 4, titulo: 'O seu cliente pede <em>sozinho,</em> às 23h.', sub: 'Dia 4: Vendas para empresas e rede de lojas.',
   frentes: [['Vendas para empresas', 8], ['Rede de lojas', 9]], amanha: 'Fernanda, segurança e o novo menu',
   listas: [
    ['Vendas para empresas', [
     ['Portal do cliente', 'O cliente vê o catálogo com o preço dele e faz o pedido sozinho, a qualquer hora.'],
     ['Recompra', 'Pedido recorrente e aviso de quem passou do ciclo normal de compra.'],
     ['Limite de desconto', 'Desconto acima do limite pede o OK do gerente, com registro.'],
     ['Metas com margem', 'Metas em valor e em margem: o vendedor ganha por vender com lucro.'],
    ]],
    ['Vendas para empresas', [
     ['Expedição', 'Separação por validade, romaneio, carga, rota e comprovante com foto ou assinatura.'],
     ['Nota da consignação', 'A remessa e o retorno da consignação com a nota certa.'],
     ['Bonificação', 'Item bonificado sai sem cobrança e com o tratamento fiscal certo.'],
     ['Representantes', 'O representante tira o pedido no celular, mesmo sem internet.'],
    ]],
    ['Rede de lojas', [
     ['Tudo numa tela só', 'Matriz, lojas, cozinha central e franquias.'],
     ['Nota da transferência', 'Entre CNPJs, com nota, sem duplicar estoque nem receita.'],
     ['Resultado da rede', 'Todas as lojas lado a lado, sem contar duas vezes o que uma vendeu para a outra.'],
     ['Produção central', 'A loja pede, a cozinha central produz e entrega, tudo registrado.'],
     ['Compras da rede', 'A matriz soma a demanda das lojas, cota uma vez e compra melhor.'],
    ]],
    ['Rede de lojas', [
     ['Ficha modelo', 'A receita padrão com versões e aprovação antes de chegar às lojas.'],
     ['Regiões e acessos', 'O supervisor regional vê só as lojas da região dele.'],
     ['Contratos de franquia', 'Royalties e fundo de marketing de cada franqueado apurados no fim do mês.'],
     ['Metas e auditoria', 'Metas por loja e checklist de padrão da marca com nota por loja.'],
    ]],
   ] },
 { n: 5, titulo: 'IA que <em>inventa</em> número? No Raiz&nbsp;2.0, não.', sub: 'Dia 5: Fernanda, segurança, o novo menu e integrações.',
   frentes: [['Fernanda', 8], ['Segurança', 6], ['Menu e telas', 3], ['Integrações', 3]], amanha: '',
   listas: [
    ['Fernanda', [
     ['Não inventa número', 'Todo número vem dos seus lançamentos. Se ela não tem o dado, diz que não tem.'],
     ['Resposta com prova', 'Cada resposta traz o valor, o período, o filtro e o link para o registro.'],
     ['Avisos no sininho', 'Custo fora do normal, preço estranho de fornecedor: o aviso chega uma vez só.'],
     ['Teto de gasto de IA', 'Um limite por empresa, com o consumo à vista.'],
    ]],
    ['Fernanda', [
     ['Faz o que você pede ' + ENT, '"Comprei 10 kg de farinha": ela lança a compra e a conta a pagar, e você confirma.'],
     ['Pelo Telegram ' + ENT, 'Pergunte de qualquer lugar.'],
     ['Agentes por área ' + ENT, 'Compras, custos, produção e qualidade olhados todo dia, com um resumo.'],
     ['No Claude e no ChatGPT ' + ENT, 'Só para leitura, com acesso que você revoga.'],
    ]],
    ['Segurança e confiança', [
     ['Sigilo da receita', 'Quem produz vê os ingredientes. Quantidade e custo, só quem você autoriza.'],
     ['Histórico de alterações', 'Preço, custo, receita e estoque com quem, quando, antes, depois e motivo.'],
     ['Clique duplo não duplica', 'O pagamento, a baixa ou a nota entram uma vez só.'],
     ['Meus aparelhos', 'Veja onde está logado e encerre um aparelho sem derrubar os outros.'],
     ['Verificação em duas etapas', 'Um código no celular além da senha, para quem quiser.'],
     ['Cada empresa só vê os seus dados', 'Todas as telas testadas para isso.'],
    ]],
    ['Menu e integrações', [
     ['Menu por tarefa', '12 itens no primeiro nível. O contador mora dentro de Nota fiscal.'],
     ['Módulos opcionais', 'Você liga só o que usa. O que está desligado não aparece.'],
     ['Telas mais visuais', 'Números grandes, cores por situação e passos guiados, no claro e no escuro.'],
     ['Painel das integrações', 'Cada integração, o último evento e o que falhou. Reprocessa com um clique.'],
     ['Pedido nunca entra duas vezes', 'O mesmo aviso chegando duas vezes vira um pedido só.'],
     ['API pública', 'Uma chave por empresa, com permissões, limites e avisos automáticos.'],
    ]],
   ] },
];
