// Навмисно ES5: клієнт має працювати в старому браузері Android 8.1.
// Розмітка PDA приходить з /ui.json, тобто з config/ui/*.xml гри на комп'ютері.
(function () {
  'use strict';

  var say = window.PdaWords.word, unfold = window.PdaWords.unfold;

  var ui, windows, state = {}, timers = [], maps = [];
  var skin = null; // вигляд PDA іншої гри, ніж ТЧ: вкладки й корпус описує окремий файл, як cop.js
  // В апці сторінка працює без мережі: файли, дані гри й команди йдуть через window.PdaApp.
  var app = window.PdaApp, setup = app ? JSON.parse(app.setup()) : {}, book = null;
  var stage = byId('stage'), view = { k: 1, turned: false, w: 0, h: 0 };

  function byId(id) { return document.getElementById(id); }
  function num(value, other) { var n = parseFloat(value); return isNaN(n) ? other || 0 : n; }
  function each(list, fn) { for (var i = 0; list && i < list.length; i++) { fn(list[i], i); } }
  function kids(node, name) {
    var out = [];
    each(node && node.c, function (c) { if (c.t === name) { out.push(c); } });
    return out;
  }
  function find(node, path) {
    each(path.split('/'), function (name) { node = node && kids(node, name)[0]; });
    return node;
  }

  // Дотики. Коли телефон вертикальний, PDA повернуто на чверть оберту разом із координатами.

  function toStage(point) {
    return view.turned ? { x: point.clientY / view.k, y: (window.innerWidth - point.clientX) / view.k }
      : { x: point.clientX / view.k, y: point.clientY / view.k };
  }
  function origin(el) {
    var x = 0, y = 0;
    while (el && el !== stage) { x += el.offsetLeft; y += el.offsetTop; el = el.offsetParent; }
    return { x: x, y: y };
  }

  var grabbed = null;
  function grip(el, move) {
    // Тягнуть смугу прокрутки: move отримує точку відносно елемента.
    function at(event) {
      var p = toStage(event.touches ? event.touches[0] : event), o = origin(el);
      if (event.cancelable) { event.preventDefault(); }
      move(p.x - o.x, p.y - o.y);
    }
    el.className += ' grip';
    el.addEventListener('touchstart', at, { passive: false });
    el.addEventListener('touchmove', at, { passive: false });
    el.addEventListener('mousedown', function (event) { grabbed = at; at(event); });
  }
  window.addEventListener('mousemove', function (event) { if (grabbed) { grabbed(event); } });
  window.addEventListener('mouseup', function () { grabbed = null; });
  document.addEventListener('contextmenu', function (event) { event.preventDefault(); });

  // Малювання елементів гри

  function box(parent, x, y, w, h, css) {
    var el = document.createElement('div');
    el.style.left = x + 'px';
    el.style.top = y + 'px';
    if (w !== undefined && w !== null) { el.style.width = w + 'px'; }
    if (h !== undefined && h !== null) { el.style.height = h + 'px'; }
    if (css) { el.className = css; }
    if (parent) { parent.appendChild(el); }
    return el;
  }

  function region(name) { return ui.textures[name.replace(/\\/g, '/').toLowerCase()]; }
  function url(r) {
    return 'url("/tex?n=' + encodeURIComponent(r[0]) + '&r=' + r[1] + ',' + r[2] + ',' + r[3] + ',' + r[4] + '")';
  }

  function picture(parent, r, x, y, w, h) {
    // Без розмірів текстура малюється у власному розмірі, як це робить двигун.
    if (!r) { return box(parent, x, y, w || 0, h || 0); } // мод назвав текстуру, якої в нього немає
    var el = box(parent, x, y, w || r[3], h || r[4]);
    el.style.backgroundImage = url(r);
    if (w) { el.style.backgroundSize = '100% 100%'; }
    return el;
  }

  function inside(parent, r, x, y, w, h) {
    // Іконка чи портрет на відведеному місці: вписуємо цілком і посередині, пропорції картинки не міняємо.
    var k = Math.min(w / r[3], h / r[4]), a = r[3] * k, b = r[4] * k;
    if (Math.abs(w / h / (r[3] / r[4]) - 1) < 0.03) { return picture(parent, r, x, y, w, h); }
    return picture(parent, r, x + (w - a) / 2, y + (h - b) / 2, a, b);
  }

  function cutout(parent, r, part, x, y, w, h) {
    // Шматок текстури. Береться з цілої картинки, бо в офлайн-пакеті лежать лише картинки з розмітки гри.
    var el = box(parent, x, y, w, h), kx = w / part[2], ky = h / part[3];
    el.style.backgroundImage = url(r);
    el.style.backgroundSize = r[3] * kx + 'px ' + r[4] * ky + 'px';
    el.style.backgroundPosition = -part[0] * kx + 'px ' + -part[1] * ky + 'px';
  }

  function tile(parent, name, x, y, w, h, from) {
    var r = region(name);
    if (!r || w <= 0 || h <= 0) { return; }
    var el = box(parent, x, y, w, h);
    el.style.backgroundImage = url(r);
    if (from) { el.style.backgroundPosition = from; }
  }

  function place(parent, node, css) {
    var a = node.a;
    return box(parent, num(a.x), num(a.y), num(a.width), num(a.height), css);
  }

  function panel(parent, name, x, y, w, h) {
    // Рамка з дев'яти текстур: кути лишаються як є, решта повторюється.
    var el = box(parent, x, y, w, h), lt = region(name + '_lt');
    if (!lt) { return el; }
    var cw = Math.min(lt[3], w / 2), ch = Math.min(lt[4], h / 2);
    tile(el, name + '_back', cw, ch, w - 2 * cw, h - 2 * ch);
    tile(el, name + '_t', cw, 0, w - 2 * cw, ch);
    tile(el, name + '_b', cw, h - ch, w - 2 * cw, ch, 'bottom');
    tile(el, name + '_l', 0, ch, cw, h - 2 * ch);
    tile(el, name + '_r', w - cw, ch, cw, h - 2 * ch, 'right');
    tile(el, name + '_lt', 0, 0, cw, ch);
    tile(el, name + '_rt', w - cw, 0, cw, ch, 'right');
    tile(el, name + '_lb', 0, h - ch, cw, ch, 'left bottom');
    tile(el, name + '_rb', w - cw, h - ch, cw, ch, 'right bottom');
    return el;
  }
  function frame(parent, node) {
    var a = node.a;
    return panel(parent, find(node, 'texture').x, num(a.x), num(a.y), num(a.width), num(a.height));
  }

  function frameLine(parent, node) {
    var el = place(parent, node), name = find(node, 'texture').x, w = num(node.a.width);
    var b = region(name + '_b'), e = region(name + '_e');
    if (b && e) {
      tile(el, name + '_back', b[3], 0, w - b[3] - e[3], b[4]);
      tile(el, name + '_b', 0, 0, b[3], b[4]);
      tile(el, name + '_e', w - e[3], 0, e[3], e[4]);
    }
    return el;
  }

  function color(a, fallback) {
    if (!a || a.r === undefined) { return fallback || 'rgb(255,255,255)'; }
    return 'rgba(' + num(a.r) + ',' + num(a.g) + ',' + num(a.b) + ',' + (a.a === undefined ? 1 : num(a.a) / 255) + ')';
  }

  function fontOf(el, a) {
    var name = a && ui.fonts[a.font] ? a.font : 'letterica18', size = ui.fonts[name];
    el.style.fontFamily = '"pda-' + name + '","Arial Narrow","Roboto Condensed",sans-serif';
    el.style.fontSize = size + 'px';
    el.style.lineHeight = size + 'px';
  }

  function fill(el, text) {
    // Коди кольору гри: %c[a,r,g,b] і %c[default]; \n записано двома символами.
    el.textContent = '';
    var parts = String(text).replace(/\\n/g, '\n').split(/%c\[([^\]]*)\]/);
    each(parts, function (part, i) {
      if (i % 2 || !part) { return; }
      var span = document.createElement('span'), c = i && parts[i - 1].split(',');
      if (c && c.length === 4) { span.style.color = 'rgb(' + num(c[1]) + ',' + num(c[2]) + ',' + num(c[3]) + ')'; }
      span.textContent = part;
      el.appendChild(span);
    });
  }

  function label(parent, node, text, css) {
    // node: елемент із дочірнім <text>, який задає шрифт, колір і вирівнювання
    var t = find(node, 'text'), a = t ? t.a : {};
    var el = box(parent, num(node.a.x) + num(a.x), num(node.a.y) + num(a.y), num(node.a.width) || null, null, css || 'line');
    fontOf(el, a);
    el.style.color = color(a);
    if (a.align) { el.style.textAlign = { r: 'right', c: 'center' }[a.align] || 'left'; }
    fill(el, text === undefined || text === null ? (t && t.x) || '' : text);
    return el;
  }

  function decor(parent, node, name) {
    each(kids(node, name || 'auto_static'), function (item) {
      var t = find(item, 'texture'), r = t && region(t.x);
      if (r) {
        var clip = place(parent, item);
        clip.style.overflow = 'hidden';
        clip.style.pointerEvents = 'none';
        if (item.a.stretch === '1') { picture(clip, r, 0, 0, num(item.a.width), num(item.a.height)); }
        else { picture(clip, r, 0, 0); }
      } else if (find(item, 'text')) { label(parent, item); }
    });
  }

  function animation(parent, node) {
    if (!node) { return; }
    var a = node.a, r = region(find(node, 'texture').x);
    if (!r) { return; }
    var el = box(parent, num(a.x), num(a.y), num(a.width), num(a.height)), n = 0;
    el.style.backgroundImage = url(r);
    timers.push(setInterval(function () {
      if (document.hidden) { return; }
      n = (n + 1) % num(a.frames, 1);
      el.style.backgroundPosition = -(n % num(a.columns, 1)) * num(a.frame_width) + 'px '
        + -Math.floor(n / num(a.columns, 1)) * num(a.frame_height) + 'px';
    }, num(a.duration, 1000) / num(a.frames, 1)));
  }

  // Дотик виконує дію, довгий дотик показує підказку гри, як наведений курсор.
  var hintBox = null;
  function hideHint() { if (hintBox) { stage.removeChild(hintBox); hintBox = null; } }
  function showHint(el, text) {
    if (skin) { hideHint(); hintBox = skin.tip(stage, text, origin(el).x, origin(el).y, view.w); return; }
    var node = find(windows.hint_item, 'button_hint'), o = origin(el), d = node && find(node, 'description');
    hideHint();
    if (!d) { return; }
    // Гра малює підказку смужкою, а деякі моди рамкою, і тоді висоту задає рамка.
    var strip = find(node, 'frame_line'), edge = strip || find(node, 'frame_window');
    var words = box(null, num(d.a.x), num(d.a.y), null, null, 'line'), h = num((strip || !edge ? node : edge).a.height);
    fontOf(words, find(d, 'text').a);
    words.style.color = color(find(d, 'text').a);
    fill(words, text);
    stage.appendChild(words);
    var w = Math.max(70, words.offsetWidth + 2 * num(d.a.x));
    stage.removeChild(words);
    hintBox = box(stage, Math.max(0, Math.min(view.w - w, o.x)), o.y > 60 ? o.y - h - 14 : o.y + 34, w, h, 'over');
    if (edge) {
      edge = JSON.parse(JSON.stringify(edge));
      edge.a.width = w;
      (strip ? frameLine : frame)(hintBox, edge);
    }
    hintBox.appendChild(words);
    hintBox.style.animation = 'pda-hint .5s linear 1';
  }

  function tap(el, fn, css, hint) {
    // Звичайний дотик діє одразу. Підказка з'являється, коли палець тримають на місці,
    // і лишається до наступного звичайного дотику.
    var timer, held = false, from = null;
    el.className += ' tap' + (css ? ' ' + css : '');
    el.addEventListener('click', function (event) {
      if (held) { held = false; event.stopPropagation(); return; }
      if (hint) { hideHint(); }
      fn(event);
    });
    if (hint) {
      var press = function (event) {
        from = event.touches ? event.touches[0] : event;
        held = false;
        clearTimeout(timer);
        timer = setTimeout(function () { held = true; showHint(el, hint); }, 500);
      };
      var release = function (event) {
        clearTimeout(timer);
        if (!held) { return; }
        // Після утримання дотик не має перемикати вкладку.
        if (event.type === 'touchend' && event.cancelable) { event.preventDefault(); held = false; }
      };
      el.addEventListener('touchstart', press, { passive: true });
      el.addEventListener('touchend', release);
      el.addEventListener('touchcancel', release);
      el.addEventListener('touchmove', function (event) {
        var to = event.touches[0];
        if (Math.abs(to.clientX - from.clientX) + Math.abs(to.clientY - from.clientY) > 10) { clearTimeout(timer); }
      }, { passive: true });
      el.addEventListener('mousedown', press);
      el.addEventListener('mouseup', release);
      el.addEventListener('mouseleave', release);
    }
    return el;
  }

  function imageButton(parent, node, fn, css, name) {
    if (!node) { return null; }
    name = name || find(node, 'texture').x;
    var el = place(parent, node), normal = region(name + '_e') || region(name), pressed = region(name + '_t') || normal;
    if (!normal) { return el; }
    el.press = function (on) {
      var r = on ? pressed : normal;
      el.pressed = on;
      el.style.backgroundImage = url(r);
      el.style.backgroundRepeat = 'no-repeat';
      el.style.width = r[3] + 'px';
      el.style.height = r[4] + 'px';
    };
    el.press(false);
    return tap(el, function (event) {
      event.stopPropagation();
      // Кнопка з check_mode лишається натиснутою, решта лише блимає.
      if (node.a.check_mode !== '1') {
        el.press(true);
        setTimeout(function () { el.press(false); }, 150);
      }
      fn(el);
    }, css, node.a.hint);
  }

  // Ряд вкладок. З позначками гра сама розставляє назви впритул: позначка, назва, «//».
  function tabs(parent, node, onSelect, sign) {
    var bar = place(parent, node), buttons = [], at = null;
    function select(index) {
      each(buttons, function (b, i) { b.el.style.color = i === index ? b.on : b.off; });
      onSelect(index);
    }
    each(kids(node, 'button'), function (button, i) {
      var c = find(button, 'text_color'), y = num(button.a.y), h = num(button.a.height), mark = null, el;
      if (sign) {
        if (at === null) { at = num(button.a.x); }
        if (i) {
          var gap = label(bar, button, '//');
          gap.style.left = at + 'px';
          gap.style.width = 'auto';
          gap.style.color = 'rgb(90,90,90)';
          at += gap.offsetWidth;
        }
        mark = box(bar, at, y + Math.floor((h - 11) / 2), 9, 11);
        at += 12;
      }
      el = label(bar, button);
      if (sign) {
        el.style.left = at + 'px';
        el.style.width = 'auto';
        at += el.offsetWidth + 3;
      }
      el.style.height = Math.max(h, 18) + 'px';
      buttons.push({ el: el, mark: mark, on: color(find(c, 't').a), off: color(find(c, 'e').a) });
      tap(el, function () { select(i); }, '', button.a.hint);
    });
    select.width = at;
    select.signs = function (fresh) {
      each(buttons, function (b, i) { b.mark.style.backgroundImage = url(region(fresh(i) ? sign[0] : sign[1])); });
    };
    return select;
  }
  function only(node, numbers) {
    // Ті самі вкладки, але лише з переліченими номерами.
    if (!numbers) { return node; }
    var copy = JSON.parse(JSON.stringify(node)), buttons = kids(copy, 'button'), first = buttons[0].a.x;
    copy.c = copy.c.filter(function (c) { return c.t !== 'button' || numbers.indexOf(buttons.indexOf(c)) >= 0; });
    kids(copy, 'button')[0].a.x = first;
    return copy;
  }
  function signTextures(w) {
    return [find(w, 'updated_section_static/texture').x, find(w, 'old_section_static/texture').x];
  }

  // Смуга прокрутки з текстур гри. get() дає [зсув, видима частина, уся довжина].

  function scrollbar(parent, x, y, length, flat, always, get, set) {
    var skin = find(windows.scroll_bar, 'pda'), side = flat ? 'height' : 'width';
    var first = region(find(skin, flat ? 'left_arrow/texture_e' : 'up_arrow/texture_e').x);
    var last = region(find(skin, flat ? 'right_arrow/texture_e' : 'down_arrow/texture_e').x);
    var back = find(skin, flat ? 'back/texture' : 'back_v/texture').x, thumb = region(find(skin, flat ? 'box/texture' : 'box_v/texture').x);
    var thick = num(skin.a.height, 17), bar = flat ? box(parent, x, y, length, thick) : box(parent, x, y, thick, length);
    var a = flat ? first[3] : first[4], b = flat ? last[3] : last[4], room = length - a - b, handle, size = 0;
    if (flat) { tile(bar, back, a, 0, room, thick); } else { tile(bar, back, 0, a, thick, room); }
    handle = flat ? picture(bar, thumb, a, 0, 20, thick) : picture(bar, thumb, 0, a, thick, 20);
    function drag(px, py) {
      var g = get(), free = room - size;
      if (free > 0) { set(((flat ? px : py) - a - size / 2) / free * (g[2] - g[1])); }
    }
    grip(flat ? box(bar, a, -6, room, thick + 12) : box(bar, -8, a, thick + 16, room), flat
      ? function (px) { drag(px + a, 0); } : function (px, py) { drag(0, py + a); });
    tap(picture(bar, first, 0, 0), function () { var g = get(); set(g[0] - g[1] / 4); }, flat ? '' : 'thin-tap');
    tap(flat ? picture(bar, last, length - b, 0) : picture(bar, last, 0, length - b), function () { var g = get(); set(g[0] + g[1] / 4); }, flat ? '' : 'thin-tap');
    bar.style[side] = thick + 'px';
    return function () {
      var g = get(), extra = g[2] - g[1], shown = extra > 1;
      bar.style.display = shown || always ? '' : 'none';
      handle.style.display = shown ? '' : 'none';
      size = Math.max(20, Math.min(room, room * g[1] / g[2]));
      handle.style[flat ? 'width' : 'height'] = size + 'px';
      handle.style[flat ? 'left' : 'top'] = a + (shown ? (room - size) * Math.max(0, Math.min(1, g[0] / extra)) : 0) + 'px';
    };
  }

  function fling(pad) {
    // У поверненому вигляді список гортає сама сторінка: браузери по-різному рахують напрямок пальця.
    var y, at, speed = 0, frame = null;
    function step() {
      pad.scrollTop += speed * 16;
      speed *= 0.95;
      frame = Math.abs(speed) > 0.02 ? requestAnimationFrame(step) : null;
    }
    pad.style.touchAction = 'none';
    pad.addEventListener('touchstart', function (event) {
      // Живе оновлення може прибрати рядок з-під пальця, тому слухаємо сам рядок, а не список.
      var el = event.target;
      function move(e) {
        var to = toStage(e.touches[0]).y, now = Date.now();
        speed = speed * 0.3 + (y - to) / Math.max(1, now - at) * 0.7;
        pad.scrollTop += y - to;
        y = to; at = now;
        if (e.cancelable) { e.preventDefault(); }
        e.stopPropagation();
      }
      function end() {
        el.removeEventListener('touchmove', move);
        el.removeEventListener('touchend', end);
        el.removeEventListener('touchcancel', end);
        if (Date.now() - at < 80 && Math.abs(speed) > 0.05) { frame = requestAnimationFrame(step); }
      }
      cancelAnimationFrame(frame);
      speed = 0;
      y = toStage(event.touches[0]).y;
      at = Date.now();
      el.addEventListener('touchmove', move, { passive: false });
      el.addEventListener('touchend', end);
      el.addEventListener('touchcancel', end);
    }, { passive: true });
  }

  function scroller(parent, a) {
    var x = num(a.x), y = num(a.y), w = num(a.width), h = num(a.height), up = num(a.top_indent), left = num(a.left_ident);
    var pad = box(parent, x + left, y + up, w - 17 - left - num(a.right_ident), h - up - num(a.bottom_indent), 'scroll');
    var body = document.createElement('div');
    body.className = 'flow';
    pad.appendChild(body);
    function get() { return [pad.scrollTop, pad.clientHeight, pad.scrollHeight]; }
    function set(to) { pad.scrollTop = to; }
    var draw = skin ? skin.scrollbar(parent, x + w - 17, y, h, get, set)
      : scrollbar(parent, x + w - 17, y, h, false, a.always_show_scroll === '1', get, set);
    pad.addEventListener('scroll', function () { more(pad.scrollTop); draw(); });
    if (view.turned) { fling(pad); }
    function more(top) {
      // Довгий список малюється частинами, на екран наперед: сотні рядків одразу старий телефон не тягне.
      while (list.rest.length && body.offsetHeight < top + 3 * pad.clientHeight) { each(list.rest.splice(0, 10), list.draw); }
    }
    var list = { body: body, view: pad, top: null, rest: [], refresh: function () {
      var top = list.top;
      more(top === null ? pad.scrollTop : top);
      if (top !== null) { pad.scrollTop = top; list.top = null; }
      draw();
    } };
    return list;
  }

  function clear(list, home) {
    // Живе оновлення не має збивати прокрутку.
    list.top = home ? 0 : list.view.scrollTop;
    list.body.textContent = '';
    list.rest = [];
  }
  function rows(list, items, draw) {
    list.rest = (items || []).slice();
    list.draw = draw;
  }
  function row(list, height) {
    var el = document.createElement('div');
    el.className = 'in';
    if (height) { el.style.height = height + 'px'; }
    list.body.appendChild(el);
    return el;
  }
  function paragraph(list, text, node, css, tag) {
    var el = row(list), font = node && find(node, tag || 'text'), a = font ? font.a : {};
    fontOf(el, a);
    el.style.color = color(a);
    if (node) { el.style.paddingLeft = num(node.a.x) + 'px'; }
    el.className += ' ' + (css || 'text');
    fill(el, text);
    return el;
  }
  function article(list, item, tag) {
    // Картинка посередині, текст одразу під нею. Дрібні картинки збільшуємо до 65 за довшою стороною,
    // а без картинки лишає замість неї порожнє місце з розмітки.
    var node = find(windows.encyclopedia_item, tag + '/objective_item'), at = find(node, 'image').a, im = item.image;
    var k = im ? Math.max(1, 65 / Math.max(im[3], im[4])) : 1, w = im ? im[3] * k : num(at.width), h = im ? im[4] * k : num(at.height);
    var place = row(list, num(at.y) + h);
    if (im) { picture(place, im, Math.max(0, (num(node.a.width) - w) / 2), num(at.y), w, h); }
    paragraph(list, item.text, find(node, 'text_cont'));
  }

  // Карта

  function MapView(parent, a, old) {
    var self = this;
    this.w = num(a.width);
    this.h = num(a.height);
    this.el = box(parent, num(a.x), num(a.y), this.w, this.h, 'map');
    this.world = box(this.el, 0, 0, 0, 0, 'world');
    this.marks = box(this.el, 0, 0, 0, 0);
    var g = ui.maps.global_map.bound;
    this.size = [g[2] - g[0], g[3] - g[1]];
    this.min = Math.max(this.w / this.size[0], this.h / this.size[1]) /* карта завжди заповнює вікно */;
    this.scale = old ? old.scale : 2.2;
    this.center = old ? old.center : [this.size[0] / 2, this.size[1] / 2];
    if (book && !old) { this.scale = this.min; }
    this.follow = old ? old.follow : !book;
    this.pin = old ? old.pin : null;
    this.images = {};
    this.spots = [];
    this.arrows = [];
    picture(this.world, ui.maps.global_map.texture, 0, 0, this.size[0], this.size[1]);
    each(Object.keys(ui.maps), function (name) {
      var m = ui.maps[name];
      if (m.global) {
        self.images[name] = box(self.world, m.global[0], m.global[1], m.global[2] - m.global[0], m.global[3] - m.global[1]);
        self.images[name].style.display = 'none';
        if (tiny(name)) {
          // Браузер округлює розміри до цілих пікселів ще до масштабування, і план завширшки у два пікселі втрачав би форму.
          var st = self.images[name].style, g = m.global, times = 512 / Math.max(g[2] - g[0], g[3] - g[1]);
          st.left = st.top = '0px';
          st.width = (g[2] - g[0]) * times + 'px';
          st.height = (g[3] - g[1]) * times + 'px';
          st.transformOrigin = '0 0';
          st.transform = 'translate(' + g[0] + 'px,' + g[1] + 'px) scale(' + 1 / times + ')';
        }
      }
    });
    this.pieces = [];
    each(Object.keys(ui.maps), function (name) {
      // Велика карта має ще й детальні шматки. Вони з'являються зблизька й лише там, куди дивляться.
      var m = ui.maps[name], t = m.global && m.tiles;
      each(t && t.parts, function (r) {
        var kx = (m.global[2] - m.global[0]) / t.size[0], ky = (m.global[3] - m.global[1]) / t.size[1];
        self.pieces.push({ from: t.from, r: r, el: null, at: [m.global[0] + r[1] * kx, m.global[1] + r[2] * ky, r[3] * kx, r[4] * ky] });
      });
    });
    this.tool = null;
    this.moved = [];
    this.touch();
    maps.push(this);
  }
  each([['mousemove', 'drag'], ['mouseup', 'drop']], function (pair) {
    window.addEventListener(pair[0], function (event) { each(maps, function (map) { map[pair[1]](event); }); });
  });

  MapView.prototype.max = function () {
    // Підземелля на глобальній карті крихітні, тому для них дозволено більший масштаб.
    var m = ui.maps[this.level()], limit = ui.maps.global_map.max_zoom;
    return m && m.global ? Math.max(limit, 1.5 * this.w / (m.global[2] - m.global[0])) : limit;
  };
  // В енциклопедії гравця немає, тому рівень вибирають самі.
  MapView.prototype.level = function () { return book ? this.place : state.level; };
  MapView.prototype.go = function (level) {
    // Рівень на все вікно карти.
    var g = ui.maps[level].global;
    this.place = level;
    this.follow = false;
    this.scale = Math.min(this.w / (g[2] - g[0]), this.h / (g[3] - g[1]));
    this.center = [(g[0] + g[2]) / 2, (g[1] + g[3]) / 2];
    this.draw();
  };
  function tiny(level) { var g = ui.maps[level].global; return g[2] - g[0] < 10; }
  function below(level, here) {
    // Два рівні ЧАЕС лежать на одному місці, видно лише один.
    return level === 'l12_stancia_2' ? here !== level : level === 'l12_stancia' && here === 'l12_stancia_2';
  }

  function toGlobal(level, x, z) {
    var m = ui.maps[level];
    if (!m || !m.global) { return null; }
    var b = m.bound, g = m.global;
    return [g[0] + (x - b[0]) / (b[2] - b[0]) * (g[2] - g[0]), g[1] + (b[3] - z) / (b[3] - b[1]) * (g[3] - g[1])];
  }

  MapView.prototype.draw = function () {
    var s = this.scale = Math.max(this.min, Math.min(this.max(), this.scale)), self = this;
    var c = this.center, busy = false;
    var hw = this.w / 2 / s, hh = this.h / 2 / s;
    c[0] = Math.max(hw, Math.min(this.size[0] - hw, c[0]));
    c[1] = Math.max(hh, Math.min(this.size[1] - hh, c[1]));
    var left = this.w / 2 - c[0] * s, top = this.h / 2 - c[1] * s;
    this.world.style.transform = 'translate(' + left + 'px,' + top + 'px) scale(' + s + ')';
    each(Object.keys(this.images), function (name) {
      var g = ui.maps[name].global, el = self.images[name], w = (g[2] - g[0]) * s;
      var here = self.level(), twin = book ? below(name, here) : name === 'l12_stancia_2' && here !== name;
      var seen = w > 40 && !twin && (!tiny(name) || name === here) && left + g[2] * s > 0 && left + g[0] * s < self.w
        && top + g[3] * s > 0 && top + g[1] * s < self.h;
      if (seen && ui.maps[name].texture && !el.style.backgroundImage) { el.style.backgroundImage = url(ui.maps[name].texture); }
      el.style.display = seen ? '' : 'none';
    });
    each(this.pieces, function (p) {
      var x = left + p.at[0] * s, y = top + p.at[1] * s;
      var seen = s >= p.from && x < self.w && y < self.h && x + p.at[2] * s > 0 && y + p.at[3] * s > 0;
      if (seen && !p.el) {
        // Запас на піксель ховає шви.
        p.el = box(self.world, p.at[0], p.at[1], p.at[2] + 0.4, p.at[3] + 0.4);
        p.el.style.backgroundImage = url(p.r);
      } else if (!seen && p.el) {
        self.world.removeChild(p.el);
        p.el = null;
      }
    });
    each(this.spots, function (spot) {
      // Мітки, що ростуть із картою, у підземеллях із їхнім масштабом закрили б усе, а на загальному плані зникли б.
      var k = !spot.def.scale ? 1 : Math.max(book ? 14 / spot.def.w : 0, Math.min(spot.def.most || ui.maps.global_map.max_zoom, s));
      var w = spot.def.w * k, h = spot.def.h * k, x = left + spot.at[0] * s, y = top + spot.at[1] * s;
      var shown = x > -40 && y > -40 && x < self.w + 40 && y < self.h + 40 && !self.hidden(spot);
      if (spot.shown !== shown) {
        // Елемент з'являється разом із міткою: в енциклопедії їх сотні, а видно одразу небагато.
        spot.shown = shown;
        if (!spot.el && shown) { spot.el = spotBox(self.marks, spot.def); }
        if (spot.el) { spot.el.style.display = shown ? '' : 'none'; }
      }
      if (!shown) { return; }
      var st = spot.el.style;
      if (spot.def.pulse && !book && !pulsed[spot.key]) {
        // Нова мітка один раз пульсує, коли вперше потрапляє на екран.
        pulsed[spot.key] = Date.now();
      }
      var grow = spot.def.pulse && !book ? pulseAt(spot.def.pulse, Date.now() - pulsed[spot.key]) : 0;
      if (grow) { busy = true; }
      k = grow || 1;
      if (!spot.def.stretch) { w = spot.def.texture[3]; h = spot.def.texture[4]; }
      w *= k;
      h *= k;
      st.width = w + 'px';
      st.height = h + 'px';
      st.transform = 'translate(' + (x - w / 2) + 'px,' + (y - h / 2) + 'px)'
        + (spot.def.angle ? ' rotate(' + spot.def.angle + 'deg)' : '') + (spot.def.heading && spot.turn !== undefined ? ' rotate(' + spot.turn + 'deg)' : '');
    });
    each(this.arrows, function (arrow) { self.point(arrow, left, top); });
    this.say(left, top);
    each(this.moved, function (fn) { fn(); });
    if (busy && !this.pulsing && this.w) {
      this.pulsing = true;
      setTimeout(function () { self.pulsing = false; if (maps.indexOf(self) >= 0) { self.draw(); } }, 40);
    }
  };

  MapView.prototype.hidden = function (spot) {
    var here = this.level();
    return book && spot.level !== here && (tiny(spot.level) || below(spot.level, here));
  };
  function spotBox(parent, def) {
    var el = box(parent, 0, 0);
    // Складена мітка має кілька шарів, місце кожного подано у відсотках.
    each(def.layers || [{ texture: def.texture, at: [0, 0, 100, 100] }], function (layer) {
      var st = def.layers ? box(el, 0, 0).style : el.style;
      st.backgroundImage = url(layer.texture);
      st.backgroundSize = '100% 100%';
      if (def.layers) { each(['left', 'top', 'width', 'height'], function (key, i) { st[key] = layer.at[i] + '%'; }); }
    });
    return el;
  }

  // Коли яка мітка вперше з'явилася. Живе довше за карту: поворот екрана не має запускати пульсування знову.
  var pulsed = {};
  function pulseAt(pulse, ms) {
    var t = ms / 1000 / pulse.time, keys = pulse.keys;
    for (var i = 1; i < keys.length; i++) {
      if (t < keys[i][0]) {
        return keys[i - 1][1] + (keys[i][1] - keys[i - 1][1]) * (t - keys[i - 1][0]) / (keys[i][0] - keys[i - 1][0]);
      }
    }
    return 0;
  }

  var MIDDLE = 0.73; // верхня половина текстури стрілки ТЧ порожня, тому її середина нижче; інша гра каже свою
  MapView.prototype.point = function (arrow, left, top) {
    // Стрілка веде до переходу, через який лежить шлях, а на своєму рівні до самої цілі.
    // Перехід видно: стрілка стоїть на ньому й показує, куди йти далі. Не видно: вона на краю карти.
    var s = this.scale, w = this.w, h = this.h, spot = arrow.spot, def = spot.def, st = arrow.el.style, way = arrow.way;
    var r = def.arrow.texture, k = def.scale ? s : 1, hw = def.w * k / 2, hh = def.h * k / 2;
    var x = left + spot.at[0] * s, y = top + spot.at[1] * s, seen = x + hw > 5 && y + hh > 5 && x - hw < w - 5 && y - hh < h - 5;
    if (way) { x = left + way.at[0] * s; y = top + way.at[1] * s; }
    var cx = w / 2, cy = h / 2, dx = x - cx, dy = y - cy, ax = cx - r[4] / 3, ay = cy - r[4] / 3;
    var inside = Math.min(ax - Math.abs(dx), ay - Math.abs(dy));
    st.display = seen && (!way || inside < 0) ? 'none' : '';
    if (st.display) { return; }
    var turn = Math.atan2(dx, -dy) * 180 / Math.PI;
    if (inside < 0) {
      var part = Math.min(dx ? ax / Math.abs(dx) : 1e9, dy ? ay / Math.abs(dy) : 1e9);
      dx *= part;
      dy *= part;
    } else {
      // Біля краю поворот міняється поступово, тому на межі стрілка не стрибає.
      var d = (way.turn - turn) % 360;
      d = d > 180 ? d - 360 : d < -180 ? d + 360 : d;
      turn += d * Math.min(1, inside / 40);
    }
    st.transform = 'translate(' + (cx + dx - r[3] / 2) + 'px,' + (cy + dy - r[4] * (def.arrow.middle || MIDDLE)) + 'px) rotate(' + turn + 'deg)';
  };

  function wayOf(way) {
    // Перехід і напрям від нього до місця, куди він веде.
    var at = way && toGlobal(state.level, way.at[0], way.at[1]), next = at && toGlobal(way.level, way.next[0], way.next[1]);
    return next ? { at: at, turn: Math.atan2(next[0] - at[0], at[1] - next[1]) * 180 / Math.PI } : null;
  }

  function arrowBox(parent, arrow) {
    var el = box(parent, 0, 0, arrow.texture[3], arrow.texture[4], 'over'), c = arrow.color;
    el.style.zIndex = 4;
    el.style.transformOrigin = '50% ' + (arrow.middle || MIDDLE) * 100 + '%';
    if (Math.min(c[0], c[1], c[2]) > 240) { el.style.backgroundImage = url(arrow.texture); return el; }
    // Фарбована стрілка: форма з текстури, колір із розмітки.
    el.style.backgroundColor = 'rgb(' + c.join() + ')';
    el.style.webkitMaskImage = url(arrow.texture);
    return el;
  }

  MapView.prototype.setSpots = function () {
    var self = this;
    each(this.arrows, function (arrow) { self.el.removeChild(arrow.el); });
    this.marks.textContent = '';
    this.spots = [];
    this.arrows = [];
    function add(type, at, hint) {
      var def = ui.spots[type];
      if (!def || !at) { return null; }
      var spot = { def: def, at: at, el: null, text: hint || def.hint };
      self.spots.push(spot);
      return spot;
    }
    var keys = {};
    each(state.locations, function (l) {
      if (self.wanted && !self.wanted(l)) { return; }
      var spot = add(l.type, toGlobal(l.level, l.position[0], l.position[1]), l.hint);
      if (!spot) { return; }
      spot.key = l.type + ':' + l.object;
      spot.level = l.level;
      keys[spot.key] = true;
      if (!l.arrow || !spot.def.arrow) { return; }
      add('border', spot.at, '');
      self.arrows.push({ spot: spot, el: arrowBox(self.el, spot.def.arrow), way: wayOf(l.way) });
    });
    each(this.extra && this.extra(), function (x) {
      var spot = add(x[0], toGlobal(x[1], x[2], x[3]), x[4]);
      if (spot) { spot.level = x[1]; }
    });
    each(Object.keys(pulsed), function (key) { if (!keys[key]) { delete pulsed[key]; } });
    var m = state.motion;
    this.me = [];
    if (m && toGlobal(state.level, 0, 0)) {
      this.target = toGlobal(state.level, m.position[0], m.position[2]);
      this.now = this.target.slice();
      each(m.heading === null ? ['actor_location'] : ['actor_location', 'actor_location_p'], function (type) {
        var spot = add(type, self.now, ui.words.st_map_actor);
        if (spot) { spot.key = 'me'; spot.turn = m.heading; self.me.push(spot); }
      });
      if (this.follow) { this.center = this.now.slice(); }
    }
    this.draw();
  };

  MapView.prototype.move = function () {
    var m = state.motion, self = this;
    if (!m || !this.me || !this.me.length) { this.setSpots(); return; }
    this.target = toGlobal(state.level, m.position[0], m.position[2]);
    if (!this.target) { return; }
    each(this.me, function (spot) { spot.turn = m.heading; });
    if (!this.moving) {
      this.moving = true;
      // Гра надсилає позицію п'ять разів на секунду, між ними мітка рухається плавно.
      (function step() {
        var dx = self.target[0] - self.now[0], dy = self.target[1] - self.now[1];
        var far = Math.abs(dx) + Math.abs(dy);
        var k = far > 20 || far * self.scale < 0.3 ? 1 : 0.25;
        self.now[0] += dx * k;
        self.now[1] += dy * k;
        if (self.follow) { self.center = self.now.slice(); }
        self.draw();
        if (k < 1) { requestAnimationFrame(step); } else { self.moving = false; }
      }());
    }
  };

  MapView.prototype.say = function (left, top) {
    // Відкритий підпис мітки: рамка завширшки 210, висота за текстом. Їздить разом із міткою.
    var pin = this.pin, spot = pin, self = this, key = pin && pin.key + '|' + pin.text;
    if (pin && !pin.place) {
      spot = null;
      each(this.spots, function (s) { if (s.key === pin.key) { spot = s; } });
      if (!spot) { this.pin = pin = null; }
    }
    if (this.hint && (!pin || this.hint.key !== key)) { this.el.removeChild(this.hint.el); this.hint = null; }
    if (!pin) { return; }
    if (!this.hint) {
      var node = find(windows.hint_item, 'hint_item'), d = node && find(node, 'description');
      if (!d) { return; }
      var words = label(this.el, d, pin.text, 'text'), w = num(node.a.width), h = words.offsetHeight + 20;
      this.el.removeChild(words);
      this.hint = { key: key, w: w, h: h, el: panel(this.el, find(node, 'frame/texture').x, 0, 0, w, h) };
      this.hint.el.className = 'over';
      this.hint.el.appendChild(words);
    }
    var x = left + spot.at[0] * this.scale, y = top + spot.at[1] * this.scale, st = this.hint.el.style;
    st.display = x < 0 || y < 0 || x > this.w || y > this.h ? 'none' : '';
    st.left = Math.max(0, Math.min(self.w - this.hint.w, x + 12)) + 'px';
    st.top = Math.max(0, y > this.hint.h + 12 ? y - this.hint.h - 12 : Math.min(self.h - this.hint.h, y + 16)) + 'px';
  };

  MapView.prototype.tap = function (x, y) {
    // Дотик до мітки показує її підпис, повторний дотик ховає. На загальній карті так само з назвою рівня.
    if (this.tool) { this.zoom(this.tool === 'in' ? 1.5 : 1 / 1.5, x, y, true); return; }
    var self = this, s = this.scale, best = null, near = 34;
    var gx = this.center[0] + (x - this.w / 2) / s, gy = this.center[1] + (y - this.h / 2) / s;
    each(this.spots, function (spot) {
      var d = Math.sqrt(Math.pow(spot.at[0] - gx, 2) + Math.pow(spot.at[1] - gy, 2)) * s;
      if (d < near && spot.key && spot.text && !self.hidden(spot)) { near = d; best = { key: spot.key, text: spot.text }; }
    });
    if (!best && s <= this.min * 1.01 && Object.keys(ui.maps).length > 2) {
      each(Object.keys(ui.maps), function (key) {
        var g = ui.maps[key].global;
        if (g && gx > g[0] && gx < g[2] && gy > g[1] && gy < g[3]) {
          best = { key: key, text: ui.maps[key].name, place: true, at: [(g[0] + g[2]) / 2, (g[1] + g[3]) / 2] };
        }
      });
    }
    if (!best) { return; }
    this.pin = this.pin && this.pin.key === best.key ? null : best;
    this.draw();
  };

  MapView.prototype.show = function (type, object) {
    // Показує мітку завдання посередині карти.
    var self = this, found = false;
    each(state.locations, function (l) {
      var at = l.type === type && l.object === object && toGlobal(l.level, l.position[0], l.position[1]);
      if (!at) { return; }
      if (book && self.place !== l.level) { self.go(l.level); }
      self.follow = false;
      self.center = at;
      found = true;
    });
    if (found) { this.scale = Math.max(this.scale, 2.2); this.draw(); }
    return found;
  };

  MapView.prototype.zoom = function (k, px, py, aim) {
    // Точка під пальцями лишається на місці.
    if (aim) { this.follow = false; }
    if (this.follow || px === undefined) { px = this.w / 2; py = this.h / 2; }
    var before = this.scale, gx = this.center[0] + (px - this.w / 2) / before, gy = this.center[1] + (py - this.h / 2) / before;
    this.scale = Math.max(this.min, Math.min(this.max(), before * k));
    this.center = [gx - (px - this.w / 2) / this.scale, gy - (py - this.h / 2) / this.scale];
    this.draw();
  };

  MapView.prototype.toActor = function () {
    this.follow = true;
    if (this.scale < 1) { this.scale = 2.2; }
    if (this.now) { this.center = this.now.slice(); }
    this.draw();
  };

  MapView.prototype.toGlobalMap = function () {
    this.follow = false;
    this.scale = this.min;
    this.center = [this.size[0] / 2, this.size[1] / 2];
    this.draw();
  };

  MapView.prototype.touch = function () {
    var self = this, last = null, still = null;
    function read(event) {
      var o = origin(self.el), t = event.touches || [event], a = toStage(t[0]), b = t[1] ? toStage(t[1]) : a;
      return { n: t.length, x: (a.x + b.x) / 2 - o.x, y: (a.y + b.y) / 2 - o.y,
        d: Math.sqrt(Math.pow(a.x - b.x, 2) + Math.pow(a.y - b.y, 2)) };
    }
    function start(event) {
      last = read(event);
      still = last.n === 1 ? last : null;
    }
    function move(event) {
      if (!last) { return; }
      var now = read(event);
      if (event.cancelable) { event.preventDefault(); }
      if (now.n !== last.n) { last = now; return; }
      if (now.n > 1 && last.d > 5) { self.zoom(now.d / last.d, now.x, now.y); }
      var dx = now.x - last.x, dy = now.y - last.y;
      if (still && Math.abs(dx) + Math.abs(dy) < 8) { return; }
      still = null;
      // Доки двома пальцями лише масштабують, карта й далі стежить за гравцем.
      if (now.n === 1) { self.follow = false; }
      if (!self.follow) {
        self.center[0] -= dx / self.scale;
        self.center[1] -= dy / self.scale;
        self.draw();
      }
      last = now;
    }
    function end(event) {
      var point = still;
      last = event.touches && event.touches.length ? read(event) : null;
      if (!last && point) {
        still = null;
        if (event.type !== 'touchcancel') { self.tap(point.x, point.y); }
        if (event.cancelable && event.touches) { event.preventDefault(); }
      }
    }
    this.el.addEventListener('touchstart', start, { passive: true });
    this.el.addEventListener('touchmove', move, { passive: false });
    this.el.addEventListener('touchend', end);
    this.el.addEventListener('touchcancel', end);
    this.el.addEventListener('mousedown', start);
    this.drag = move;
    this.drop = end;
    this.el.addEventListener('wheel', function (event) {
      var p = read(event);
      event.preventDefault();
      self.zoom(event.deltaY < 0 ? 1.25 : 0.8, p.x, p.y);
    }, { passive: false });
  };

  function mapWindow(parent, main, m) {
    frame(parent, find(main, 'main_map_frame'));
    var a = find(main, 'main_map_frame/level_frame').a, map = new MapView(parent, a, m.view);
    m.view = map;
    // Смуги прокрутки карти: під нею і праворуч.
    function bar(flat) {
      var i = flat ? 0 : 1, part = flat ? map.w : map.h;
      map.moved.push(scrollbar(parent, flat ? num(a.x) : num(a.x) + map.w + 5, flat ? num(a.y) + map.h + 5 : num(a.y), part, flat, true, function () {
        var whole = map.size[i] * map.scale, seen = Math.min(part, whole);
        return [map.center[i] * map.scale - seen / 2, seen, whole];
      }, function (to) {
        var half = Math.min(part, map.size[i] * map.scale) / 2;
        map.follow = false;
        map.center[i] = Math.max(half, Math.min(map.size[i] * map.scale - half, to + half)) / map.scale;
        map.draw();
      }));
    }
    bar(true);
    bar(false);
    var header = find(main, 'map_header_frame_line'), line = frameLine(parent, header), tools = find(header, 'tool_bar');
    var holder = box(line, num(tools.a.x), num(tools.a.y), null, null, 'tools');
    imageButton(holder, find(tools, 'global_map_btn'), function () { map.toGlobalMap(); });
    if (!book) { imageButton(holder, find(tools, 'actor_btn'), function () { map.toActor(); }); }
    // Лупа, як у грі, лишається ввімкненою, і масштаб міняється там, де торкнулися карти.
    var zoom = {};
    function choose(name) {
      map.tool = map.tool === name ? null : name;
      each(['in', 'out'], function (key) { if (zoom[key]) { zoom[key].press(map.tool === key); } });
    }
    each(['in', 'out'], function (key) {
      zoom[key] = imageButton(holder, find(tools, 'zoom_' + key + '_btn'), function () { choose(key); });
    });
    if (m.tool) { choose(m.tool); }
    map.moved.push(function () { m.tool = map.tool; });
    return map;
  }

  // Вкладки. Кожна повертає функцію, що малює змінені дані.
  // m живе довше за вкладку: у ньому вибране, масштаб карти і m.close для кнопки «Назад».

  var STATE_ICON = { active: 'ui_icons_PDA_subtask_active', done: 'ui_icons_PDA_subtask_accomplished', failed: 'ui_icons_PDA_subtask_failed' };
  var BIT = { news: 2, journal: 8, diary: 0x400 };

  function pick(m, id) {
    m.chosen = id;
    opened(m, function () { m.chosen = null; });
  }

  var panes = {
    quests: { find: ['tasks'], needs: ['tasks', 'active', 'motion', 'level', 'locations'], build: function (pane, m) {
      var main = find(windows.pda_events, 'main_wnd'), root = place(pane, main);
      var left = find(main, 'left_frame'), lf = frame(root, left);
      decor(lf, left);
      var head = find(left, 'left_frame_header'), hl = frameLine(lf, head);
      label(hl, find(head, 'title'));
      animation(hl, find(head, 'anim_static'));
      var list = scroller(lf, find(left, 'list').a);
      var right = find(main, 'right_frame'), rf = place(root, right);
      var descr = find(right, 'task_descr_view/main_frame'), df = frame(rf, descr);
      decor(df, descr);
      var dh = find(descr, 'header_frame_line');
      label(frameLine(df, dh), find(dh, 'title'));
      var details = scroller(df, find(descr, 'scroll_view').a);
      var mw = find(right, 'map_wnd/main_wnd'), mf = place(rf, mw), map = mapWindow(mf, mw, m);
      var job = windows.job_item, rootNode = find(job, 'task_root_item'), sub = find(job, 'task_sub_item');
      m.filter = m.filter || 0;

      function onMap(step) {
        return step.spot && (state.locations || []).some(function (l) { return l.type === step.spot[0] && l.object === step.spot[1]; });
      }
      function current() {
        var list = state.tasks || [], id = m.chosen || (state.active && state.active[0]);
        return list.filter(function (t) { return t.id === id; })[0] || list.filter(listed)[0];
      }
      function listed(task) {
        var first = task.steps[0];
        return !!first && (book ? task.group === m.filter : first.state === ['active', 'done', 'failed'][m.filter]);
      }
      if (book) {
        // На карті завдань лише переходи й місця вибраного завдання, усе решта у вкладці «Карта».
        map.wanted = function (l) {
          var task = current();
          return l.kind === 'changer' || !!task && task.steps.some(function (s) { return s.spot && s.spot[1] === l.object; });
        };
      }
      function open(task, step) {
        m.chosen = task.id;
        m.step = step;
        if (book) { map.pin = null; map.setSpots(); }
        if (m.text) { m.home = true; } else {
          var at = step && task.steps[step];
          // Для завдання цілком береться активна ціль або перша, що є на карті.
          if (!at && state.active && state.active[0] === task.id) { at = task.steps[state.active[1]]; }
          if (!at || !onMap(at)) { at = task.steps.filter(function (s) { return s.state === 'active' && onMap(s); })[0]; }
          if (at) { map.show(at.spot[0], at.spot[1]); }
        }
        render();
      }
      function touched(task, step) {
        // Другий дотик до того самого рядка робить задачу чи ціль активною в грі.
        var now = Date.now(), same = m.last && m.last.id === task.id && m.last.step === step && now - m.last.at < 400;
        m.last = same ? null : { id: task.id, step: step, at: now };
        if (!same || book) { open(task, step); return; }
        if (!step) {
          if (state.active && state.active[0] === task.id) { return; }
          task.steps.some(function (s, i) { if (i && s.state === 'active') { step = i; } return !!step; });
        }
        if (step && !(state.active && state.active[0] === task.id && state.active[1] === step)) { choose(task.id, step); }
      }
      function choose(id, step) {
        var wait = m.wait = { id: id, step: step };
        function done(problem) {
          if (m.wait !== wait) { return; }
          m.wait = null;
          if (problem) { notice(problem); }
          if (panes.quests.render) { panes.quests.render({ active: 1 }); }
        }
        render();
        if (app && !linked) { done(say('page.no_link')); return; }
        if (!state.control) { done(say('page.order_off')); return; }
        send(id, step, function (problem) {
          if (problem) { done(problem); return; }
          // Гра прийняла вибір, значок переїде разом із наступними даними.
          setTimeout(function () { done(''); }, 3000);
        });
      }
      function flip(task) {
        // Кнопка в рядку завдання міняє праву половину: карта або опис.
        m.text = !m.text;
        if (m.text) { opened(m, function () { m.text = false; }); } else { m.close = null; }
        open(task);
      }
      function side() {
        mf.style.display = m.text ? 'none' : '';
        df.style.display = m.text ? '' : 'none';
        if (!m.text) { map.draw(); return; }
        var task = current();
        clear(details, m.home);
        m.home = false;
        each(task && task.articles, function (a) { article(details, a, 'events_wnd'); });
        details.refresh();
      }
      function taskRow(task) {
        var el = row(list), im = find(rootNode, 'image').a, cap = find(rootNode, 'caption');
        if (task.icon) { inside(el, task.icon, num(im.x), num(im.y), num(im.width), num(im.height)); }
        var title = label(el, cap, task.title, 'text'), timeNode = find(rootNode, 'caption_time');
        var time = label(el, timeNode, task.received), y = num(cap.a.y) + title.offsetHeight + 3, bottom = y + num(timeNode.a.height);
        time.style.top = y + 'px';
        if (task.left) {
          label(el, find(rootNode, 'rem_time'), task.left).style.top = bottom + 'px';
          bottom += num(find(rootNode, 'rem_time').a.height);
        }
        var button = find(rootNode, 'switch_description_btn');
        el.style.height = Math.max(num(im.y) + num(im.height), bottom, num(button.a.y) + num(button.a.height)) + 'px';
        tap(el, function () { touched(task, 0); }, 'row-tap');
        button = { a: JSON.parse(JSON.stringify(button.a)), c: button.c };
        button.a.check_mode = '0';
        imageButton(el, button, function () { flip(task); }, 'wide-tap', m.text ? 'ui_icons_newPDA_showmap' : 'ui_icons_newPDA_showtext').style.zIndex = 1;
      }
      function stepRow(task, step, i) {
        var el = row(list), d = find(sub, 'description'), at = find(sub, 'state_image').a, icon = !book && region(STATE_ICON[step.state]);
        if (icon) { picture(el, icon, num(at.x), num(at.y)); }
        var words = label(el, d, step.text + (step.note ? '\n%c[255,140,140,140](' + step.note + ')' : ''), 'text'), mark = find(sub, 'active_objecttive_image'), go = find(sub, 'show_descr_btn');
        words.style.color = color(find(d, 'text_colors/' + { active: 'active', done: 'accomplished', failed: 'failed' }[step.state]).a);
        el.style.height = Math.max(num(mark.a.y) + num(mark.a.height), num(d.a.y) + words.offsetHeight) + 'px';
        var chosen = state.active && state.active[0] === task.id && state.active[1] === i, wait = m.wait;
        if (chosen || (wait && wait.id === task.id && wait.step === i)) {
          var blink = picture(el, region(find(mark, 'texture').x), num(mark.a.x), num(mark.a.y), num(mark.a.width), num(mark.a.height));
          // Надіслано, але гра ще не підтвердила: значок напівпрозорий і не блимає.
          if (!chosen) { blink.style.opacity = 0.35; }
          else if (ui.blink.ui_too_slow_blinking) { blink.style.animation = 'pda-blink ' + ui.blink.ui_too_slow_blinking.time + 's linear infinite'; }
        }
        if (!m.text && onMap(step)) {
          var button = imageButton(el, go, function () { open(task, i); }, 'wide-tap');
          button.style.zIndex = 1;
          button.press(m.chosen === task.id && m.step === i);
        }
        tap(el, function () { touched(task, i); }, 'row-tap');
      }
      function render() {
        if (m.wait && state.active && state.active[0] === m.wait.id && state.active[1] === m.wait.step) { m.wait = null; }
        clear(list, m.top);
        m.top = false;
        rows(list, (state.tasks || []).filter(listed), function (task) {
          taskRow(task);
          each(task.steps, function (step, i) { if (i) { stepRow(task, step, i); } });
        });
        list.refresh();
        side();
      }
      var groups = find(left, 'filter_tab');
      if (book) {
        groups = only(groups, [0, 1]);
        each(kids(groups, 'button'), function (b, i) {
          find(b, 'text').x = [say('page.story_tasks'), say('page.repeat_tasks')][i];
          b.a.hint = [say('page.story_hint'), say('page.repeat_hint')][i];
        });
      }
      tabs(lf, groups, function (i) { m.filter = i; m.top = true; render(); })(m.filter);
      return function (changed) {
        if (changed.locations !== undefined || changed.level !== undefined) { map.setSpots(); }
        else if (changed.motion && !m.text) { map.move(); }
        if (changed.tasks !== undefined || changed.active !== undefined || changed.locations !== undefined) { render(); }
      };
    } },

    map: { find: ['locations'], needs: ['motion', 'level', 'locations'], build: function (pane, m) {
      var main = find(windows.pda_map, 'map_wnd/main_wnd'), whole = place(pane, main), map = mapWindow(whole, main, m);
      if (book) { mapFilters(whole, main, map, m); }
      return function (changed) {
        if (changed.locations !== undefined || changed.level !== undefined) { map.setSpots(); } else { map.move(); }
        if (book && book.words.length && changed.locations !== undefined) { map.meet(); }
      };
    } },

    diary: { find: ['articles'], needs: ['articles', 'news', 'sections'], build: function (pane, m) {
      var main = find(windows.events_new, 'main_wnd'), root = place(pane, main);
      var left = find(main, 'left_frame'), lf = frame(root, left), right = find(main, 'right_frame'), rf = frame(root, right);
      decor(lf, left);
      decor(rf, right);
      frameLine(rf, find(right, 'right_frame_header'));
      var head = find(left, 'left_frame_header'), hl = frameLine(lf, head);
      animation(hl, find(head, 'anim_static'));
      var wa = find(left, 'work_area'), list = scroller(place(lf, wa), find(wa, 'src_list').a);
      var wb = find(right, 'work_area'), area = place(rf, wb), scroll = find(wb, 'scroll_view').a, na = find(windows.news, 'list').a;
      var holders = [place(area, { a: { x: 0, y: 0 } }), place(area, { a: { x: 0, y: 0 } })];
      var body = scroller(holders[0], scroll);
      var news = scroller(holders[1], { x: na.x, y: na.y, width: na.width, height: scroll.height, right_ident: na.right_ident });
      m.mode = m.mode || 0;
      m.open = m.open || {};
      m.seen = m.seen || {};
      function render() {
        var journal = m.mode === 0;
        holders[0].style.display = journal ? '' : 'none';
        holders[1].style.display = journal ? 'none' : '';
        clear(list);
        clear(body);
        if (journal) {
          tree(list, articles('journal'), m, find(wa, 'src_list'), render);
          each(articles('journal'), function (a) { if (a.id === m.chosen) { article(body, a, 'encyclopedia_wnd'); } });
        } else {
          clear(news);
          each(state.news, newsRow);
          news.refresh();
        }
        list.refresh();
        body.refresh();
        look(BIT.diary | (journal ? BIT.journal : BIT.news));
        select.signs(function (i) { return fresh(BIT.diary | (i ? BIT.news : BIT.journal)); });
      }
      function newsRow(n) {
        var node = find(windows.news, n.talk ? 'talk_item' : 'news_item'), el = row(news), im = find(node, 'image').a;
        if (n.icon) { inside(el, n.icon, num(im.x), num(im.y), num(im.width), num(im.height)); }
        var date = label(el, find(node, 'date_text_cont'), n.time), words = label(el, find(node, 'text_cont'), n.text, 'text');
        el.style.height = Math.max(num(im.y) + num(im.height), words.offsetTop + words.offsetHeight, date.offsetTop + 16) + 'px';
      }
      var select = tabs(hl, only(find(head, 'filter_tab'), book && [0]), function (i) { m.mode = i; if (m.ready) { render(); } }, signTextures(windows.events_new));
      m.ready = false;
      select(m.mode);
      m.ready = true;
      return render;
    } },

    contacts: { find: ['contacts'], needs: ['contacts'], build: function (pane, m) {
      var w = windows.pda_contacts_new, root = place(pane, find(w, 'main_wnd'));
      var lf = frame(root, find(w, 'left_frame_window')), rf = frame(root, find(w, 'right_frame_window'));
      var hl = frameLine(lf, find(w, 'left_frame_line'));
      label(hl, find(w, 'left_frame_line/title'));
      animation(hl, find(w, 'a_static'));
      frameLine(rf, find(w, 'right_frame_line'));
      decor(lf, w, 'left_auto_static');
      decor(rf, w, 'right_auto_static');
      var list = scroller(lf, find(w, 'list').a), bio = scroller(rf, find(w, 'detail_list').a);
      return function render() {
        var c = windows.pda_character;
        clear(list);
        clear(bio);
        each(state.contacts, function (p) {
          var node = find(windows.stalkers_ranking_character, '_biography_list');
          if (p.id !== m.chosen) { return; }
          paragraph(bio, p.bio || (book ? say('page.no_bio') : ''), node, 'text', 'font');
          if (book && p.spot) {
            var link = paragraph(bio, '\n' + say('page.show_on_map'), node, 'text', 'font');
            link.style.color = 'rgb(231,168,12)';
            tap(link, function () { showOnMap(p.spot); }, 'row-tap');
          }
        });
        rows(list, state.contacts, function (p) {
          var el = row(list, 90), icon = find(c, 'icon_static').a;
          decor(el, find(c, 'pda_char_auto_statics'));
          label(el, find(c, 'name_static'), p.name);
          if (p.icon) { inside(el, p.icon, num(icon.x), num(icon.y), num(icon.width), num(icon.height)); }
          each(['community', 'reputation', 'relation', 'rank'], function (key) {
            if (book && key === 'relation') { return; }
            label(el, find(c, key + '_caption'));
            var value = label(el, find(c, key + '_static'), p[key] || '');
            if (key === 'relation' && p.relation_color) { value.style.color = p.relation_color; }
          });
          tap(el, function () { pick(m, p.id); render(); }, 'row-tap');
        });
        list.refresh();
        bio.refresh();
      };
    } },

    ranking: { find: ['ranking'], needs: ['ranking'], build: function (pane, m) {
      var w = windows.stalkers_ranking, root = place(pane, find(w, 'main_wnd'));
      var lf = frame(root, find(w, 'info_frame_window')), rf = frame(root, find(w, 'chicon_frame_window'));
      var hl = frameLine(lf, find(w, 'info_frame_line'));
      label(hl, find(w, 'info_frame_line/title'), book ? say('page.ranks_book') : null);
      animation(hl, find(w, 'a_static'));
      frameLine(rf, find(w, 'chicon_frame_line'));
      decor(lf, find(w, 'left_auto'));
      decor(rf, find(w, 'right_auto'));
      var card = place(rf, find(w, 'character_info')), list = scroller(lf, find(w, 'list').a);
      return function render() {
        var kinds = find(w, 'stalkers_list');
        function line(name, values, on) {
          var node = find(kinds, name), el = row(list, num(node.a.height));
          each([1, 2, 3], function (i) {
            var part = find(node, 'text_' + i);
            if (!find(part, 'text')) { return; }
            var text = label(el, part, values && values[i - 1]);
            if (on && part.a.highlight_text === '1') { text.style.color = highlight(part.a); }
          });
          if (find(node, 'auto')) { decor(el, find(node, 'auto')); }
          return el;
        }
        clear(list);
        card.textContent = '';
        if (state.ranking && !state.ranking.length) { line('no_items'); }
        var top = state.ranking && state.ranking[0] && state.ranking[0].place;
        each(state.ranking, function (p) { if ((m.chosen || top) === p.place) { character(card, p); } });
        rows(list, state.ranking, function (p) {
          var on = (m.chosen || top) === p.place, value = p.rank_low < p.rank_value ? p.rank_low + '–' + p.rank_value : p.rank_value;
          if (p.place > 19 && p.actor) { line('item_ellipsis'); }
          tap(line(p.actor ? 'item_actor' : 'item_human', [p.place + '.', p.name, value], on),
            function () { pick(m, p.place); render(); }, 'row-tap');
        });
        list.refresh();
      };
    } },

    statistics: { find: ['groups', 'points'], needs: ['player', 'statistics', 'attitudes', 'groups', 'points'], build: function (pane, m) {
      var w = windows.actor_statistic, root = place(pane, find(w, 'main_wnd'));
      var lf = frame(root, find(w, 'chicon_frame_window')), rf = frame(root, find(w, 'info_frame_window'));
      var hl = frameLine(lf, find(w, 'chicon_frame_line')), name = label(hl, find(w, 'chicon_frame_line/title'));
      animation(hl, find(w, 'a_static'));
      var title = label(frameLine(rf, find(w, 'info_frame_line')), find(w, 'info_frame_line/title')), usual = title.textContent;
      decor(lf, w, 'right_auto_static');
      decor(rf, w, 'left_auto_static');
      var heading = label(rf, find(w, 'article_header_static'));
      var card = place(lf, find(w, 'character_info')), list = scroller(lf, find(w, 'master_list').a);
      var area = find(w, 'detail_list').a, top = find(w, 'article_header_static').a, parts = find(w, 'actor_stats_wnd');
      var under = num(top.y) + num(top.height) - num(area.y);
      if (book && under > 0) {
        // У моді список починається вище за заголовок, бо гра його не показує.
        area = JSON.parse(JSON.stringify(area));
        area.y = num(area.y) + under;
        area.height = num(area.height) - under;
      }
      var details = scroller(rf, area);
      function points(id) {
        var data = state.statistics, sum = 0;
        if (!data) { return '–'; }
        each(id === 'total' ? Object.keys(data) : [id], function (key) {
          each(data[key], function (d) { sum += d.count * d.points; });
        });
        return sum;
      }
      if (book) { return function render() { groupsAndPoints(m, parts, [name, title, heading], card, list, details, render); }; }
      return function render() {
        card.textContent = '';
        if (state.player) { fill(name, state.player.name); character(card, state.player); }
        clear(list);
        clear(details);
        each(kids(parts, 'master_part'), function (part) {
          var id = part.a.id, el = row(list, num(part.a.height)), one = find(part, 'text_1'), two = find(part, 'text_2');
          var text = label(el, one);
          if (find(two, 'text')) {
            var value = label(el, two, id === 'reputation' ? (state.player ? state.player.reputation : '–') : points(id));
            if (id === 'reputation' && state.player && state.player.reputation_color) { value.style.color = state.player.reputation_color; }
          }
          if (find(part, 'auto')) { decor(el, find(part, 'auto')); }
          if (one.a.highlight_text !== '1') { return; }
          if (m.chosen === id) { text.style.color = highlight(one.a); }
          tap(el, function () { pick(m, id); render(); }, 'row-tap');
        });
        fill(title, ui.words['st_detail_list_for_' + (m.chosen === 'reputation' ? 'community_relations' : m.chosen)] || usual);
        each(m.chosen === 'reputation' && state.attitudes, function (d) {
          var node = find(parts, 'detail_part_5') || find(parts, 'detail_part_def'), el = row(details, num(node.a.height));
          label(el, find(node, 'text_1'), d.name);
          label(el, find(node, 'text_2'), d.text).style.color = d.color;
          label(el, find(node, 'text_3'), d.points);
          decor(el, find(node, 'auto'));
        });
        each(state.statistics && state.statistics[m.chosen], function (d, i) {
          var node = find(parts, 'detail_part_def'), el = row(details);
          label(el, find(node, 'text_0'), i + 1 + '.');
          var words = label(el, find(node, 'text_1'), d.name, 'text');
          label(el, find(node, 'text_2'), d.text || 'x' + d.count);
          label(el, find(node, 'text_3'), d.text ? '' : d.points);
          decor(el, find(node, 'auto'));
          el.style.height = Math.max(num(node.a.height), words.offsetHeight + 3) + 'px';
        });
        list.refresh();
        details.refresh();
      };
    } },

    encyclopedia: { find: ['articles'], needs: ['articles'], build: function (pane, m) {
      var w = windows.encyclopedia, root = place(pane, find(w, 'main_wnd'));
      var bf = frame(root, find(w, 'left_frame_window')), lf = frame(root, find(w, 'right_frame_window'));
      frameLine(bf, find(w, 'left_frame_line'));
      var hl = frameLine(lf, find(w, 'right_frame_line'));
      label(hl, find(w, 'right_frame_line/title'));
      animation(hl, find(w, 'a_static'));
      decor(bf, w, 'left_auto_static');
      decor(lf, w, 'right_auto_static');
      var title = label(bf, find(w, 'article_header_static'), ''), body = scroller(bf, find(w, 'info_list').a);
      var list = scroller(lf, find(w, 'idx_list').a);
      m.open = m.open || {};
      m.seen = m.seen || {};
      return function render() {
        clear(list);
        clear(body);
        fill(title, '');
        tree(list, articles('encyclopedia'), m, w, render);
        each(articles('encyclopedia'), function (x) {
          if (x.id !== m.chosen) { return; }
          fill(title, x.name);
          article(body, x, 'encyclopedia_wnd');
        });
        list.refresh();
        body.refresh();
      };
    } }
  };
  var ORDER = ['quests', 'map', 'diary', 'contacts', 'ranking', 'statistics', 'encyclopedia'];

  function highlight(a) { return 'rgba(' + num(a.hR) + ',' + num(a.hG) + ',' + num(a.hB) + ',' + num(a.hA, 255) / 255 + ')'; }
  function articles(type) { return (state.articles || []).filter(function (a) { return a.type === type; }); }

  // Вкладки енциклопедії, для яких у грі є лише дані гравця.

  function groupsAndPoints(m, parts, titles, card, list, details, render) {
    // «Дані»: початкове ставлення угруповань і очки за вбивства з файлів гри.
    var part = kids(parts, 'master_part').filter(function (p) { return find(p, 'text_1').a.highlight_text === '1'; })[0];
    var node = find(parts, 'detail_part_5') || find(parts, 'detail_part_def'), points = state.points || [], groups = state.groups || [];
    var entries = groups.map(function (g) { return { id: g.id, name: g.name, rows: g.rows }; });
    if (points.length) { entries.push({ id: 'points', name: say('page.kill_points'), rows: points }); }
    var chosen = entries.filter(function (e) { return e.id === m.chosen; })[0] || entries[0];
    card.textContent = '';
    clear(list);
    clear(details);
    fill(titles[0], say('page.factions'));
    fill(titles[1], !chosen || chosen.id === 'points' ? say('page.from_files') : say('page.start_attitude'));
    fill(titles[2], chosen ? chosen.name : '');
    var about = box(card, 0, 0, num(card.style.width) - 10, null, 'text');
    fontOf(about, { font: 'letterica16' });
    about.style.color = 'rgb(140,140,140)';
    fill(about, say('page.start_values'));
    each(entries, function (e) {
      var el = row(list, num(part.a.height)), text = label(el, find(part, 'text_1'), e.name);
      if (find(part, 'auto')) { decor(el, find(part, 'auto')); }
      if (e === chosen) { text.style.color = highlight(find(part, 'text_1').a); }
      tap(el, function () { pick(m, e.id); render(); }, 'row-tap');
    });
    rows(details, chosen && chosen.rows, function (d) {
      var el = row(details, num(node.a.height));
      label(el, find(node, 'text_1'), d.name);
      if (d.text) { label(el, find(node, 'text_2'), d.text).style.color = d.color; }
      label(el, find(node, 'text_3'), d.points);
      decor(el, find(node, 'auto'));
    });
    list.refresh();
    details.refresh();
  }

  var KINDS = [['changer', say('page.passages')], ['person', say('page.people')], ['goal', say('page.goals')], ['treasure', say('page.stashes')]];
  function mapFilters(parent, main, map, m) {
    // У заголовку карти: вибір рівня й види міток. Вид, якого в моді немає, не показуємо.
    var header = find(main, 'map_header_frame_line'), tools = find(header, 'tool_bar'), at = num(header.a.x) + num(tools.a.x), holder = box(parent, 0, num(header.a.y), null, null, 'tools');
    var open = null, area = find(main, 'main_map_frame/level_frame').a;
    at += Math.max.apply(null, tools.c.map(function (c) { return num(c.a.x) + num(c.a.width); })) + 16;
    m.kinds = m.kinds || { changer: true, person: true };
    map.wanted = function (l) { return m.kinds[l.kind] || book.words.length > 0 || (map.pin && map.pin.key === l.type + ':' + l.object); };
    function button(text, on, fn) {
      var el = box(holder, at, 1, null, 20, 'line');
      fontOf(el, { font: 'letterica18' });
      el.style.color = on ? 'rgb(231,168,12)' : 'rgb(127,127,127)';
      fill(el, text);
      at += el.offsetWidth + 16;
      return tap(el, function () { fn(el); });
    }
    function close() { if (open) { parent.removeChild(open); open = null; } }
    button(say('page.level'), true, function () {
      if (open) { m.close = null; close(); return; }
      var levels = Object.keys(ui.maps).filter(function (name) { return ui.maps[name].global; });
      var w = 250, h = Math.min(num(area.height) - 10, levels.length * 24 + 24);
      open = panel(parent, 'ui_pda_frame_sub', num(area.x) + 4, num(area.y) + 4, w, h);
      open.style.zIndex = 4;
      open.style.backgroundColor = 'rgba(0,0,0,.75)';
      var list = scroller(open, { x: 10, y: 10, width: w - 16, height: h - 20 });
      each(levels, function (name) {
        var el = row(list, 24), text = box(el, 4, 3, null, null, 'line');
        fontOf(text, { font: 'letterica18' });
        text.style.color = name === map.place ? 'rgb(231,168,12)' : 'rgb(181,170,148)';
        fill(text, name === 'l12_stancia_2' ? say('page.part_two', ui.maps[name].name) : ui.maps[name].name);
        tap(el, function () { m.close = null; close(); map.pin = null; map.go(name); }, 'row-tap');
      });
      list.refresh();
      opened(m, close);
    });
    var have = {};
    each(book.all.locations, function (l) { have[l.kind] = true; });
    each(KINDS, function (kind) {
      if (!have[kind[0]]) { return; }
      button(kind[1], m.kinds[kind[0]], function (el) {
        m.kinds[kind[0]] = !m.kinds[kind[0]];
        el.style.color = m.kinds[kind[0]] ? 'rgb(231,168,12)' : 'rgb(127,127,127)';
        map.setSpots();
      });
    });
  }
  MapView.prototype.meet = function () {
    // Знайдене пошуком має бути видно. Якщо на екрані його немає, карта переходить до першого збігу.
    var found = this.spots, person = (state.locations || []).filter(function (l) { return l.kind === 'person'; })[0];
    var first = person || (state.locations || [])[0];
    if (!first || found.some(function (s) { return s.shown; })) { return; }
    this.show(first.type, first.object);
  };
  function showOnMap(spot) {
    select(tabNames.indexOf('map'));
    var map = panes.map.memo.view;
    each(state.locations, function (l) {
      if (l.type === spot[0] && l.object === spot[1]) { map.pin = { key: l.type + ':' + l.object, text: l.hint }; }
    });
    map.setSpots();
    map.show(spot[0], spot[1]);
  }

  function character(card, p) {
    var c = windows.stalkers_ranking_character, icon = find(c, 'icon_static').a;
    if (p.icon) { inside(card, p.icon, num(icon.x), num(icon.y), num(icon.width), num(icon.height)); }
    each(['rank', 'community', 'relation'], function (key) {
      if (key === 'relation' && !p.relation) { return; }
      label(card, find(c, key + '_caption'));
      var value = label(card, find(c, key + '_static'), p[key]);
      if (key === 'relation' && p.relation_color) { value.style.color = p.relation_color; }
    });
  }

  function tree(list, items, m, fonts, render) {
    // Теки вкладені одна в одну, непрочитане зелене, як у грі.
    var root = { kids: [], items: [], byName: {} };
    each(items, function (item) {
      var at = root;
      each(item.group, function (name) {
        if (!at.byName[name]) {
          at.byName[name] = { name: name, path: (at.path || '') + '/' + name, kids: [], items: [], byName: {} };
          at.kids.push(at.byName[name]);
        }
        at = at.byName[name];
      });
      at.items.push(item);
    });
    function unread(item) { return !item.read && !m.seen[item.id]; }
    function fresh(node) { return node.items.some(unread) || node.kids.some(fresh); }
    function line(text, node, depth, green, id, fn) {
      var el = row(list, 20), name = box(el, 2 + depth * 9, 1, null, null, 'line'), over = region('ui/ui_pda_over_list');
      fontOf(name, node.a);
      name.style.color = green ? 'rgb(0,255,0)' : color(node.a);
      fill(name, text);
      if (m.last === id && over) {
        el.style.backgroundImage = url(over);
        el.style.backgroundSize = '100% 100%';
      }
      tap(el, function () { m.last = id; fn(); render(); }, 'row-tap');
    }
    (function show(node, depth) {
      each(node.kids, function (part) {
        var open = m.open[part.path] || (book && book.words.length);
        line((open ? '-' : '+') + part.name, find(fonts, 'tree_root_font'), depth, fresh(part), part.path,
          function () { m.open[part.path] = !m.open[part.path]; });
        if (open) { show(part, depth + 1); }
      });
      each(node.items, function (item) {
        line(item.name, find(fonts, 'tree_item_font'), depth + 1, unread(item), item.id,
          function () { m.seen[item.id] = true; pick(m, item.id); });
      });
    }(root, 0));
  }

  // Підгонка вікон гри під екран телефона.
  // Гра малює PDA для 1024x768. Тут міняються лише розміри вікон: рамки, карта і
  // списки стають ширшими чи вищими, а картинки й текст зберігають пропорції.

  // Вікна, де ліва і права половини описані не вкладено, а поруч.
  var HALVES = {
    pda_contacts_new: [['left_frame_window', 'left_frame_line', 'list', 'a_static', 'left_auto_static'],
      ['right_frame_window', 'right_frame_line', 'detail_list', 'right_auto_static']],
    stalkers_ranking: [['info_frame_window', 'info_frame_line', 'list', 'a_static', 'left_auto'],
      ['chicon_frame_window', 'chicon_frame_line', 'character_info', 'right_auto']],
    actor_statistic: [['chicon_frame_window', 'chicon_frame_line', 'character_info', 'master_list', 'a_static', 'right_auto_static'],
      ['info_frame_window', 'info_frame_line', 'article_header_static', 'detail_list', 'left_auto_static']],
    encyclopedia: [['right_frame_window', 'right_frame_line', 'idx_list', 'a_static', 'right_auto_static'],
      ['left_frame_window', 'left_frame_line', 'article_header_static', 'info_list', 'left_auto_static']],
    pda_events: [['main_wnd/left_frame'], ['main_wnd/right_frame']],
    events_new: [['main_wnd/left_frame'], ['main_wnd/right_frame']],
    pda_map: [['map_wnd/main_wnd']]
  };
  var GAP = 15;

  function grow(node, w, h, dw, dh) {
    // Елемент біля правого чи нижнього краю тримається краю, широкий тягнеться разом із вікном.
    each(node.c, function (child) {
      var a = child.a, x = num(a.x), y = num(a.y), cw = num(a.width), ch = num(a.height), ew = 0, eh = 0;
      if (child.t === 'button') { return; }  // вкладки стоять одна за одною від лівого краю
      if (!cw && !ch) {
        if (child.t !== 'text') { grow(child, w, h, dw, dh); }
        return;
      }
      if (x + cw > w * 0.75) { if (x > w / 2) { a.x = x + dw; } else { ew = dw; a.width = cw + dw; } }
      if (y + ch > h * 0.75 && ch < h * 2) {
        if (y > h / 2) { a.y = y + dh; } else {
          eh = dh;
          a.height = ch + dh;
          if (cw <= 4 && dh) { a.height = h + dh - y - 10; a.stretch = '1'; }
        }
      }
      grow(child, cw, ch, ew, eh);
    });
  }

  function resizeFrame(node, x, y, w, h) {
    var a = node.a, ow = num(a.width), oh = num(a.height);
    a.x = x; a.y = y; a.width = w; a.height = h;
    grow(node, ow, oh, w - ow, h - oh);
    return [ow, oh, w - ow, h - oh];
  }

  function arrange(x, y, w, h) {
    windows = JSON.parse(JSON.stringify(ui.windows));
    // Рядки списків описані окремо від самих списків: ширина, на яку їх розраховано, і потрібні вузли.
    var stats = find(windows.actor_statistic, 'actor_stats_wnd'), ranks = find(windows.stalkers_ranking, 'stalkers_list');
    var rows = {
      pda_events: [[320, windows.job_item]], events_new: [null, [400, windows.news]], pda_contacts_new: [[400, windows.pda_character]],
      stalkers_ranking: [[400, ranks]],
      actor_statistic: [[250, { c: kids(stats, 'master_part') }], [390, { c: kids(stats, 'detail_part_def') }]]
    };
    each(Object.keys(HALVES), function (name) {
      var file = windows[name], halves = HALVES[name], main = find(file, name === 'pda_map' ? 'map_wnd/main_wnd' : 'main_wnd');
      if (!main) { return; }
      if (halves.length === 1) { resizeFrame(main, x, y, w, h); return; }
      main.a.x = x; main.a.y = y; main.a.width = w; main.a.height = h;
      var frames = halves.map(function (names) { return find(file, names[0]); });
      if (!frames[0] || !frames[1]) { return; }
      var lw = num(frames[0].a.width), first = Math.round((w - GAP) * lw / (lw + num(frames[1].a.width)));
      each(halves, function (names, i) {
        var d = resizeFrame(frames[i], i ? first + GAP : 0, 0, i ? w - GAP - first : first, h);
        each(names.slice(1), function (part) {
          each(kids(file, part), function (node) { grow({ c: [node] }, d[0], d[1], d[2], d[3]); });
        });
        var r = rows[name] && rows[name][i];
        if (r && r[1]) {
          each(r[1].c, function (node) { if (!num(node.a.x) && num(node.a.width) >= r[0] * 0.75) { node.a.width = num(node.a.width) + d[2]; } });
          grow({ c: r[1].c.map(function (node) { return { t: 'row', a: {}, c: node.c }; }) }, r[0], 1e6, d[2], 0);
          if (name === 'pda_contacts_new') { grow(r[1], r[0], 1e6, d[2], 0); }
        }
      });
    });
  }

  // Корпус: кути, кнопки й гумові накладки лишаються як є, подовжуються рівні ділянки металу.
  function drawCase(parent, r, w, h) {
    var dx = w - r[3], dy = h - r[4], a = Math.round(dx * 0.3);
    var columns = [[0, 130, 0, 130], [130, 185, 130, 185 + a], [185, 727, 185 + a, 727 + a], [727, 860, 727 + a, 860 + dx], [860, r[3], 860 + dx, w]];
    var fixed = [], cut = [];
    each(columns, function (c, i) {
      var rows = i < 4 ? [[0, 140, 0, 140], [140, 400, 140, 400 + dy], [400, r[4], 400 + dy, h]]
        : [[0, 590, 0, 590], [590, 630, 590, 630 + dy], [630, r[4], 630 + dy, h]];
      each(rows, function (q) {
        ((c[1] - c[0] === c[3] - c[2]) && (q[1] - q[0] === q[3] - q[2]) ? fixed : cut).push([c, q]);
      });
    });
    each(cut.concat(fixed), function (part, i) {
      // Запас у піксель ховає шви між частинами.
      var c = part[0], q = part[1], stretched = i < cut.length;
      var l = !stretched && c[0] > 0 ? 1 : 0, t = !stretched && q[0] > 0 ? 1 : 0;
      var e = !stretched && c[1] < r[3] ? 1 : 0, b = !stretched && q[1] < r[4] ? 1 : 0;
      cutout(parent, r, [c[0] - l, q[0] - t, c[1] - c[0] + l + e, q[1] - q[0] + t + b],
        c[2] - l, q[2] - t, c[3] - c[2] + l + e, q[3] - q[2] + t + b);
    });
    glass(parent, r, 99, 78, w - r[3] + 781, h - r[4] + 540);
  }
  function glass(parent, r, x, y, w, h) {
    var k = Math.max(w / 781, h / 540);
    cutout(parent, r, [99, 78, w / k, h / k], x, y, w, h);
  }

  // Каркас: стартовий екран або PDA. Обидва завжди альбомні.

  var active = 'quests', screen = app ? 'pda' : 'start', mode = (setup.mode || recall('mode')) === 'clean' ? 'clean' : 'case', tabNames = ORDER;
  var clock, select, lost, size = '', seen = 0;

  function recall(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function remember(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* приватний режим */ } }

  function start(layout) {
    var style = document.createElement('style'), css = '', names = Object.keys(layout.fonts), waiting = names.length, done = false;
    ui = layout;
    if (ui.kind) {
      windows = ui.windows;
      skin = window.PdaKinds[ui.kind]({ ui: ui, state: state, book: function () { return book; }, box: box, each: each, find: find, kids: kids, num: num,
        region: region, picture: picture, inside: inside, cutout: cutout, fill: fill, fontOf: fontOf, color: color, tap: tap, grip: grip, scroller: scroller, row: row,
        rows: rows, clear: clear, pick: pick, opened: opened, MapView: MapView, show: show, showOnMap: showOnMap, order: order, animation: animation, scrollbar: scrollbar });
      panes = skin.panes;
      ORDER = tabNames = skin.order;
      active = ORDER[0];
    }
    each(names, function (name) { css += '@font-face{font-family:"pda-' + name + '";src:url("/font?n=' + name + '&v=' + ui.font_version + '")}'; });
    each([['ui_too_slow_blinking', 'pda-blink'], ['ui_btn_hint', 'pda-hint']], function (pair) {
      css += '@keyframes ' + pair[1] + '{';
      each(ui.blink[pair[0]] && ui.blink[pair[0]].keys, function (k) { css += k[0] * 100 + '%{opacity:' + k[1] + '}'; });
      css += '}';
    });
    style.textContent = css;
    document.head.appendChild(style);
    function ready() {
      if (done) { return; }
      done = true;
      byId('loading').style.display = 'none';
      if (setup.book || ui.book) { get('/book.json', openBook); return; }
      fit();
      if (app) { app.ready(); } else { connect(); }
    }
    // Ширина назв вкладок залежить від шрифту, тому спершу чекаємо на нього.
    function one() { waiting--; if (!waiting) { ready(); } }
    if (document.fonts && document.fonts.load) {
      each(names, function (name) { document.fonts.load('16px "pda-' + name + '"', 'A').then(one, one); });
    } else { ready(); }
    setTimeout(ready, 4000);
  }

  function fit(force) {
    // innerHeight, а не 100vh: в Android 100vh рахує і місце під рядком адреси.
    var W = window.innerWidth, H = window.innerHeight, key = [W, H, screen, mode].join();
    if (!ui || !W || !H || (key === size && force !== true)) { return; }
    if ((setup.book || ui.book) && !book) { return; } // книга ще завантажується, openBook покличе знову
    size = key;
    each(timers, clearInterval);
    timers = [];
    maps = [];
    hintBox = lost = clock = select = null;
    stage.textContent = '';
    view.turned = H > W;
    if (view.turned) { build(H, W); } else { build(W, H); }
  }

  function build(W, H) {
    var r = region(find(ui.windows.pda, 'background_static/texture').x), clean = mode === 'clean';
    var size = skin ? skin.size(screen === 'start' || clean) : screen === 'start' || clean ? [769, 524] : [r[3], r[4]], k = Math.min(W / size[0], H / size[1]);
    var w = Math.ceil(W / k), h = Math.ceil(H / k);
    view.k = k; view.w = w; view.h = h;
    stage.style.width = w + 'px';
    stage.style.height = h + 'px';
    stage.style.transform = (view.turned ? 'translate(' + window.innerWidth + 'px,0) rotate(90deg) ' : '') + 'scale(' + k + ')';
    if (screen === 'start') { chooser(r, w, h); return; }
    if (skin) {
      select = skin.build(stage, w, h, clean, searchField);
      clock = select.clock;
      lost = select.lost;
      status();
      select(tabNames.indexOf(active));
      return;
    }
    // Місця вікон, вкладок і годинника взято з pda.xml, відлік від кута корпуса.
    var pda = JSON.parse(JSON.stringify(ui.windows.pda)), at = find(pda, 'background_static').a, main = find(ui.windows.pda_map, 'map_wnd/main_wnd').a;
    var x = num(main.x) - num(at.x), y = num(main.y) - num(at.y), ww = num(main.width) + w - r[3], hh = num(main.height) + h - r[4], down = h - r[4], right = w - r[3];
    if (clean) {
      glass(stage, r, 0, 0, w, h);
      right = w - 8 - num(main.width);
      down = h - 6 - 516;
      ww = w - 8;
      hh = num(main.height) + down;
    } else { drawCase(stage, r, w, h); }
    var dx = clean ? 4 - x : 0, dy = clean ? 4 - y : 0;
    arrange(x + dx, y + dy, ww, hh);
    each(ORDER, function (name) {
      panes[name].el = box(stage, 0, 0, null, null, 'pane');
      panes[name].render = null;
    });
    function move(node, sx, sy) {
      node.a.x = num(node.a.x) - num(at.x) + dx + sx;
      node.a.y = num(node.a.y) - num(at.y) + dy + sy;
      return node;
    }
    var line = move(find(pda, 'mbbackground_frame_line'), 0, down), timer = move(find(pda, 'timer_frame_line'), right, down);
    line.a.width = num(line.a.width) + right;
    var under = box(stage, 0, 0), bar = move(find(pda, 'tab'), 0, down);
    if (!book) {
      frameLine(under, line);
      clock = label(frameLine(under, timer), find(timer, 'title'), state.clock || '');
    }
    var numbers = book && tabNames.map(function (name) { return ORDER.indexOf(name); });
    select = tabs(stage, only(bar, numbers), function (i) { show(tabNames[i]); }, signTextures(pda));
    if (book) { searchLine(under, line, timer, num(bar.a.x) + select.width + 12); }
    lost = clean ? box(stage, 0, 3, w - 12, 16, 'lost') : box(stage, 0, num(line.a.y) + num(line.a.height) + 4, w - 32, 16, 'lost');
    if (!clean) { lost.style.width = num(line.a.x) + ww + 'px'; }
    fontOf(lost, { font: 'letterica16' });
    status();
    select(tabNames.indexOf(active));
  }

  // Енциклопедія: ті самі вкладки, але з усім, що є у файлах гри, без гравця й з пошуком.

  function openBook(all) {
    book = { all: all, words: [], text: '' };
    // Вкладки, для якої у файлах гри чи мода немає нічого, не буде.
    // У вигляді іншої гри вкладки стоять усі: порожня сама каже, чому вона порожня.
    tabNames = skin ? ORDER : ORDER.filter(filled);
    active = tabNames.indexOf('encyclopedia') >= 0 ? 'encyclopedia' : tabNames[0];
    each(Object.keys(all), function (key) { state[key] = all[key]; });
    fit();
    if (app) { app.ready(); }
  }
  function search(text) {
    book.text = text;
    book.words = text.toLowerCase().split(/\s+/).filter(function (word) { return word; });
    var found = {};
    each(Object.keys(book.all), function (key) {
      found[key] = !book.words.length ? book.all[key] : book.all[key].filter(function (item) {
        item.where = item.where || wordsOf(item).join(' ').toLowerCase();
        return book.words.every(function (word) { return item.where.indexOf(word) >= 0; });
      });
    });
    receive(found);
    // Нічого не знайшлося тут, але є в іншій вкладці: показуємо її.
    if (book.words.length && !filled(active)) {
      var other = ['encyclopedia'].concat(tabNames).filter(filled)[0];
      if (other) { select(tabNames.indexOf(other)); }
    }
  }
  function filled(name) {
    var data = state.articles ? state : book.all;
    return panes[name].find.some(function (key) {
      var items = data[key] || [];
      if (key === 'articles') { items = items.filter(function (a) { return a.type === (name === 'diary' ? 'journal' : 'encyclopedia'); }); }
      return items.length > 0;
    });
  }
  // Поля, які людина бачить; номери й назви картинок пошук не чіпає.
  var SEEN = ['name', 'group', 'text', 'title', 'received', 'hint', 'bio', 'community', 'rank', 'reputation', 'note', 'steps', 'articles',
    'client', 'items', 'about', 'rules', 'how', 'reward'];
  function wordsOf(item) {
    var out = [];
    each(SEEN, function (key) {
      var value = item[key];
      each(value instanceof Array ? value : [value], function (v) {
        if (typeof v === 'string') { out.push(v); } else if (v && typeof v === 'object') { out = out.concat(wordsOf(v)); }
      });
    });
    if (item.level && ui.maps[item.level]) { out.push(ui.maps[item.level].name); }
    return out;
  }
  function searchLine(parent, line, timer, end) {
    // Поле пошуку забирає місце, яке лишили вкладки.
    var extra = Math.max(0, Math.min(130, num(line.a.x) + num(line.a.width) - end));
    line.a.width = num(line.a.width) - extra;
    timer.a.x = num(timer.a.x) - extra;
    timer.a.width = num(timer.a.width) + extra;
    frameLine(parent, line);
    searchField(frameLine(parent, timer));
  }
  function searchField(el) {
    var input = document.createElement('input');
    input.type = 'text';
    input.placeholder = say('page.search');
    input.value = book.text;
    input.autocomplete = 'off';
    input.spellcheck = false;
    fontOf(input, { font: 'letterica18' });
    input.oninput = function () { search(input.value); };
    el.appendChild(input);
  }

  function chooser(r, w, h) {
    // Стартовий екран: дві великі кнопки з мініатюрами обох виглядів.
    var gap = 24, bw = (w - 3 * gap) / 2, bh = Math.min(h - 2 * gap, bw * 0.95), y = (h - bh) / 2;
    windows = ui.windows;
    if (skin) { skin.mini(stage, true, w, h); } else { glass(stage, r, 0, 0, w, h); }
    each([['case', say('page.with_case')], ['clean', say('page.clean')]], function (item, i) {
      var el = (skin ? skin.card : function (p, x, y, w, h) { return panel(p, 'ui_pda_frame_sub', x, y, w, h); })(stage, gap + i * (bw + gap), y, bw, bh), s = Math.min((bw - 50) / r[3], (bh - 90) / r[4]);
      var mini = box(el, (bw - r[3] * s) / 2, 26, r[3], r[4]);
      mini.style.transformOrigin = '0 0';
      mini.style.transform = 'scale(' + s + ')';
      if (skin) {
        skin.mini(mini, !!i, r[3], r[4]);
        skin.card(mini, i ? 20 : 40, i ? 20 : 46, r[3] - (i ? 40 : 80), r[4] - (i ? 40 : 112));
      } else { small(mini, i); }
      var title = box(el, 0, bh - 50, bw, 25, 'line');
      fontOf(title, { font: 'letterica25' });
      title.style.textAlign = 'center';
      title.style.color = item[0] === mode ? 'rgb(231,168,12)' : 'rgb(181,170,148)';
      fill(title, item[1]);
      tap(el, function () { enter(item[0]); });
    });
    function small(mini, i) {
      if (i) { glass(mini, r, 40, 30, r[3] - 80, r[4] - 60); } else { drawCase(mini, r, r[3], r[4]); }
      var area = i ? [48, 40, r[3] - 96, r[4] - 126] : [107, 70, 761, 475];
      panel(mini, 'ui_pda_frame_sub', area[0], area[1], area[2], area[3]);
      frameLine(mini, { a: { x: area[0], y: area[1] + area[3] + 9, width: area[2], height: 32 }, c: [{ t: 'texture', x: 'ui_string_01', a: {} }] });
    }
  }

  function show(name) {
    var bit = 0x100 << ORDER.indexOf(name), pane = panes[name];
    panes[active].el.className = 'pane';
    hideHint();
    active = name;
    pane.el.className = 'pane on';
    pane.memo = pane.memo || {};
    if (!pane.render) {
      pane.render = pane.build(pane.el, pane.memo);
      pane.dirty = state;
    }
    look(bit);
    if (pane.memo.close) { opened(pane.memo, pane.memo.close); }
    paint();
  }

  function paint() {
    var pane = panes[active], dirty = pane && pane.dirty;
    if (screen !== 'pda' || !dirty || !pane.render) { return; }
    pane.dirty = null;
    pane.render(dirty);
  }

  // Позначки нових записів. Відкрите на телефоні вважаємо переглянутим, у грі нічого не міняється.
  function fresh(bits) { return !!((state.sections || 0) & ~seen & bits); }
  function look(bits) { seen |= bits & (state.sections || 0); signs(); }
  function signs() { if (select) { select.signs(function (i) { return fresh(0x100 << ORDER.indexOf(tabNames[i])); }); } }

  var page;
  function receive(changed) {
    each(Object.keys(changed), function (key) { state[key] = changed[key]; });
    each(ORDER, function (name) {
      var pane = panes[name];
      each(pane.needs, function (key) {
        if (changed[key] !== undefined && pane.render) {
          pane.dirty = pane.dirty || {};
          pane.dirty[key] = changed[key];
        }
      });
    });
    if (changed.page) {
      // Нову версію сторінки беремо лише на стартовому екрані, щоб не викидати людину з PDA.
      page = page || changed.page;
      renew();
    }
    if (changed.sections !== undefined) {
      seen &= state.sections || 0;
      if (screen === 'pda') { look(0x100 << ORDER.indexOf(active)); }
    }
    if (changed.clock !== undefined && clock) { fill(clock, state.clock); }
    status();
    paint();
  }
  function renew() { if (screen === 'start' && page && state.page !== page) { location.reload(); } }

  // Зв'язок із комп'ютером. Напис з'являється, лише коли дані не наживо.

  var noticeText = '', noticeTimer;
  var linked = false, saved = '', lastHeard = Date.now(), source;
  function status() {
    var s = state.status || {}, save = state.save, text = '';
    if (!lost || book) { return; }
    if (!linked && app) { text = saved ? say('page.saved_at', saved) : say('page.no_data'); }
    else if (!linked) { text = say('page.no_link'); }
    else if (s.source === 'wait') { text = say('page.paused'); }
    else if (s.source === 'save' && save) { text = say('page.from_save', save.time); }
    else if (s.source === 'none') { text = say('page.not_running'); }
    if (linked && noticeText) { text = noticeText; }
    if (lost.textContent !== text) { lost.textContent = text; }
  }
  function notice(text) {
    // Коротке повідомлення в рядку стану.
    clearTimeout(noticeTimer);
    noticeText = text;
    noticeTimer = setTimeout(function () { noticeText = ''; status(); }, 4000);
    status();
  }
  function order(task, answer) {
    // Активне завдання в іграх, де в нього немає окремих цілей.
    var problem = app && !linked ? say('page.no_link') : !state.control ? say('page.order_off')
      : (state.status || {}).source !== 'live' ? say('page.silent') : '';
    function done(text) { if (text) { notice(text); } answer(text); }
    if (problem) { done(problem); } else { send(task, 1, done); }
  }
  function send(task, step, answer) {
    if (app) {
      answers = answer;
      app.order(task, step);
      return;
    }
    var request = new XMLHttpRequest(), problem = say('page.pc_silent');
    request.open('POST', '/active');
    request.timeout = 8000;
    request.setRequestHeader('Content-Type', 'application/json');
    request.setRequestHeader('X-Stalker-PDA', '1');
    request.onloadend = function () {
      try { problem = unfold(JSON.parse(request.responseText)).problem || ''; } catch (e) { /* відповіді немає */ }
      answer(problem && say('page.task_kept', problem));
    };
    request.send(JSON.stringify({ task: task, step: step }));
  }
  var answers;
  if (app) {
    // Це викликає апка.
    window.pdaApp = {
      receive: function (data, first) {
        if (book) { return; } // давня апка не знає про ігри без живих даних
        // Перше повідомлення містить усе: чого в ньому немає, того немає і в грі.
        if (first) { each(Object.keys(state), function (key) { if (data[key] === undefined) { data[key] = null; } }); }
        receive(unfold(data));
      },
      link: function (on, time) { saved = time; setLink(on); },
      answered: function (problem) { problem = unfold(problem); if (answers) { answers(problem && say('page.task_kept', problem)); answers = null; } },
      back: function () {
        // true: закрито відкритий запис; false: апка має вийти з PDA.
        return closeRecord();
      }
    };
  }
  function setLink(on) { linked = on; status(); }
  function heard() { lastHeard = Date.now(); if (!linked) { setLink(true); } }

  function connect() {
    if (source) { source.close(); }
    source = new EventSource('/events?w=' + window.innerWidth + '&h=' + window.innerHeight + '&d=' + (window.devicePixelRatio || 1));
    source.onmessage = function (event) { heard(); receive(unfold(JSON.parse(event.data))); };
    source.addEventListener('alive', heard);
    source.onerror = function () { setLink(false); };
  }

  // Комп'ютер озивається щонайменше раз на 3 секунди. Тиша означає обрив Wi-Fi.
  setInterval(function () {
    if (source && Date.now() - lastHeard > 10000) { setLink(false); lastHeard = Date.now(); connect(); }
  }, 1000);

  function later() {
    // Старий Chrome повідомляє про поворот раніше, ніж оновлює розміри.
    fit();
    setTimeout(fit, 150);
    setTimeout(fit, 500);
  }
  each(['resize', 'orientationchange'], function (name) { window.addEventListener(name, function () { later(); }); });

  // Повний екран і системна кнопка «Назад».
  // Глибина історії: 0 стартовий екран, 1 PDA, 2 відкритий у ньому запис.

  var depth = 0, wasFull = false, silent = false;

  function isFull() { return !!(document.fullscreenElement || document.webkitFullscreenElement); }
  function quiet(result, then) { if (result && result.then) { result.then(then || function () {}, function () {}); } }
  function landscape() {
    // Де замкнути орієнтацію не можна, PDA повертає сама сторінка.
    try { quiet(window.screen.orientation && window.screen.orientation.lock && window.screen.orientation.lock('landscape'), later); } catch (e) { /* не підтримується */ }
  }

  function enter(choice) {
    var root = document.documentElement, ask = root.requestFullscreen || root.webkitRequestFullscreen;
    mode = choice;
    remember('mode', mode);
    screen = 'pda';
    if (ask && !isFull()) { try { quiet(ask.call(root), landscape); } catch (e) { /* лишаємося у вікні */ } }
    deeper(1);
    fit();
  }
  function deeper(to) {
    if (app || depth >= to) { return; }
    depth = to;
    history.pushState({ depth: to }, '');
  }
  function opened(m, close) { m.close = close; deeper(2); }

  function toStart() {
    screen = 'start';
    if (isFull()) { quiet((document.exitFullscreen || document.webkitExitFullscreen).call(document)); }
    if (depth) { silent = true; history.go(-depth); depth = 0; }
    fit();
    if (!silent) { renew(); }
  }

  window.addEventListener('popstate', function (event) {
    if (app) { return; }
    depth = event.state && event.state.depth || 0;
    if (silent) { silent = false; renew(); return; }
    if (screen !== 'pda') { return; }
    if (!depth || !closeRecord()) { toStart(); }
  });
  function closeRecord() {
    var m = panes[active].memo, close = m && m.close;
    if (!close) { return false; }
    m.close = null;
    close();
    panes[active].render(state);
    return true;
  }
  function fullChanged() {
    // Перше «Назад» Android лише знімає повний екран, сторінка про кнопку не дізнається.
    if (wasFull && !isFull() && screen === 'pda') { toStart(); }
    wasFull = isFull();
    if (wasFull) { landscape(); }
    later();
  }
  each(['fullscreenchange', 'webkitfullscreenchange'], function (name) { document.addEventListener(name, fullChanged); });
  // Після перезавантаження сторінки історія може пам'ятати старі кроки.
  if (history.state && history.state.depth) { silent = true; history.go(-history.state.depth); }

  function get(path, done) {
    var request = new XMLHttpRequest();
    request.open('GET', path);
    request.onload = function () { if (request.status === 200) { done(unfold(JSON.parse(request.responseText))); } else { request.onerror(); } };
    request.onerror = function () { setTimeout(function () { get(path, done); }, 2000); };
    request.send();
  }
  get('/ui.json', start);
}());
