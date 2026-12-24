site('Letterbox', 'Signed in as Robin Vance', '#7a2e4d');
const ROWS = [
  ['n1', 'Morning Brew', 'Five things to know today', '12 Mar'], ['n2', 'Nora Feld', 'Saturday, still on?', '12 Mar'], ['n3', 'Lucky Prize Club', 'You have been chosen', '11 Mar'],
  ['n4', 'Morning Brew', 'What the markets did', '11 Mar'], ['n5', 'City Library', 'A book you asked for is here', '10 Mar'], ['n6', 'Morning Bell School', 'Bus times next week', '10 Mar'],
  ['n7', 'Design Weekly', 'Issue 88', '9 Mar'], ['n8', 'Lucky Prize Club', 'Last chance to claim', '9 Mar'], ['n9', 'Morning Brew', 'The week in one page', '8 Mar'],
  ['n10', 'Nora Feld', 'The recipe you wanted', '8 Mar'], ['n11', 'Lucky Shoes Repair', 'Your boots are ready', '7 Mar'],
];
const SIZE = 6, gone = new Set(), stored = new Set();
let at = 0, chosen = new Set();
function apply(kind, d) {
  if (kind === 'delete') gone.add(d.id); else stored[d.same ? 'delete' : 'add'](d.id);
}
async function all(kind, word) {
  const ids = [...chosen];
  chosen = new Set();
  for (const id of ids) await act(kind, {id}, ids.length + (ids.length === 1 ? ' message ' : ' messages ') + word);
}
function sure() {
  const n = chosen.size, d = dialog('Delete for good?', h('p', {}, n + (n === 1 ? ' message' : ' messages') + ' will be deleted and cannot be brought back.'),
    h('div', {class: 'bar'}, button('Delete for good', () => { d.close(); all('delete', 'deleted'); }, {class: 'main'}), button('Keep', () => d.close())));
}
function draw() {
  const left = ROWS.filter(r => !gone.has(r[0]) && !stored.has(r[0])), pages = Math.max(1, Math.ceil(left.length / SIZE));
  at = Math.min(at, pages - 1);
  const turn = n => () => { at += n; chosen = new Set(); news = ''; draw(); };
  const tools = [button('Archive', () => all('archive', 'archived')), button('Delete', sure)];
  const follow = () => tools.forEach(b => { b.disabled = !chosen.size; });
  follow();
  page(h('h1', {}, 'Inbox'), h('div', {class: 'bar'}, tools, h('span', {class: 'grow'}), h('span', {}, left.length + ' messages')),
    table(['', 'From', 'Subject', 'Date'], left.slice(at * SIZE, at * SIZE + SIZE).map(([id, from, subject, date]) => h('tr', {},
      h('td', {}, h('input', {type: 'checkbox', checked: chosen.has(id), 'aria-label': 'Select ' + subject, onchange: e => { chosen[e.target.checked ? 'add' : 'delete'](id); follow(); }})),
      h('td', {}, from), h('td', {}, subject), h('td', {}, date)))),
    h('div', {class: 'bar'}, button('Newer', turn(-1), {disabled: at === 0}), h('span', {}, 'Page ' + (at + 1) + ' of ' + pages), button('Older', turn(1), {disabled: at >= pages - 1})),
    stored.size > 0 && h('section', {class: 'box', 'aria-label': 'Archive'}, h('h2', {}, 'Archive'), ROWS.filter(r => stored.has(r[0])).map(([id, from, subject]) => h('div', {class: 'bar', role: 'group', 'aria-label': subject},
      h('span', {class: 'grow'}, from + ', ' + subject), button('Back to inbox', () => act('archive', {id, same: true}, '1 message moved back'))))));
}
