(function () {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  window.api = async function (url, opcoes = {}) {
    const resp = await fetch(url, {
      method: opcoes.method || 'GET',
      headers: Object.assign({ 'Content-Type': 'application/json', 'X-CSRF': window.CSRF }, opcoes.headers || {}),
      body: opcoes.body ? JSON.stringify(opcoes.body) : undefined,
      credentials: 'same-origin'
    });
    let dados = {};
    try { dados = await resp.json(); } catch (e) {}
    if (resp.status === 401) { location.reload(); }
    if (!resp.ok) throw new Error(dados.erro || 'Não foi possível concluir a operação.');
    return dados;
  };

  window.toast = function (msg, tipo = 'ok') {
    const box = $('#toasts');
    if (!box) return;
    const el = document.createElement('div');
    el.className = 'toast ' + tipo;
    el.innerHTML = '<svg class="ic"><use href="#i-' + (tipo === 'ok' ? 'check' : 'alert') + '"/></svg><div></div><button class="fechar" type="button" aria-label="Fechar">×</button>';
    el.querySelector('div').textContent = msg;
    box.appendChild(el);
    agendarSaida(el, tipo);
  };

  function agendarSaida(el, tipo) {
    const tempo = tipo === 'erro' ? 9000 : 4500;
    setTimeout(() => { el.style.transition = 'opacity .3s, transform .3s'; el.style.opacity = '0'; el.style.transform = 'translateY(6px)'; setTimeout(() => el.remove(), 320); }, tempo);
  }
  $$('#toasts .toast').forEach(el => agendarSaida(el, el.classList.contains('erro') ? 'erro' : 'ok'));
  document.addEventListener('click', e => { const b = e.target.closest('.toast .fechar'); if (b) b.parentElement.remove(); });

  window.escapar = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  window.moeda = c => (Number(c || 0) / 100).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
  window.lerNumero = txt => {
    txt = String(txt ?? '').trim().replace(/R\$|\s/g, '');
    if (!txt) return 0;
    if (txt.includes(',')) txt = txt.replace(/\./g, '').replace(',', '.');
    const n = Number(txt);
    return isFinite(n) ? n : NaN;
  };
  window.fmtNum = (n, casas = 2) => Number(n || 0).toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
  window.fmtQtd = n => Number(n || 0).toLocaleString('pt-BR', { maximumFractionDigits: 3 });
  window.debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  const raiz = document.documentElement;
  function aplicarTema(pref, salvar) {
    const escuro = pref === 'escuro' || (pref === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
    raiz.setAttribute('data-tema', escuro ? 'escuro' : 'claro');
    raiz.setAttribute('data-pref', pref);
    $$('.tema-opcoes button').forEach(b => b.classList.toggle('sel', b.dataset.tema === pref));
    const icone = $('.tema-ic-sol use');
    if (icone) icone.setAttribute('href', escuro ? '#i-moon' : '#i-sun');
    if (salvar) {
      try { localStorage.setItem('tema', pref); } catch (e) {}
      if (window.CSRF && $('.sidebar')) api('/api/tema', { method: 'POST', body: { tema: pref } }).catch(() => {});
    }
  }
  aplicarTema(raiz.getAttribute('data-pref') || 'auto', false);
  const chkEf = $('#efeitos');
  if (chkEf) {
    chkEf.checked = raiz.getAttribute('data-efeitos') !== 'off';
    chkEf.addEventListener('change', () => {
      const v = chkEf.checked ? 'on' : 'off';
      raiz.setAttribute('data-efeitos', v);
      try { localStorage.setItem('efeitos', v); } catch (e) {}
    });
  }
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (raiz.getAttribute('data-pref') === 'auto') aplicarTema('auto', false); });

  document.addEventListener('click', e => {
    const t = e.target.closest('[data-tema]');
    if (t && t.tagName === 'BUTTON') { aplicarTema(t.dataset.tema, true); return; }
    const a = e.target.closest('[data-acao]');
    const menu = $('#menu-usuario');
    if (a && a.dataset.acao === 'tema-rapido') {
      aplicarTema(raiz.getAttribute('data-tema') === 'escuro' ? 'claro' : 'escuro', true);
    } else if (a && a.dataset.acao === 'usuario') {
      menu.classList.toggle('aberto');
      return;
    } else if (e.target.closest('#menu-usuario')) {
      return;
    } else if (a && a.dataset.acao === 'menu') {
      document.body.classList.toggle('menu-aberto');
      return;
    } else if (a && a.dataset.acao === 'paleta') {
      abrirPaleta();
    }
    if (menu && !e.target.closest('.usuario-menu')) menu.classList.remove('aberto');
    if (document.body.classList.contains('menu-aberto') && !e.target.closest('.sidebar')) document.body.classList.remove('menu-aberto');
  });

  document.addEventListener('submit', e => {
    const f = e.target;
    if (f.dataset.confirma && !confirm(f.dataset.confirma)) { e.preventDefault(); return; }
    const b = f.querySelector('button[type=submit]:not([data-sem-trava])');
    if (b) setTimeout(() => { b.disabled = true; }, 0);
  });

  $$('tr[data-href]').forEach(tr => tr.addEventListener('click', e => {
    if (e.target.closest('a,button,input,select,form')) return;
    if (e.ctrlKey || e.metaKey) window.open(tr.dataset.href, '_blank'); else location.href = tr.dataset.href;
  }));

  const paleta = $('#paleta');
  const pq = $('#paleta-q');
  const pres = $('#paleta-res');
  let selIdx = 0;
  function abrirPaleta() {
    if (!paleta) return;
    paleta.classList.add('aberto');
    pq.value = '';
    pres.innerHTML = '<div class="vazio" style="padding:28px"><p class="sutil">Comece a digitar para buscar em todo o sistema.</p></div>';
    setTimeout(() => pq.focus(), 20);
  }
  function fecharPaleta() { paleta && paleta.classList.remove('aberto'); }
  function marcar() { $$('a', pres).forEach((a, i) => a.classList.toggle('sel', i === selIdx)); const s = $('a.sel', pres); s && s.scrollIntoView({ block: 'nearest' }); }
  if (paleta) {
    paleta.addEventListener('click', e => { if (e.target === paleta) fecharPaleta(); });
    pq.addEventListener('input', debounce(async () => {
      const termo = pq.value.trim();
      if (termo.length < 2) { pres.innerHTML = '<div class="vazio" style="padding:28px"><p class="sutil">Digite pelo menos 2 letras.</p></div>'; return; }
      try {
        const r = await api('/api/busca?q=' + encodeURIComponent(termo));
        if (!r.grupos.length) { pres.innerHTML = '<div class="vazio" style="padding:28px"><p>Nada encontrado para <b>' + escapar(termo) + '</b>.</p></div>'; return; }
        pres.innerHTML = r.grupos.map(g => '<div class="gr">' + escapar(g.titulo) + '</div>' + g.itens.map(i =>
          '<a href="' + escapar(i.url) + '"><span class="ic-box"><svg class="ic sm"><use href="#i-' + escapar(i.icone) + '"/></svg></span><span><div>' + escapar(i.titulo) + '</div><div class="s">' + escapar(i.sub) + '</div></span></a>').join('')).join('');
        selIdx = 0; marcar();
      } catch (err) { pres.innerHTML = '<div class="vazio"><p>' + escapar(err.message) + '</p></div>'; }
    }, 180));
    pq.addEventListener('keydown', e => {
      const itens = $$('a', pres);
      if (e.key === 'ArrowDown') { selIdx = Math.min(selIdx + 1, itens.length - 1); marcar(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { selIdx = Math.max(selIdx - 1, 0); marcar(); e.preventDefault(); }
      else if (e.key === 'Enter' && itens[selIdx]) { location.href = itens[selIdx].href; }
    });
  }
  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); abrirPaleta(); }
    if (e.key === 'Escape') { fecharPaleta(); $$('.sobreposicao.aberto').forEach(m => m.classList.remove('aberto')); }
  });

  document.addEventListener('click', e => {
    const ab = e.target.closest('[data-abrir]');
    if (ab) { const m = document.getElementById(ab.dataset.abrir); m && m.classList.add('aberto'); const f = m && m.querySelector('input,select,textarea'); f && setTimeout(() => f.focus(), 30); }
    const fc = e.target.closest('[data-fechar]');
    if (fc) fc.closest('.sobreposicao').classList.remove('aberto');
    if (e.target.classList && e.target.classList.contains('sobreposicao') && e.target.id !== 'paleta') e.target.classList.remove('aberto');
  });

  function mascaraDoc(valor) {
    const d = valor.toUpperCase().replace(/[^0-9A-Z]/g, '').slice(0, 14);
    if (d.length <= 11 && /^\d*$/.test(d)) {
      return d.replace(/(\d{3})(\d)/, '$1.$2').replace(/(\d{3})(\d)/, '$1.$2').replace(/(\d{3})(\d{1,2})$/, '$1-$2');
    }
    return d.replace(/^(\w{2})(\w)/, '$1.$2').replace(/^(\w{2})\.(\w{3})(\w)/, '$1.$2.$3').replace(/\.(\w{3})(\w)/, '.$1/$2').replace(/(\w{4})(\w)/, '$1-$2');
  }
  $$('input[data-mascara=doc]').forEach(inp => inp.addEventListener('input', () => { inp.value = mascaraDoc(inp.value); }));

  async function buscarCnpj(inp, forcar) {
    const doc = inp.value.toUpperCase().replace(/[^0-9A-Z]/g, '');
    const status = inp.closest('.campo').querySelector('.cnpj-status');
    const form = inp.form;
    const mapa = JSON.parse(inp.dataset.cnpj);
    if (doc.length !== 14) { if (forcar) { status.textContent = 'Informe os 14 caracteres do CNPJ.'; status.className = 'ajuda cnpj-status erro'; } return; }
    const auto = form.elements[inp.dataset.auto];
    if (!forcar && auto && auto.value.trim()) return;
    if (inp.dataset.consultado === doc && !forcar) return;
    inp.dataset.consultado = doc;
    status.textContent = 'Consultando a Receita Federal…';
    status.className = 'ajuda cnpj-status';
    try {
      const r = await api('/api/cnpj/' + doc);
      for (const [chave, campo] of Object.entries(mapa)) {
        const el = form.elements[campo];
        if (el && r[chave] !== undefined && r[chave] !== '') el.value = r[chave];
      }
      if (form.elements.tipo) form.elements.tipo.value = 'PJ';
      if (form.elements.pix && !form.elements.pix.value) form.elements.pix.value = r.cnpj;
      if (form.elements.sigla && !form.elements.sigla.value) form.elements.sigla.value = (r.fantasia || r.razao).split(/\s+/)[0].toUpperCase().slice(0, 12);
      const partes = [r.situacao ? 'Situação: ' + r.situacao : ''];
      if (r.ie_consultada) partes.push(r.ie === 'ISENTO' ? 'Inscrição estadual: ISENTO' : 'Inscrição estadual: ' + r.ie);
      else partes.push('Inscrição estadual não consultada agora: preencha ou tente de novo em 1 minuto');
      status.textContent = partes.filter(Boolean).join(' · ');
      status.className = 'ajuda cnpj-status ' + (r.situacao && r.situacao.toLowerCase() !== 'ativa' ? 'erro' : 'ok');
    } catch (err) {
      inp.dataset.consultado = '';
      status.textContent = err.message;
      status.className = 'ajuda cnpj-status erro';
    }
  }
  async function buscarCep(inp) {
    const d = inp.value.replace(/\D/g, '').slice(0, 8);
    inp.value = d.length > 5 ? d.slice(0, 5) + '-' + d.slice(5) : d;
    if (d.length !== 8 || inp.dataset.consultado === d) return;
    inp.dataset.consultado = d;
    const status = inp.closest('.campo').querySelector('.cep-status');
    status.textContent = 'Consultando CEP…';
    status.className = 'ajuda cep-status';
    try {
      const r = await api('/api/cep/' + d);
      for (const [chave, campo] of Object.entries(JSON.parse(inp.dataset.cep))) {
        const el = inp.form.elements[campo];
        if (el && r[chave]) el.value = r[chave];
      }
      status.textContent = r.cidade + '/' + r.uf;
      status.className = 'ajuda cep-status ok';
    } catch (err) {
      inp.dataset.consultado = '';
      status.textContent = err.message;
      status.className = 'ajuda cep-status erro';
    }
  }
  $$('input[data-cep]').forEach(inp => inp.addEventListener('input', debounce(() => buscarCep(inp), 300)));

  $$('input[data-cnpj]').forEach(inp => {
    inp.addEventListener('input', debounce(() => buscarCnpj(inp, false), 400));
    const btn = inp.parentElement.querySelector('[data-buscar-cnpj]');
    if (btn) btn.addEventListener('click', () => buscarCnpj(inp, true));
  });
  $$('input[data-mascara=tel]').forEach(inp => inp.addEventListener('input', () => {
    const d = inp.value.replace(/\D/g, '').slice(0, 11);
    if (d.length <= 2) inp.value = d;
    else if (d.length <= 6) inp.value = '(' + d.slice(0, 2) + ') ' + d.slice(2);
    else if (d.length <= 10) inp.value = '(' + d.slice(0, 2) + ') ' + d.slice(2, 6) + '-' + d.slice(6);
    else inp.value = '(' + d.slice(0, 2) + ') ' + d.slice(2, 7) + '-' + d.slice(7);
  }));
})();

(function () {
  const naJanela = () => !!(window.pywebview && window.pywebview.api);
  const ARQUIVO = /(\/pdf(\?|$)|exportar|\/modelo(\?|$)|\/erros(\?|$)|\/backup\/)/;

  function paraBase64(blob) {
    return new Promise((ok, falha) => {
      const r = new FileReader();
      r.onload = () => ok(String(r.result).split(',')[1] || '');
      r.onerror = falha;
      r.readAsDataURL(blob);
    });
  }

  function nomeDoArquivo(resp, url) {
    const cd = resp.headers.get('Content-Disposition') || '';
    const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
    if (m) return decodeURIComponent(m[1]);
    const tipo = resp.headers.get('Content-Type') || '';
    const base = url.pathname.split('/').filter(Boolean).join('_') || 'arquivo';
    return base + (tipo.includes('pdf') ? '.pdf' : tipo.includes('sheet') ? '.xlsx' : '');
  }

  window.abrirLink = async function (href) {
    const url = new URL(href, location.href);
    if (url.origin !== location.origin) {
      if (naJanela()) window.pywebview.api.abrir_externo(url.href);
      else window.open(url.href, '_blank', 'noopener');
      return;
    }
    if (!naJanela()) { window.open(url.href, '_blank'); return; }
    if (!ARQUIVO.test(url.pathname + url.search)) { location.href = url.href; return; }
    try {
      const resp = await fetch(url.href, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error();
      const tipo = resp.headers.get('Content-Type') || '';
      if (tipo.includes('text/html')) { location.href = url.href; return; }
      const nome = nomeDoArquivo(resp, url);
      const salvo = await window.pywebview.api.abrir_arquivo(nome, await paraBase64(await resp.blob()));
      window.toast && window.toast('Arquivo salvo em Downloads: ' + salvo);
    } catch (e) {
      window.toast && window.toast('Não foi possível abrir o arquivo.', 'erro');
    }
  };

  document.addEventListener('click', e => {
    const a = e.target.closest('a[href]');
    if (!a || e.defaultPrevented || a.hasAttribute('data-salvar-antes') || !naJanela()) return;
    const url = new URL(a.getAttribute('href'), location.href);
    const externo = url.origin !== location.origin;
    if (!externo && a.target !== '_blank' && !ARQUIVO.test(url.pathname + url.search)) return;
    e.preventDefault();
    window.abrirLink(url.href);
  });
})();
