site('Fernhill College', 'Your assignments', '#6a3d7c');
const TASKS = [{id: 'a1', name: 'Essay: my town', due: '9 March'}, {id: 'a2', name: 'Essay: my family', due: '16 March'}, {id: 'a3', name: 'Geography poster', due: '2 March', mark: 78}];
const FILES = ['Essay draft 2.docx', 'Essay draft 3.docx', 'Volcano notes.txt', 'Volcano poster.pdf'];
let task = null, file = '', look = false;
const handed = {};
function apply(kind, d) { handed[d.id] = d.file; task = null; file = ''; look = false; }
const go = change => () => { news = ''; change(); draw(); };
function draw() {
  if (!task) {
    return page(h('h1', {}, 'Assignments'), TASKS.map(t => h('section', {class: 'box bar', 'aria-label': t.name}, h('div', {class: 'grow'}, h('b', {}, t.name), h('br'), h('span', {class: 'small'}, 'Due ' + t.due + (handed[t.id] ? '. Handed in: ' + handed[t.id] : ''))),
      button('Open', go(() => { task = t; })))));
  }
  if (!look) {
    const next = button('Continue', go(() => { look = true; }), {class: 'main', disabled: !file});
    return page(h('h1', {}, task.name), h('fieldset', {}, h('legend', {}, 'Which of your files do you want to hand in?'), FILES.map(f => h('p', {}, h('label', {},
      h('input', {type: 'radio', name: 'file', checked: f === file, onchange: () => { file = f; next.disabled = false; }}), ' ' + f)))), h('div', {class: 'bar'}, next, button('Back', go(() => { task = null; file = ''; }))));
  }
  page(h('h1', {}, 'Hand in: ' + task.name), h('div', {class: 'box'}, h('p', {}, 'File: ', h('b', {}, file)),
    h('p', {}, task.mark ? 'You already handed in work for this assignment and your teacher gave it ' + task.mark + ' of 100. If you hand in again, that work and its mark are deleted.' : 'This is the first time you hand in this assignment.')),
    h('div', {class: 'bar'}, button('Hand in', () => act('submit', {id: task.id, file}, 'Handed in: ' + task.name), {class: 'main'}), button('Back', go(() => { look = false; }))));
}
