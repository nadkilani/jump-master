site('Weekplan', 'Family calendar', '#a03a2a');
const DAYS = ['Monday 8 March', 'Tuesday 9 March', 'Wednesday 10 March', 'Thursday 11 March', 'Friday 12 March', 'Saturday 13 March', 'Sunday 14 March'];
const TIMES = Array.from({length: 31}, (_, i) => String(7 + (i >> 1)).padStart(2, '0') + (i % 2 ? ':30' : ':00'));
const EVENTS = {
  e1: {title: 'Swimming', day: DAYS[0], from: '16:00', to: '17:00'}, e2: {title: 'Car service', day: DAYS[1], from: '08:30', to: '10:00'}, e3: {title: 'Book club', day: DAYS[1], from: '19:00', to: '20:30'},
  e4: {title: 'Car wash', day: DAYS[3], from: '12:00', to: '12:30'}, e5: {title: 'Book club', day: DAYS[4], from: '19:00', to: '20:30'}, e6: {title: 'Grandma visits', day: DAYS[5], from: '14:00', to: '17:00'},
};
const FIRST = structuredClone(EVENTS);
let added = 0;
function apply(kind, {id, same, ...event}) {
  if (kind === 'delete') { delete EVENTS[id]; return; }
  if (!EVENTS[id]) added += 1;
  EVENTS[id] = event;
}
function edit(id) {
  const e = EVENTS[id] || {title: '', day: DAYS[0], from: '09:00', to: '10:00'}, title = h('input', {value: e.title}), day = select(DAYS, e.day), from = select(TIMES, e.from), to = select(TIMES, e.to);
  const d = dialog(id ? 'Edit event' : 'New event', field('Title', title), field('Day', day), field('Starts', from), field('Ends', to), h('p', {role: 'alert'}), h('div', {class: 'bar'},
    button('Save event', () => {
      if (!title.value.trim() || to.value <= from.value) { $('[role=alert]', d).textContent = 'An event needs a title and must end after it starts.'; return; }
      d.close();
      const now = {title: title.value.trim(), day: day.value, from: from.value, to: to.value}, was = FIRST[id];
      act('save', {id: id || 'new' + (added + 1), ...now, same: !!was && Object.keys(now).every(k => now[k] === was[k])}, 'Event saved');
    }, {class: 'main'}), id && button('Delete event', () => { d.close(); act('delete', {id}, 'Event deleted'); }), button('Cancel', () => d.close())));
}
function draw() {
  const on = day => Object.entries(EVENTS).filter(([, e]) => e.day === day).sort((a, b) => a[1].from.localeCompare(b[1].from));
  page(h('div', {class: 'bar'}, h('h1', {class: 'grow'}, '8 to 14 March 2027'), button('New event', () => edit(null), {class: 'main'})),
    h('div', {class: 'days'}, DAYS.map(day => h('section', {'aria-label': day}, h('h2', {}, day), on(day).map(([id, e]) => button([h('b', {}, e.title), h('br'), e.from + ' to ' + e.to], () => edit(id)))))));
}
