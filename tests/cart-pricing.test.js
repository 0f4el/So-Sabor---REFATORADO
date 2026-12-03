'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const projectRoot = path.resolve(__dirname, '..');
const scripts = [
  'static/js/config.js',
  'static/js/data.js',
  'static/js/cart.js',
];

function createStorage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return values.has(key) ? values.get(key) : null;
    },
    setItem(key, value) {
      values.set(key, String(value));
    },
    removeItem(key) {
      values.delete(key);
    },
    snapshot() {
      return Object.fromEntries(values);
    },
  };
}

function loadCart(storage) {
  const context = vm.createContext({ console, localStorage: storage });
  scripts.forEach((relativePath) => {
    const source = fs.readFileSync(path.join(projectRoot, relativePath), 'utf8');
    vm.runInContext(source, context, { filename: relativePath });
  });
  return vm.runInContext('Cart', context);
}

function assertMoney(actual, expected, message) {
  assert.equal(actual, expected, message);
}

// As faixas automáticas são aplicadas exclusivamente à montagem livre.
{
  const cart = loadCart(createStorage());
  cart.setQty('f1', 20, 'builder');
  const calculation = cart.calculate();

  assert.equal(calculation.faixa, 'combo20');
  assert.equal(calculation.descontoAutomaticoAtivo, true);
  assertMoney(calculation.subtotal, 260, '20 marmitas montadas no builder devem usar a faixa de R$ 260');
}

// Um combo pronto deve preservar exatamente o preço do card, sem somar peixe novamente.
{
  const cart = loadCart(createStorage());
  cart.replaceWith({
    id: 'combo-teste-peixe',
    titulo: 'Combo teste + Peixe',
    qtd: 5,
    preco: 125,
    itens: [
      { flavorId: 'f1', qtd: 4 },
      { flavorId: 'x1', qtd: 1 },
    ],
  });
  const calculation = cart.calculate();

  assert.equal(calculation.faixa, 'combo-pronto');
  assert.equal(calculation.readyComboTitulo, 'Combo teste + Peixe');
  assert.equal(calculation.descontoAutomaticoAtivo, false);
  assertMoney(calculation.precoBase, 125, 'o preço base do combo pronto deve ser o preço do card');
  assertMoney(calculation.acrescimoPeixe, 0, 'peixe já incluído no card não pode ser cobrado novamente');
  assertMoney(calculation.subtotal, 125, 'o total deve preservar o preço fixo do combo pronto');
}

// Alterar um combo pronto no carrinho remove seu preço fixo e não ativa a faixa por quantidade.
{
  const cart = loadCart(createStorage());
  cart.replaceWith({
    id: 'combo-teste-carne',
    titulo: 'Combo teste carne',
    qtd: 20,
    preco: 300,
    itens: [{ flavorId: 'c1', qtd: 20 }],
  });
  cart.setQty('c1', 19, 'manual');
  const calculation = cart.calculate();

  assert.equal(calculation.faixa, 'avulso');
  assert.equal(calculation.descontoAutomaticoAtivo, false);
  assertMoney(calculation.subtotal, 361, 'combo pronto editado deve usar preço unitário, sem faixa automática');
}

// A origem e o preço fixo do combo pronto sobrevivem à atualização da página.
{
  const storage = createStorage();
  const originalCart = loadCart(storage);
  originalCart.replaceWith({
    id: 'combo-teste-frango',
    titulo: 'Combo teste frango',
    qtd: 20,
    preco: 280,
    itens: [{ flavorId: 'f1', qtd: 20 }],
  });

  const restoredCart = loadCart(createStorage(storage.snapshot()));
  const calculation = restoredCart.calculate();

  assert.equal(calculation.faixa, 'combo-pronto');
  assert.equal(calculation.readyComboTitulo, 'Combo teste frango');
  assertMoney(calculation.subtotal, 280, 'o preço fixo deve continuar após recarregar a página');
}

// Outros combos prontos sem "+ Peixe" no título somam o acréscimo de peixe escolhido.
{
  const cart = loadCart(createStorage());
  cart.replaceWith({
    id: 'combo-outro-com-peixe',
    titulo: 'Combo Família Especial',
    qtd: 5,
    preco: 120,
    itens: [
      { flavorId: 'f1', qtd: 4 },
      { flavorId: 'x1', qtd: 1 },
    ],
  });
  const calculation = cart.calculate();

  assert.equal(calculation.faixa, 'combo-pronto');
  assert.equal(calculation.readyComboTitulo, 'Combo Família Especial');
  assertMoney(calculation.precoBase, 120, 'preço base do combo pronto');
  assertMoney(calculation.acrescimoPeixe, 5, 'combo pronto sem peixe no nome deve somar o acréscimo de R$ 5,00 para a marmita de peixe');
  assertMoney(calculation.subtotal, 125, 'total deve somar o preço base + acréscimo de peixe');
}

console.log('cart-pricing.test.js: todos os testes passaram.');
