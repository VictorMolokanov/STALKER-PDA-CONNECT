// PDA Чистого неба: карта із завданнями, війна угруповань, рейтинг і журнал, у живому режимі й в енциклопедії.
// Корпус, списки й картинки малює cop.js, дотики й карту pda.js. Місця, кольори й написи беруться з розмітки гри. Також ES5.
window.PdaKinds = window.PdaKinds || {};
window.PdaKinds.clearsky = function (kit) {
  'use strict';

  var say = window.PdaWords.word;

  var ui = kit.ui, W = ui.windows, state = kit.state, book = kit.book;
  var box = kit.box, each = kit.each, find = kit.find, kids = kit.kids, num = kit.num, region = kit.region, picture = kit.picture;
  var fill = kit.fill, tap = kit.tap, row = kit.row, rows = kit.rows, clear = kit.clear, pick = kit.pick;
  var STORY = 'primary_task_location', SIDE = 'secondary_task_location';

  return window.PdaKinds.cop(kit, function (panes, t) {
    var words = t.words, stretched = t.stretched, framed = t.framed, strip = t.strip, across = t.across, upright = t.upright, list = t.list;
    var paragraph = t.paragraph, choice = t.choice, link = t.link, chosen = t.chosen;

    function shown(node, end) { return region(find(node, 'texture').x + end); }
    function hint(node) { var h = node && find(node, 'hint_text'); return h ? h.x : ''; }
    function panel(parent, x, y, w, h) { return strip(parent, 'ui_pda2_fr2', x, y, w, h, true); }
    function dialog(parent, x, y, w, h) { return framed(parent, 'ui_icons_PDA_dialog', x, y, w, h); }
    function plain(text) { return String(text || '').replace(/%c\[[^\]]*\]/g, '').replace(/\\n/g, '\n').replace(/\n[ \t]*(\n[ \t]*)+/g, '\n'); }
    function byId(items, id) { return (items || []).filter(function (one) { return one.id === id; })[0]; }
    function tinted(parent, r, a, x, y, w, h) {
      // Картинку гра множить на колір із розмітки.
      var el = picture(parent, r, x, y, w, h);
      if (a.r === undefined) { return el; }
      el.style.backgroundColor = 'rgb(' + [num(a.r), num(a.g), num(a.b)].join() + ')';
      el.style.backgroundBlendMode = 'multiply';
      el.style.webkitMaskImage = el.style.backgroundImage;
      el.style.webkitMaskSize = '100% 100%';
      return el;
    }
    function inked(parent, node, text, x, y, w, align) {
      // Напис кольором і шрифтом свого вузла розмітки.
      var a = find(node, 'text').a, el = words(parent, text === undefined ? find(node, 'text').x : text, a.font, kit.color(a), x, y, w);
      if (align || a.align === 'r' || a.align === 'c') { el.style.textAlign = align || (a.align === 'r' ? 'right' : 'center'); }
      return el;
    }
    function bar(parent, node, x, y, w, h) {
      // Смуга гри: бліда на всю довжину, а поверх кольорова частина. У режимі back росте справа наліво.
      var el = box(parent, x, y, w, h), under = find(node, 'background/texture'), over = find(node, 'progress/texture'), back = node.a.mode === 'back';
      var pale = region(under.x), full = region(over.x), part;
      if (pale) { picture(el, pale, 0, 0, w, h).style.opacity = num(under.a.a) / 255; }
      part = box(el, 0, 0, 0, h);
      part.style.overflow = 'hidden';
      if (back) { part.style.left = 'auto'; part.style.right = '0'; }
      if (full) {
        var ink = tinted(part, full, over.a, 0, 0, w, h);
        if (back) { ink.style.left = 'auto'; ink.style.right = '0'; }
      }
      return function (value) { part.style.width = Math.max(0, Math.min(1, value || 0)) * w + 'px'; };
    }
    function ratio(value, most) { return most ? value / most : 0; }
    function check(parent, x, y, text, tint, on, fn) {
      // Галочка, як у фільтрах журналу. Повертає місце праворуч від себе.
      var el = box(parent, x, y, null, 32), mark = box(el, 4, 7, 17, 17), name = words(el, text, 'letterica16', tint, 28, 8);
      function show() { mark.textContent = ''; stretched(mark, 'ui_PDA_checker' + (on() ? '_t' : '_e'), 0, 0, 17, 17); }
      show();
      el.style.width = name.offsetWidth + 34 + 'px';
      tap(el, function () { fn(); show(); });
      return x + name.offsetWidth + 44;
    }
    function badge(parent, big, over, x, y, w, h) {
      if (big && big[3] > 1) { kit.inside(parent, big, x, y, w, h); }
      stretched(parent, over, x, y, w, h);
    }

    // Шапка гри: смуга з назвою вкладки, самі вкладки біля правого краю і значок, що крутиться.
    // Місця рахуються від розмітки: ліворуч і праворуч рамки стоять на 29 і 826, вміст вкладки починається на 89 і закінчується на 709.

    var TOP = 48, EDGE = ui.edge, noise = find(W.pda, 'noice_static/texture');
    function X(v) { return t.area().x + (v - 29) * t.area().w / 797; }
    function Y(v) { return t.area().y + (v - 89) * t.area().h / 620; }
    var steady = true;  // у списках гри смуга стоїть завжди, крім кількох місць (див. quiet)
    t.scrollbar = function (parent, x, y, length, get, set) { return kit.scrollbar(parent, x, y, length, false, steady && !book(), get, set); };
    function quiet(parent, x, y, w, h) { var was = steady, made; steady = false; made = list(parent, x, y, w, h); steady = was; return made; }
    function decor(pane, node, flat) {
      // Тло, лінії й написи вікна так, як їх складено в розмітці. Товщина ліній лишається своя.
      var a = node.a, name = find(node, 'texture').x, w = num(a.width) * t.area().w / 797, h = num(a.height) * t.area().h / 620;
      if (region(name + '_b')) { strip(pane, name, X(num(a.x)), Y(num(a.y)), w, h, a.vertical === '1'); } else { stretched(pane, name, X(num(a.x)), Y(num(a.y)), w, h); }
      each(kids(node, 'auto_frameline'), function (line) {
        var b = line.a, up = b.vertical === '1';
        strip(pane, find(line, 'texture').x, X(num(a.x) + num(b.x)), Y(num(a.y) + num(b.y)), up ? num(b.width) : num(b.width) * t.area().w / 797,
          up ? num(b.height) * t.area().h / 620 : num(b.height), up);
      });
      each(kids(node, 'auto_static'), function (text) { inked(pane, text, undefined, X(num(a.x) + num(text.a.x)), Y(num(a.y) + num(text.a.y)) - 2); });
    }
    t.build = function (stage, w, h, clean, search) {
      var x = clean ? 6 : EDGE.l + 9, y = clean ? 2 : EDGE.t + 7, room = w - 2 * x, tabs = [], end = x + room - 51, base = y + 15;
      if (clean) { t.glass(stage, 0, 0, w, h); } else { t.shell(stage, w, h); }
      t.area({ x: x, y: y + TOP, w: room, h: h - y - TOP - (clean ? 5 : EDGE.b + 5) });
      each(t.order, function (name) { panes[name].el = box(stage, 0, 0, null, null, 'pane'); panes[name].render = null; });
      var C = find(W.pda, 'caption_static'), S = find(W.pda, 'anim_static');
      stretched(stage, find(C, 'texture').x, x, y, room, TOP);
      kit.animation(stage, { a: { x: x + room - 43, y: y + 12, width: S.a.frame_width, height: S.a.frame_height, frames: S.a.frames, duration: S.a.duration,
        columns: S.a.columns, frame_width: S.a.frame_width, frame_height: S.a.frame_height }, c: S.c });
      var made = t.order.map(function (name, i) {
        var node = t.button[name], el = box(stage, 0, base, 10, 27), text = words(el, find(node, 'text').x, find(node, 'text').a.font, '', 15, 5), wide = text.offsetWidth + 30;
        el.style.width = wide + 'px';
        // Вибрана вкладка лишається натиснутою: це стан _t, а не _d.
        var skins = ['e', 't'].map(function (s) {
          var skin = strip(el, find(node, 'texture_' + s).x, 0, 0, wide, 27);
          el.insertBefore(skin, text);
          return skin;
        });
        tabs.push({ skins: skins, text: text, colors: ['e', 't'].map(function (s) { return kit.color(find(node, 'text_color/' + s).a); }) });
        tap(el, function () { select(i); }, '', node.a.hint);
        return { el: el, w: wide };
      });
      for (var i = made.length - 1; i >= 0; i--) {
        end -= made[i].w;
        made[i].el.style.left = end + 'px';
        end -= 1;
      }
      var title = inked(stage, C, '', x + 24, base + 5);
      if (book()) {
        var field = box(stage, x + 14, base - 2, end - x - 22, 31);
        search(field);
      } else {
        // Обом написам поруч тісно, тому стан зв'язку на свій час стає на місце назви (правило в pda.css).
        select.lost = words(stage, '', 'letterica16', title.style.color, x + 24, base + 5, end - x - 30, 'line lost instead');
        select.lost.style.textAlign = 'left';
        stage.insertBefore(select.lost, title);
      }
      if (noise) {
        // Подряпини й відблиск скла гра малює поверх усього.
        var glare = picture(stage, region(noise.x), clean ? 0 : EDGE.l, clean ? 0 : EDGE.t, clean ? w : w - EDGE.l - EDGE.r, clean ? h : h - EDGE.t - EDGE.b);
        glare.style.opacity = num(noise.a.a) / 255;
        glare.style.pointerEvents = 'none';
        glare.style.zIndex = 9;
      }
      function select(index) {
        each(tabs, function (one, i) {
          each(one.skins, function (s, k) { s.style.visibility = (i === index) === (k === 1) ? 'inherit' : 'hidden'; });
          one.text.style.color = one.colors[i === index ? 1 : 0];
        });
        if (!book()) { fill(title, find(C, 'text').x + find(t.button[t.order[index]], 'text').x); }
        kit.show(t.order[index]);
      }
      select.signs = function () {};
      return select;
    };

    // Карта і завдання

    function spots(task) { return !task ? [] : task.spots || (task.spot ? [task.spot] : []); }
    var GROUPS = [['goal', say('page.tasks')], ['person', say('page.people')], ['treasure', say('page.caches')], ['point', say('page.bases')]];

    panes.map = { find: ['tasks', 'locations'], needs: ['tasks', 'active', 'second', 'locations', 'motion', 'level'], build: function (pane, m) {
      var T = W.tasks, area = t.area(), all = book(), x = area.x, y = area.y, w = area.w, kx = w / 797, head = all ? 34 : 88, side = all ? 330 : 292 * kx;
      var fw = w - 37, fh = area.h - head - 32, first = Object.keys(ui.maps).filter(function (n) { return ui.maps[n].global; })[0], place, levels = null;
      m.kinds = m.kinds || { person: true };
      m.hidden = m.hidden || {};
      if (m.list === undefined) { m.list = !!all; }

      function H(v) { return y + (v - 89) * 88 / 101; }
      if (!all) {
        // Рамка двох завдань над картою.
        strip(pane, 'ui_pda2_fr2', x, y, w, 130, true);
        strip(pane, 'ui_pda2_line_d', x + 6 * kx, y + 1, 783 * kx, 4);
        strip(pane, 'ui_pda2_line_v', x + 788 * kx, y + 6, 3, 60, true);
        stretched(pane, 'ui_pda2_delimiter_03', x, H(168), w, 27);
        strip(pane, 'ui_pda2_split', X(70), H(132), 746 * kx, 7);
      }
      framed(pane, 'ui_pda2_mapframe', x, y + head, w, area.h - head);
      var map = new kit.MapView(pane, { x: x + 6, y: y + head + 5, width: fw, height: fh }, m.view);
      each([0, 1], function (i) {
        // Смуги прокрутки карти, як у грі: праворуч і знизу.
        var part = i ? map.h : map.w, length = i ? area.h - head - 11 : fw;
        map.moved.push(kit.scrollbar(pane, i ? x + w - 26 : x + 6, i ? y + head + 5 : y + area.h - 22, length, !i, true, function () {
          var whole = map.size[i] * map.scale, seen = Math.min(part, whole);
          return [map.center[i] * map.scale - seen / 2, seen, whole];
        }, function (to) {
          var half = Math.min(part, map.size[i] * map.scale) / 2;
          map.follow = false;
          map.center[i] = Math.max(half, Math.min(map.size[i] * map.scale - half, to + half)) / map.scale;
          map.draw();
        }));
      });
      if (all && !m.view) { map.go(first); }
      m.view = map;
      map.wanted = function (l) {
        // У самій грі карта показує все, що знає гравець. Фільтри потрібні лише енциклопедії, де міток сотні.
        if (l.kind === 'goal' && m.hidden[l.object]) { return false; }
        return !all || l.kind === 'changer' || m.kinds[l.kind === 'base' ? 'point' : l.kind] || all.words.length > 0
          || (map.pin && map.pin.key === l.type + ':' + l.object) || spots(chosen(state.tasks, m)).some(function (s) { return s[1] === l.object; });
      };
      map.extra = function () {
        var task = all && chosen(state.tasks, m), out = [];
        each(spots(task), function (s) {
          each(state.locations, function (l) {
            if (l.type === s[0] && l.object === s[1] && l.type !== STORY && l.type !== SIDE) {
              out.push([task.story ? STORY : SIDE, l.level, l.position[0], l.position[1], task.title]);
            }
          });
        });
        return out;
      };

      // Два рядки, як у грі: сюжетне завдання і вибране додаткове.
      var story, second, S = find(T, 'storyline_task_item'), A = find(T, 'secondary_task_item'), open_ = find(T, 'btn_second_task');
      function aim(node, top, which) {
        tap(picture(pane, shown(node, '_e'), X(num(node.a.x)), top, 22, 22), function () { var task = which(); if (task) { focus(task); } }, '', hint(node));
      }
      if (all) {
        var at = x + 44;
        each(GROUPS, function (g) {
          at = check(pane, at, y + 1, g[1], t.PLAIN, function () { return m.kinds[g[0]]; }, function () { m.kinds[g[0]] = !m.kinds[g[0]]; map.setSpots(); });
        });
        place = words(pane, '', 'letterica18', t.ORANGE, at, y + 8, x + w - at - 8);
        place.style.textAlign = 'right';
        tap(place, function () {
          if (levels) { m.close = null; shut(); return; }
          var names = Object.keys(ui.maps).filter(function (n) { return ui.maps[n].global; }), h = Math.min(fh - 4, names.length * 34 + 26);
          levels = dialog(pane, x + w - 270, y + head + 8, 260, h);
          levels.style.zIndex = 9;
          var into = list(levels, 10, 12, 240, h - 24);
          each(names, function (n) { choice(into, ui.maps[n].name, n === map.place, function () { m.close = null; shut(); map.pin = null; map.go(n); }); });
          into.refresh();
          kit.opened(m, shut);
        });
        map.moved.push(function () { var name = ui.maps[map.level()].name; if (place.textContent !== name) { fill(place, name); } });
      } else {
        story = { icon: box(pane, X(35), H(98), 41, 30), text: inked(pane, find(S, 't_caption'), '', X(78), H(100), 700 * kx) };
        stretched(pane, 'ui_pda2_mtask_overlay', X(34), H(96), 43, 33);
        second = { text: inked(pane, find(A, 't_caption'), '', X(78), H(147), 670 * kx), index: inked(pane, find(T, 'second_task_index'), '', X(782) - 60, H(147), 60) };
        each([story.text, second.text], function (el) { el.style.overflow = 'hidden'; el.style.textOverflow = 'ellipsis'; });
        tap(story.text, function () { reveal(main()); }, 'thin-tap');
        tap(second.text, function () { reveal(extra()); }, 'thin-tap');
        aim(find(T, 'btn_task_focus'), H(104), main);
        aim(find(T, 'btn_task_focus2'), H(145), extra);
      }
      function shut() { if (levels) { pane.removeChild(levels); levels = null; } }
      tap(all ? picture(pane, shown(open_, '_e'), x + 4, y + head - 33, 36, 30) : picture(pane, shown(open_, '_e'), X(35), H(138), 41, 30), function () { toggle(); }, 'plain-tap', hint(open_));

      // Кнопки карти сіткою три на три, як у грі.
      var cell = 36, pad = box(pane, x + 6 + fw - 3 * cell - 4, y + head + 5 + fh - 3 * cell - 4, 3 * cell, 3 * cell, 'tools');
      function step(dx, dy) {
        return function () { map.center[0] += dx * map.w / 4 / map.scale; map.center[1] += dy * map.h / 4 / map.scale; map.follow = false; map.draw(); };
      }
      var moves = [legend, step(0, -1), function () { map.zoom(1.5); }, step(-1, 0), all ? null : function () { map.toActor(); }, step(1, 0),
        function () { map.zoom(1 / 1.5); }, step(0, 1), function () { map.toGlobalMap(); }];
      each(moves, function (move, i) {
        var node = find(T, 'btn_nav_parent/btn_nav_' + i), r = node && shown(node, '_e');
        if (move && r) { tap(picture(pad, r, i % 3 * cell + 2, Math.floor(i / 3) * cell + 2, cell - 4, cell - 4), move, 'plain-tap', hint(node)); }
      });
      var signs = null;
      function legend() {
        if (signs) { m.close = null; hide(); return; }
        var node = find(T, 'map_legend_wnd'), items = kids(find(node, 'legend_list'), 'item'), wide = 250 * kx, h = Math.min(fh - 8, items.length * 26 + 58), into;
        signs = dialog(pane, X(29 + 522), y + head + 8, wide, h);
        signs.style.zIndex = 8;
        words(signs, find(node, 't_caption/text').x, 'letterica16', t.DIM, 16, 12);
        strip(signs, 'ui_pda2_line_d', 14, 34, wide - 28, 4);
        into = quiet(signs, 14, 44, wide - 26, h - 54);
        each(items, function (i) {
          var image = find(i, 'image'), skin = find(image, 'texture'), r = region(skin.x), el = row(into, 26), a = image.a, k = 1.2;
          if (r) { tinted(el, r, skin.a, num(a.x) * k, 3 + num(a.y), num(a.width) * k, num(a.height)); }
          inked(el, find(i, 'text_static'), undefined, 40, 4);
        });
        into.refresh();
        cross = region('ui_task_bt_close_e');
        if (cross) { tap(picture(signs, cross, wide - 28, 10, 16, 16), function () { m.close = null; hide(); }); }
        kit.opened(m, hide);
      }
      function hide() { if (signs) { pane.removeChild(signs); signs = null; } }

      // Список завдань
      var board = box(pane, x + 11, y + head + 11, side, fh - 10), L = find(T, 'second_task_wnd');
      board.style.zIndex = 7;
      dialog(board, 0, 0, side, fh - 10);
      var title = words(board, '', 'letterica16', t.DIM, 16, 12, side - 60), count = inked(board, find(L, 't_counter'), '', side - 110, 12, 60), cross = region('ui_task_bt_close_e');
      if (cross) { tap(picture(board, cross, side - 32, 10, 16, 16), function () { if (m.chosen) { back(); } else { toggle(); } }); }
      strip(board, 'ui_pda2_line_d', 12, 34, side - 24, 4);
      var into = list(board, 10, 40, side - 20, fh - 66);

      function main() { return byId(state.tasks, state.active); }
      function extra() { return byId(state.tasks, state.second); }
      function others() { return (state.tasks || []).filter(function (one) { return all || !one.story; }); }
      function toggle() { m.list = !m.list; m.chosen = null; m.close = null; render(); map.setSpots(); }
      function back() { m.chosen = null; m.close = null; map.setSpots(); render(true); }
      function look(s) {
        map.pin = null;
        map.setSpots();
        // Мітка має бути видна поруч зі списком, а не під ним.
        if (map.show(s[0], s[1]) && m.list) { map.center[0] -= (side + 10) / 2 / map.scale; map.draw(); }
      }
      function focus(task) { if (spots(task).length) { look(spots(task)[0]); } }
      function open(task) { pick(m, task.id); render(true); focus(task); }
      function touched(task) {
        // Як у Поклику: перший дотик показує місце й відкриває опис, другий робить завдання активним у грі.
        var same = m.last === task.id && m.timer;
        clearTimeout(m.timer);
        m.timer = null;
        m.last = task.id;
        if (same) { if (task.id !== state.second && m.wait !== task.id) { choose(task.id); } return; }
        focus(task);
        m.timer = setTimeout(function () { m.timer = null; open(task); }, 400);
      }
      function choose(id) {
        m.wait = id;
        render();
        // Гра прийняла вибір, але новий стан приходить на мить пізніше.
        kit.order(id, function (problem) { setTimeout(function () { if (m.wait === id) { m.wait = null; render(); } }, problem ? 0 : 2000); });
      }
      function reveal(task) { if (task) { m.list = true; open(task); } }
      function render(home) {
        var task = chosen(state.tasks, m), items = others();
        if (story) {
          var one = main(), two = extra(), extras = items.length;
          story.icon.textContent = '';
          if (one && one.icon) { kit.inside(story.icon, one.icon, 0, 0, 41, 30); }
          fill(story.text, one ? one.title : '');
          fill(second.text, two ? two.title : '');
          fill(second.index, two ? items.indexOf(two) + 1 + ' / ' + extras : '');
        }
        board.style.display = m.list ? '' : 'none';
        if (!m.list) { return; }
        clear(into, home);
        fill(title, task ? '' : all ? say('page.tasks') : find(L, 't_caption/text').x);
        fill(count, task ? '' : items.length);
        if (task) {
          paragraph(into, task.title, t.WHITE, null, 2);
          if (task.from) { paragraph(into, task.from, t.DIM, 'letterica16', 2); }
          if (task.received) { paragraph(into, task.received, t.DIM, 'letterica16', 2); }
          if (all && spots(task).length) { link(into, say('page.show_on_map'), function () { focus(task); }); }
          else if (task.note) { paragraph(into, say('page.goal', task.note), t.DIM, 'letterica16', 6); }
          if (task.where && ui.maps[state.level] && task.where !== ui.maps[state.level].name) { paragraph(into, task.where, t.DIM, 'letterica16', 4); }
          if (task.text) { paragraph(into, task.text, t.PLAIN, 'letterica16', 8); }
          each(task.steps, function (s) { if (s.text) { paragraph(into, s.text, t.PLAIN, 'letterica16', 10); } });
          each(spots(task).length > 1 ? spots(task) : [], function (s, i) {
            tap(paragraph(into, say('page.place', i + 1), t.ORANGE, 'letterica16', 10), function () { look(s); }, 'row-tap');
          });
          if (task.steps) {
            paragraph(into, say('page.reward'), t.ORANGE, 'letterica16', 14);
            paragraph(into, task.reward || say('page.no_reward'), task.reward ? t.LIGHT : t.DIM, 'letterica16', 4);
          }
        } else {
          if (!all) { rows(into, items, line); } else { rows(into, items, function (one) {
            var el = choice(into, one.title, one.id === state.second, function () { open(one); }, one.story ? t.LIGHT : t.PLAIN, 34), r = region(one.story ? 'ui_cur_task' : 'ui_pda2_secondary_task');
            if (r) { tinted(el, r, one.story ? {} : { r: 242, g: 231, b: 11 }, 9, 8, 17, 18); }
          }); }
        }
        into.refresh();
      }
      function line(one) {
        // Рядок списку, як у грі: назва й дві кнопки, показати мітку й навести карту.
        var node = find(L, 'task_item'), el = row(into), on = one.id === state.second, name = box(el, 8, 5, side - 118, null, 'text'), at = side - 104;
        kit.fontOf(name, { font: 'letterica18' });
        name.style.color = kit.color(find(node, on ? 'activ' : 'read').a);
        fill(name, one.title);
        el.style.height = Math.max(35, name.offsetHeight + 10) + 'px';
        if (m.wait === one.id && !on) { el.style.backgroundColor = 'rgba(120,125,130,.14)'; }
        tap(el, function () { touched(one); }, 'row-tap');
        if (!one.spot) { return; }
        var key = one.spot[1], eye = box(el, at, 5, 24, 21);
        function look_() { eye.textContent = ''; picture(eye, region('ui_task_bt_visible_' + (m.hidden[key] ? 't' : 'e')), 0, 0, 24, 21); }
        look_();
        tap(eye, function (event) { m.hidden[key] = !m.hidden[key]; look_(); map.setSpots(); }, '', hint(find(node, 'btn_view')));
        tap(picture(el, region('ui_task_bt_center_e'), at + 38, 5, 21, 21), function () { m.hidden[key] = false; look_(); focus(one); }, '', hint(find(node, 'btn_focus')));
      }
      return function (changed) {
        var full = changed === state || changed.locations !== undefined || changed.tasks !== undefined || changed.level !== undefined;
        if (full) { map.setSpots(); } else if (changed.motion) { map.move(); }
        if (!all && state.level && m.level !== state.level) { m.level = state.level; map.follow = true; map.toActor(); }
        if (changed === state || changed.tasks !== undefined || changed.active !== undefined || changed.second !== undefined) { render(); }
        if (all && all.words.length && changed.locations !== undefined && (state.locations || []).length) { map.meet(); }
      };
    } };

    // Війна угруповань

    panes.war = { find: ['factions'], needs: ['war', 'player', 'factions'], build: function (pane, m) { return (book() ? sides : front)(pane, m); } };

    function front(pane, m) {
      // Вікно гри цілком: кожна річ стоїть на своєму місці, лише стиснута до пропорцій екрана телефона.
      var F = W.war, area = t.area(), kx = area.w / 797, ky = area.h / 620, both = ['our', 'enemy'], parts = {};
      function text(name, value) {
        var a = find(F, name).a;
        // Напис біля правого краю росте ліворуч, тому місце для нього починається раніше.
        var spare = find(F, name + '/text').a.align === 'r' ? 120 : 0;
        return inked(pane, find(F, name), value, X(num(a.x) - spare), Y(num(a.y)), (num(a.width) + spare) * kx);
      }
      strip(pane, 'ui_pda2_fr', area.x, area.y, area.w, area.h, true);
      stretched(pane, 'ui_pda2_fr_delimiter_fraction', area.x, Y(340), area.w, 103 * ky);
      text('target_static');
      text('state_static');
      each([1, 2], function (n) { var a = find(F, 'static_line' + n).a; strip(pane, 'ui_pda2_line_' + (n === 1 ? 'h' : 'd'), X(num(a.x)), Y(num(a.y)), num(a.width) * kx, 3); });
      each([3, 4], function (n) { var a = find(F, 'static_line' + n).a; strip(pane, 'ui_pda2_line_v', X(num(a.x)), Y(num(a.y)), 3, num(a.height) * ky, true); });
      each(['left', 'right'], function (n) { var a = find(F, 'static_line_' + n).a; strip(pane, 'ui_pda2_line_d', X(num(a.x)), Y(num(a.y)), num(a.width) * kx, 4); });
      var title = text('target_caption', ''), goal = quiet(pane, X(262), Y(155), 335 * kx, 112 * ky), stages = box(pane, X(210), Y(370), 434 * kx, 36), note = words(pane, '', 'letterica16', t.LIGHT, X(230), Y(412), 394 * kx);
      note.style.textAlign = 'center';
      each(both, function (who) {
        var icon = find(F, 'static_' + who + '_icon').a, one = parts[who] = {};
        var tall = num(icon.height) * ky, wide = tall * 251 / 196, x = X(num(icon.x));  // герб зберігає свої пропорції й тримається краю
        one.icon = box(pane, who === 'our' ? x : x + num(icon.width) * kx - wide, Y(num(icon.y)), wide, tall);
        one.name = text('static_' + who + '_name', '');
        text('static_' + who + '_frac_info');
        each(['mem_count', 'resource'], function (what) {
          var a = find(F, 'progress_' + who + '_' + what).a;
          text('static_' + who + '_' + what);
          one[what] = bar(pane, find(F, 'progress_' + who + '_' + what), X(num(a.x)), Y(num(a.y)) + 4, num(a.width) * kx, num(a.height) * ky);
        });
        var s = find(F, 'progress_' + who + '_state').a;
        one.state = bar(pane, find(F, 'progress_' + who + '_state'), X(num(s.x)), Y(num(s.y)), num(s.width) * kx, num(s.height) * ky);
      });
      return function render() {
        var war = state.war, most = war ? war.most : {}, me = war && byId(war.factions, war.me), shownStages = me ? me.stages : [];
        fill(title, me ? me.title : war ? ui.words.ui_st_no_faction : '');
        clear(goal);
        if (me && me.text) { paragraph(goal, me.text, 'rgb(170,170,170)', 'letterica16', 0).style.textAlign = 'center'; }
        else if (!war) { paragraph(goal, say('page.no_war'), t.DIM, 'letterica16', 10).style.textAlign = 'center'; }
        goal.refresh();
        each(both, function (who, i) {
          var f = war && byId(war.factions, i ? war.enemy : war.me) || null, one = parts[who];
          if (!me) { f = null; }
          one.icon.textContent = '';
          badge(one.icon, f && f.big, 'ui_fm_over_fraction_logo_' + (i ? 'r' : 'l'), 0, 0, 196 * ky * 251 / 196, 196 * ky);
          fill(one.name, f ? f.name : '');
          one.state(f ? ratio(f.power, most.power) : 0);
          one.mem_count(f ? ratio(f.members, most.members) : 0);
          one.resource(f ? ratio(f.resource, most.resource) : 0);
        });
        stages.textContent = '';
        fill(note, '');
        var step = 71 * kx, from = (434 * kx - shownStages.length * step + 17 * kx) / 2;
        each(shownStages, function (s, i) {
          tap(kit.inside(stages, s.icon, from + i * step, 0, 54 * kx, 32), function () { fill(note, note.textContent === s.text ? '' : s.text); }, 'thin-tap', s.text);
        });
      };
    }

    function relations(into, items, width) {
      paragraph(into, say('page.at_start'), t.ORANGE, 'letterica16', 14);
      each(items, function (r) {
        var el = row(into, 26);
        words(el, r.name, 'letterica16', t.PLAIN, 10, 6);
        words(el, r.text, 'letterica16', r.color, 0, 6, width - 30).style.textAlign = 'right';
      });
    }

    function sides(pane, m) {
      var s = t.sheet(pane, find(W.pda, 'tab').c.filter(function (b) { return b.a.id === 'eptFractionWar'; })[0].a.hint, say('page.war_note'));
      var a = Math.round(s.w * 0.27), names = list(s.el, s.x, s.y + 1, a, s.h - 2), wide = s.w - a - 1, card = list(s.el, s.x + a + 1, s.y + 1, wide, s.h - 2);
      upright(s.el, s.x + a, s.y, s.h);
      return function render() {
        var items = state.factions || [], now = chosen(items, m) || items[0];
        clear(names);
        each(items, function (f) {
          var el = choice(names, f.name, f === now, function () { pick(m, f.id); m.home = true; render(); }, null, f.wide ? 84 : 14);
          if (f.wide) { el.style.height = '38px'; badge(el, f.wide, 'ui_fm_list_foverlay', 8, 3, 74, 32); }
        });
        names.refresh();
        clear(card, m.home);
        m.home = false;
        if (now) {
          var top = row(card, now.big ? 122 : 40);
          if (now.big) { badge(top, now.big, 'ui_fm_over_fraction_logo_l', 10, 8, 142, 110); }
          words(top, now.name, 'letterica25', t.WHITE, now.big ? 166 : 10, 12);
          if (now.location) { words(top, ui.words.st_location + ' ' + now.location, 'letterica16', t.PLAIN, now.big ? 166 : 160, 48); }
          if (now.base) { words(top, say('page.base', now.base), 'letterica16', t.PLAIN, now.big ? 166 : 160, now.location ? 72 : 16); }
          if (now.spot) { link(card, say('page.show_base'), function () { kit.showOnMap(now.spot); }); }
          if (now.stages.length) { paragraph(card, say('page.war_stages'), t.ORANGE, 'letterica16', 14); }
          each(now.stages, function (stage, i) {
            var el = row(card, 40);
            if (stage.icon) { kit.inside(el, stage.icon, 10, 4, 58, 31); }
            words(el, i + 1 + '. ' + stage.title, 'letterica18', t.LIGHT, 80, 9, wide - 110);
            each(stage.places, function (p) {
              var line = paragraph(card, p.name, p.spot ? t.ORANGE : t.PLAIN, 'letterica16', 4);
              line.style.paddingLeft = '80px';
              if (p.spot) { tap(line, function () { kit.showOnMap(p.spot); }, 'row-tap'); }
            });
          });
          relations(card, now.relations, wide);
        }
        card.refresh();
      };
    }

    // Рейтинг

    panes.ranking = { find: ['people'], needs: ['player', 'statistics', 'war', 'people'], build: function (pane, m) { return (book() ? known : mine)(pane, m); } };

    function face(hero, icon, x, y, p) {
      // Портрет, звання й угруповання гравця, однакові на двох вкладках.
      if (p.icon) { kit.inside(hero, p.icon, x, y, 166, 88); }
      stretched(hero, 'ui_fm_over_chars', x, y, 166, 88);
      if (p.rank_icon) { kit.inside(hero, p.rank_icon, x + 178, y, 40, 37); }
      badge(hero, p.wide, 'ui_fm_base_fraction', x + 170, y + 40, 116, 47);
    }
    function middle(pane, node, word) {
      inked(pane, node, find(node, 'text').x + ui.words[word], X(num(node.a.x)), Y(num(node.a.y)) - 3);
    }

    function mine(pane) {
      var R = W.ranking, area = t.area(), C = find(R, 'actor_ch_info'), k = area.w / 797, values = [], hero, bright = kit.color(find(R, 'stat_info/value').a);
      decor(pane, find(R, 'background'));
      decor(pane, find(R, 'center_background'));
      hero = box(pane, 0, 0);
      each(kids(find(R, 'stat_info'), 'stat'), function (stat) {
        var name = inked(pane, stat, undefined, X(num(stat.a.x)), Y(num(stat.a.y)) - 2);
        values.push(words(pane, '', 'letterica16', bright, name.offsetLeft + name.offsetWidth + 6, name.offsetTop));
      });
      middle(pane, find(R, 'center_caption'), 'ui_ranking_center_caption');
      inked(pane, find(R, 'fraction_static'), undefined, X(46), Y(343) - 4);
      each(['fraction_line1', 'fraction_line2'], function (n) { var a = find(R, n).a; strip(pane, find(R, n + '/texture').x, X(num(a.x)), Y(num(a.y)), num(a.width) * k, num(a.height)); });
      var L = find(R, 'fraction_list'), into = list(pane, X(46), Y(364), 773 * k, Y(702) - Y(364));
      return function render() {
        var p = state.player, s = state.statistics, war = state.war;
        hero.textContent = '';
        if (p) {
          var x = X(46), c;
          face(hero, null, X(42), Y(92), p);
          inked(hero, find(C, 'name_static'), p.name, x, Y(210), 210 * k).style.overflow = 'hidden';
          c = inked(hero, find(C, 'community_caption'), undefined, x, Y(240));
          inked(hero, find(C, 'community_static'), p.community, x + c.offsetWidth + 6, Y(240));
          c = inked(hero, find(R, 'money_caption'), undefined, x, Y(265));
          inked(hero, find(R, 'money_value'), p.money + ' RU', x + c.offsetWidth + 6, Y(265));
        }
        each(values, function (el, i) { fill(el, s ? s.values[i] : '–'); });
        clear(into);
        if (!war) { paragraph(into, say('page.no_war'), t.DIM, 'letterica16', 10); }
        each(war && war.factions, function (f, i) {
          var el = row(into, 62), v = f.goodwill;
          inked(el, find(L, 'serial_number'), String(i + 1), 8 * k, 5);
          inked(el, find(L, 'name'), f.name, 33 * k, 5);
          each([['location', f.location], ['power', String(f.power)]], function (line, n) {
            var cap = inked(el, find(L, line[0] + '_static'), undefined, 33 * k, 24 + n * 17);
            inked(el, find(L, line[0] + '_value'), line[1], 33 * k + 6 + cap.offsetWidth, 24 + n * 17);
          });
          each([['minus', -v - 1000], ['center_minus', -v], ['center_plus', v], ['plus', v - 1000]], function (one) {
            var node = find(L, 'relation_' + one[0]);
            bar(el, node, num(node.a.x) * k, 11, num(node.a.width) * k, 32)(one[1] / 1000);
          });
          stretched(el, 'ui_pda2_delimiter_02', 446 * k, 10, 35 * k, 44);
          each(['minus', 'plus'], function (one) { stretched(el, 'ui_pda2_delimiter_01', num(find(L, 'border_' + one).a.x) * k, 47, 10, 5); });
          inked(el, find(L, 'enemy_static'), undefined, 340 * k, 44, 101 * k);
          inked(el, find(L, 'frined_static'), undefined, 487 * k, 44, 101 * k);
          badge(el, f.wide, 'ui_fm_list_foverlay', 642 * k, 4, 127, 53);
        });
        into.refresh();
      };
    }

    function known(pane, m) {
      var s = t.sheet(pane, say('page.people'), say('page.counters_note')), a = Math.round(s.w * 0.34), wide = s.w - a - 1;
      upright(s.el, s.x + a, s.y, s.h);
      var people = list(s.el, s.x, s.y + 1, a, s.h - 2), card = list(s.el, s.x + a + 1, s.y + 1, wide, s.h - 2);
      return function render() {
        var crowd = state.people || [], items = [], last = null, now = chosen(crowd, m) || crowd[0];
        each(crowd, function (p) {
          if (p.community !== last) { last = p.community; items.push({ name: last }); }
          items.push(p);
        });
        clear(people);
        rows(people, items, function (p) {
          choice(people, p.name, p === now, function () { if (p.id) { pick(m, p.id); m.home = true; render(); } }, p.id ? null : t.ORANGE, p.id ? 24 : 10);
        });
        people.refresh();
        clear(card, m.home);
        m.home = false;
        if (now) {
          var el = row(card, 104);
          if (now.icon) { kit.inside(el, now.icon, 10, 8, 132, 86); }
          stretched(el, 'ui_fm_over_chars', 10, 8, 132, 86);
          each([[now.name, t.WHITE], [now.community, t.PLAIN], [now.rank, t.PLAIN], [now.reputation, t.PLAIN]], function (one, i) {
            words(el, one[0], i ? 'letterica16' : 'letterica18', one[1], 146, 10 + i * 23, wide - 170).style.overflow = 'hidden';
          });
          if (now.role) { paragraph(card, now.role, t.LIGHT, 'letterica16', 6); }
          if (now.spot) { link(card, say('page.show_on_map'), function () { kit.showOnMap(now.spot); }); }
          if (now.note) { paragraph(card, now.note, t.DIM, 'letterica16', 6); }
          if (now.rules.length) {
            paragraph(card, say('page.upgrades_by'), t.ORANGE, 'letterica16', 14);
            paragraph(card, now.rules.join(', '), t.PLAIN, 'letterica16', 4);
          }
          if (now.bio) { paragraph(card, now.bio, t.PLAIN, null, 8); }
        }
        card.refresh();
      };
    }

    // Журнал

    panes.logs = { find: ['messages', 'upgrades'], needs: ['news', 'player', 'clock', 'today', 'messages', 'upgrades'], build: function (pane, m) { return (book() ? told : diary)(pane, m); } };

    function told(pane, m) {
      // В енциклопедії тут те, що передають по рації, і вдосконалення зброї та костюмів.
      var s = t.sheet(pane, say('page.news_upgrades'), say('page.news_note')), a = Math.round(s.w * 0.32), wide = s.w - a - 1;
      upright(s.el, s.x + a, s.y, s.h);
      var names = list(s.el, s.x, s.y + 1, a, s.h - 2), body = list(s.el, s.x + a + 1, s.y + 1, wide, s.h - 2);
      function upgrade(one) {
        var el = row(body), left = 12, name, text, y = 8;
        if (one.icon) { kit.inside(el, one.icon, 12, 10, 70, 40); }
        left = 94;
        function line(value, tint) {
          if (!value) { return; }
          text = words(el, value, 'letterica16', tint, left, y, wide - left - 34, 'text');
          text.style.lineHeight = '20px';
          y += text.offsetHeight + 2;
        }
        name = one.cost ? words(el, ui.words.st_upgr_cost + ' ' + one.cost + ' RU', 'letterica16', 'rgb(220,185,85)', wide - 200, 8, 172) : null;
        if (name) { name.style.textAlign = 'right'; }
        line(one.name, t.LIGHT);
        line(one.gain, t.ORANGE);
        line(one.text, t.PLAIN);
        if (one.unable.length) { line(say('page.unable', one.unable.join(', ')), t.DIM); }
        if (one.data.length) { line(say('page.need_data', one.data.join(', ')), t.DIM); }
        el.style.height = Math.max(58, y + 8) + 'px';
      }
      return function render() {
        var talk = state.messages || [], ups = state.upgrades || [], items = [], places = [];
        each(talk, function (one) { if (places.indexOf(one.place) < 0) { places.push(one.place); } });
        if (places.length) { items.push({ name: say('page.messages') }); }
        each(places, function (p) { items.push({ id: 'place:' + p, name: p || say('page.no_level_name'), place: p }); });
        each([[say('page.weapons'), false], [say('page.suits'), true]], function (kind) {
          var found = ups.filter(function (u) { return u.outfit === kind[1]; });
          if (found.length) { items.push({ name: kind[0] }); }
          each(found, function (u) { items.push(u); });
        });
        var now = chosen(items, m) || items.filter(function (i) { return i.id; })[0];
        clear(names);
        rows(names, items, function (one) {
          choice(names, one.name, now && one.id === now.id, function () { if (one.id) { pick(m, one.id); m.home = true; render(); } }, one.id ? null : t.ORANGE, one.id ? 24 : 10);
        });
        names.refresh();
        clear(body, m.home);
        m.home = false;
        if (now && now.tiers) {
          var top = row(body, 74), r = now.icon, k = r ? Math.min(150 / r[3], 62 / r[4], 1.4) : 0, lines = [];
          if (r) { picture(top, r, 12, 6, r[3] * k, r[4] * k); }
          words(top, now.name, 'letterica18', t.WHITE, 176, 12, wide - 200);
          words(top, now.who.length ? say('page.made_by', now.who.join(', ')) : say('page.made_by_none'), 'letterica16', t.PLAIN, 176, 36, wide - 200, 'text');
          each(now.tiers, function (tier, i) {
            lines.push({ title: say('page.step', i + 1) });
            each(tier, function (one, n) { if (n && tier[n - 1].group === one.group) { lines.push({ or: true }); } lines.push(one); });
          });
          rows(body, lines, function (one) {
            if (one.title) { paragraph(body, one.title, t.ORANGE, 'letterica16', 12); }
            else if (one.or) { paragraph(body, say('page.or'), t.DIM, 'letterica16', 0); }
            else { upgrade(one); }
          });
        } else if (now) {
          rows(body, talk.filter(function (one) { return one.place === now.place; }), function (one) { paragraph(body, one.text, 'rgb(189,189,224)', null, 10); });
        }
        body.refresh();
      };
    }

    function diary(pane, m) {
      var G = W.logs, area = t.area(), k = area.w / 797, C = find(G, 'actor_ch_info'), hero;
      m.on = m.on || [true, true];
      decor(pane, find(G, 'background'));
      decor(pane, find(G, 'center_background'));
      hero = box(pane, 0, 0);
      each(['filter_news', 'filter_talk'], function (name, i) {
        var node = find(G, name), text = find(node, 'text');
        check(pane, X(num(node.a.x)) - 4, Y(num(node.a.y)) - 8, text.x, kit.color(text.a), function () { return m.on[i]; }, function () { m.on[i] = !m.on[i]; render(true); });
      });
      var cap = inked(pane, find(G, 'date_caption'), undefined, X(583) - 160, Y(100), 154), clock = inked(pane, find(G, 'date'), '', X(583), Y(100));
      inked(pane, find(G, 'period_caption'), undefined, X(416) - 166, Y(170) + 2, 154);
      var tile = stretched(pane, 'ui_date_back_tile', X(438), Y(170), 188 * k, 23);
      if (tile) { tile.style.opacity = num(find(G, 'period/texture').a.a) / 255; }
      var date = inked(pane, find(G, 'period'), '', X(438), Y(170) + 2, 188 * k);
      function turn(node, x, by) {
        tap(picture(pane, shown(find(G, node), '_e'), x, Y(170), 26, 23), function () {
          var last = ((state.news || {}).days || []).length - 1;
          m.day = Math.max(0, Math.min(last, day() + by));
          if (m.day === last) { m.day = null; }
          render(true);
        });
      }
      turn('btn_prev_period', X(438) - 26, -1);
      turn('btn_next_period', X(626), 1);
      middle(pane, find(G, 'center_caption'), 'ui_logs_center_caption');
      var I = find(G, 'logs_item'), wide = 773 * k, into = list(pane, X(46), Y(267), wide, Y(703) - Y(267));
      // Останній день змінюється разом із грою, вибраний раніше лишається.
      function day() { return m.day === undefined || m.day === null ? ((state.news || {}).days || []).length - 1 : m.day; }
      function render(home) {
        var news = state.news || { days: [], words: [], icons: [], rows: [] }, now = day(), p = state.player;
        hero.textContent = '';
        if (p) {
          face(hero, null, X(42), Y(92), p);
          inked(hero, find(C, 'name_static'), p.name, X(292), Y(96), 200 * k).style.overflow = 'hidden';
        }
        fill(clock, state.clock ? state.clock + ', ' + state.today : '');
        var items = news.rows.filter(function (r) { return r[0] === now && m.on[r[2]]; }).reverse();
        fill(date, news.days[now] || '–');
        clear(into, home === true);
        rows(into, items, function (r) {
          var el = row(into), icon = news.icons[r[5]];
          if (icon) { kit.inside(el, icon, 0, 2, 50, 32); }
          inked(el, find(I, 'date_static'), r[1], 57, 0);
          inked(el, find(I, 'caption_static'), news.words[r[3]], 159, 0, wide - 190).style.overflow = 'hidden';
          var text = inked(el, find(I, 'text_static'), plain(news.words[r[4]]), 57, 18, wide - 90);
          text.className = 'text';
          text.style.lineHeight = '20px';
          el.style.height = Math.max(40, 22 + text.offsetHeight) + 'px';
        });
        into.refresh();
      }
      return function (changed) { render(changed === state && m.day === undefined); };
    }
  });
};
