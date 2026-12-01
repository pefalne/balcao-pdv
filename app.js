// Tela do Balcão: fala com a API em /api. Valores sempre em centavos.
const $ = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const moeda = (c) => fmt.format(c / 100);
const PIN_CHAVE = 'balcao:pin';

function lerPin() { try { return localStorage.getItem(PIN_CHAVE) || ''; } catch { return ''; } }
function gravarPin(p) { try { localStorage.setItem(PIN_CHAVE, p); } catch { /* sem armazenamento: pede de novo */ } }

async function api(caminho, opcoes = {}) {
  const r = await fetch('/api' + caminho, {
    ...opcoes,
    headers: { 'Content-Type': 'application/json', ...(lerPin() ? { 'X-PIN': lerPin() } : {}), ...(opcoes.headers || {}) },
  });
  if (r.status === 401) {
    const p = prompt('PIN do caixa:');
    if (p) { gravarPin(p); return api(caminho, opcoes); }
  }
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = dados.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => x.msg).join('; ') : d || `Erro ${r.status}`);
  }
  return dados;
}

/** '12,50' | '1.234,56' | '12.5' -> centavos; '' -> 0 */
function paraCentavos(t) {
  let s = String(t || '').trim().replace(/R\$\s*/i, '').replace(/\s/g, '');
  if (!s) return 0;
  if (s.includes(',')) {
    if (!/^\d{1,3}(\.\d{3})*,\d{1,2}$|^\d+,\d{1,2}$/.test(s)) throw new Error(`Valor inválido: ${t}`);
    s = s.replace(/\./g, '').replace(',', '.');
  } else if (!/^\d+(\.\d{1,2})?$/.test(s)) throw new Error(`Valor inválido: ${t}`);
  const [i, d = ''] = s.split('.');
  return Number(i) * 100 + Number((d + '00').slice(0, 2));
}

// ---------- Abas ----------
const ABAS = ['vender', 'produtos', 'caixa'];
function abrirAba(nome) {
  for (const a of ABAS) {
    $(`aba-${a}`).setAttribute('aria-selected', String(a === nome));
    $(`painel-${a}`).hidden = a !== nome;
  }
  if (nome === 'produtos') carregarProdutos();
  if (nome === 'caixa') carregarCaixa();
  if (nome === 'vender') $('codigo').focus();
}
for (const a of ABAS) $(`aba-${a}`).addEventListener('click', () => abrirAba(a));

// ---------- Venda ----------
let carrinho = []; // { produto, qtd }

function aviso(texto, tipo = 'ok') {
  const m = $('msg'); m.textContent = texto; m.className = `msg ${tipo}`;
}

function desconto(subtotal) {
  const t = $('desconto').value.trim();
  if (!t) return { desconto: 0, desconto_pct: 0, valor: 0 };
  if (t.endsWith('%')) {
    const pct = Number(t.slice(0, -1).replace(',', '.'));
    if (!(pct >= 0 && pct <= 100)) throw new Error('Desconto em % vai de 0 a 100.');
    return { desconto: 0, desconto_pct: pct, valor: Math.round((subtotal * pct) / 100) };
  }
  const v = paraCentavos(t);
  return { desconto: v, desconto_pct: 0, valor: v };
}

function formaPagamento() { return document.querySelector('input[name=pag]:checked').value; }

function renderCupom() {
  $('itens').replaceChildren(...carrinho.map((it, idx) => {
    const li = document.createElement('li');
    const nome = Object.assign(document.createElement('span'), { textContent: it.produto.nome });
    const det = Object.assign(document.createElement('span'), { className: 'det' });
    const menos = Object.assign(document.createElement('button'), { type: 'button', textContent: '−' });
    menos.setAttribute('aria-label', `Tirar um ${it.produto.nome}`);
    menos.onclick = () => { it.qtd -= 1; if (it.qtd <= 0) carrinho.splice(idx, 1); renderCupom(); };
    const mais = Object.assign(document.createElement('button'), { type: 'button', textContent: '+' });
    mais.setAttribute('aria-label', `Mais um ${it.produto.nome}`);
    mais.onclick = () => { if (it.qtd < it.produto.estoque) { it.qtd += 1; renderCupom(); } else aviso(`Só há ${it.produto.estoque} de ${it.produto.nome} no estoque.`, 'erro'); };
    det.append(menos, `${it.qtd} × ${moeda(it.produto.preco)}`, mais);
    const val = Object.assign(document.createElement('span'), { className: 'val', textContent: moeda(it.qtd * it.produto.preco) });
    li.append(nome, det, val);
    return li;
  }));
  $('cupom-vazio').hidden = carrinho.length > 0;
  const subtotal = carrinho.reduce((t, it) => t + it.qtd * it.produto.preco, 0);
  $('subtotal').textContent = moeda(subtotal);
  let total = subtotal;
  try { total = Math.max(0, subtotal - desconto(subtotal).valor); $('desconto').setCustomValidity(''); }
  catch (e) { $('desconto').setCustomValidity(e.message); }
  $('total').textContent = moeda(total);
  const dinheiro = formaPagamento() === 'dinheiro';
  $('caixa-recebido').hidden = !dinheiro;
  const tp = $('troco-previa');
  tp.className = 'troco-previa';
  tp.textContent = '';
  if (dinheiro && $('recebido').value.trim() && carrinho.length) {
    try {
      const rec = paraCentavos($('recebido').value);
      if (rec >= total) tp.textContent = `Troco: ${moeda(rec - total)}`;
      else { tp.textContent = `Faltam ${moeda(total - rec)}`; tp.classList.add('falta'); }
    } catch (e) { tp.textContent = e.message; tp.classList.add('falta'); }
  }
  $('b-cobrar').disabled = carrinho.length === 0;
  $('b-cobrar').textContent = carrinho.length ? `Cobrar ${moeda(total)}` : 'Cobrar';
}

function adicionar(produto, qtd) {
  const ja = carrinho.find((it) => it.produto.id === produto.id);
  const nova = (ja ? ja.qtd : 0) + qtd;
  if (nova > produto.estoque) { aviso(`Só há ${produto.estoque} de ${produto.nome} no estoque.`, 'erro'); return; }
  if (ja) ja.qtd = nova; else carrinho.push({ produto, qtd });
  aviso(`${qtd} × ${produto.nome} adicionado.`);
  renderCupom();
}

let buscaTimer;
$('codigo').addEventListener('input', () => {
  clearTimeout(buscaTimer);
  const q = $('codigo').value.trim();
  if (q.length < 2 || /^\d{8,}$/.test(q)) { $('resultados').replaceChildren(); return; }
  buscaTimer = setTimeout(async () => {
    try { mostrarResultados(await api(`/produtos?q=${encodeURIComponent(q)}`)); } catch (e) { aviso(e.message, 'erro'); }
  }, 200);
});

function mostrarResultados(lista) {
  $('resultados').replaceChildren(...lista.slice(0, 12).map((p) => {
    const li = document.createElement('li');
    const b = document.createElement('button');
    b.type = 'button';
    b.innerHTML = '<b></b><span class="preco"></span><small></small>';
    b.querySelector('b').textContent = p.nome;
    b.querySelector('.preco').textContent = moeda(p.preco);
    const s = b.querySelector('small');
    s.textContent = `${p.estoque} em estoque · ${p.codigo}`;
    if (p.estoque <= 5) s.classList.add('pouco');
    b.onclick = () => { adicionar(p, Number($('qtd').value) || 1); limparEntrada(); };
    li.append(b);
    return li;
  }));
}

function limparEntrada() { $('codigo').value = ''; $('qtd').value = 1; $('resultados').replaceChildren(); $('codigo').focus(); }

$('f-codigo').addEventListener('submit', async (e) => {
  e.preventDefault();
  const q = $('codigo').value.trim();
  if (!q) return;
  const qtd = Number($('qtd').value) || 1;
  try {
    let p;
    if (/^\d{3,}$/.test(q)) {
      p = await api(`/produtos/codigo/${encodeURIComponent(q)}`).catch(() => null);
    }
    if (!p) {
      const lista = await api(`/produtos?q=${encodeURIComponent(q)}`);
      if (lista.length === 1) p = lista[0];
      else if (lista.length > 1) { mostrarResultados(lista); aviso('Escolha o produto na lista.', 'ok'); return; }
    }
    if (!p) { aviso(`Nenhum produto com "${q}". Cadastre em Produtos.`, 'erro'); return; }
    adicionar(p, qtd);
    limparEntrada();
  } catch (err) { aviso(err.message, 'erro'); }
});

for (const id of ['desconto', 'recebido']) $(id).addEventListener('input', renderCupom);
document.querySelectorAll('input[name=pag]').forEach((r) => r.addEventListener('change', renderCupom));

function limparVenda() { carrinho = []; $('desconto').value = ''; $('recebido').value = ''; aviso(''); renderCupom(); limparEntrada(); }
$('b-limpar').addEventListener('click', () => { if (!carrinho.length || confirm('Limpar a venda atual?')) limparVenda(); });

$('b-cobrar').addEventListener('click', async () => {
  try {
    const subtotal = carrinho.reduce((t, it) => t + it.qtd * it.produto.preco, 0);
    const d = desconto(subtotal);
    const pagamento = formaPagamento();
    const corpo = { itens: carrinho.map((it) => ({ produto_id: it.produto.id, qtd: it.qtd })), desconto: d.desconto, desconto_pct: d.desconto_pct, pagamento };
    if (pagamento === 'dinheiro' && $('recebido').value.trim()) corpo.recebido = paraCentavos($('recebido').value);
    $('b-cobrar').disabled = true;
    const v = await api('/vendas', { method: 'POST', body: JSON.stringify(corpo) });
    mostrarVenda(v);
  } catch (e) { aviso(e.message, 'erro'); renderCupom(); }
});

function mostrarVenda(v) {
  const box = $('venda-detalhe');
  box.replaceChildren();
  const p = (t, cls) => { const e = document.createElement('p'); e.textContent = t; if (cls) e.className = cls; box.append(e); };
  p(`Venda nº ${v.id} · ${moeda(v.total)} no ${{ dinheiro: 'dinheiro', pix: 'Pix', debito: 'débito', credito: 'crédito' }[v.pagamento]}`);
  if (v.desconto) p(`Desconto: ${moeda(v.desconto)}`);
  if (v.pagamento === 'dinheiro') {
    p('Troco');
    p(moeda(v.troco), 'troco-grande');
    if (v.troco_cedulas.length) p('Sugestão: ' + v.troco_cedulas.map(([valor, q]) => `${q} × ${moeda(valor)}`).join(', '));
  }
  if (v.pix) {
    p(v.pix_demo ? 'Pix copia e cola (DEMONSTRAÇÃO: configure PIX_CHAVE para receber de verdade):' : 'Pix copia e cola:');
    const code = document.createElement('p'); code.className = 'pix'; code.textContent = v.pix; box.append(code);
    const copiar = document.createElement('button');
    copiar.type = 'button'; copiar.className = 'secundario'; copiar.textContent = 'Copiar código Pix';
    copiar.onclick = () => navigator.clipboard?.writeText(v.pix).then(() => { copiar.textContent = 'Copiado'; });
    box.append(copiar);
  }
  $('d-venda').showModal();
}
$('b-nova').addEventListener('click', () => { $('d-venda').close(); limparVenda(); });
$('d-venda').addEventListener('close', () => { if (carrinho.length) limparVenda(); });

// Atalhos de teclado do caixa
document.addEventListener('keydown', (e) => {
  if ($('painel-vender').hidden || $('d-venda').open) return;
  if (e.key === 'F2') { e.preventDefault(); $('codigo').focus(); }
  if (e.key === 'F4') { e.preventDefault(); if (!$('b-cobrar').disabled) $('b-cobrar').click(); }
  if (e.key === 'Escape' && document.activeElement === $('codigo')) { e.preventDefault(); $('b-limpar').click(); }
});

// ---------- Produtos ----------
async function carregarProdutos() {
  try {
    const lista = await api(`/produtos?q=${encodeURIComponent($('busca-produtos').value.trim())}`);
    $('lista-produtos').replaceChildren(...lista.map((p) => {
      const tr = document.createElement('tr');
      for (const [txt, cls] of [[p.codigo, ''], [p.nome, ''], [moeda(p.preco), 'n'], [String(p.estoque), 'n']]) {
        const td = document.createElement('td'); td.textContent = txt; if (cls) td.className = cls; tr.append(td);
      }
      const td = document.createElement('td');
      const ed = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Editar' });
      ed.setAttribute('aria-label', `Editar ${p.nome}`);
      ed.onclick = () => editar(p);
      const ap = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Remover' });
      ap.setAttribute('aria-label', `Remover ${p.nome}`);
      ap.onclick = async () => { if (confirm(`Remover "${p.nome}" da lista? As vendas antigas continuam no caixa.`)) { await api(`/produtos/${p.id}`, { method: 'DELETE' }); carregarProdutos(); } };
      td.append(ed, ' ', ap); tr.append(td);
      return tr;
    }));
  } catch (e) { alert(e.message); }
}
let buscaProd;
$('busca-produtos').addEventListener('input', () => { clearTimeout(buscaProd); buscaProd = setTimeout(carregarProdutos, 200); });

function editar(p) {
  const f = $('f-produto');
  f.id.value = p.id; f.codigo.value = p.codigo; f.nome.value = p.nome;
  f.preco.value = (p.preco / 100).toFixed(2).replace('.', ','); f.estoque.value = p.estoque;
  $('t-form-produto').textContent = `Editar ${p.nome}`;
  f.nome.focus();
}
$('f-produto').addEventListener('reset', () => { $('t-form-produto').textContent = 'Novo produto'; $('f-produto').querySelector('.msg').textContent = ''; });
$('f-produto').addEventListener('submit', async (e) => {
  e.preventDefault();
  const f = e.target; const msg = f.querySelector('.msg');
  try {
    const corpo = { codigo: f.codigo.value.trim(), nome: f.nome.value.trim(), preco: paraCentavos(f.preco.value), estoque: Number(f.estoque.value) || 0 };
    if (!corpo.preco) throw new Error('Informe o preço.');
    if (f.id.value) await api(`/produtos/${f.id.value}`, { method: 'PUT', body: JSON.stringify(corpo) });
    else await api('/produtos', { method: 'POST', body: JSON.stringify(corpo) });
    f.reset(); f.id.value = '';
    carregarProdutos();
  } catch (err) { msg.textContent = err.message; }
});

// ---------- Caixa do dia ----------
const hoje = () => new Date(Date.now() - 3 * 3600 * 1000).toISOString().slice(0, 10); // horário de Brasília
$('dia').value = hoje();
$('dia').addEventListener('change', carregarCaixa);

async function carregarCaixa() {
  try {
    const c = await api(`/caixa?dia=${$('dia').value || hoje()}`);
    const cards = [
      ['Total vendido', moeda(c.total), 'destaque'], ['Vendas', String(c.vendas)], ['Ticket médio', moeda(c.ticket_medio)],
      ['Dinheiro', moeda(c.por_pagamento.dinheiro)], ['Pix', moeda(c.por_pagamento.pix)],
      ['Cartão', moeda(c.por_pagamento.debito + c.por_pagamento.credito)], ['Descontos', moeda(c.descontos)], ['Canceladas', String(c.canceladas)],
    ];
    $('resumo-caixa').replaceChildren(...cards.map(([t, v, cls]) => {
      const d = document.createElement('div'); if (cls) d.className = cls;
      d.append(Object.assign(document.createElement('span'), { textContent: t }), Object.assign(document.createElement('b'), { textContent: v }));
      return d;
    }));
    $('mais-vendidos').replaceChildren(...(c.mais_vendidos.length ? c.mais_vendidos : [null]).map((m) => {
      const li = document.createElement('li');
      li.textContent = m ? `${m.nome} · ${m.qtd} un.` : 'Nenhuma venda neste dia.';
      if (m) li.append(Object.assign(document.createElement('b'), { textContent: moeda(m.total) }));
      return li;
    }));
    $('ultimas').replaceChildren(...c.ultimas.map((v) => {
      const li = document.createElement('li'); if (v.cancelada) li.className = 'cancelada';
      li.append(`Nº ${v.id} · ${v.criada_em.slice(11, 16)} · ${v.pagamento}`);
      const dir = document.createElement('span');
      dir.append(Object.assign(document.createElement('b'), { textContent: moeda(v.total) }));
      if (!v.cancelada) {
        const b = Object.assign(document.createElement('button'), { type: 'button', textContent: 'Cancelar' });
        b.setAttribute('aria-label', `Cancelar venda ${v.id}`);
        b.onclick = async () => { if (confirm(`Cancelar a venda nº ${v.id}? O estoque volta.`)) { await api(`/vendas/${v.id}/cancelar`, { method: 'POST' }); carregarCaixa(); } };
        dir.append(' ', b);
      }
      li.append(dir);
      return li;
    }));
  } catch (e) { alert(e.message); }
}

renderCupom();
api("/produtos").then(mostrarResultados).catch((e) => aviso(e.message, "erro"));
