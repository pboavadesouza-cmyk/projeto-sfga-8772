(function () {
  const $ = s => document.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const O = window.ORC;
  const st = { cab: Object.assign({}, O.cab), itens: O.itens.map(i => Object.assign({}, i)) };
  const empresasPorId = Object.fromEntries(O.empresas.map(e => [e.id, e]));
  let sujo = false, salvando = null, timer = null;

  const elItens = $('#itens');
  const elSalvo = $('#salvo');

  function centavos(txt) { const n = lerNumero(txt); return isNaN(n) ? 0 : Math.round(n * 100); }
  function qtdNum(txt) { const n = lerNumero(txt); return isNaN(n) ? 0 : n; }
  function totalItem(i) {
    const desc = lerNumero(i.desconto) || 0;
    return Math.round(qtdNum(i.qtd) * centavos(i.preco) * (100 - desc) / 100);
  }
  function limiteVendedor() {
    const op = $('#vendedor').selectedOptions[0];
    return op && op.dataset.limite ? Number(op.dataset.limite) / 100 : 0;
  }
  function dispDe(i) { return (i.empresas || []).find(e => e.id === i.empresa_id); }

  function estado(txt, cls) {
    elSalvo.className = 'salvo ' + (cls || '');
    elSalvo.lastElementChild.textContent = txt;
  }

  function marcarSujo() {
    sujo = true;
    estado('Salvando…', 'pendente');
    clearTimeout(timer);
    timer = setTimeout(salvar, 700);
  }

  async function salvar() {
    clearTimeout(timer);
    if (salvando) { await salvando.catch(() => {}); }
    if (!sujo) return true;
    sujo = false;
    const corpo = {
      cliente_id: st.cab.cliente_id || null,
      vendedor_id: Number($('#vendedor').value) || null,
      condicao: $('#condicao').value,
      validade: $('#validade').value,
      obs: $('#obs').value,
      itens: st.itens.map(i => ({ produto_id: i.produto_id, empresa_id: i.empresa_id, qtd: i.qtd, preco: i.preco, desconto: i.desconto }))
    };
    salvando = api('/api/orcamentos/' + O.id, { method: 'POST', body: corpo });
    try {
      const r = await salvando;
      estado('Salvo às ' + r.salvo_em);
      return true;
    } catch (err) {
      sujo = true;
      estado('Não salvo', 'erro');
      toast(err.message, 'erro');
      return false;
    } finally { salvando = null; }
  }
  window.addEventListener('beforeunload', e => { if (sujo) { e.preventDefault(); e.returnValue = ''; } });

  function linhaHTML(i, idx) {
    const d = dispDe(i);
    const opcoes = (i.empresas || []).map(e => `<option value="${e.id}" ${e.id === i.empresa_id ? 'selected' : ''}>${escapar(e.sigla)} · ${fmtQtd(e.estoque / 1000)}</option>`).join('');
    return `<tr data-idx="${idx}">
      <td><div class="item-prod">${i.foto ? `<img class="mini sm" src="${escapar(i.foto)}" alt="">` : ''}<div style="min-width:0"><span class="tit">${escapar(i.descricao)}</span><div class="item-meta"><span class="sutil">${escapar(i.codigo)} · ${escapar(i.unidade)}</span>${(i.empresas || []).length > 1 ? `<select class="sel-emp" data-campo="empresa_id" title="Trocar a empresa que vai faturar este item">${opcoes}</select>` : ''}</div><div class="avisos"></div></div></div></td>
      <td class="q direita"><input class="inp num" data-campo="qtd" inputmode="decimal" value="${escapar(i.qtd)}"></td>
      <td class="p direita"><input class="inp num" data-campo="preco" inputmode="decimal" value="${escapar(i.preco)}"></td>
      <td class="d direita"><input class="inp num" data-campo="desconto" inputmode="decimal" value="${escapar(i.desconto)}" placeholder="0"></td>
      <td class="direita num nowrap"><b class="tot"></b></td>
      <td class="direita"><button class="btn fantasma sm" type="button" data-remover title="Remover item"><svg class="ic sm"><use href="#i-trash"/></svg></button></td>
    </tr>`;
  }

  function render() {
    if (!st.itens.length) {
      elItens.innerHTML = `<div class="vazio"><div class="ic-vazio"><svg class="ic lg"><use href="#i-box"/></svg></div><h3>Nenhum item ainda</h3><p>Busque acima. Aparecem os produtos de todas as empresas, com o estoque de cada uma.</p></div>`;
      atualizarTotais();
      return;
    }
    const grupos = O.empresas.map(e => ({ e, idx: st.itens.map((i, k) => i.empresa_id === e.id ? k : -1).filter(k => k >= 0) })).filter(g => g.idx.length);
    elItens.innerHTML = grupos.map(g => `
      <div class="grupo-emp" style="--c:${g.e.cor}" data-emp="${g.e.id}">
        <div class="grupo-emp-cab"><span class="nm"><span class="chip" style="--c:${g.e.cor}">${escapar(g.e.sigla)}</span> ${escapar(g.e.nome)}</span><b class="num sub"></b></div>
        <div class="tabela-env"><table class="tab itens">
          <colgroup><col><col style="width:84px"><col style="width:104px"><col style="width:70px"><col style="width:118px"><col style="width:40px"></colgroup>
          <thead><tr><th>Produto</th><th class="direita">Qtd</th><th class="direita">Unitário</th><th class="direita">Desc. %</th><th class="direita">Total</th><th></th></tr></thead>
          <tbody>${g.idx.map(k => linhaHTML(st.itens[k], k)).join('')}</tbody>
        </table></div>
      </div>`).join('');
    atualizarTotais();
  }

  function atualizarTotais() {
    const limite = limiteVendedor();
    let geral = 0;
    const porEmp = {};
    st.itens.forEach((i, idx) => {
      const t = totalItem(i);
      geral += t;
      porEmp[i.empresa_id] = (porEmp[i.empresa_id] || 0) + t;
      const tr = elItens.querySelector(`tr[data-idx="${idx}"]`);
      if (!tr) return;
      tr.querySelector('.tot').textContent = moeda(t);
      const avisos = [];
      const d = dispDe(i);
      if (d && qtdNum(i.qtd) * 1000 > d.estoque) avisos.push(`Estoque ${escapar(d.sigla)}: ${fmtQtd(d.estoque / 1000)}`);
      if (qtdNum(i.qtd) <= 0) avisos.push('Quantidade inválida');
      const desc = lerNumero(i.desconto) || 0;
      let efetivo = desc;
      if (d && d.preco > 0 && centavos(i.preco) < d.preco) efetivo = 100 - (100 - desc) * centavos(i.preco) / d.preco;
      if (!O.liberaDesconto && efetivo > limite + 0.0001) avisos.push(`Desconto ${fmtNum(efetivo, 1)}% acima do limite (${fmtNum(limite, 1)}%)`);
      tr.querySelector('.avisos').innerHTML = avisos.map(a => `<div class="alerta-estoque"><svg class="ic sm"><use href="#i-alert"/></svg>${a}</div>`).join('');
    });
    $$('.grupo-emp', elItens).forEach(g => { g.querySelector('.sub').textContent = moeda(porEmp[g.dataset.emp] || 0); });
    $('#total-geral').textContent = moeda(geral);
    const emps = O.empresas.filter(e => porEmp[e.id] !== undefined);
    $('#resumo-emp').innerHTML = emps.length ? emps.map(e => `<div class="resumo-linha"><span class="chip" style="--c:${e.cor}">${escapar(e.sigla)}</span><b class="num">${moeda(porEmp[e.id])}</b></div>`).join('') : '<p class="sutil">Adicione produtos para ver o total por empresa.</p>';
    $('#aviso-separacao').innerHTML = emps.length > 1
      ? `<div class="aviso-box"><svg class="ic sm"><use href="#i-layers"/></svg><div>Ao faturar, este orçamento vira <b>${emps.length} vendas</b>, uma por CNPJ. Cada empresa baixa só o próprio estoque.</div></div>` : '';
    $('#limite-info').textContent = $('#vendedor').value ? `Desconto máximo: ${fmtNum(limite, 1)}%` : '';
  }

  elItens.addEventListener('input', e => {
    const campo = e.target.dataset.campo;
    if (!campo || campo === 'empresa_id') return;
    const idx = Number(e.target.closest('tr').dataset.idx);
    st.itens[idx][campo] = e.target.value;
    atualizarTotais();
    marcarSujo();
  });
  elItens.addEventListener('change', e => {
    if (e.target.dataset.campo !== 'empresa_id') return;
    const idx = Number(e.target.closest('tr').dataset.idx);
    const it = st.itens[idx];
    const nova = Number(e.target.value);
    const dup = st.itens.findIndex((o, k) => k !== idx && o.produto_id === it.produto_id && o.empresa_id === nova);
    if (dup >= 0) {
      st.itens[dup].qtd = String(qtdNum(st.itens[dup].qtd) + qtdNum(it.qtd)).replace('.', ',');
      st.itens.splice(idx, 1);
      toast('O produto já estava nesta empresa. As quantidades foram somadas.');
    } else {
      it.empresa_id = nova;
      const d = dispDe(it);
      if (d) it.preco = fmtNum(d.preco / 100);
    }
    render();
    marcarSujo();
  });
  elItens.addEventListener('click', e => {
    const b = e.target.closest('[data-remover]');
    if (!b) return;
    st.itens.splice(Number(b.closest('tr').dataset.idx), 1);
    render();
    marcarSujo();
  });
  elItens.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.matches('input')) { e.preventDefault(); $('#prod-busca').focus(); }
  });
  elItens.addEventListener('focusin', e => { if (e.target.matches('input.num')) e.target.select(); });

  function adicionar(p, empresaId) {
    const emp = p.empresas.find(e => e.id === empresaId) || p.empresas[0];
    const existe = st.itens.findIndex(i => i.produto_id === p.id && i.empresa_id === emp.id);
    if (existe >= 0) {
      st.itens[existe].qtd = String(qtdNum(st.itens[existe].qtd) + 1).replace('.', ',');
      toast(`${p.descricao}: quantidade aumentada.`);
    } else {
      st.itens.push({
        produto_id: p.id, codigo: p.codigo, descricao: p.descricao, unidade: p.unidade, empresa_id: emp.id, foto: p.foto,
        qtd: '1', preco: fmtNum(emp.preco / 100), desconto: '',
        empresas: p.empresas.map(e => ({ id: e.id, sigla: e.sigla, cor: e.cor, preco: e.preco, estoque: e.estoque }))
      });
    }
    render();
    marcarSujo();
    const idx = existe >= 0 ? existe : st.itens.length - 1;
    const inp = elItens.querySelector(`tr[data-idx="${idx}"] input[data-campo=qtd]`);
    if (inp) { inp.focus(); inp.select(); }
  }

  const pb = $('#prod-busca'), ps = $('#prod-sug');
  let resultados = [], selP = 0;
  function melhorEmpresa(p) {
    const comEstoque = p.empresas.filter(e => e.estoque > 0).sort((a, b) => b.estoque - a.estoque);
    return (comEstoque[0] || p.empresas[0]).id;
  }
  function renderSug() {
    if (!resultados.length) { ps.innerHTML = '<div class="op sutil">Nenhum produto encontrado.</div>'; ps.classList.add('aberto'); return; }
    ps.innerHTML = resultados.map((p, k) => `
      <div class="op prod-op ${k === selP ? 'sel' : ''}" data-k="${k}">
        <div class="info">${p.foto ? `<img class="mini sm" src="${escapar(p.foto)}" alt="">` : '<span class="mini sm vazia"><svg class="ic sm"><use href="#i-box"/></svg></span>'}<div><div>${escapar(p.descricao)}</div><div class="s">${escapar(p.codigo)} · ${escapar(p.unidade)}</div></div></div>
        <div class="emps">${p.empresas.map(e => `<button type="button" class="chip emp-btn ${e.estoque <= 0 ? 'zerado' : ''}" style="--c:${e.cor}" data-emp="${e.id}" title="Adicionar pela ${escapar(e.sigla)}">${escapar(e.sigla)} <span class="qt">${escapar(fmtQtd(e.estoque / 1000))} · ${moeda(e.preco)}</span></button>`).join('')}</div>
      </div>`).join('') + '<div class="op sutil" style="cursor:default;font-size:12px">Clique na empresa para escolher de onde sai o item. <kbd>Enter</kbd> usa a empresa com mais estoque.</div>';
    ps.classList.add('aberto');
  }
  pb.addEventListener('input', debounce(async () => {
    const t = pb.value.trim();
    if (t.length < 2) { ps.classList.remove('aberto'); return; }
    try {
      resultados = (await api('/api/produtos?q=' + encodeURIComponent(t))).itens;
      selP = 0;
      renderSug();
    } catch (err) { toast(err.message, 'erro'); }
  }, 160));
  pb.addEventListener('keydown', e => {
    if (!ps.classList.contains('aberto') || !resultados.length) return;
    if (e.key === 'ArrowDown') { selP = Math.min(selP + 1, resultados.length - 1); renderSug(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { selP = Math.max(selP - 1, 0); renderSug(); e.preventDefault(); }
    else if (e.key === 'Enter') { e.preventDefault(); const p = resultados[selP]; fecharSug(); adicionar(p, melhorEmpresa(p)); }
    else if (e.key === 'Escape') fecharSug();
  });
  ps.addEventListener('mousedown', e => {
    e.preventDefault();
    const op = e.target.closest('.prod-op');
    if (!op) return;
    const p = resultados[Number(op.dataset.k)];
    const b = e.target.closest('[data-emp]');
    fecharSug();
    adicionar(p, b ? Number(b.dataset.emp) : melhorEmpresa(p));
  });
  function fecharSug() { ps.classList.remove('aberto'); pb.value = ''; resultados = []; }
  pb.addEventListener('blur', () => setTimeout(() => ps.classList.remove('aberto'), 120));

  const cb = $('#cliente-busca'), cs = $('#cliente-sug');
  let clientes = [], selC = 0;
  function renderCli() {
    cs.innerHTML = clientes.length ? clientes.map((c, k) => `<div class="op ${k === selC ? 'sel' : ''}" data-k="${k}"><div>${escapar(c.nome)}</div><div class="s">${escapar([c.fantasia, c.doc, c.cidade].filter(Boolean).join(' · '))}</div></div>`).join('')
      : '<div class="op sutil">Nenhum cliente encontrado. <a href="/cadastros/clientes/novo" target="_blank">Cadastrar novo</a></div>';
    cs.classList.add('aberto');
  }
  function escolherCliente(c) {
    st.cab.cliente_id = c.id;
    cb.value = c.nome;
    $('#cliente-info').textContent = [c.doc, c.cidade].filter(Boolean).join(' · ') || 'Cliente selecionado';
    const sel = $('#vendedor');
    if (c.vendedor_id) {
      if (![...sel.options].some(op => Number(op.value) === c.vendedor_id)) sel.add(new Option(c.responsavel || 'Responsável', c.vendedor_id));
      sel.value = String(c.vendedor_id);
      sel.disabled = true;
      $('#carteira-info').textContent = `Cliente da carteira de ${c.responsavel}: a venda fica com ele.`;
    } else {
      sel.disabled = false;
      $('#carteira-info').textContent = '';
    }
    const ficha = $('#cliente-ficha');
    if (ficha) { ficha.href = '/crm/clientes/' + c.id; ficha.style.display = ''; }
    atualizarTotais();
    cs.classList.remove('aberto');
    marcarSujo();
  }
  cb.addEventListener('input', debounce(async () => {
    const t = cb.value.trim();
    if (!t) { if (st.cab.cliente_id) { st.cab.cliente_id = null; $('#cliente-info').textContent = 'Nenhum cliente selecionado.'; marcarSujo(); } cs.classList.remove('aberto'); return; }
    if (t.length < 2) return;
    try { clientes = (await api('/api/clientes?q=' + encodeURIComponent(t))).itens; selC = 0; renderCli(); } catch (err) { toast(err.message, 'erro'); }
  }, 180));
  cb.addEventListener('keydown', e => {
    if (!cs.classList.contains('aberto') || !clientes.length) return;
    if (e.key === 'ArrowDown') { selC = Math.min(selC + 1, clientes.length - 1); renderCli(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { selC = Math.max(selC - 1, 0); renderCli(); e.preventDefault(); }
    else if (e.key === 'Enter') { e.preventDefault(); escolherCliente(clientes[selC]); }
  });
  cs.addEventListener('mousedown', e => { const op = e.target.closest('.op[data-k]'); if (op) { e.preventDefault(); escolherCliente(clientes[Number(op.dataset.k)]); } });
  cb.addEventListener('blur', () => setTimeout(() => cs.classList.remove('aberto'), 150));
  cb.addEventListener('focus', () => cb.select());

  ['#vendedor', '#condicao', '#validade'].forEach(s => $(s).addEventListener('change', () => { atualizarTotais(); marcarSujo(); }));
  $('#obs').addEventListener('input', marcarSujo);

  document.addEventListener('submit', async e => {
    const f = e.target;
    if (!f.hasAttribute('data-salvar-antes') || e.defaultPrevented) return;
    if (!sujo && !salvando) return;
    e.preventDefault();
    if (await salvar()) f.submit();
    else $$('button', f).forEach(b => b.disabled = false);
  });
  document.addEventListener('click', async e => {
    const a = e.target.closest('a[data-salvar-antes]');
    if (!a) return;
    if (window.pywebview && window.pywebview.api) {
      e.preventDefault();
      if ((sujo || salvando) && !(await salvar())) return;
      window.abrirLink(a.href);
      return;
    }
    if (!sujo && !salvando) return;
    e.preventDefault();
    const janela = window.open('', '_blank');
    if (await salvar()) { if (janela) janela.location = a.href; else location.href = a.href; }
    else if (janela) janela.close();
  });

  render();
  estado('Salvo');
  if (!st.itens.length && !st.cab.cliente_id) cb.focus();
})();
