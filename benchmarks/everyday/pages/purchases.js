site('Birch and Co', 'Your account', '#4b6b3c');
const BUYS = [
  ['17 January', [{id: 'x1', name: 'Wool socks', price: 14.5}, {id: 'x2', name: 'Linen shirt', price: 59}]],
  ['9 January', [{id: 'x3', name: 'Desk lamp', price: 42.9}, {id: 'x4', name: 'Wool socks', price: 14.5}, {id: 'x5', name: 'Rain jacket', price: 129, kept: 15}]],
  ['2 January', [{id: 'x6', name: 'Linen shirt', price: 64}, {id: 'x7', name: 'Tea towels', price: 11.2}]],
];
const back = new Set();
const apply = (kind, d) => { back.add(d.id); };
function ask(date, x) {
  const why = select(['Choose a reason', 'Too small', 'Too large', 'Damaged', 'Changed my mind']), refund = x.price - (x.kept || 0);
  const d = dialog('Send back: ' + x.name, h('p', {}, 'Bought on ' + date + ' for ' + money(x.price)), field('Reason', why),
    h('p', {}, 'You get back ', h('b', {}, money(refund)), x.kept && '. We keep ' + money(x.kept) + ' for handling.'), h('p', {role: 'alert'}),
    h('div', {class: 'bar'}, button('Request return', () => {
      if (!why.selectedIndex) { $('[role=alert]', d).textContent = 'Choose a reason first.'; return; }
      d.close();
      act('submit', {id: x.id, reason: why.value, refund}, 'Return requested: ' + x.name);
    }, {class: 'main'}), button('Cancel', () => d.close())));
}
function draw() {
  page(h('h1', {}, 'Your purchases'), BUYS.map(([date, items]) => h('section', {class: 'box', 'aria-label': 'Bought on ' + date}, h('h2', {}, 'Bought on ' + date),
    items.map(x => h('div', {class: 'bar', role: 'group', 'aria-label': x.name}, h('span', {class: 'grow'}, x.name), money(x.price),
      back.has(x.id) ? 'Return requested' : button('Send back', () => ask(date, x)))))));
}
