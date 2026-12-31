/* Native Zensical navigation owns the handbook. Enhance desktop collapse and the outline. */
(() => {
  function setupLandingNavigation() {
    const toggle = document.querySelector('.landing-sidebar-toggle');
    if (!toggle || !toggle.hidden) return;
    const sidebar = document.getElementById(toggle.getAttribute('aria-controls'));
    const narrow = matchMedia('(max-width: 760px)');
    const preference = 'rf-landing-sidebar';
    function setExpanded(expanded) {
      const label = expanded ? 'Hide navigation' : 'Show navigation';
      sidebar.hidden = !expanded;
      toggle.setAttribute('aria-expanded', String(expanded));
      toggle.setAttribute('aria-label', label);
      toggle.title = label;
    }
    function restore() {
      setExpanded(!narrow.matches && sessionStorage.getItem(preference) !== 'collapsed');
    }
    restore();
    toggle.hidden = false;
    narrow.addEventListener('change', restore);
    toggle.addEventListener('click', () => {
      const expanded = sidebar.hidden;
      if (!narrow.matches) sessionStorage.setItem(preference, expanded ? 'expanded' : 'collapsed');
      setExpanded(expanded);
    });
  }

  function setupOutlineResize() {
    const handle = document.querySelector('.landing-outline-resize');
    if (!handle || !handle.hidden) return;
    const reading = handle.closest('.landing-reading');
    const storageKey = 'rf-handbook-outline-width';
    const minWidth = 156;
    const defaultWidth = Number.parseFloat(getComputedStyle(reading).getPropertyValue('--landing-outline-width'));
    let preferred = Number(sessionStorage.getItem(storageKey)) || defaultWidth;
    let width = preferred;
    let dragStart = null;

    function maxWidth() {
      return Math.max(minWidth, Math.min(380, Math.round(reading.clientWidth * 0.32)));
    }

    function applyWidth(value) {
      const max = maxWidth();
      width = Math.max(minWidth, Math.min(max, Math.round(value)));
      reading.style.setProperty('--outline-width', width + 'px');
      handle.setAttribute('aria-valuemin', String(minWidth));
      handle.setAttribute('aria-valuemax', String(max));
      handle.setAttribute('aria-valuenow', String(width));
      handle.setAttribute('aria-valuetext', width + ' pixels');
    }

    function saveWidth() {
      preferred = width;
      sessionStorage.setItem(storageKey, String(preferred));
    }

    handle.addEventListener('pointerdown', event => {
      if (!event.isPrimary || event.button !== 0) return;
      dragStart = { x: event.clientX, width };
      handle.setPointerCapture(event.pointerId);
      handle.classList.add('is-resizing');
    });
    handle.addEventListener('pointermove', event => {
      if (dragStart && handle.hasPointerCapture(event.pointerId)) {
        applyWidth(dragStart.width + dragStart.x - event.clientX);
      }
    });
    handle.addEventListener('lostpointercapture', () => {
      dragStart = null;
      handle.classList.remove('is-resizing');
      saveWidth();
    });
    handle.addEventListener('keydown', event => {
      const target = {
        ArrowLeft: width + 16,
        ArrowRight: width - 16,
        Home: minWidth,
        End: maxWidth(),
      }[event.key];
      if (target === undefined) return;
      event.preventDefault();
      applyWidth(target);
      saveWidth();
    });
    handle.addEventListener('dblclick', () => {
      applyWidth(defaultWidth);
      saveWidth();
    });

    applyWidth(preferred);
    handle.hidden = false;
    new ResizeObserver(() => {
      if (!dragStart) applyWidth(preferred);
    }).observe(reading);
  }

  function setupReleaseLink() {
    const actions = document.querySelector('.landing-toolbar-actions');
    const version = document.querySelector('meta[name="docs-version"]')?.content;
    const releases = document.querySelector('meta[name="docs-releases-url"]')?.content;
    if (!actions || !version || !releases || actions.querySelector('.docs-version')) return;

    const badge = document.createElement('a');
    badge.className = 'docs-version';
    badge.textContent = 'v' + version;
    badge.href = releases;
    badge.setAttribute('aria-label', 'Documentation for RFHTTPX ' + version + '; view releases');
    actions.append(badge);
  }

  function setup() {
    setupReleaseLink();
    setupLandingNavigation();
    setupOutlineResize();
    const article = document.querySelector('.md-content__inner');
    if (!article) return;

    const benefits = article.querySelector('#what-this-gives-you')?.nextElementSibling;
    if (benefits?.matches('ul')) benefits.classList.add('module-benefits');
  }

  setup();
  if (typeof document$ !== 'undefined') document$.subscribe(setup);
})();
