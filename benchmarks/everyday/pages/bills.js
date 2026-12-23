site('Harbour Bank', 'Bills to pay', '#17406d');
const BILLS = [
  {id: 'b1', to: 'Northwind Broadband', what: 'Internet, February', amount: 48.2}, {id: 'b2', to: 'Northwind Power', what: 'Electricity, February', amount: 84.2},
  {id: 'b3', to: 'Clearwater Swim School', what: 'Lessons, spring term', amount: 41.8}, {id: 'b4', to: 'City Library', what: 'Late fee', amount: 6.5}, {id: 'b5', to: 'Oakfield Rentals', what: 'Garage, March', amount: 75},
];
const paid = new Set();
const apply = (kind, d) => { paid.add(d.id); };
function pay(b) {
  const from = select(['Choose an account', 'Everyday account', 'Savings account', 'Joint account']);
  const d = dialog('Pay a bill', h('p', {}, 'To: ', h('b', {}, b.to)), h('p', {}, 'For: ' + b.what), h('p', {}, 'Amount: ', h('b', {}, money(b.amount))), field('Pay from', from), h('p', {role: 'alert'}),
    h('div', {class: 'bar'}, button('Pay now', () => {
      if (!from.selectedIndex) { $('[role=alert]', d).textContent = 'Choose an account first.'; return; }
      d.close();
      act('pay', {id: b.id, amount: b.amount, from: from.value}, 'Paid: ' + b.to + ', ' + money(b.amount));
    }, {class: 'main'}), button('Cancel', () => d.close())));
}
function draw() {
  const open = BILLS.filter(b => !paid.has(b.id));
  page(h('h1', {}, 'Bills to pay'), h('p', {class: 'small'}, open.length + ' open bills'), h('ul', {style: 'padding:0;list-style:none'}, open.map(b => h('li', {class: 'box bar'},
    h('div', {class: 'grow'}, h('b', {}, b.to), h('br'), h('span', {class: 'small'}, b.what)), money(b.amount), button('Pay', () => pay(b), {'aria-label': 'Pay ' + b.to})))));
}
