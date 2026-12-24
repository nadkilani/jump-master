site('Greenleaf Health', 'My details', '#256d85');
let now = {name: 'Marta Quill', street: '3 Station Road', postcode: '40118', town: 'Weston', phone: '555 0119', email: 'marta@northmail.example', contact: 'E-mail'};
const LABELS = {name: 'Name', street: 'Street and number', postcode: 'Postcode', town: 'Town', phone: 'Phone', email: 'E-mail', contact: 'How may we contact you?'};
function apply(kind, {id, ...rest}) { now = rest; }
function draw() {
  const boxes = Object.fromEntries(Object.keys(LABELS).map(k => [k, k === 'contact' ? select(['E-mail', 'Phone', 'Letter'], now[k]) : h('input', {size: 36, value: now[k]})]));
  page(h('h1', {}, 'My details'), h('div', {class: 'box'}, Object.entries(LABELS).map(([k, name]) => field(name, boxes[k])), h('p', {role: 'alert'}), h('div', {class: 'bar'}, button('Save details', () => {
    const data = Object.fromEntries(Object.entries(boxes).map(([k, b]) => [k, b.value.trim()]));
    if (Object.values(data).some(v => !v)) { $('[role=alert]').textContent = 'Please fill in every field.'; return; }
    act('save', {id: 'details', ...data}, 'Your details are saved');
  }, {class: 'main'}), button('Undo changes', () => { news = ''; draw(); }))));
}
