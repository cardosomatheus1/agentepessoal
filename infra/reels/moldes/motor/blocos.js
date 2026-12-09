// Blocos novos, compartilhados pelos moldes 66 a 100 (LEIAME.md, "Blocos novos"). Um molde novo monta telas com
// Bl.inicio($m): capa, telas de conteúdo e fecho, iguais no vídeo e no carrossel (no vídeo cada tela é uma cena, no
// carrossel um slide). O bloco cuida da área livre, da entrada das peças, do tempo de leitura e das recusas comuns;
// o molde só desenha a sua peça principal. Texto da ficha entra sempre por textContent.
(() => {
const M = window.Motor;
// ícones a mais (traço simples, mesmo padrão do motor)
const IC = {
  escudo: '<path d="M12 3l8 3v6c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
  documento: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
  balanca: '<path d="M12 4v16M7 20h10M5 7h14M5 7l-2.5 6a2.8 2.8 0 005 0zM19 7l-2.5 6a2.8 2.8 0 005 0z"/>',
  regua: '<path d="M3 16L16 3l5 5L8 21z"/><path d="M7.5 13.5l1.5 1.5M10 11l2 2M12.5 8.5L14 10M15 6l2 2"/>',
  cama: '<path d="M3 18V8M3 14h18v4M21 14v-2a3 3 0 00-3-3h-7v5"/><circle cx="7" cy="11" r="1.6"/>',
  sol: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3L7 7M17 17l1.7 1.7M5.3 18.7L7 17M17 7l1.7-1.7"/>',
  aviao: '<path d="M3 13l18-8-6 16-3-6z"/><path d="M12 15l3-4"/>',
  mala: '<rect x="4" y="8" width="16" height="12" rx="2"/><path d="M9 8V5h6v3M4 13h16"/>',
  livro: '<path d="M4 5c3-1 5-1 8 1 3-2 5-2 8-1v14c-3-1-5-1-8 1-3-2-5-2-8-1z"/><path d="M12 6v14"/>',
  oculos: '<circle cx="7" cy="14" r="3.5"/><circle cx="17" cy="14" r="3.5"/><path d="M10.5 14h3M3.5 14L5 7M20.5 14L19 7"/>',
  capelo: '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11.5V16c2 2 10 2 12 0v-4.5M22 9v6"/>',
  raio: '<path d="M13 2L5 14h6l-1 8 8-12h-6z"/>',
  agua: '<path d="M12 3c4 5 6 8 6 11a6 6 0 01-12 0c0-3 2-6 6-11z"/>',
  ferro: '<path d="M3 17h18l-2-7H9a6 6 0 00-6 6z"/><path d="M9 10V7h8"/>',
  varal: '<path d="M2 6c6 3 14 3 20 0M8 7.5V18h8V7.8"/>',
  proibido: '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
  ingresso: '<path d="M3 8a2 2 0 002-2h14a2 2 0 002 2v2a2 2 0 000 4v2a2 2 0 00-2 2H5a2 2 0 00-2-2v-2a2 2 0 000-4z"/><path d="M14 6v12"/>',
  pasta: '<path d="M3 6h6l2 2h10v11H3z"/>',
  frasco: '<path d="M9 3h6M10 3v5l-4 9a3 3 0 003 4h6a3 3 0 003-4l-4-9V3"/><path d="M8 15h8"/>',
  anel: '<circle cx="12" cy="14" r="6"/><path d="M9 5l3-2 3 2-3 3z"/>',
  sofa: '<path d="M4 12V8a2 2 0 012-2h12a2 2 0 012 2v4M3 12a2 2 0 014 0v3h10v-3a2 2 0 014 0v5H3zM6 17v2M18 17v2"/>',
  tijolo: '<rect x="3" y="5" width="18" height="14" rx="1"/><path d="M3 10h18M3 14.5h18M9 5v5M15 10v4.5M9 14.5V19"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  pilula: '<rect x="3" y="8.5" width="18" height="7" rx="3.5" transform="rotate(-35 12 12)"/><path d="M9.5 7.5l5 9"/>',
};
const ic = (n, extra = '') => IC[n]
  ? `<span class="ico ${extra}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${IC[n]}</svg></span>`
  : M.icone(n, extra);
const ICONES = ['check', 'x', 'estrela', 'relogio', 'calendario', 'local', 'telefone', 'chat', 'carrinho', 'moto', 'cartao', 'dinheiro', 'presente', 'coracao', 'fogo', 'etiqueta', 'caixa', 'camera', 'tesoura', 'chave', 'bolo', 'xicara', 'pata', 'casa', 'pessoa', 'pessoas', 'megafone', 'brilho', 'seta', 'info', 'alerta', 'cadeado', 'folha', 'link', 'grafico', 'percentual', 'trofeu', 'balao', 'lupa', 'mais', 'menos', 'carro', 'haltere', 'dente', 'vestido', 'garfo'].concat(Object.keys(IC));

const el = (tag, cls, txt, pai) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; if (pai) pai.appendChild(e); return e; };
// texto conferido pelo motor: precisa de altura fixa para poder encolher
const txt = (pai, cls, texto, h, fs) => { const e = el('div', 't seg ' + cls, texto, pai); if (h) e.style.height = h + 'px'; if (fs) e.style.fontSize = fs + 'px'; return e; };
const linhas = (s, porLinha, max = 9, min = 1) => Math.min(max, Math.max(min, Math.ceil(String(s || '').length / porLinha)));
const SEM = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'];
const MES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
const data = iso => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(iso || ''); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; };
const ddmm = d => String(d.getDate()).padStart(2, '0') + '/' + String(d.getMonth() + 1).padStart(2, '0');
const dias = (a, b) => Math.round((new Date(b.getFullYear(), b.getMonth(), b.getDate()) - new Date(a.getFullYear(), a.getMonth(), a.getDate())) / 864e5);
const todos = x => typeof x === 'string' ? [x] : Array.isArray(x) ? x.flatMap(todos) : x && typeof x === 'object' ? Object.entries(x).filter(([k]) => !k.startsWith('_')).flatMap(([, v]) => todos(v)) : [];
// promessa que conselho de profissão regulada não aceita em anúncio (OAB, CFM, CFO, CFC, CFP): resultado garantido,
// superlativo, antes e depois, sensacionalismo
const PROMESSA = /\bgarant(e|imos|ido|ida|ia de resultado)\b|resultado (certo|garantido)|100\s?%|\bcausa ganha\b|\bcura\b|\bsem dor\b|\bo melhor\b|\ba melhor\b|n[úu]mero 1|\bantes e depois\b|\bmilagr|\bdefinitiv[oa]\b|\bimbat[íi]vel\b/i;

function inicio($m) {
  const video = $m.FORMATO !== 'carrossel', palco = $m.$('#palco'), F = $m.F, Mc = $m.M;
  const K = {
    $m, video, telas: [],
    // uma tela: cena no vídeo, slide no carrossel; devolve a caixa onde o molde põe as peças
    tela(id, cls = '') {
      let fora, box;
      if (video) { fora = el('div', 'cena', null, palco); const cam = el('div', 'cam full', null, fora); box = el('div', 'k-box ' + cls, null, cam); }
      else { fora = el('div', 'slide', null, palco); box = el('div', 'k-box ' + cls, null, fora); }
      fora.id = id; K.telas.push({ id, fora, box }); return box;
    },
    foto(pai, caminho, h) { const f = el('div', 'k-foto', null, pai); f.style.height = h + 'px'; const i = el('img', '', null, f); i.alt = ''; i.src = $m.midia(caminho); return f; },
    cab(box, olho, titulo, fs = 66) { if (olho) txt(box, 'k-olho', olho); const n = linhas(titulo, Math.round(1500 / fs), 3); return txt(box, 'tit k-h2 rv', titulo, Math.round(n * fs * 1.08) + 6, fs); },
    // capa: com foto do negócio quando há; sem foto, um medalhão com o ícone do assunto
    capa(o) {
      const box = K.tela('kCapa');
      if (o.foto) K.foto(box, o.foto, video ? 540 : 430);
      else if (o.icone) { const m = el('div', 'k-medalha', null, box); m.innerHTML = ic(o.icone); }
      if (o.olho) txt(box, 'k-olho', o.olho);
      const fs = o.foto ? 92 : 118, n = linhas(o.titulo, o.foto ? 17 : 13, o.foto ? 3 : 4);
      txt(box, 'tit k-h1 rv', o.titulo, Math.round(n * fs * 1.05) + 8, fs);
      if (o.sub) txt(box, 'k-sub', o.sub, linhas(o.sub, 36, 3) * 54 + 4);
      if (!video) { const pe = el('div', 'k-pe t', 'arrasta', box.parentNode); pe.insertAdjacentHTML('beforeend', ' ' + ic('seta')); }
      return box;
    },
    // fecho: o produto ou serviço que o post vende, com foto e preço quando há (todo post termina vendendo)
    fecho(o) {
      const box = K.tela('kFecho');
      let alvo = box;
      if (o.foto) { const f = K.foto(box, o.foto, video ? 560 : 440); if (o.preco != null) el('div', 'k-preco', typeof o.preco === 'number' ? $m.brl(o.preco) : o.preco, f); }
      else { alvo = el('div', 'cartao k-cartaz', null, box); if (o.icone) { const m = el('div', 'k-medalha', null, alvo); m.style.cssText = 'width:130px;height:130px;font-size:70px'; m.innerHTML = ic(o.icone); } }
      if (o.olho) txt(alvo, 'k-mao', o.olho, 72);
      txt(alvo, 'tit k-h2', o.nome, linhas(o.nome, 20, 2) * 84 + 6, 78);
      if (o.detalhe) txt(alvo, 'k-sub', o.detalhe, linhas(o.detalhe, o.foto ? 36 : 32, 3) * 54 + 4);
      if (!o.foto && o.preco != null) { const w = el('div', '', null, alvo); el('div', 'k-preco', typeof o.preco === 'number' ? $m.brl(o.preco) : o.preco, w); }
      return box;
    },
    nota() { if (!F.nota || typeof F.nota !== 'string') return; if (video) el('div', 'nota', F.nota, palco).id = 'nota'; else K.telas.forEach(t => el('div', 'nota-slide', F.nota, t.fora)); },
    // marca de teste com preço na tela precisa dizer que é exemplo (mesma regra dos moldes do-rascunho e anatomia)
    exemplo(temPreco) { if (temPreco && Mc._teste && !/exemplo/i.test(F.nota || '')) $m.erro('marca de teste: valor na tela precisa de "nota": "valores de exemplo"'); },
    semPromessa(extra) { const t = todos(F).concat(extra || []).find(s => PROMESSA.test(s)); if (t) $m.erro('profissão regulada: sem promessa de resultado, superlativo ou antes e depois ("' + t.slice(0, 50) + '")'); },
    // durações: cada cena dura pelo menos o tempo de ler o que apareceu nela (0,8 s + 0,25 s por palavra nova) e um respiro
    duracoes(base) {
      K.nota();
      if (!video) return {};
      let d = K.telas.map((_, i) => (base && base[i]) || 2.6);
      for (let it = 0; it < 5; it++) {
        const S = [0]; d.forEach(x => S.push(+(S[S.length - 1] + x).toFixed(3))); S.push(S[S.length - 1] + 3);
        $m.S = S; $m.N = S.length - 1;
        const antes = new Set(); let mudou = false;
        d = d.map((x, i) => { $m.def.quadro(Math.max(S[i], S[i + 1] - 0.08), F, $m);
          const agora = new Set($m.textosVisiveis()); let n = 0; agora.forEach(s => { if (!antes.has(s)) n += s.split(' ').filter(w => /[\p{L}\d]/u.test(w)).length; }); agora.forEach(s => antes.add(s));
          const min = +(1.0 + 0.25 * n).toFixed(2); if (x < min - 0.01) { mudou = true; return min; } return x; });
        if (!mudou) break;
      }
      return { duracoes: d };
    },
    i(id) { return K.telas.findIndex(t => t.id === id); },
    ini(id) { return $m.ini(K.i(id)); },
    // quadro padrão: troca de cena do estilo, título palavra por palavra, foto crescendo com zoom lento, o resto
    // entra em cascata. Peça com data-k="livre" fica por conta do molde.
    q(t) {
      K.telas.forEach((tl, i) => {
        $m.cena(tl.fora, t, i, i, { push: 0.015 }); /* zoom leve: a caixa vai até x=910 e os botões do Reel começam em 920 */ const a = $m.ini(i), b = $m.fim(i); let j = 0;
        for (const e of tl.box.children) {
          if (e.dataset.k === 'livre') continue;
          const t0 = a + 0.12 + j * 0.11; j++;
          if (e.classList.contains('rv')) $m.revela(e, t, t0, 0.06);
          else if (e.classList.contains('k-foto')) { const q = $m.eb($m.p(t, a + 0.05, 0.6)); e.style.opacity = Math.min(1, q * 3); e.style.transform = `scale(${0.9 + 0.1 * q})`; const im = e.querySelector('img'); if (im) im.style.scale = String(1.03 + 0.08 * $m.p(t, a, b - a + 0.5)); }
          else if (e.classList.contains('k-medalha')) { const q = $m.el($m.p(t, a + 0.1, 0.9)); e.style.opacity = Math.min(1, q * 3); e.style.transform = `scale(${q})`; }
          else $m.entra(e, t, t0, 0.5, 40);
        }
        const pr = tl.box.querySelector('.k-preco'); if (pr) { const q = $m.eb($m.p(t, a + 0.7, 0.4)); pr.style.opacity = Math.min(1, q * 3); pr.style.transform = `rotate(-3deg) scale(${0.6 + 0.4 * q})`; }
      });
      const n = $m.$('#nota'); if (n) n.style.opacity = t < $m.ini(K.telas.length) ? 1 : 0;
    },
    // peças de uma lista entrando uma a uma a partir de t0 (estouro leve); devolve quando a última termina
    cascata(els, t, t0, passo = 0.14, dy = 46) { els.forEach((e, k) => { const q = $m.eb($m.p(t, t0 + k * passo, 0.5)); e.style.opacity = Math.min(1, q * 2.5); e.style.transform = `translateY(${(1 - q) * dy}px) scale(${0.94 + 0.06 * q})`; }); return t0 + els.length * passo + 0.5; },
  };
  return K;
}
// registra um molde feito com os blocos: `monta` desenha as telas (vale para vídeo e carrossel), `quadro` anima só a
// peça própria do molde (o resto o bloco anima), `base` dá a duração mínima de cada tela
function molde(def) {
  let K = null;
  M.molde({ id: def.id, formatos: def.formatos,
    montar(F, Mc, $m) { K = inicio($m); def.monta(F, Mc, $m, K); if ($m.erros.length) return {}; return K.duracoes(def.base ? def.base(F, K) : null); },
    quadro(t, F, $m) { if (!K) return; K.q(t); if (def.quadro) def.quadro(t, F, $m, K); },
    slides(F, Mc, $m) { K = inicio($m); def.monta(F, Mc, $m, K); K.nota(); },
  });
}
window.Bl = { molde, inicio, el, txt, linhas, ic, ICONES, data, ddmm, dias, todos, SEM, MES, PROMESSA };
})();
