site('Cupboard', 'My files, Documents', '#33564a');
const FIRST = {f1: 'Budget 2024.xlsx', f2: 'Budget 2026.xlsx', f3: 'Insurance letter.pdf', f4: 'Recipe bread.docx', f5: 'Recipe soup.docx', f6: 'scan_0041.pdf', f7: 'scan_0042.pdf'};
const names = {...FIRST}, moved = {}, gone = new Set();
let chosen = null;
function apply(kind, d) {
  if (kind === 'rename') names[d.id] = d.name;
  if (kind === 'move') moved[d.id] = d.same ? '' : d.folder;
  if (kind === 'delete') gone.add(d.id);
  chosen = null;
}
const ask = (title, name, control, go) => {
  const d = dialog(title, h('p', {}, names[chosen]), control && field(name, control),
    h('div', {class: 'bar'}, button(title, () => { if (control && (!control.value.trim() || control.value === 'Choose')) return; d.close(); go(); }, {class: 'main'}), button('Cancel', () => d.close())));
};
function draw() {
  const id = chosen, name = h('input', {size: 34, value: names[id] || ''}), folder = select(['Choose', 'House', 'Kitchen', 'School']);
  const tools = [
    button('Rename', () => ask('Rename file', 'New name', name, () => act('rename', {id, name: name.value, same: name.value === FIRST[id]}, 'Renamed'))),
    button('Move', () => ask('Move file', 'To the folder', folder, () => act('move', {id, folder: folder.value}, 'Moved to ' + folder.value))),
    button('Delete', () => ask('Delete file', '', null, () => act('delete', {id}, 'Deleted')))];
  tools.forEach(b => { b.disabled = !id; });
  const here = Object.keys(names).filter(x => !gone.has(x) && !moved[x]);
  page(h('h1', {}, 'Documents'), h('div', {class: 'bar'}, tools), table(['', 'Name', 'Type'], here.map(x => h('tr', {},
    h('td', {}, h('input', {type: 'radio', name: 'file', checked: x === id, 'aria-label': 'Select ' + names[x], onchange: () => { chosen = x; news = ''; draw(); }})),
    h('td', {}, names[x]), h('td', {}, {xlsx: 'Spreadsheet', pdf: 'PDF', docx: 'Document'}[names[x].split('.').pop()] || 'File')))), h('p', {class: 'small'}, here.length + ' files'),
    Object.keys(names).filter(x => moved[x]).map(x => h('div', {class: 'box bar', role: 'group', 'aria-label': names[x]}, h('span', {class: 'grow'}, names[x] + ' is now in ' + moved[x]),
      button('Move back', () => act('move', {id: x, folder: 'Documents', same: true}, 'Moved back to Documents')))));
}
