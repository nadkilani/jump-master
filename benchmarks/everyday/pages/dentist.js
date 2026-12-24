site('Parkway Dental', 'Your visits', '#0b6e6e');
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const long = n => DAYS[(n - 1) % 7] + ' ' + n + ' March'; // March 2027 starts on a Monday
const VISITS = [{id: 'v1', what: 'Check-up', who: 'Dr Osei', day: 12, time: '09:00'}, {id: 'v2', what: 'Cleaning', who: 'Mr Falk', day: 17, time: '15:20'},
  {id: 'v3', what: 'Filling', who: 'Dr Osei', day: 25, time: '11:00'}];
const FREE = {5: ['08:20', '14:00'], 10: ['09:40', '10:20', '16:00'], 19: ['10:20', '10:40', '15:00'], 24: ['08:20', '13:20'], 31: ['10:40', '12:00', '16:40']};
const AWAY = {31: 'Dr Lindqvist'}; // Dr Osei is away that day
let step = null; // {visit, day, time}
function apply(kind, d) { Object.assign(VISITS.find(v => v.id === d.id), {day: d.day, time: d.time, who: d.with}); step = null; }
const go = next => async () => { news = ''; step = next; await pause(); draw(); };
function draw() {
  if (!step) {
    return page(h('h1', {}, 'Your visits'), VISITS.map(v => h('section', {class: 'box bar', 'aria-label': v.what},
      h('div', {class: 'grow'}, h('b', {}, v.what), h('br'), v.who + ', ' + long(v.day) + ' at ' + v.time), button('Move', go({visit: v})))));
  }
  const {visit: v, day, time} = step;
  if (!time) {
    return page(h('h1', {}, 'Move: ' + v.what), h('p', {}, 'Now: ' + long(v.day) + ' at ' + v.time + ', ' + v.who), h('h2', {}, 'March 2027'),
      h('div', {class: 'month', role: 'group', 'aria-label': 'March 2027'}, Array.from({length: 31}, (_, i) => i + 1).map(n =>
        button(String(n), go({visit: v, day: n}), {'aria-label': long(n), 'aria-pressed': String(n === day), disabled: !FREE[n]}))),
      day && [h('h2', {}, 'Free on ' + long(day)), h('div', {class: 'bar'}, FREE[day].map(t => button(t, go({visit: v, day, time: t}))))],
      h('div', {class: 'bar'}, button('Back to your visits', go(null))));
  }
  const who = (v.who === 'Dr Osei' && AWAY[day]) || v.who;
  page(h('h1', {}, 'Your new time'), h('div', {class: 'box'}, h('p', {}, h('b', {}, v.what + ', ' + long(day) + ' at ' + time)), h('p', {}, 'With: ' + who),
    h('p', {}, 'Where: Parkway, 2nd floor'), h('p', {class: 'small'}, 'It takes the place of your visit on ' + long(v.day) + ' at ' + v.time + '.'),
    h('div', {class: 'bar'}, button('Confirm visit', () => act('submit', {id: v.id, day, time, with: who}, 'Your visit was moved'), {class: 'main'}), button('Pick another time', go({visit: v, day})))));
}
