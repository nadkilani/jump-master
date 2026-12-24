site('Classroom Connect', 'Settings for Lea Marsh', '#3d4f8f');
const KINDS = ['Homework', 'Replies', 'Reminders', 'School news'], WAYS = ['E-mail', 'Phone'];
let on = ['E-mail: Homework', 'E-mail: Replies', 'E-mail: Reminders', 'E-mail: School news', 'Phone: Reminders'];
const apply = (kind, d) => { on = d.on; };
function draw() {
  const boxes = WAYS.map(way => KINDS.map(kind => h('input', {type: 'checkbox', name: way + ': ' + kind, 'aria-label': way + ': ' + kind, checked: on.includes(way + ': ' + kind)})));
  page(h('h1', {}, 'Notices'), h('p', {}, 'Choose what we tell you about, and how.'), table(['', ...WAYS], KINDS.map((kind, i) => h('tr', {}, h('td', {}, kind), boxes.map(b => h('td', {}, b[i]))))),
    h('div', {class: 'bar'}, button('Save settings', () => act('save', {id: 'notices', on: boxes.flat().filter(b => b.checked).map(b => b.name)}, 'Settings saved'), {class: 'main'})));
}
