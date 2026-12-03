/* ==========================================================
   CHECKOUT.JS
   ----------------------------------------------------------
   Modal de finalização + envio pro WhatsApp + PIX.
   ========================================================== */

const Checkout = (function() {
  const $ = (s, el = document) => el.querySelector(s);

  let lastOrderData = null;   // guardado pra usar no PIX modal

  function open() {
    const calc = Cart.calculate();
    if (calc.totalMarmitas === 0) {
      UI.showToast('Adicione marmitas ao carrinho antes de finalizar');
      return;
    }
    UI.openModal('checkoutModal');
    updateSummary();
  }

  function updateSummary() {
    const calc = Cart.calculate();
    const form = $('#checkoutForm');
    const payment = form.querySelector('input[name="pagamento"]:checked')?.value || 'pix';
    const adj = Cart.applyPaymentAdjustment(calc.subtotal, payment);

    const descricaoPedido = calc.faixa === 'combo-pronto'
      ? calc.readyComboTitulo
      : `${calc.totalMarmitas} marmitas ${calc.qtdPeixe ? `(${calc.qtdPeixe} peixe)` : ''}`;
    const rows = [
      `<div class="checkout-summary-row"><span>${descricaoPedido}</span><span>${fmt(calc.precoBase + calc.acrescimoPeixe)}</span></div>`,
    ];
    if (calc.feijao) {
      rows.push(`<div class="checkout-summary-row"><span>\ud83e\uded8 Feij\u00e3o em todas as marmitas</span><span>+ ${fmt(calc.acrescimoFeijao)}</span></div>`);
    }
    if (adj.ajuste < 0) {
      rows.push(`<div class="checkout-summary-row"><span class="discount">${adj.label}</span><span class="discount">− ${fmt(Math.abs(adj.ajuste))}</span></div>`);
    } else if (adj.ajuste > 0) {
      rows.push(`<div class="checkout-summary-row"><span class="surcharge">${adj.label}</span><span class="surcharge">+ ${fmt(adj.ajuste)}</span></div>`);
    }
    rows.push(`<div class="checkout-summary-row total"><span>Total</span><span>${fmt(adj.total)}</span></div>`);
    rows.push(`<div class="checkout-summary-row"><span style="font-size:.78rem;color:var(--text-soft)">+ Frete (combinar por WhatsApp)</span><span></span></div>`);

    $('#checkoutSummary').innerHTML = rows.join('');
  }

  /* --- Formata CEP enquanto digita --- */
  function bindCepMask() {
    const input = $('#c_cep');
    if (!input) return;
    input.addEventListener('input', (e) => {
      let v = e.target.value.replace(/\D/g, '').slice(0, 8);
      if (v.length > 5) v = v.slice(0, 5) + '-' + v.slice(5);
      e.target.value = v;
    });
  }

  /* --- Formata telefone/WhatsApp enquanto digita --- */
  function bindPhoneMask() {
    const input = $('#c_telefone');
    if (!input) return;
    input.addEventListener('input', (e) => {
      const digits = e.target.value.replace(/\D/g, '').slice(0, 11);
      if (digits.length <= 2) e.target.value = digits ? `(${digits}` : '';
      else if (digits.length <= 6) e.target.value = `(${digits.slice(0, 2)}) ${digits.slice(2)}`;
      else if (digits.length <= 10) e.target.value = `(${digits.slice(0, 2)}) ${digits.slice(2, 6)}-${digits.slice(6)}`;
      else e.target.value = `(${digits.slice(0, 2)}) ${digits.slice(2, 7)}-${digits.slice(7)}`;
    });
  }

  /* --- Validação simples --- */
  function validate(form) {
    let ok = true;
    const required = ['nome', 'telefone', 'cep', 'bairro', 'rua', 'numero'];
    required.forEach(name => {
      const f = form.elements[name];
      const invalid = !f.value.trim();
      f.classList.toggle('is-invalid', invalid);
      if (invalid) ok = false;
    });
    return ok;
  }

  async function saveOrder(data) {
    const calc = data.calc || {};
    const itens = (calc.detalhes || []).map(({ flavor, qtd }) => ({
      id: flavor.id || '',
      nome: flavor.nome || '',
      categoria: flavor.categoria || '',
      qtd,
    }));
    const faixaLabels = {
      'avulso': 'Avulso',
      'combo5': 'Combo 5',
      'combo10': 'Combo 10',
      'combo20': 'Combo 20',
      'combo30': 'Combo 30',
      'combo20lowcarb': 'Combo 20 Low Carb',
    };
    const comboTitulo = calc.faixa === 'combo-pronto'
      ? (calc.readyComboTitulo || 'Combo pronto')
      : (faixaLabels[calc.faixa] || '');
    const adj = Cart.applyPaymentAdjustment(calc.subtotal || 0, data.pagamento);

    const response = await fetch('/api/pedidos', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        nome: data.nome,
        telefone: data.telefone,
        cep: data.cep,
        bairro: data.bairro,
        rua: data.rua,
        numero: data.numero,
        pagamento: data.pagamento,
        observacoes: data.observacoes,
        itens,
        feijao: !!calc.feijao,
        combo_titulo: comboTitulo,
        valor_total: Number(adj.total.toFixed(2)),
      }),
    });

    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.erro || 'Não foi possível salvar o pedido.');
    return result;
  }

  /* --- Monta a mensagem formatada pro WhatsApp --- */
  function buildWhatsappMessage(data) {
    const calc = data.calc;
    const lines = [];
    lines.push(`*🍲 NOVO PEDIDO #${data.pedidoId} — Só Sabor*`);
    lines.push('');
    lines.push('*👤 CLIENTE*');
    lines.push(`Nome: ${data.nome}`);
    lines.push(`Telefone/WhatsApp: ${data.telefone}`);
    lines.push('');
    lines.push('*📍 ENDEREÇO*');
    lines.push(`CEP: ${data.cep}`);
    lines.push(`${data.rua}, ${data.numero}`);
    lines.push(`Bairro: ${data.bairro}`);
    lines.push('');
    lines.push('*🍱 PEDIDO*');

    // Agrupa por categoria
    const categorias = { frango: [], carne: [], porco: [], peixe: [], lowcarb: [] };
    calc.detalhes.forEach(({ flavor, qtd }) => {
      if (categorias[flavor.categoria]) {
        categorias[flavor.categoria].push(`  ${qtd}x ${flavor.nome}`);
      }
    });
    const labels = { frango: 'Frango', carne: 'Carne', porco: 'Porco', peixe: 'Peixe', lowcarb: 'Low Carb' };
    Object.keys(categorias).forEach(cat => {
      if (categorias[cat].length) {
        lines.push(`*${labels[cat]}*`);
        lines.push(categorias[cat].join('\n'));
      }
    });

    lines.push('');
    lines.push(`Total de marmitas: *${calc.totalMarmitas}*`);
    if (calc.acrescimoPeixe > 0) lines.push(`(${calc.qtdPeixe} de peixe · +${fmt(calc.acrescimoPeixe)})`);
    if (calc.feijao) lines.push(`🥘 Feijão em todas as marmitas · +${fmt(calc.acrescimoFeijao)}`);

    const faixaLabel = calc.faixa === 'combo-pronto'
      ? `Preço fixo: ${calc.readyComboTitulo}`
      : {
          'avulso': 'Avulso',
          'combo5': 'Combo 5 aplicado',
          'combo10': 'Combo 10 aplicado',
          'combo20': 'Combo 20 aplicado',
          'combo30': 'Combo 30 aplicado',
          'combo20lowcarb': 'Combo 20 Low Carb',
        }[calc.faixa] || calc.faixa;
    lines.push(`Faixa: ${faixaLabel}`);

    lines.push('');
    lines.push('*💰 PAGAMENTO*');
    const payLabels = {
      'pix': 'Pix',
      'dinheiro': 'Dinheiro na entrega',
      'credito': 'Cartão de Crédito',
      'debito': 'Cartão de Débito',
    };
    lines.push(`Forma: ${payLabels[data.pagamento]}`);
    lines.push(`Subtotal: ${fmt(calc.subtotal)}`);
    const adj = Cart.applyPaymentAdjustment(calc.subtotal, data.pagamento);
    if (adj.ajuste !== 0) {
      const sign = adj.ajuste < 0 ? '−' : '+';
      lines.push(`${adj.label}: ${sign} ${fmt(Math.abs(adj.ajuste))}`);
    }
    lines.push(`*Total: ${fmt(adj.total)}*`);
    lines.push('_(+ frete a combinar)_');

    if (data.observacoes) {
      lines.push('');
      lines.push('*📝 OBSERVAÇÕES*');
      lines.push(data.observacoes);
    }

    lines.push('');
    lines.push('_Pedido enviado pelo site._');

    return lines.join('\n');
  }

  /* --- Envia para o WhatsApp --- */
  function sendToWhatsapp(message, targetWindow = null) {
    const phone = CONFIG.loja.whatsapp;
    const url = `https://wa.me/${phone}?text=${encodeURIComponent(message)}`;

    if (targetWindow && !targetWindow.closed) {
      targetWindow.location.replace(url);
      return;
    }

    // Usa link âncora para evitar bloqueio de popup em navegadores mobile.
    const a = document.createElement('a');
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  /* --- Bind do form --- */
  function bindForm() {
    const form = $('#checkoutForm');
    if (!form) return;

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!validate(form)) {
        UI.showToast('Preencha os campos obrigatórios');
        return;
      }

      const data = {
        nome: form.elements.nome.value.trim(),
        telefone: form.elements.telefone.value.trim(),
        cep: form.elements.cep.value.trim(),
        bairro: form.elements.bairro.value.trim(),
        rua: form.elements.rua.value.trim(),
        numero: form.elements.numero.value.trim(),
        observacoes: form.elements.observacoes.value.trim(),
        pagamento: form.elements.pagamento.value,
        calc: Cart.calculate(),
      };
      const submitButton = form.querySelector('button[type="submit"]');
      // Reserva a aba durante o clique do usuário; assim ela não é bloqueada após o await.
      const whatsappWindow = data.pagamento === 'pix' ? null : window.open('about:blank', '_blank');
      if (whatsappWindow) whatsappWindow.opener = null;
      submitButton.disabled = true;
      submitButton.textContent = 'Salvando pedido...';

      try {
        const savedOrder = await saveOrder(data);
        data.pedidoId = savedOrder.id;
        lastOrderData = data;
        const message = buildWhatsappMessage(data);

        // Se é Pix, abre o modal do Pix antes de mandar pro WhatsApp.
        if (data.pagamento === 'pix') {
          UI.closeAllModals();
          openPixModal(data, message);
        } else {
          sendToWhatsapp(message, whatsappWindow);
          UI.closeAllModals();
          UI.showToast(`Pedido #${data.pedidoId} salvo e enviado para o WhatsApp!`);
        }
      } catch (error) {
        if (whatsappWindow && !whatsappWindow.closed) whatsappWindow.close();
        UI.showToast(error.message || 'Não foi possível salvar o pedido. Tente novamente.', 4500);
      } finally {
        submitButton.disabled = false;
        submitButton.textContent = 'Confirmar pedido →';
      }
    });

    // Atualiza resumo ao mudar forma de pagamento
    form.addEventListener('change', (e) => {
      if (e.target.name === 'pagamento') updateSummary();
    });

    bindCepMask();
    bindPhoneMask();
  }

  /* --- Modal PIX --- */
  function openPixModal(data, message) {
    const adj = Cart.applyPaymentAdjustment(data.calc.subtotal, 'pix');
    $('#pixAmount').textContent = fmt(adj.total);
    UI.openModal('pixModal');

    // Botão copiar
    $('#copyPix').onclick = () => {
      const key = CONFIG.pix.chave;
      navigator.clipboard.writeText(key).then(() => {
        UI.showToast('Chave Pix copiada!');
        $('#copyPix').textContent = '✓ Copiado';
        setTimeout(() => { $('#copyPix').textContent = 'Copiar'; }, 2500);
      }).catch(() => {
        UI.showToast('Copie manualmente: ' + key, 4000);
      });
    };

    // Enviar comprovante
    $('#pixSendWhatsapp').onclick = () => {
      sendToWhatsapp(message + '\n\n✅ Pagamento feito via Pix — enviando comprovante em seguida!');
    };
  }

  return { open, bindForm };
})();
