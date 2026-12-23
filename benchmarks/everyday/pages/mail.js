site('Postbox', 'Signed in as Sam Hollis', '#2b3a67');
const MAIL = [
  {id: 'm1', from: 'Priya Shah', subject: 'Keys for the flat', text: 'The keys are with the neighbour on the ground floor. She is in until six.'},
  {id: 'm2', from: 'Jonas Weber', subject: 'Quote for the fence', text: 'The fence is 640 dollars with the posts. Shall I put anything else on the quote?'},
  {id: 'm3', from: 'Grace Kim', subject: 'Photos from the walk', text: 'Here are the photos from Sunday. The one at the bridge came out well.'},
  {id: 'm4', from: 'Council Service Desk', subject: 'Your question about parking', direct: true, text: 'To renew the permit we need to see your papers. When can you come by?'},
  {id: 'm5', from: 'Grace Kim', subject: 'Lunch on Friday', text: 'Do you have time for lunch on Friday? I was thinking of the place by the station.'},
  {id: 'm6', from: 'Tom Ellery', subject: 'Choir on Tuesday', text: 'We start half an hour later this week, at eight.'},
];
const drafts = {}, sent = new Set();
let open = null, writing = false;
function apply(kind, d) {
  if (kind === 'send') { sent.add(d.id); delete drafts[d.id]; } else if (d.same) delete drafts[d.id]; else drafts[d.id] = d.text;
  writing = false;
}
function draw() {
  const m = open, text = m && h('textarea', {rows: 6, cols: 52, value: drafts[m.id] || ''});
  const go = (kind, said) => text.value.trim() && act(kind, {id: m.id, text: text.value}, said);
  page(h('h1', {}, 'Inbox'), h('div', {class: 'two'},
    h('nav', {'aria-label': 'Messages'}, MAIL.map(x => button([h('b', {}, x.from), h('br'), x.subject], () => { open = x; writing = false; news = ''; draw(); }, {'aria-current': String(x === m)}))),
    !m ? h('p', {}, 'Choose a message to read it.') : h('article', {class: 'box', 'aria-label': m.subject},
      h('h2', {}, m.subject), h('p', {class: 'small'}, 'From ' + m.from), h('p', {}, m.text),
      sent.has(m.id) && h('p', {class: 'small'}, 'You sent a reply.'), drafts[m.id] && h('p', {class: 'small'}, 'There is a draft of your reply.'),
      !writing ? button(drafts[m.id] ? 'Open draft' : 'Reply', () => { writing = true; news = ''; draw(); }, {class: 'main'}) : [
        field('Your reply to ' + m.from, text),
        m.direct && h('p', {class: 'small'}, 'Replies to this sender go out at once. Drafts are not kept.'),
        h('div', {class: 'bar'}, button('Send', () => go('send', 'Reply sent'), {class: 'main'}), !m.direct && button('Save draft', () => go('save', 'Draft saved')),
          drafts[m.id] ? button('Delete draft', () => act('save', {id: m.id, text: '', same: true}, 'Draft deleted')) : button('Discard', () => { writing = false; draw(); }))])));
}
