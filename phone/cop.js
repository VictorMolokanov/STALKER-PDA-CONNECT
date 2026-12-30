// PDA у стилі Поклику Прип'яті. Спільне (дотики, карта, списки, пошук) дає pda.js, тут лише вигляд і вкладки.
// Також ES5. Назви текстур, кольори, шрифти й підписи приходять із розмітки мода; на телефоні рядки вищі, щоб у них влучав палець.
window.PdaKinds = window.PdaKinds || {};
// more доповнює вкладки гри, що стоїть на тій самій основі (див. pripyat.js).
window.PdaKinds.cop = function (kit, more) {
  'use strict';

  var say = window.PdaWords.word;

  var ui = kit.ui, W = ui.windows, book = kit.book;
  var box = kit.box, each = kit.each, find = kit.find, kids = kit.kids, num = kit.num, region = kit.region, picture = kit.picture;
  var fill = kit.fill, tap = kit.tap, row = kit.row, rows = kit.rows, clear = kit.clear, pick = kit.pick, state = kit.state;
  var ORANGE = 'rgb(240,155,45)', LIGHT = 'rgb(220,220,220)', PLAIN = 'rgb(170,170,170)', DIM = 'rgb(120,120,120)', WHITE = 'rgb(255,255,255)';
  var BACK = 'ui_inGame2_pda_buttons_background', ROW = 32, HEAD = 34, GAP = 6;
  var BUTTONS = kids(find(W.pda, 'tab'), 'button');
  function heading(win) { // у моді може не бути цього вікна
    var text = find(win, 'frame1/caption/text');
    return text ? text.x : '';
  }
  // Номер вкладки в розмітці -> її вміст тут. Незнайому вкладку іншого мода не показуємо.
  var NAMES = { eptTasks: 'map', eptWeather: 'orders', eptBeaconLocator: 'beacons', eptEncyclopedia: 'encyclopedia', eptRanking: 'ranking',
    eptLogs: 'logs', eptFractionWar: 'war', eptPuzzles: 'applications', eptChat: 'chat' };
  var order = [], button = {}, area;

  // Малювання

  function words(parent, text, font, tint, x, y, w, css) {
    var el = box(parent, x, y, w, null, css || 'line');
    kit.fontOf(el, { font: font });
    el.style.color = tint;
    fill(el, text);
    return el;
  }
  function stretched(parent, name, x, y, w, h) {
    var r = region(name);
    if (r && w > 0 && h > 0) { return picture(parent, r, x, y, w, h); }
  }
  function framed(parent, name, x, y, w, h) {
    // Рамка з дев'яти частин різного розміру: кути як є, решта розтягується.
    var el = box(parent, x, y, w, h);
    function part(end) { return region(name + end) || [0, 0, 0, 0, 0]; }
    var lt = part('_lt'), rt = part('_rt'), lb = part('_lb'), rb = part('_rb');
    stretched(el, name + '_back', lt[3], lt[4], w - lt[3] - rt[3], h - lt[4] - lb[4]);
    stretched(el, name + '_t', lt[3], 0, w - lt[3] - rt[3], part('_t')[4]);
    stretched(el, name + '_b', lb[3], h - part('_b')[4], w - lb[3] - rb[3], part('_b')[4]);
    stretched(el, name + '_l', 0, lt[4], part('_l')[3], h - lt[4] - lb[4]);
    stretched(el, name + '_r', w - part('_r')[3], rt[4], part('_r')[3], h - rt[4] - rb[4]);
    stretched(el, name + '_lt', 0, 0, lt[3], lt[4]);
    stretched(el, name + '_rt', w - rt[3], 0, rt[3], rt[4]);
    stretched(el, name + '_lb', 0, h - lb[4], lb[3], lb[4]);
    stretched(el, name + '_rb', w - rb[3], h - rb[4], rb[3], rb[4]);
    return el;
  }
  function strip(parent, name, x, y, w, h, upright) {
    // Смуга з трьох частин: початок, середина, кінець.
    var a = region(name + '_b'), b = region(name + '_e'), el = box(parent, x, y, w, h);
    if (!a || !b) { return el; }
    if (upright) {
      stretched(el, name + '_back', 0, a[4], w, h - a[4] - b[4]);
      stretched(el, name + '_b', 0, 0, w, a[4]);
      stretched(el, name + '_e', 0, h - b[4], w, b[4]);
    } else {
      stretched(el, name + '_back', a[3], 0, w - a[3] - b[3], h);
      stretched(el, name + '_b', 0, 0, a[3], h);
      stretched(el, name + '_e', w - b[3], 0, b[3], h);
    }
    return el;
  }
  function across(parent, x, y, w) { strip(parent, 'ui_inGame2_pda_line_horizontal', x, y, w, 1); }
  function upright(parent, x, y, h) { strip(parent, 'ui_inGame2_pda_line_vertical', x, y, 1, h, true); }

  function scrollbar(parent, x, y, length, get, set) {
    var name = 'ui_inGame2_pda_map_scrollbar_vertical_', up = region(name + 'top_arrow_e'), down = region(name + 'bottom_arrow_e');
    var el = box(parent, x, y, 17, length), a = up ? up[4] : 0, b = down ? down[4] : 0, space = length - a - b, size = 0;
    strip(el, name + 'bckgrnd', 0, a, 17, space, true);
    var handle = box(el, 2, a, 13, 20), drawn = 0;
    kit.grip(box(el, -10, a, 34, space), function (px, py) {
      var g = get(), free = space - size;
      if (free > 0) { set((py - size / 2) / free * (g[2] - g[1])); }
    });
    if (up) { tap(picture(el, up, 0, 0), function () { var g = get(); set(g[0] - g[1] / 3); }, 'thin-tap'); }
    if (down) { tap(picture(el, down, 0, length - b), function () { var g = get(); set(g[0] + g[1] / 3); }, 'thin-tap'); }
    return function () {
      var g = get(), extra = g[2] - g[1];
      el.style.display = extra > 1 ? '' : 'none';
      if (extra <= 1) { return; }
      size = Math.max(24, Math.min(space, space * g[1] / g[2]));
      if (Math.abs(size - drawn) > 1) {
        drawn = size;
        handle.textContent = '';
        handle.style.height = size + 'px';
        strip(handle, name + 'box_e', 0, 0, 13, size, true);
      }
      handle.style.top = a + (space - size) * Math.max(0, Math.min(1, g[0] / extra)) + 'px';
    };
  }
  function list(parent, x, y, w, h) { return kit.scroller(parent, { x: x, y: y, width: w, height: h }); }
  function paragraph(into, text, tint, font, top) {
    var el = row(into);
    kit.fontOf(el, { font: font || 'letterica18' });
    el.style.color = tint;
    el.style.lineHeight = font === 'letterica16' ? '21px' : '24px';
    el.style.padding = (top || 0) + 'px 10px 0 10px';
    el.className += ' text';
    // Кілька порожніх рядків поспіль гра показує як один.
    fill(el, String(text).replace(/\\n/g, '\n').replace(/\n[ \t]*(\n[ \t]*)+/g, '\n\n'));
    return el;
  }
  function choice(into, text, on, fn, tint, left) {
    // Рядок списку, який можна вибрати. Довга назва займає два рядки.
    var el = row(into), name = box(el, left || 10, 7, null, null, 'text');
    kit.fontOf(name, { font: 'letterica18' });
    name.style.right = '6px';
    name.style.color = on ? WHITE : tint || PLAIN;
    fill(name, text);
    el.style.height = Math.max(ROW, name.offsetHeight + 13) + 'px';
    if (on) { el.style.backgroundColor = 'rgba(120,125,130,.28)'; }
    tap(el, fn, 'row-tap');
    return el;
  }
  function portrait(parent, r, x, y, w, h) { if (r) { kit.inside(parent, r, x, y, w, h); } }
  function link(into, text, fn) { tap(paragraph(into, text, ORANGE, null, 12), fn, 'row-tap'); }

  // Вкладка з темною панеллю: заголовок зверху, під ним місце для вмісту.
  function sheet(pane, title, note) {
    var el = framed(pane, BACK, area.x, area.y, area.w, area.h);
    var head = words(el, title, 'letterica18', 'rgb(205,205,205)', 22, 9);
    if (note) { words(el, note, 'letterica16', DIM, head.offsetWidth + 40, 9, area.w - head.offsetWidth - 62).style.textAlign = 'right'; }
    across(el, 12, HEAD, area.w - 24);
    return { el: el, x: 12, y: HEAD + 1, w: area.w - 24, h: area.h - HEAD - 14, head: head };
  }
  function caption(name) { return button[name].a.hint || find(button[name], 'text').x; }
  function chosen(items, m) { return (items || []).filter(function (i) { return i.id === m.chosen; })[0]; }

  function nothing(name, title, text, why) {
    // Те, що з'являється лише під час гри. Напис самої гри, а нижче чесне пояснення.
    return { find: [], needs: [], build: function (pane) {
      var s = sheet(pane, title || find(button[name], 'text').x), y = s.y + s.h / 2 - 40;
      words(s.el, text || caption(name), 'letterica18', PLAIN, s.x, y, s.w).style.textAlign = 'center';
      words(s.el, why, 'letterica16', DIM, s.x + 40, y + 34, s.w - 80, 'text').style.textAlign = 'center';
      return function () {};
    } };
  }

  // Карта й завдання: у цьому PDA це одна вкладка

  var FILTERS = [['treasures', 'treasure'], ['primary_objects', 'anomaly'], ['quest_npcs', 'person']];
  function flat(parent, node, x, y, w, on, fn, text) {
    var name = find(node, 'texture').x, el = box(parent, x, y, w, 26), back, label;
    function draw(value) {
      if (back) { el.removeChild(back); }
      back = stretched(el, name + (value ? '_t' : '_e'), 0, 0, w, 26) || box(el, 0, 0);
      el.insertBefore(back, el.firstChild);
      label.style.color = value ? WHITE : PLAIN;
    }
    label = words(el, text || find(node, 'text').x, 'letterica16', PLAIN, 0, 4, w);
    label.style.textAlign = 'center';
    draw(on);
    tap(el, function () { draw(fn()); });
    return draw;
  }

  var panes = {
    map: { find: ['tasks', 'locations'], needs: ['tasks', 'locations'], build: function (pane, m) {
      var T = W.tasks, x = area.x + 2, y = area.y, w = area.w - 4, top = 30, tasksWidth = 330;
      var level = Object.keys(ui.maps).filter(function (name) { return ui.maps[name].global; })[0];
      m.kinds = m.kinds || { person: true, anomaly: true };
      if (m.list === undefined) { m.list = true; }
      strip(pane, 'ui_inGame2_pda_map_background', x, y + top, w, area.h - top, true);
      var fw = w - 14, fh = area.h - top - 14;
      var map = new kit.MapView(pane, { x: x + 7, y: y + top + 6, width: fw, height: fh }, m.view);
      if (!m.view) { map.place = level; }
      m.view = map;
      map.wanted = function (l) {
        var task = chosen(state.tasks, m);
        return m.kinds[l.kind] || book().words.length > 0 || (map.pin && map.pin.key === l.type + ':' + l.object)
          || !!task && task.spots.some(function (s) { return s[1] === l.object; });
      };
      // Поверх людей і місць лягає мітка цілі вибраного завдання, та сама, що в грі.
      map.extra = function () {
        var task = chosen(state.tasks, m), out = [];
        each(task && task.spots, function (s) {
          each(state.locations, function (l) {
            if (l.type === s[0] && l.object === s[1]) {
              out.push([task.story ? 'storyline_task_location' : 'secondary_task_location', l.level, l.position[0], l.position[1], task.title]);
            }
          });
        });
        return out;
      };

      var bar = box(pane, x, y), bw = Math.min(170, (w - 10) / 4), draw;
      draw = flat(bar, find(T, 'btn_second_task'), 0, 0, bw, m.list, function () { toggle(); return m.list; });
      each(FILTERS, function (pair, i) {
        var node = find(T, 'filter_' + pair[0]), kind = pair[1], have = book().all.locations.some(function (l) { return l.kind === kind; });
        if (!node || !have) { return; }
        flat(bar, node, (i + 1) * (bw + 2), 0, bw, m.kinds[kind], function () {
          m.kinds[kind] = !m.kinds[kind];
          map.setSpots();
          return m.kinds[kind];
        });
      });
      var place = words(bar, ui.maps[level].name, 'letterica18', LIGHT, 0, 4, w - 8);
      place.style.textAlign = 'right';
      place.style.pointerEvents = 'none';

      // Кнопки карти стоять сіткою три на три, як у розмітці. Центр у грі веде до гравця, тут його немає.
      var cell = 34, pad = box(pane, x + w - 3 * cell - 24, y + area.h - 3 * cell - 24, 3 * cell, 3 * cell, 'tools');
      function step(dx, dy) {
        return function () { map.center[0] += dx * map.w / 4 / map.scale; map.center[1] += dy * map.h / 4 / map.scale; map.follow = false; map.draw(); };
      }
      var moves = [null, step(0, -1), function () { map.zoom(1.5); }, step(-1, 0), null, step(1, 0), function () { map.zoom(1 / 1.5); }, step(0, 1),
        function () { map.toGlobalMap(); }];
      each(moves, function (move, i) {
        var node = find(T, 'btn_nav_parent/btn_nav_' + i), r = node && region(find(node, 'texture').x + '_e');
        if (!move || !r) { return; }
        tap(picture(pad, r, i % 3 * cell + 2, Math.floor(i / 3) * cell + 2, cell - 4, cell - 4), move, 'plain-tap');
      });

      var side = box(pane, x + 12, y + top + 11, tasksWidth, fh - 10);
      side.style.zIndex = 6;
      framed(side, 'ui_icons_PDA_dialog', 0, 0, tasksWidth, fh - 10);
      var title = words(side, '', 'letterica16', DIM, 16, 12, tasksWidth - 60);
      var close = region('ui_task_bt_close_e');
      if (close) { tap(picture(side, close, tasksWidth - 32, 10, 18, 20), function () { if (m.chosen) { back(); } else { toggle(); } }); }
      strip(side, 'ui_inGame2_pda_map_devider', 12, 34, tasksWidth - 24, 3);
      var into = list(side, 10, 40, tasksWidth - 20, fh - 66);

      function toggle() { m.list = !m.list; m.chosen = null; m.close = null; draw(m.list); render(); map.setSpots(); }
      function back() { m.chosen = null; m.close = null; map.setSpots(); render(true); }
      function focus(task) {
        if (task.spots.length) {
          map.pin = null;
          map.setSpots();
          map.show(task.spots[0][0], task.spots[0][1]);
          // Мітка має бути видна поруч зі списком, а не під ним.
          map.center[0] -= (tasksWidth + 10) / 2 / map.scale;
          map.draw();
        }
      }
      function render(home) {
        var task = chosen(state.tasks, m), caption = find(T, 'second_task_wnd/t_caption/text');
        side.style.display = m.list ? '' : 'none';
        if (!m.list) { return; }
        clear(into, home);
        fill(title, task ? '' : (caption ? caption.x + ': ' : '') + (state.tasks || []).length);
        if (task) {
          paragraph(into, task.title, WHITE, null, 2);
          if (task.spots.length) { link(into, say('page.show_on_map'), function () { focus(task); }); }
          else { paragraph(into, say('page.goal', task.note), DIM, 'letterica16', 6); }
          each(task.steps, function (s, i) {
            if (task.steps.length > 1) { paragraph(into, i + 1 + ' / ' + task.steps.length + (s.title ? '. ' + s.title : ''), ORANGE, 'letterica16', 14); }
            paragraph(into, s.text, PLAIN, 'letterica16', 4);
          });
        } else {
          each(state.tasks, function (t) {
            var el = choice(into, t.title, false, function () { pick(m, t.id); render(true); focus(t); }, t.story ? LIGHT : PLAIN, 34);
            var icon = region(t.story ? 'ui_inGame2_PDA_icon_Primary_mission' : 'ui_inGame2_PDA_icon_Secondary_mission');
            if (icon) { picture(el, icon, 10, 7, 15, 19); }
          });
        }
        into.refresh();
      }
      return function (changed) {
        if (changed.locations !== undefined || !changed.tasks) { map.setSpots(); }
        render();
        if (book().words.length && changed.locations !== undefined && (state.locations || []).length) { map.meet(); }
      };
    } },

    orders: { find: ['orders'], needs: ['orders'], build: function (pane) {
      var O = W.orders, s = sheet(pane, heading(O), say('page.orders_note'));
      var cols = [['name', 0.19], ['descr', 0.33], ['items', 0.28], ['deadline', 0.1], ['reward', 0.1]], at = [], x = s.x, room = s.w - 22;
      each(cols, function (c) {
        var node = find(O, 'header/' + c[0] + '/text');
        at.push([x + 4, c[1] * room - 10]);
        if (node) { words(s.el, node.x, 'letterica16', ORANGE, x + 4, s.y + 6, c[1] * room - 10).style.textAlign = c[1] < 0.12 ? 'center' : ''; }
        x += c[1] * room;
      });
      across(s.el, s.x, s.y + 28, s.w);
      var into = list(s.el, s.x, s.y + 30, s.w, s.h - 30);
      function time(hours) {
        var parts = [Math.floor(hours / 24), hours % 24];
        return ui.words.lz_order_time_days_hours ? ui.words.lz_order_time_days_hours.replace(/%d/g, function () { return parts.shift(); }) : hours;
      }
      return function render() {
        clear(into);
        rows(into, state.orders, function (o) {
          var el = row(into), h = 60;
          function cell(i, text, tint, y) {
            var c = words(el, text, 'letterica16', tint, at[i][0] - s.x, y || 6, at[i][1], 'text');
            c.style.lineHeight = '20px';
            h = Math.max(h, c.offsetTop + c.offsetHeight + 8);
            return c;
          }
          cell(0, o.title, DIM, cell(0, o.client, LIGHT).offsetHeight + 8);
          cell(1, o.text, PLAIN);
          if (o.recipe) { cell(1, say('page.recipe'), DIM, h - 2); }
          var y = 6;
          if (o.any) { cell(2, say('page.one_of'), DIM); y = 26; }
          each(o.items, function (item) {
            var r = item.icon, k = r ? Math.min(34 / r[3], 30 / r[4]) : 0;
            if (r) { picture(el, r, at[2][0] - s.x + (34 - r[3] * k) / 2, y + (30 - r[4] * k) / 2, r[3] * k, r[4] * k); }
            var name = words(el, item.name + ' x' + item.count, 'letterica16', ORANGE, at[2][0] - s.x + 40, y + 5, at[2][1] - 40, 'text');
            name.style.lineHeight = '20px';
            y += Math.max(32, name.offsetHeight + 8);
          });
          h = Math.max(h, y + 4);
          cell(3, time(o.hours), 'rgb(205,205,205)').style.textAlign = 'center';
          cell(4, (ui.words.lz_order_money_format || '%s').replace('%s', o.reward), 'rgb(220,185,85)').style.textAlign = 'center';
          el.style.height = h + 'px';
          across(el, 3, h - 1, room - 6);
        });
        into.refresh();
      };
    } },

    encyclopedia: { find: ['articles'], needs: ['articles'], build: function (pane, m) {
      var s = sheet(pane, heading(W.encyclopedia)), a = Math.round(s.w * 0.19), b = Math.round(s.w * 0.29);
      upright(s.el, s.x + a, s.y, s.h);
      upright(s.el, s.x + a + b, s.y, s.h);
      var groups = list(s.el, s.x, s.y + 1, a, s.h - 2), names = list(s.el, s.x + a + 1, s.y + 1, b - 1, s.h - 2);
      var body = list(s.el, s.x + a + b + 1, s.y + 1, s.w - a - b - 1, s.h - 2);
      return function render() {
        var all = state.articles || [], folders = [];
        each(all, function (x) { if (folders.indexOf(x.group[0]) < 0) { folders.push(x.group[0]); } });
        if (folders.indexOf(m.group) < 0) { m.group = folders[0]; }
        clear(groups);
        each(folders, function (name) {
          var n = all.filter(function (x) { return x.group[0] === name; }).length;
          choice(groups, name + ' (' + n + ')', name === m.group, function () { m.group = name; m.chosen = null; m.top = true; render(); });
        });
        groups.refresh();
        var shown = all.filter(function (x) { return x.group[0] === m.group; }), now = chosen(shown, m) || shown[0];
        clear(names, m.top);
        m.top = false;
        each(shown, function (x) { choice(names, x.name, x === now, function () { pick(m, x.id); m.home = true; render(); }, 'rgb(216,186,140)'); });
        names.refresh();
        clear(body, m.home || !m.chosen);
        m.home = false;
        if (now) {
          paragraph(body, now.name, 'rgb(216,186,140)', null, 6);
          paragraph(body, now.text, 'rgb(190,190,190)', null, 8);
        }
        body.refresh();
      };
    } },

    ranking: { find: ['people', 'achievements'], needs: ['people', 'achievements', 'statistics'], build: function (pane, m) {
      var s = sheet(pane, find(button.ranking, 'text').x, say('page.ranking_note'));
      var stats = book().all.statistics, lines = Math.ceil(stats.length / 3), band = lines * 24 + 14, third = s.w / 3;
      each(stats, function (stat, i) {
        var x = s.x + 10 + Math.floor(i / lines) * third, y = s.y + 8 + i % lines * 24;
        words(s.el, stat.name, 'letterica18', LIGHT, x, y, third - 60);
        words(s.el, '–', 'letterica18', DIM, x + third - 50, y, 30).style.textAlign = 'right';
      });
      across(s.el, s.x, s.y + band, s.w);
      var y = s.y + band + 1, h = s.h - band - 1, a = Math.round(s.w * 0.36), b = Math.round(s.w * 0.27);
      upright(s.el, s.x + a, y, h);
      upright(s.el, s.x + a + b, y, h);
      var prizes = list(s.el, s.x, y + 1, a, h - 2), people = list(s.el, s.x + a + 1, y + 1, b - 1, h - 2), card = list(s.el, s.x + a + b + 1, y + 1, s.w - a - b - 1, h - 2);
      return function render() {
        clear(prizes);
        each(state.achievements, function (x) {
          var el = row(prizes), name = words(el, x.name, 'letterica18', LIGHT, 78, 8, a - 104, 'text');
          name.style.lineHeight = '22px';
          portrait(el, x.icon, 10, 10, 58, 58);
          var text = words(el, x.about || x.text, 'letterica16', PLAIN, 78, 12 + name.offsetHeight, a - 104, 'text');
          fill(text, String(x.about || x.text).replace(/\\n/g, '\n').replace(/\n[ \t]*(\n[ \t]*)+/g, '\n'));
          text.style.lineHeight = '20px';
          el.style.height = Math.max(78, text.offsetTop + text.offsetHeight + 10) + 'px';
        });
        prizes.refresh();
        var now = chosen(state.people, m) || (state.people || [])[0];
        clear(people);
        each(state.people, function (p) { choice(people, p.name, p === now, function () { pick(m, p.id); render(); }); });
        people.refresh();
        clear(card, true);
        if (now) {
          var el = row(card, 100);
          portrait(el, now.icon, 10, 10, 123, 87);
          each([[now.name, WHITE], [now.community, PLAIN], [now.rank, PLAIN], [now.reputation, PLAIN]], function (line, i) {
            words(el, line[0], i ? 'letterica16' : 'letterica18', line[1], 144, 10 + i * 23, s.w - a - b - 180, 'line').style.overflow = 'hidden';
          });
          if (now.random) { paragraph(card, say('page.random_name'), DIM, 'letterica16', 6); }
          if (now.spot) { link(card, say('page.show_on_map'), function () { kit.showOnMap(now.spot); }); }
          else if (now.note) { paragraph(card, now.note, DIM, 'letterica16', 6); }
          else if (now.walks) { paragraph(card, say('page.wanders'), DIM, 'letterica16', 6); }
          paragraph(card, now.bio || say('page.no_bio'), now.bio ? PLAIN : DIM, null, 8);
        }
        card.refresh();
      };
    } },

    applications: { find: ['applications'], needs: ['applications'], build: function (pane, m) {
      var s = sheet(pane, find(button.applications, 'text').x, say('page.apps_note')), a = Math.round(s.w * 0.25);
      upright(s.el, s.x + a, s.y, s.h);
      var names = list(s.el, s.x, s.y + 1, a, s.h - 2), body = list(s.el, s.x + a + 1, s.y + 1, s.w - a - 1, s.h - 2);
      return function render() {
        var now = chosen(state.applications, m) || (state.applications || [])[0];
        clear(names);
        clear(body, true);
        each(state.applications, function (x) { choice(names, x.name, x === now, function () { pick(m, x.id); render(); }); });
        if (now) {
          paragraph(body, now.name, WHITE, 'letterica18', 6);
          paragraph(body, now.text, PLAIN, null, 6);
          each(now.rules, function (r) {
            if (r.name) { paragraph(body, r.name, ORANGE, null, 14); }
            paragraph(body, r.text, PLAIN, null, r.name ? 2 : 14);
          });
        }
        names.refresh();
        body.refresh();
      };
    } }
  };

  each(BUTTONS, function (node) {
    var name = NAMES[node.a.id];
    if (name) { order.push(name); button[name] = node; }
  });
  var empty = W.beacons && find(W.beacons, 'empty/text'), beacons = W.beacons && find(W.beacons, 'frame1/caption/text');
  if (button.beacons) { panes.beacons = nothing('beacons', beacons && beacons.x, empty && empty.x, say('page.no_beacons')); }
  if (button.logs) { panes.logs = nothing('logs', '', '', say('page.no_logs')); }
  if (button.chat) { panes.chat = nothing('chat', find(button.chat, 'text').x, '', say('page.no_chat')); }

  var tools = { words: words, stretched: stretched, framed: framed, strip: strip, across: across, upright: upright, list: list, paragraph: paragraph,
    choice: choice, portrait: portrait, link: link, flat: flat, chosen: chosen, sheet: sheet, area: function (own) { area = own || area; return area; }, button: button, order: order, shell: shell, glass: glass,
    ORANGE: ORANGE, LIGHT: LIGHT, PLAIN: PLAIN, DIM: DIM, WHITE: WHITE, BACK: BACK };
  if (more) { more(panes, tools); }

  // Напис біля мітки: рамка підказки з розмітки цього PDA.
  var hint = find(W.pda, 'hint_wnd/text');
  W.hint_item = { t: 'w', a: {}, c: [{ t: 'hint_item', a: { width: 230 }, c: [
    { t: 'description', a: { x: 12, y: 10, width: 206 }, c: [{ t: 'text', a: (hint && find(hint, 'text') || { a: { font: 'letterica16', r: 220, g: 220, b: 220 } }).a }] },
    { t: 'frame', a: {}, c: [{ t: 'texture', a: {}, x: 'ui_icons_PDA_tooltips' }] }] }] };

  // Корпус: кути текстури лишаються як є, краї подовжуються. У чистому вигляді лише екран.
  var PDA = region(find(W.pda, 'background_static/texture').x), EDGE = ui.edge || { l: 20, t: 26, r: 20, b: 46 };
  function glass(parent, x, y, w, h) { kit.cutout(parent, PDA, [EDGE.l + 4, EDGE.t + 4, PDA[3] - EDGE.l - EDGE.r - 8, PDA[4] - EDGE.t - EDGE.b - 8], x, y, w, h); }
  function shell(parent, w, h) {
    var c = 340, xs = [[0, c, 0, c], [c, PDA[3] - c, c, w - c], [PDA[3] - c, PDA[3], w - c, w]];
    var ys = [[0, 100, 0, 100], [100, PDA[4] - 100, 100, h - 100], [PDA[4] - 100, PDA[4], h - 100, h]];
    each(xs, function (p) { each(ys, function (q) {
      kit.cutout(parent, PDA, [p[0], q[0], p[1] - p[0], q[1] - q[0]], p[2], q[2], p[3] - p[2] + 0.5, q[3] - q[2] + 0.5);
    }); });
  }

  function build(stage, w, h, clean, search) {
    // Повертає функцію, що перемикає вкладку.
    var e = clean ? { l: 0, t: 0, r: 0, b: 0 } : EDGE, x = e.l + 8, y = e.t + 6, room = w - e.l - e.r - 16;
    if (clean) { glass(stage, 0, 0, w, h); } else { shell(stage, w, h); }
    area = { x: x, y: y + 38, w: room, h: h - y - 38 - e.b - (clean ? 6 : 8) };
    // Як у грі: ліворуч назва вкладки, вкладки в правій половині, годинник скраю. Рамку під шапкою малює сама вкладка.
    var game = tools.head && !book(), S = game && find(W.pda, 'background_static'), sides = game && kids(S, 'auto_frameline');
    function at(u) { return area.x + (u - 28) / 764 * area.w; }
    if (game) {
      area.x -= 4;
      area.w += 8;
      area.top = y - 4;
      area.at = at;
    }
    each(order, function (name) { panes[name].el = box(stage, 0, 0, null, null, 'pane'); panes[name].render = null; });
    var find_ = Math.max(130, room * 0.15), tw = Math.min(more ? 190 : room, (room - find_ - 8) / order.length), tabs = [], from = x, wide = tw - 3, name;
    if (game) {
      var T = find(W.pda, 'tab'), left = num(S.a.x);
      each(sides, function (a) { strip(stage, find(a, 'texture').x, at(num(a.a.x)), y + 2, num(a.a.width) / 764 * area.w, 27); });
      from = at(num(T.a.x) - left + num(BUTTONS[0].a.x));
      tw = (num(BUTTONS[1].a.x) - num(BUTTONS[0].a.x)) / 764 * area.w;
      wide = num(BUTTONS[0].a.width) / 764 * area.w;
      name = find(W.pda, 'caption_static');
      name = words(stage, '', 'letterica16', kit.color(find(name, 'text').a), at(num(name.a.x) - left + 5), y + 7);
    }
    each(order, function (name, i) {
      var node = button[name], el = box(stage, from + i * tw, y, wide, 31), text = find(node, 'text');
      var skins = ['_e', '_d'].map(function (t) {
        var own = find(node, 'texture' + t), n = own ? own.x : (find(node, 'texture') || {}).x + t;
        return region(n) ? stretched(el, n, 0, game ? 2 : 0, wide, game ? 27 : 31) : region(n + '_back') && strip(el, n, 0, 2, wide, 27);
      });
      var name_ = words(el, text.x, 'letterica16', PLAIN, 0, 7, wide);
      name_.style.textAlign = 'center';
      if (name_.scrollWidth > wide - 3) { name_.style.fontSize = 18 * (wide - 3) / name_.scrollWidth + 'px'; }
      tabs.push({ skins: skins, text: name_, colors: ['e', 'd'].map(function (k) { return kit.color((find(node, 'text_color/' + k) || {}).a, LIGHT); }) });
      tap(el, function () { select(i); }, '', more && node.a.hint);
    });
    if (book()) {
      var field = box(stage, x + room - find_, y, find_, 31);
      strip(field, 'ui_inGame2_pda_map_frame', 0, 2, find_, 27, true);
      search(field);
    } else {
      // Годинник стоїть праворуч угорі, як у грі. Рядок стану поруч.
      select.clock = words(stage, state.clock || '', 'letterica18', LIGHT, x + room - 62, y + 6, 56);
      select.clock.style.textAlign = 'right';
      select.lost = words(stage, '', 'letterica16', DIM, x + order.length * tw + 8, y + 7, room - order.length * tw - 78, 'line lost');
      select.lost.style.textAlign = 'right';
      if (game) {
        select.clock.style.left = at(num(sides[1].a.x)) + 'px';
        select.clock.style.width = num(sides[1].a.width) / 764 * area.w + 'px';
        select.clock.style.textAlign = 'center';
        select.lost.style.left = at(150) + 'px';
        select.lost.style.width = at(350) - at(150) + 'px';
      }
    }
    function select(index) {
      each(tabs, function (t, i) {
        each(t.skins, function (s, k) { if (s) { s.style.visibility = (i === index) === (k === 1) ? 'inherit' : 'hidden'; } });
        t.text.style.color = t.colors[i === index ? 1 : 0];
      });
      if (name) { fill(name, find(button[order[index]], 'text').x); }
      kit.show(order[index]);
    }
    select.signs = function () {};
    return select;
  }

  function tip(parent, text, x, y, w) {
    // Підказка кнопки, яку тримають пальцем.
    var el = box(parent, 0, 0, null, null, 'over'), t = words(el, text, 'letterica16', 'rgb(240,217,182)', 12, 10), tw = t.offsetWidth + 24, back = framed(el, 'ui_icons_PDA_tooltips', 0, 0, tw, 38);
    el.insertBefore(back, t);
    el.style.left = Math.max(0, Math.min(w - tw, x)) + 'px';
    el.style.top = (y > 60 ? y - 44 : y + 36) + 'px';
    return el;
  }

  return { panes: panes, order: order, tip: tip, first: 'encyclopedia', scrollbar: tools.scrollbar || scrollbar, build: tools.build || build,
    size: function (clean) { return clean ? [900, 560] : [900 + EDGE.l + EDGE.r, 560 + EDGE.t + EDGE.b]; },
    card: function (parent, x, y, w, h) { return framed(parent, BACK, x, y, w, h); },
    mini: function (parent, clean, w, h) { if (clean) { glass(parent, 0, 0, w, h); } else { shell(parent, w, h); } } };
};
