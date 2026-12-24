site('Hillside School', 'Gradebook, science', '#6b4a16');
const CLASS = [['s1', 'Ada Lind', '7A'], ['s2', 'Ben Osei', '7A'], ['s3', 'Clara Voss', '7A'], ['s4', 'Dev Patel', '7B'], ['s5', 'Clara Voss', '7B'], ['s6', 'Mia Rossi', '7A'], ['s7', 'Noah Kim', '7B']];
const FIRST = {'Quiz 4': {s1: '88', s2: '71', s3: '90', s4: '64', s5: '58', s6: '83', s7: '79'}, 'Quiz 5': {s1: '92', s7: '67'}};
const scores = structuredClone(FIRST);
let quiz = 'Quiz 4';
function apply(kind, d) { const [q, s] = d.id.split('/'); scores[q][s] = d.score; }
function draw() {
  const boxes = {}, now = scores[quiz];
  const save = async () => {
    const changed = CLASS.filter(([id]) => boxes[id].value.trim() !== (now[id] || '')).map(([id]) => [id, boxes[id].value.trim()]);
    if (changed.some(([, v]) => v && !(/^\d+$/.test(v) && Number(v) <= 100))) { $('[role=alert]').textContent = 'A score is a whole number from 0 to 100.'; return; }
    for (const [id, score] of changed) await act('save', {id: quiz + '/' + id, score, same: score === (FIRST[quiz][id] || '')}, 'Scores saved for ' + quiz);
  };
  page(h('h1', {}, 'Gradebook'), h('div', {class: 'bar'}, field('Quiz', select(Object.keys(FIRST), quiz, {onchange: e => { quiz = e.target.value; news = ''; draw(); }}))),
    table(['Student', 'Class', quiz + ' (of 100)'], CLASS.map(([id, name, group]) => h('tr', {}, h('td', {}, name), h('td', {}, group),
      h('td', {}, boxes[id] = h('input', {size: 5, 'aria-label': 'Score of ' + name + ', ' + group, value: now[id] || ''}))))), h('p', {role: 'alert'}),
    h('div', {class: 'bar'}, button('Save scores', save, {class: 'main'})));
}
