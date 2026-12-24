site('Drawer', 'Shared folders', '#444b57');
const FOLDERS = ['Club accounts', 'House papers', 'Summer trip', 'Summer trip photos'];
const PEOPLE = [['Anna Berg', 'anna.berg@northmail.example'], ['Anna Berg', 'annaberg@lakemail.example'], ['Ida Holm', 'ida.holm@northmail.example'], ['Ivan Holm', 'ivan.holm@northmail.example'], ['Tomas Sandoval', 'tomas@lakemail.example']];
const shared = Object.fromEntries(FOLDERS.map(f => [f, []]));
const apply = (kind, d) => { shared[d.folder].push(d); };
function share(folder) {
  let to = null;
  const right = select(['Can view', 'Can edit']), search = h('input', {type: 'search', autocomplete: 'off'}), found = h('div', {'aria-live': 'polite'}), go = button('Share', () => {
    d.close();
    act('send', {folder, to, right: right.value}, folder + ' is now shared');
  }, {class: 'main', disabled: true});
  search.addEventListener('input', () => {
    const word = search.value.trim().toLowerCase(), hits = word ? PEOPLE.filter(p => p.join(' ').toLowerCase().includes(word)) : [];
    to = null;
    go.disabled = true;
    found.replaceChildren(...hits.map(([name, address]) => button(name + ', ' + address, () => { to = address; go.disabled = false; found.replaceChildren(h('p', {}, 'Share with ', h('b', {}, name), ', ' + address)); })), word && !hits.length ? 'Nobody found' : '');
  });
  const d = dialog('Share: ' + folder, field('Person', search), found, field('What they can do', right), h('p', {class: 'small'}, 'They get an e-mail with a link to the folder.'), h('div', {class: 'bar'}, go, button('Cancel', () => d.close())));
}
function draw() {
  page(h('h1', {}, 'Your folders'), FOLDERS.map(f => h('section', {class: 'box bar', 'aria-label': f}, h('div', {class: 'grow'}, h('b', {}, f), h('br'),
    h('span', {class: 'small'}, shared[f].length ? 'Shared with ' + shared[f].map(s => s.to + ' (' + s.right.toLowerCase() + ')').join(', ') : 'Only you')), button('Share', () => share(f)))));
}
