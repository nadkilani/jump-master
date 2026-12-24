site('Coastline Trains', 'Tickets', '#8a3b12');
const STOPS = ['Choose', 'Abbey', 'Castle', 'Elm Park', 'Harbour'], DATES = ['Choose', '4 March', '5 March', '6 March'];
const TRAINS = [
  {id: 'c1', from: 'Abbey', to: 'Castle', leaves: '07:45', price: 12.8}, {id: 'c2', from: 'Abbey', to: 'Castle', leaves: '08:15', price: 12.8}, {id: 'c3', from: 'Abbey', to: 'Castle', leaves: '09:15', price: 10.6},
  {id: 'c4', from: 'Elm Park', to: 'Harbour', leaves: '09:15', price: 9.4}, {id: 'c5', from: 'Elm Park', to: 'Harbour', leaves: '09:45', price: 9.4},
  {id: 'c6', from: 'Castle', to: 'Abbey', leaves: '16:30', price: 12.8}, {id: 'c7', from: 'Castle', to: 'Abbey', leaves: '17:30', price: 12.8, now: 17.8},
];
let trip = null, train = null, seat = false;
const bought = [];
function apply(kind, d) { bought.push(d); trip = train = null; seat = false; }
function draw() {
  const [from, to, date] = [select(STOPS, trip && trip.from), select(STOPS, trip && trip.to), select(DATES, trip && trip.date)], problem = h('p', {role: 'alert'});
  if (train) {
    const total = (train.now || train.price) + (seat ? 3 : 0);
    return page(h('h1', {}, 'Your ticket'), h('div', {class: 'box'}, h('p', {}, h('b', {}, train.from + ' to ' + train.to)), h('p', {}, trip.date + ', leaves at ' + train.leaves), h('p', {}, 'One adult, single'),
      train.now && h('p', {}, 'The fare for this train has changed since your search.'),
      h('p', {}, h('label', {}, h('input', {type: 'checkbox', checked: seat, onchange: e => { seat = e.target.checked; draw(); }}), ' Keep a seat for me, $3.00')), h('p', {}, 'Total to pay: ', h('b', {}, money(total)))),
      h('div', {class: 'bar'}, button('Buy ticket', () => act('pay', {id: train.id, date: trip.date, seat, total}, 'Ticket bought'), {class: 'main'}), button('Back to the trains', () => { train = null; draw(); })));
  }
  const find = async () => {
    if (![from, to, date].every(s => s.selectedIndex)) { problem.textContent = 'Choose where from, where to and the date.'; return; }
    trip = {from: from.value, to: to.value, date: date.value};
    news = '';
    await pause();
    draw();
  };
  const found = trip && TRAINS.filter(t => t.from === trip.from && t.to === trip.to);
  page(h('h1', {}, 'Find a train'), h('div', {class: 'bar'}, field('From', from), field('To', to), field('Date', date), button('Find trains', find, {class: 'main'})), problem,
    trip && (found.length ? table(['Leaves', 'From', 'To', 'Single', ''], found.map(t => h('tr', {}, [t.leaves, t.from, t.to, money(t.price)].map(x => h('td', {}, x)), h('td', {}, button('Choose', () => { train = t; draw(); }))))) : h('p', {}, 'No direct trains.')),
    bought.length > 0 && h('div', {class: 'box'}, h('h2', {}, 'Your tickets'), bought.map(b => { const t = TRAINS.find(x => x.id === b.id); return h('p', {}, b.date + ', ' + t.leaves + ', ' + t.from + ' to ' + t.to); })));
}
