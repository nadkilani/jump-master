site('Acme Expenses', 'Signed in as Dana Reyes', '#1f4e5f');
const ROWS = [
  {id: 't1', date: '28 January', shop: 'Blue Bottle', amount: 14.2}, {id: 't2', date: '27 January', shop: 'City Cabs', amount: 23.4},
  {id: 't3', date: '26 January', shop: 'Staples', amount: 61.99}, {id: 't4', date: '22 January', shop: 'Yellow Cab', amount: 31.75},
  {id: 't5', date: '21 January', shop: 'Hotel Arden', amount: 212}, {id: 't6', date: '16 January', shop: 'City Cabs', amount: 19.8, fee: 4.5},
  {id: 't7', date: '14 January', shop: 'City Cabs', amount: 23.4}, {id: 't8', date: '14 January', shop: 'Sweetgreen', amount: 23.4},
];
const filed = new Set();
const apply = (kind, d) => { filed.add(d.id); };
function file(r) {
  const kind = select(['Choose a category', 'Meals', 'Taxi', 'Hotel', 'Parking', 'Office supplies']), note = h('input', {}), total = r.amount + (r.fee || 0);
  const d = dialog('File expense', h('p', {}, r.shop + ', ' + r.date), h('p', {}, 'Paid by card: ' + money(r.amount)), r.fee && h('p', {}, 'Card fee: ' + money(r.fee)),
    h('p', {}, 'Total to claim: ', h('b', {}, money(total))), field('Category', kind), field('Note (optional)', note), h('p', {role: 'alert'}),
    h('div', {class: 'bar'}, button('Submit', () => {
      if (!kind.selectedIndex) { $('[role=alert]', d).textContent = 'Choose a category first.'; return; }
      d.close();
      act('submit', {id: r.id, total, category: kind.value, note: note.value}, 'Submitted: ' + r.shop + ', ' + money(total));
    }, {class: 'main'}), button('Cancel', () => d.close())));
}
function draw() {
  page(h('h1', {}, 'Card payments to file'), table(['Date', 'Paid to', 'Amount', ''], ROWS.map(r => h('tr', {},
    h('td', {}, r.date), h('td', {}, r.shop), h('td', {}, money(r.amount)), h('td', {}, filed.has(r.id) ? 'Submitted' : button('File', () => file(r)))))));
}
