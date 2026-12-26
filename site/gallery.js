/* Picture gallery.
   A plain click on a linked picture opens it here, in the page. Everything else stays a normal link:
   right click, middle click, Cmd, Ctrl, Shift or Alt click, and every click when JavaScript is off.

   Markup: <a href="big.webp"><img src="small.webp" alt="..."></a>, nothing else.
   All the linked pictures of a page make one gallery. To keep some together, wrap them in an element
   with data-gallery. To leave a link alone, put data-gallery="off" on it or around it. */
(() => {
  'use strict';
  if (typeof HTMLDialogElement !== 'function' || !HTMLDialogElement.prototype.showModal) return;

  const FILE = /\.(?:avif|gif|jpe?g|png|svg|webp)$/i;
  const WORDS = {
    en: { box: 'Pictures', prev: 'Previous picture', next: 'Next picture', close: 'Close', more: 'Zoom in', less: 'Zoom out', of: 'of' },
    it: { box: 'Immagini', prev: 'Immagine precedente', next: 'Immagine successiva', close: 'Chiudi', more: 'Ingrandisci', less: 'Riduci', of: 'di' },
    es: { box: 'Imágenes', prev: 'Imagen anterior', next: 'Imagen siguiente', close: 'Cerrar', more: 'Ampliar', less: 'Reducir', of: 'de' }
  };
  const words = WORDS[document.documentElement.lang.slice(0, 2).toLowerCase()] || WORDS.en;
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  const ICONS = {
    prev: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7', close: 'M6 6l12 12M18 6L6 18',
    more: 'M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13M15.5 15.5L20 20M10.5 7.8v5.4M7.8 10.5h5.4',
    less: 'M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13M15.5 15.5L20 20M7.8 10.5h5.4'
  };

  let box, strip, number, said, keys;   // built the first time a picture is opened
  let sheets = [];               // one for each picture
  let at = 0;                    // the picture on screen
  let aim = null;                // where a smooth scroll is going
  let zoomed = false;
  let opener = null, openedAt = 0, width = 0, settle = 0;
  let drag = null, dragged = false, pressed = null;
  let last = null;               // the click that has closed the gallery: when and where
  let place = null;              // where the page was when the gallery opened
  let memory = null, later = 0;  // how the browser remembers the scroll position, to be put back

  const node = (tag, name) => { const el = document.createElement(tag); el.className = name; return el; };

  function setKey(button, icon, label) {
    let path = button.querySelector('path');
    if (!path) {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 24 24');
      svg.setAttribute('aria-hidden', 'true');
      path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      svg.append(path);
      button.append(svg);
    }
    path.setAttribute('d', ICONS[icon]);
    button.setAttribute('aria-label', label);
  }

  /* ---- which links are pictures ---- */

  function isPicture(link) {
    if (!(link instanceof HTMLAnchorElement) || link.hasAttribute('download')) return false;
    if (!link.querySelector('img') || link.closest('[data-gallery="off"]')) return false;
    return link.origin === location.origin && FILE.test(link.pathname);
  }

  const groupOf = link => link.parentElement && link.parentElement.closest('[data-gallery]');

  function pictures(link) {
    const group = groupOf(link);
    const seen = new Set();
    return [...(group || document).querySelectorAll('a[href]')].filter(a => {
      if (!isPicture(a) || groupOf(a) !== group || seen.has(a.href)) return false;
      // Of two links to the same file, the one that was clicked. Closed <details> and hidden copies stay out.
      if (a.href === link.href ? a !== link : a.checkVisibility && !a.checkVisibility()) return false;
      seen.add(a.href);
      return true;
    });
  }

  /* ---- one picture ---- */

  function sheet(link) {
    const thumb = link.querySelector('img');
    const el = node('figure', 'gallery-sheet');
    const stage = node('div', 'gallery-stage');
    const image = node('img', 'gallery-image');
    image.alt = thumb.alt;
    image.decoding = 'sync';   // no empty frame when the large file takes the place of the small one
    image.draggable = false;
    stage.append(image);
    el.append(stage);
    const figure = link.closest('figure');
    const text = figure && figure.querySelector('figcaption');
    let caption = null;
    if (text && text.innerText.trim()) {
      caption = node('figcaption', 'gallery-caption');
      caption.textContent = text.innerText.trim();
      el.append(caption);
    }
    return { link, thumb, el, stage, image, caption, size: null, whole: false, asked: false, times: 1 };
  }

  function take(s, img, whole) {
    const { stage } = s;
    const hold = zoomed && s === sheets[at]
      ? [(stage.scrollLeft + stage.clientWidth / 2) / stage.scrollWidth, (stage.scrollTop + stage.clientHeight / 2) / stage.scrollHeight] : null;
    s.size = [img.naturalWidth || img.width || 1200, img.naturalHeight || img.height || 900];
    s.whole = whole;
    s.el.classList.remove('is-waiting');
    s.image.src = img.currentSrc || img.src;
    fit(s);
    if (hold) {   // the large file has arrived while zoomed: same size, same place, only sharper
      stage.scrollLeft = hold[0] * stage.scrollWidth - stage.clientWidth / 2;
      stage.scrollTop = hold[1] * stage.scrollHeight - stage.clientHeight / 2;
    }
  }

  function load(s) {
    if (!s || s.asked) return;
    s.asked = true;
    const { thumb, link } = s;
    const vector = /\.svg$/i.test(link.pathname);
    const ready = thumb.complete && thumb.naturalWidth > 0;
    // With srcset the browser reports a corrected size, not the one of the file.
    const same = ready && !vector && thumb.currentSrc === link.href && !thumb.srcset && !thumb.closest('picture');
    s.el.classList.remove('is-missing');
    if (ready) take(s, thumb, same);
    else s.el.classList.add('is-waiting');
    if (same) return;
    const big = new Image();
    big.onload = () => take(s, big, !vector);
    big.onerror = () => {
      s.el.classList.remove('is-waiting');
      if (!ready) s.el.classList.add('is-missing');
      s.asked = false;   // coming back to this picture tries again
    };
    big.src = link.href;
  }

  // The size on screen: as large as the room allows, never larger than the file.
  function fit(s) {
    if (!s.size) return;
    const [w, h] = s.size;
    const css = getComputedStyle(s.el);
    const px = name => parseFloat(css[name]) || 0;
    const roomW = s.el.clientWidth - px('paddingLeft') - px('paddingRight');
    const roomH = s.el.clientHeight - px('paddingTop') - px('paddingBottom') - (s.caption ? s.caption.offsetHeight + px('rowGap') : 0);
    const shown = Math.min(Math.max(roomW, 48) / w, Math.max(roomH, 48) / h, s.whole ? 1 : Infinity);
    if (!zoomed || s !== sheets[at]) s.times = 1;
    else if (s.times === 1) s.times = 1 / shown > 1.25 ? Math.min(1 / shown, 3) : 2;
    s.image.style.width = Math.round(w * shown * s.times) + 'px';
    s.image.style.height = Math.round(h * shown * s.times) + 'px';
  }

  function zoom(on, x, y) {
    const s = sheets[at];
    if (!s || !s.size || on === zoomed) return;
    if (on) {
      aim = null;
      strip.scrollTo({ left: at * width, behavior: 'instant' });   // never zoom halfway between two pictures
    }
    const before = s.image.getBoundingClientRect();
    const px = x === undefined ? innerWidth / 2 : x;
    const py = y === undefined ? innerHeight / 2 : y;
    const fx = Math.min(1, Math.max(0, (px - before.left) / before.width));
    const fy = Math.min(1, Math.max(0, (py - before.top) / before.height));
    zoomed = on;
    box.classList.toggle('is-zoomed', on);
    s.el.classList.toggle('is-zoomed', on);
    fit(s);
    if (on) {   // the point under the pointer stays under the pointer
      const room = s.stage.getBoundingClientRect();
      s.stage.scrollLeft = s.image.offsetLeft + fx * s.image.offsetWidth - (px - room.left);
      s.stage.scrollTop = s.image.offsetTop + fy * s.image.offsetHeight - (py - room.top);
    }
    setKey(keys.zoom, on ? 'less' : 'more', on ? words.less : words.more);
  }

  /* ---- moving between pictures ---- */

  function update() {
    number.textContent = `${at + 1} ${words.of} ${sheets.length}`;
    said.textContent = `: ${sheets[at].image.alt}`;
    keys.prev.setAttribute('aria-disabled', String(at === 0));
    keys.next.setAttribute('aria-disabled', String(at === sheets.length - 1));
    sheets.forEach((s, i) => { s.el.inert = i !== at; });
    load(sheets[at]);
    load(sheets[at + 1]);
    load(sheets[at - 1]);
  }

  function goTo(i, still) {
    const to = Math.min(sheets.length - 1, Math.max(0, i));
    zoom(false);
    aim = to;
    strip.scrollTo({ left: to * strip.clientWidth, behavior: still || calm.matches ? 'instant' : 'smooth' });
    if (still || calm.matches) { at = to; aim = null; update(); }
  }

  const step = by => goTo((aim === null ? at : aim) + by);

  function onScroll() {
    if (!sheets.length || strip.clientWidth !== width) return;   // the window is being resized
    clearTimeout(settle);
    settle = setTimeout(() => { aim = null; }, 140);
    const i = Math.min(sheets.length - 1, Math.max(0, Math.round(strip.scrollLeft / width)));
    if (i !== at) { zoom(false); at = i; update(); }
  }

  function onResize() {
    if (!box.open) return;
    zoom(false);
    width = strip.clientWidth;
    sheets.forEach(fit);
    strip.scrollTo({ left: at * width, behavior: 'instant' });
  }

  function onKey(e) {
    e.stopPropagation();   // the page below may use the same keys
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (zoomed && way) {
      e.preventDefault();
      sheets[at].stage.scrollBy({ left: way[0] * 120, top: way[1] * 120, behavior: calm.matches ? 'instant' : 'smooth' });
    } else if (way && way[0]) {
      e.preventDefault();
      step(way[0]);
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      goTo(e.key === 'Home' ? 0 : sheets.length - 1);
    }
  }

  function onClick(e) {
    const elsewhere = pressed && pressed !== e.target;   // pressed here and let go there: selecting the caption, for one
    pressed = null;
    if (dragged) { dragged = false; return; }
    if (elsewhere || performance.now() - openedAt < 300) return;   // or the second half of a double click on the page
    if (Math.abs(strip.scrollLeft - at * width) > 2) return;       // still moving to the next picture
    if (e.target.classList.contains('gallery-image')) zoom(!zoomed, e.clientX, e.clientY);
    else if (e.target.closest('.gallery-caption')) return;
    else if (zoomed) zoom(false);
    else shut(e);
  }

  // The second half of a double click must not land on what is under the gallery.
  function shut(e) {
    if (e.detail > 0) last = { time: performance.now(), x: e.clientX, y: e.clientY };
    box.close();
  }

  // With a mouse, a zoomed picture is moved by dragging it. Touch and trackpad scroll it on their own.
  function onPointer(e) {
    if (e.type === 'pointerdown') {
      dragged = false;
      pressed = e.target;
      drag = zoomed && e.pointerType === 'mouse' && e.button === 0 && !e.ctrlKey ? { x: e.clientX, y: e.clientY } : null;
    } else if (e.type === 'pointermove' && drag) {
      if (!(e.buttons & 1)) { drag = null; return; }   // let go where the page could not see it
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!dragged && Math.hypot(dx, dy) < 5) return;
      dragged = true;
      sheets[at].stage.scrollBy({ left: -dx, top: -dy, behavior: 'instant' });
      drag = { x: e.clientX, y: e.clientY };
    } else if (e.type !== 'pointermove') {
      drag = null;
    }
  }

  /* ---- opening and closing ---- */

  function build() {
    if (box) {
      if (!box.isConnected) document.body.append(box);   // the site has replaced the page without reloading it
      return;
    }
    box = node('dialog', 'gallery');
    box.setAttribute('aria-label', words.box);
    strip = node('div', 'gallery-strip');
    strip.tabIndex = -1;
    strip.autofocus = true;   // the focus starts here, not on a button
    const bar = node('div', 'gallery-bar');
    const count = node('p', 'gallery-count');
    count.setAttribute('aria-live', 'polite');
    number = node('span', 'gallery-number');
    said = node('span', 'gallery-said');   // for screen readers only: which picture this is
    count.append(number, said);
    keys = {};
    for (const [name, icon, label] of [['prev', 'prev', words.prev], ['next', 'next', words.next], ['zoom', 'more', words.more], ['close', 'close', words.close]]) {
      const button = node('button', `gallery-key gallery-${name}`);
      button.type = 'button';
      setKey(button, icon, label);
      keys[name] = button;
    }
    bar.append(keys.prev, count, keys.next, keys.zoom, keys.close);
    box.append(strip, bar);
    document.body.append(box);

    keys.prev.addEventListener('click', () => step(-1));
    keys.next.addEventListener('click', () => step(1));
    keys.zoom.addEventListener('click', () => zoom(!zoomed));
    keys.close.addEventListener('click', shut);
    strip.addEventListener('click', onClick);
    strip.addEventListener('scroll', onScroll, { passive: true });
    strip.addEventListener('pointerdown', onPointer);
    for (const type of ['pointermove', 'pointerup', 'pointercancel']) box.addEventListener(type, onPointer);
    box.addEventListener('keydown', onKey);
    box.addEventListener('close', onClose);
    new ResizeObserver(onResize).observe(strip);
    // Back, on a phone, closes the gallery and leaves the page where it was.
    addEventListener('click', e => {
      if (last && e.detail > 0 && performance.now() - last.time < 500 && Math.hypot(e.clientX - last.x, e.clientY - last.y) < 40) {
        e.preventDefault();
        e.stopPropagation();
      }
    }, true);
    addEventListener('popstate', () => { if (box.open) box.close(); else settlePage(); });
  }

  function settlePage() {
    if (!place) return;
    const { x, y } = place;
    place = null;
    if (scrollX !== x || scrollY !== y) scrollTo({ left: x, top: y, behavior: 'instant' });
    later = setTimeout(() => { history.scrollRestoration = memory; memory = null; }, 400);   // the browser moves the page a moment after popstate
  }

  function open(link) {
    build();
    const links = pictures(link);
    if (!links.length) { location.assign(link.href); return; }
    sheets = links.map(sheet);
    at = Math.max(0, links.findIndex(a => a.href === link.href));
    aim = null;
    opener = link;
    strip.replaceChildren(...sheets.map(s => s.el));
    box.classList.toggle('is-single', sheets.length < 2);
    const root = document.documentElement;
    const bar = innerWidth - root.clientWidth;
    place = { x: scrollX, y: scrollY };
    if (bar > 0) root.style.paddingRight = bar + 'px';   // where scrollbars take room: no sideways jump
    root.classList.add('gallery-open');
    box.showModal();
    try {
      clearTimeout(later);
      if (memory === null) memory = history.scrollRestoration;
      history.scrollRestoration = 'manual';   // or a page opened at #section would jump back to it
      history.pushState({ ...(history.state && typeof history.state === 'object' ? history.state : {}), gallery: true }, '');
    } catch { /* some embedded pages forbid it: the gallery works, only Back does not close it */ }
    width = strip.clientWidth;
    openedAt = performance.now();
    strip.scrollTo({ left: at * width, behavior: 'instant' });
    update();
  }

  function onClose() {
    zoom(false);
    clearTimeout(settle);
    document.documentElement.classList.remove('gallery-open');
    document.documentElement.style.paddingRight = '';
    if (history.state && history.state.gallery) history.back();
    else settlePage();
    sheets = [];
    strip.replaceChildren();
    if (opener) opener.focus({ preventScroll: true });
    opener = null;
  }

  document.addEventListener('click', e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = e.target instanceof Element && e.target.closest('a[href]');
    if (!link || !isPicture(link)) return;
    e.preventDefault();
    open(link);
  });
})();
