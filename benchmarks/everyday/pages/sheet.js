site('Shared Sheet', 'House budget, March', '#2f6b4f');
const HEADS = ['Item', 'Amount', 'Paid by'];
const FIRST = [['Rent', '850', 'Omar'], ['Electricity', '84.20', 'Lea'], ['Groceries', '212.35', 'Omar'], ['Rental van', '85', 'Lea'], ['Internet', '48.20', 'Lea'], ['', '', ''], ['', '', ''], ['', '', '']];
const cells = structuredClone(FIRST);
function apply(kind, d) { const [r, c] = d.id.split('/').map(Number); cells[r - 1][c - 1] = d.value; }
let queue = Promise.resolve();
const keep = (r, c, value) => { // saved in the background, so that typing in the next cell goes on
  const data = {id: (r + 1) + '/' + (c + 1), value: value.trim(), same: value.trim() === FIRST[r][c]};
  if (data.value === cells[r][c]) return;
  apply('save', data);
  queue = queue.then(() => post('save', data)).then(ok => { $('[role=status]').textContent = ok ? 'All changes saved' : CLOSED; });
};
function draw() {
  page(h('h1', {}, 'House budget, March'), h('p', {class: 'small'}, 'Click a cell to change it. Changes are saved when you leave the cell.'),
    table(['', ...HEADS], cells.map((row, r) => h('tr', {}, h('th', {scope: 'row'}, String(r + 1)), row.map((v, c) => h('td', {}, h('input', {value: v, 'aria-label': HEADS[c] + ', row ' + (r + 1),
      onchange: e => keep(r, c, e.target.value), onkeydown: e => { if (e.key === 'Enter') e.target.blur(); }})))))));
}
