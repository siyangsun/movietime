// Without JavaScript every day and theater is simply listed.
(function () {
  // Showtimes are New York wall-clock strings, so compare against New York "now".
  const now = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'America/New_York', dateStyle: 'short', timeStyle: 'short'
  }).format(new Date()).replace(' ', 'T');

  const age = Math.floor((Date.now() - new Date(document.body.dataset.built)) / 864e5);
  if (age >= 2) {
    const stale = document.getElementById('stale');
    stale.textContent = `These listings are ${age} days old. Check the theater before you go.`;
    stale.hidden = false;
  }

  const times = [...document.querySelectorAll('[data-start]')];
  times.forEach(t => { t.hidden = t.dataset.start < now; });

  const dayButtons = [...document.querySelectorAll('[data-pick-day]')];
  const theaterButtons = [...document.querySelectorAll('[data-pick-theater]')];
  // Store what's switched off, so newly added theaters show up by default.
  let off = new Set();
  try { off = new Set(JSON.parse(localStorage.getItem('theatersOff')) || []); } catch (e) {}

  const upcoming = times.filter(t => !t.hidden).map(t => t.dataset.start.slice(0, 10)).sort();
  let day = upcoming[0] || (dayButtons[0] && dayButtons[0].dataset.pickDay);

  function apply() {
    document.querySelectorAll('[data-day]').forEach(el => { el.dataset.off = el.dataset.day !== day; });
    document.querySelectorAll('[data-theater]').forEach(el => { el.dataset.off = off.has(el.dataset.theater); });
    // Innermost first: a group is hidden when none of its times are showing.
    [...document.querySelectorAll('[data-group]')].reverse().forEach(group => {
      group.hidden = group.dataset.off === 'true' ||
        ![...group.querySelectorAll('[data-start]')].some(t => !t.closest('[hidden], [data-off="true"]'));
    });
    document.getElementById('empty').hidden = !!document.querySelector('main [data-group]:not([hidden])');
    dayButtons.forEach(b => b.setAttribute('aria-pressed', b.dataset.pickDay === day));
    theaterButtons.forEach(b => b.setAttribute('aria-pressed', !off.has(b.dataset.pickTheater)));
  }

  dayButtons.forEach(b => b.addEventListener('click', () => { day = b.dataset.pickDay; apply(); }));
  theaterButtons.forEach(b => b.addEventListener('click', () => {
    const name = b.dataset.pickTheater;
    off.has(name) ? off.delete(name) : off.add(name);
    try { localStorage.setItem('theatersOff', JSON.stringify([...off])); } catch (e) {}
    apply();
  }));

  document.getElementById('controls').hidden = false;
  apply();
})();
