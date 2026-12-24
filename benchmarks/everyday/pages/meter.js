site('Rivermark Homes', 'Flat 12, Orchard House', '#5b4a87');
const METERS = [['Electricity', 'E-4471', 20310], ['Gas', 'G-0932', 3120], ['Water', 'W-7718', 851]];
let step = 1, meter = '', value = '';
const given = {};
function apply(kind, d) { given[d.meter] = d.value; step = 1; meter = value = ''; }
const go = n => () => { step = n; news = ''; draw(); };
function draw() {
  const last = METERS.find(m => m[0] === meter), number = h('input', {inputmode: 'numeric', value}), problem = h('p', {role: 'alert'});
  if (step === 1) {
    const next = button('Next', go(2), {class: 'main', disabled: !meter});
    return page(h('h1', {}, 'Meter reading, step 1 of 3'), h('fieldset', {}, h('legend', {}, 'Which meter?'), METERS.map(([name, id]) => h('p', {}, h('label', {},
      h('input', {type: 'radio', name: 'meter', checked: name === meter, onchange: () => { meter = name; next.disabled = false; }}), ' ' + name + ', number ' + id),
      given[name] && ' (reading received: ' + given[name] + ')'))), h('div', {class: 'bar'}, next));
  }
  if (step === 2) {
    const next = () => {
      value = number.value.trim();
      if (/^\d+$/.test(value) && Number(value) >= last[2]) return go(3)();
      problem.textContent = 'Type a whole number that is not below the last reading.';
    };
    return page(h('h1', {}, 'Meter reading, step 2 of 3'), h('p', {}, meter + ', last reading: ' + last[2]), field('New reading', number), problem,
      h('div', {class: 'bar'}, button('Next', next, {class: 'main'}), button('Back', go(1))));
  }
  page(h('h1', {}, 'Meter reading, step 3 of 3'), h('div', {class: 'box'}, h('p', {}, 'Meter: ' + meter), h('p', {}, 'New reading: ', h('b', {}, value)), h('p', {class: 'small'}, 'Used since last time: ' + (value - last[2]))),
    h('div', {class: 'bar'}, button('Hand in the reading', () => act('submit', {meter, value}, 'Reading received, thank you'), {class: 'main'}), button('Back', go(2))));
}
