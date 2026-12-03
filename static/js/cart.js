/* ==========================================================
   CART.JS
   ----------------------------------------------------------
   Estado do carrinho + cálculo de preços.
   O carrinho guarda sabores individuais + quantidades.
   Combos são tratados como "itens" virtuais: ao adicionar um
   combo, cada sabor do combo vira uma linha no carrinho.
   ========================================================== */

const Cart = (function() {
  // state: Map<flavorId, qtd>
  let items = new Map();
  let feijao = false;
  // O desconto por quantidade existe apenas para a montagem livre no builder.
  let pricingSource = 'manual'; // builder | ready-combo | manual
  let readyCombo = null;

  // Eventos — qualquer parte da UI escuta e se re-renderiza
  const listeners = new Set();
  function notify() {
    saveToStorage();
    listeners.forEach(fn => fn());
  }
  function subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); }

  function setPricingSource(source) {
    pricingSource = ['builder', 'ready-combo', 'manual'].includes(source) ? source : 'manual';
    if (pricingSource !== 'ready-combo') readyCombo = null;
  }

  /* --- CRUD --- */
  function add(flavorId, qtd = 1, source = 'builder') {
    setPricingSource(source);
    const cur = items.get(flavorId) || 0;
    items.set(flavorId, cur + qtd);
    notify();
  }
  function setQty(flavorId, qtd, source = 'builder') {
    setPricingSource(source);
    if (qtd <= 0) items.delete(flavorId);
    else items.set(flavorId, qtd);
    notify();
  }
  function remove(flavorId, source = 'manual') {
    setPricingSource(source);
    items.delete(flavorId);
    notify();
  }
  function clear() {
    items.clear();
    setPricingSource('manual');
    notify();
  }
  function getQty(flavorId) { return items.get(flavorId) || 0; }
  function getAll() { return new Map(items); }
  function setFeijao(val) { feijao = !!val; notify(); }
  function getFeijao() { return feijao; }
  function getTotalItems() {
    let total = 0;
    items.forEach(q => total += q);
    return total;
  }

  /* --- Substituir tudo (usado ao adicionar combo pronto) --- */
  function replaceWith(combo) {
    items.clear();
    combo.itens.forEach(({ flavorId, qtd }) => {
      if (qtd > 0) items.set(flavorId, (items.get(flavorId) || 0) + qtd);
    });

    const preco = Number(combo.preco);
    const qtd = Number(combo.qtd);
    if (Number.isFinite(preco) && preco >= 0 && Number.isInteger(qtd) && qtd > 0) {
      pricingSource = 'ready-combo';
      readyCombo = {
        id: String(combo.id || ''),
        titulo: String(combo.titulo || 'Combo pronto'),
        preco,
        qtd,
      };
    } else {
      setPricingSource('manual');
    }
    notify();
  }

  /* --- Cálculo de preço ---
     - Combo pronto: preserva o preço fechado configurado no card.
     - Monte seu combo: aplica automaticamente as faixas de 5, 10, 20 e 30.
     - Pedido alterado no carrinho: usa preço unitário, sem faixa automática.
  */
  function calculate() {
    let totalMarmitas = 0;
    let qtdPeixe = 0;
    const detalhes = [];

    // Detecta se tem itens low carb no carrinho
    let temLowCarb = false;
    items.forEach((qtd, flavorId) => {
      const f = findFlavor(flavorId);
      if (!f) return;
      totalMarmitas += qtd;
      if (isPeixe(flavorId)) qtdPeixe += qtd;
      if (f.categoria === 'lowcarb') temLowCarb = true;
      detalhes.push({ flavor: f, qtd });
    });

    const comboProntoValido = pricingSource === 'ready-combo'
      && readyCombo
      && totalMarmitas === readyCombo.qtd;
    const descontoAutomaticoAtivo = pricingSource === 'builder';
    let precoBase = 0;
    let faixa = 'avulso';

    if (comboProntoValido) {
      // O preço fixo do card é preservado; não há faixa automática para combo pronto.
      precoBase = readyCombo.preco;
      faixa = 'combo-pronto';
    } else if (descontoAutomaticoAtivo && temLowCarb) {
      if (totalMarmitas >= 20) {
        const extras = totalMarmitas - 20;
        precoBase = 300.00 + extras * (300.00 / 20);
      } else {
        // Ainda não fechou o combo — mostra preço projetado de R$300 como referência
        precoBase = 300.00;
      }
      faixa = 'combo20lowcarb';
    } else if (descontoAutomaticoAtivo && totalMarmitas >= 30) {
      const grupos30 = Math.floor(totalMarmitas / 30);
      const resto = totalMarmitas % 30;
      const precoGrupo30 = CONFIG.precos.combo30;
      if (resto === 0) {
        precoBase = grupos30 * precoGrupo30;
      } else if (resto >= 20) {
        precoBase = grupos30 * precoGrupo30 + CONFIG.precos.combo20;
      } else if (resto >= 10) {
        precoBase = grupos30 * precoGrupo30 + CONFIG.precos.combo10;
      } else if (resto >= 5) {
        precoBase = grupos30 * precoGrupo30 + CONFIG.precos.combo5;
      } else {
        const unitCombo = precoGrupo30 / 30;
        precoBase = grupos30 * precoGrupo30 + resto * unitCombo;
      }
      faixa = 'combo30';
    } else if (descontoAutomaticoAtivo && totalMarmitas >= 20) {
      const resto = totalMarmitas - 20;
      const precoGrupo20 = CONFIG.precos.combo20;
      if (resto === 0) {
        precoBase = precoGrupo20;
      } else if (resto >= 5) {
        precoBase = precoGrupo20 + CONFIG.precos.combo5;
      } else {
        const unitCombo = precoGrupo20 / 20;
        precoBase = precoGrupo20 + resto * unitCombo;
      }
      faixa = 'combo20';
    } else if (descontoAutomaticoAtivo && totalMarmitas >= 10) {
      precoBase = CONFIG.precos.combo10;
      if (totalMarmitas > 10) {
        const unitCombo10 = CONFIG.precos.combo10 / 10;
        precoBase += (totalMarmitas - 10) * unitCombo10;
      }
      faixa = 'combo10';
    } else if (descontoAutomaticoAtivo && totalMarmitas >= 5) {
      precoBase = CONFIG.precos.combo5;
      if (totalMarmitas > 5) {
        const unitCombo5 = CONFIG.precos.combo5 / 5;
        precoBase += (totalMarmitas - 5) * unitCombo5;
      }
      faixa = 'combo5';
    } else {
      precoBase = totalMarmitas * CONFIG.precos.unitario;
      faixa = 'avulso';
    }

    // Combos prontos com "+ Peixe" no título já têm o acréscimo de peixe embutido no preço do card.
    // Outros combos prontos (sem "+ Peixe" no título) devem somar R$ 5,00 por marmita de peixe escolhida.
    const temPeixeInclusoNoCombo = readyCombo && /peixe/i.test(readyCombo.titulo);
    const acrescimoPeixe = (comboProntoValido && temPeixeInclusoNoCombo) ? 0 : (qtdPeixe * CONFIG.precos.acrescimoPeixe);
    const acrescimoFeijao = feijao ? CONFIG.precos.acrescimoFeijao : 0;
    const subtotal = precoBase + acrescimoPeixe + acrescimoFeijao;

    const valorSemCombo = totalMarmitas * CONFIG.precos.unitario
      + qtdPeixe * CONFIG.precos.acrescimoPeixe;
    const economia = descontoAutomaticoAtivo ? Math.max(0, valorSemCombo - subtotal) : 0;

    return {
      totalMarmitas,
      qtdPeixe,
      precoBase,
      acrescimoPeixe,
      acrescimoFeijao,
      feijao,
      subtotal,
      valorSemCombo,
      economia,
      faixa,
      detalhes,
      temLowCarb,
      pricingSource,
      readyComboTitulo: comboProntoValido ? readyCombo.titulo : '',
      descontoAutomaticoAtivo,
      lowCarbIncompleto: descontoAutomaticoAtivo && temLowCarb && totalMarmitas < 20,
      precoMedio: totalMarmitas > 0 ? subtotal / totalMarmitas : 0,
    };
  }

  /* --- Aplicar ajuste de pagamento ao total --- */
  function applyPaymentAdjustment(subtotal, paymentKey) {
    const p = CONFIG.pagamento[paymentKey];
    if (!p || p.tipo === 'nenhum') return { total: subtotal, ajuste: 0, label: '' };
    const ajuste = subtotal * (p.percentual / 100);
    if (p.tipo === 'desconto') return { total: subtotal - ajuste, ajuste: -ajuste, label: `Desconto (${p.label})` };
    if (p.tipo === 'acrescimo') return { total: subtotal + ajuste, ajuste: +ajuste, label: `Acréscimo (${p.label})` };
    return { total: subtotal, ajuste: 0, label: '' };
  }

  /* --- Persistência em localStorage --- */
  function saveToStorage() {
    try {
      const obj = Object.fromEntries(items);
      localStorage.setItem('ss_cart', JSON.stringify(obj));
      localStorage.setItem('ss_feijao', feijao ? '1' : '0');
      localStorage.setItem('ss_cart_pricing', JSON.stringify({
        source: pricingSource,
        readyCombo,
      }));
    } catch (_) {}
  }
  function loadFromStorage() {
    try {
      const raw = localStorage.getItem('ss_cart');
      if (!raw) return;
      const obj = JSON.parse(raw);
      items = new Map(Object.entries(obj).map(([k, v]) => [k, Number(v)]));
      feijao = localStorage.getItem('ss_feijao') === '1';

      const rawPricing = localStorage.getItem('ss_cart_pricing');
      if (!rawPricing) {
        // Compatibilidade com carrinhos salvos antes desta regra.
        pricingSource = 'builder';
        readyCombo = null;
        return;
      }

      const savedPricing = JSON.parse(rawPricing);
      setPricingSource(savedPricing.source);
      const combo = savedPricing.readyCombo;
      if (pricingSource === 'ready-combo'
        && combo
        && Number.isFinite(Number(combo.preco))
        && Number.isInteger(Number(combo.qtd))
        && Number(combo.qtd) > 0) {
        readyCombo = {
          id: String(combo.id || ''),
          titulo: String(combo.titulo || 'Combo pronto'),
          preco: Number(combo.preco),
          qtd: Number(combo.qtd),
        };
      } else {
        setPricingSource('manual');
      }
    } catch (_) {}
  }

  // Inicia carregando do storage
  loadFromStorage();

  return {
    add, remove, setQty, clear, getQty, getAll, getTotalItems,
    replaceWith, calculate, applyPaymentAdjustment, subscribe,
    setFeijao, getFeijao,
  };
})();
