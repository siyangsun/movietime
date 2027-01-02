// Without JavaScript every day and theater is simply listed.
(function () {
  // Showtimes are New York wall-clock strings, so compare against New York "now".
  const nycNow = () => new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'America/New_York', dateStyle: 'short', timeStyle: 'short'
  }).format(new Date()).replace(' ', 'T');
  // Ignore case and accents when searching.
  const plain = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

  const times = [...document.querySelectorAll('[data-start]')];
  const dayButtons = [...document.querySelectorAll('[data-pick-day]')];
  const theaterButtons = [...document.querySelectorAll('[data-pick-theater]')];
  const search = document.getElementById('search');

  // The address bar holds the view so it can be shared; saved theaters are the fallback.
  const params = new URLSearchParams(location.search);
  // Store what's switched off, so newly added theaters show up by default.
  let off = new Set(params.getAll('hide'));
  if (!params.has('hide')) {
    try { off = new Set(JSON.parse(localStorage.getItem('theatersOff')) || []); } catch (e) {}
  }
  let picked = params.get('day');
  search.value = params.get('q') || '';
  const lengthButtons = [...document.querySelectorAll('[data-pick-length]')];
  let length = params.get('len');  // "min-max" minutes, or null for any
  // A film with no listed runtime matches no bucket.
  const wrongLength = minutes => {
    if (!length || minutes === undefined) return false;
    const [low, high] = length.split('-').map(Number);
    const n = Number(minutes);  // "" (unknown) is 0
    return !(n > 0 && n >= low && n <= high);
  };

  const tag = document.getElementById('tag');  // absent when nothing is tagged
  const by = document.getElementById('by');
  if (tag) tag.value = params.get('tag') || '';
  by.value = params.get('by') || '';

  // Stars live in this browser only, so they stay out of the shared address.
  const stars = new Set();
  let starredOnly = false;
  try {
    (JSON.parse(localStorage.getItem('starred')) || []).forEach(title => stars.add(title));
    starredOnly = localStorage.getItem('starredOnly') === '1';
  } catch (e) {}
  const starButtons = [...document.querySelectorAll('[data-star]')];
  const starredButton = document.getElementById('starred');
  const saveStars = () => {
    try {
      localStorage.setItem('starred', JSON.stringify([...stars]));
      localStorage.setItem('starredOnly', starredOnly ? '1' : '');
    } catch (e) {}
  };

  const jumpButtons = [...document.querySelectorAll('[data-jump]')];
  // First showtime on screen that starts within a button's part of the day.
  const firstIn = button => times.find(t => {
    const clock = t.dataset.start.slice(11);
    return clock >= button.dataset.jump && clock < button.dataset.until && !t.closest('[hidden], [data-off="true"]');
  });

  function share() {
    const query = new URLSearchParams();
    if (picked) query.set('day', picked);
    off.forEach(name => query.append('hide', name));
    if (search.value) query.set('q', search.value);
    if (length) query.set('len', length);
    if (tag && tag.value) query.set('tag', tag.value);
    if (by.value) query.set('by', by.value);
    const suffix = query.toString() ? '?' + query : '';
    history.replaceState(null, '', location.pathname + suffix);
    // Carry the same filters across to the other view.
    document.querySelectorAll('nav a').forEach(a => { a.search = suffix; });
  }

  function apply() {
    const now = nycNow();
    // A showing with no known runtime can't promise to be over by anything.
    times.forEach(t => {
      t.hidden = t.dataset.start < now ||
        (!!tag && !!tag.value && !t.dataset.tags.split(',').includes(tag.value)) ||
        (!!by.value && !(Number(t.dataset.end) <= Number(by.value)));
    });

    const age = Math.floor((Date.now() - new Date(document.body.dataset.built)) / 864e5);
    const stale = document.getElementById('stale');
    stale.textContent = `These listings are ${age} days old. Check the theater before you go.`;
    stale.hidden = age < 2;

    const upcoming = new Set(times.filter(t => t.dataset.start >= now).map(t => t.dataset.start.slice(0, 10)));
    dayButtons.forEach(b => { b.hidden = !upcoming.has(b.dataset.pickDay); });
    const day = upcoming.has(picked) ? picked : [...upcoming].sort()[0];
    const query = plain(search.value.trim());

    // A search or the starred list looks across every day.
    const everyDay = !!query || starredOnly;
    document.querySelectorAll('[data-day]').forEach(el => { el.dataset.off = !everyDay && el.dataset.day !== day; });
    document.querySelectorAll('[data-title], [data-theater]').forEach(el => {
      el.dataset.off = off.has(el.dataset.theater) || wrongLength(el.dataset.runtime) ||
        (starredOnly && el.dataset.title !== undefined && !stars.has(el.dataset.title)) ||
        (!!query && el.dataset.title !== undefined && !plain(el.dataset.title).includes(query));
    });
    // Unhide every group before judging any, or the last view's hidden parents
    // make their times look unavailable.
    const groups = [...document.querySelectorAll('[data-group]')];
    groups.forEach(group => { group.hidden = false; });
    // Innermost first: a group is hidden when none of its times are showing.
    groups.reverse().forEach(group => {
      group.hidden = group.dataset.off === 'true' ||
        ![...group.querySelectorAll('[data-start]')].some(t => !t.closest('[hidden], [data-off="true"]'));
    });
    document.getElementById('empty').hidden = !!document.querySelector('main [data-group]:not([hidden])');
    jumpButtons.forEach(b => { b.disabled = !firstIn(b); });
    dayButtons.forEach(b => b.setAttribute('aria-pressed', !everyDay && b.dataset.pickDay === day));
    lengthButtons.forEach(b => b.setAttribute('aria-pressed', b.dataset.pickLength === length));
    theaterButtons.forEach(b => b.setAttribute('aria-pressed', !off.has(b.dataset.pickTheater)));
    starredButton.setAttribute('aria-pressed', starredOnly);
    starButtons.forEach(b => {
      const on = stars.has(b.dataset.star);
      b.hidden = false;
      b.textContent = on ? '★' : '☆';
      b.setAttribute('aria-pressed', on);
    });
  }

  dayButtons.forEach(b => b.addEventListener('click', () => {
    picked = b.dataset.pickDay;
    search.value = '';
    starredOnly = false;
    saveStars();
    share();
    apply();
  }));
  theaterButtons.forEach(b => b.addEventListener('click', () => {
    const name = b.dataset.pickTheater;
    off.has(name) ? off.delete(name) : off.add(name);
    try { localStorage.setItem('theatersOff', JSON.stringify([...off])); } catch (e) {}
    share();
    apply();
  }));
  document.querySelectorAll('[data-pick-all]').forEach(b => b.addEventListener('click', () => {
    off = new Set(b.dataset.pickAll === 'on' ? [] : theaterButtons.map(t => t.dataset.pickTheater));
    try { localStorage.setItem('theatersOff', JSON.stringify([...off])); } catch (e) {}
    share();
    apply();
  }));
  jumpButtons.forEach(b => b.addEventListener('click', () => {
    const row = firstIn(b).closest('li');
    // Stop just below the sticky filter bar.
    row.style.scrollMarginTop = `${document.getElementById('controls').offsetHeight}px`;
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    row.scrollIntoView({ behavior: calm ? 'auto' : 'smooth' });
  }));
  // Clicking the chosen length again clears it.
  lengthButtons.forEach(b => b.addEventListener('click', () => {
    length = b.dataset.pickLength === length ? null : b.dataset.pickLength;
    share();
    apply();
  }));
  search.addEventListener('input', () => { share(); apply(); });
  [tag, by].forEach(s => s && s.addEventListener('change', () => { share(); apply(); }));
  starButtons.forEach(b => b.addEventListener('click', () => {
    const title = b.dataset.star;
    stars.has(title) ? stars.delete(title) : stars.add(title);
    saveStars();
    apply();
  }));
  starredButton.addEventListener('click', () => {
    starredOnly = !starredOnly;
    saveStars();
    apply();
  });

  document.getElementById('controls').hidden = false;
  share();
  apply();
  // A tab left open keeps dropping showtimes as they start.
  setInterval(apply, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) apply(); });
})();
