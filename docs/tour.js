// The film (two recordings). Runs in the page and never requests microphone or screen access.
const movie = document.querySelector('#film');
if (movie) {
  const video = movie.querySelector('video');
  const track = video.querySelector('track');
  const note = document.querySelector('#video-note');
  const tabs = movie.querySelectorAll('[data-clip]');
  const clips = {
    reel: {
      src: 'assets/jump-master-demo.mp4',
      vtt: 'assets/jump-master-demo.vtt',
      note: 'A tour made from screenshots of Jump Master 0.5.13.'
    },
    raw: {
      src: 'assets/voice-office.mp4',
      vtt: 'assets/voice-office.vtt',
      note: 'Four commands in Excel and Word, recorded on Windows with generated speech in Jump Master 0.5.6.'
    }
  };

  function selectClip(key, autoplay) {
    const clip = clips[key] || clips.reel;
    video.pause();
    video.src = clip.src;
    if (track) track.src = clip.vtt;
    if (note) note.textContent = clip.note;
    for (const tab of tabs) tab.setAttribute('aria-pressed', tab.dataset.clip === key);
    if (autoplay) video.play().catch(() => {});
  }

  for (const trigger of document.querySelectorAll('[data-open-clip]')) {
    trigger.addEventListener('click', event => {
      if (!movie.showModal || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      selectClip(trigger.dataset.openClip, true);
      movie.showModal();
    });
  }
  for (const tab of tabs) {
    tab.addEventListener('click', () => selectClip(tab.dataset.clip, true));
  }
  movie.addEventListener('close', () => video.pause());
  movie.addEventListener('click', e => {
    if (e.target === movie) {
      const box = movie.getBoundingClientRect();
      if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom) movie.close();
    }
  });
}
