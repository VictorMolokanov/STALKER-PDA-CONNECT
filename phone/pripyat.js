// PDA оригінального Поклику Прип'яті: три вкладки гри в обох режимах, живому й енциклопедії.
// Корпус, списки й картинки малює cop.js, дотики й карту pda.js. Розміри підібрано під телефон, решта з розмітки гри. Також ES5.
window.PdaKinds = window.PdaKinds || {};
window.PdaKinds.pripyat = function (kit) {
  'use strict';

  var say = window.PdaWords.word;

  var ui = kit.ui, W = ui.windows, state = kit.state, book = kit.book;
  var box = kit.box, each = kit.each, find = kit.find, kids = kit.kids, num = kit.num, region = kit.region, picture = kit.picture;
  var fill = kit.fill, tap = kit.tap, row = kit.row, rows = kit.rows, clear = kit.clear, pick = kit.pick;
  var STORY = 'storyline_task_location', SIDE = 'secondary_task_location';

  return window.PdaKinds.cop(kit, function (panes, t) {
    var words = t.words, stretched = t.stretched, framed = t.framed, across = t.across, upright = t.upright, list = t.list;
    var paragraph = t.paragraph, choice = t.choice, link = t.link, chosen = t.chosen;

    function shown(node, end) { return region(find(node, 'texture').x + end); }
    function plain(text) { return String(text || '').replace(/%c\[[^\]]*\]/g, '').replace(/\\n/g, '\n').replace(/\n[ \t]*(\n[ \t]*)+/g, '\n'); }
    function hint(node) { return node && node.a.hint; }
    function tinted(parent, r, a, x, y, w, h) {
      // Іконку легенди гра множить на колір із розмітки.
      var el = picture(parent, r, x, y, w, h);
      if (a.r === undefined) { return; }
      el.style.backgroundColor = 'rgb(' + [num(a.r), num(a.g), num(a.b)].join() + ')';
      el.style.backgroundBlendMode = 'multiply';
      el.style.webkitMaskImage = el.style.backgroundImage;
      el.style.webkitMaskSize = '100% 100%';
    }

    // Шапка: спільна рамка для вкладок і рядка під ними, з лінією між ними, як у грі.
    t.head = true;
    function tint(node, part, fallback) { var a = (node && find(node, part) || {}).a; return a ? kit.color(a) : fallback; }
    function crown(pane, h, line) {
      var A = t.area(), D = 'ui_inGame2_pda_map_devider', a = 208 / 764 * A.w, y = A.y - 3;
      framed(pane, t.BACK, A.x, A.top, A.w, h);
      if (!line) { return; }
      t.strip(pane, D, A.at(34), y, a, 3);
      stretched(pane, D + '_line', A.at(34) + a, y, A.at(787) - A.at(34) - 2 * a, 3);
      t.strip(pane, D, A.at(787) - a, y, a, 3);
    }
    function banner(pane, y, text) {
      // Смуга з підписом угорі нижньої рамки.
      var A = t.area();
      t.strip(pane, 'ui_inGame2_pda_ranking_center_caption', A.at(34), y + 10, A.at(787) - A.at(34), 25);
      return words(pane, text || '', 'letterica16', 'rgb(100,100,100)', A.at(44), y + 14);
    }

    // Карта і завдання

    var FILTERS = [['treasures', 'treasure'], ['primary_objects', 'place'], ['secondary_tasks', 'goal'], ['quest_npcs', 'person']];
    var GROUP = { rest: 'person' };
    function spots(task) { return !task ? [] : task.spots || (task.spot ? [task.spot] : []); }

    panes.map = { find: ['tasks', 'locations'], needs: ['tasks', 'active', 'locations', 'motion', 'level'], build: function (pane, m) {
      var T = W.tasks, area = t.area(), all = book(), x = area.x + 2, y = area.y, w = area.w - 4, head = all ? 0 : 36, top = head + 30, side = 330;
      var fw = w - 14, fh = area.h - top - 14, first = Object.keys(ui.maps).filter(function (n) { return ui.maps[n].global; })[0];
      m.kinds = m.kinds || (all ? { place: true, person: true } : { treasure: true, place: true, goal: true, person: true });
      if (m.list === undefined) { m.list = !!all; }

      if (!all) { crown(pane, y + head - area.top, true); }
      t.strip(pane, 'ui_inGame2_pda_map_background', x, y + top, w, area.h - top, true);
      var map = new kit.MapView(pane, { x: x + 7, y: y + top + 6, width: fw, height: fh }, m.view);
      if (all && !m.view) { map.go(first); }
      m.view = map;
      map.wanted = function (l) {
        var task = chosen(state.tasks, m);
        return l.kind === 'changer' || !all && l.type === STORY || m.kinds[GROUP[l.kind] || l.kind] || !!all && all.words.length > 0
          || (map.pin && map.pin.key === l.type + ':' + l.object) || spots(task).some(function (s) { return s[1] === l.object; });
      };
      map.extra = function () {
        // Енциклопедія ставить на людей і місця мітку цілі вибраного завдання.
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

      // Зверху активне завдання, під ним кнопки списку й міток.
      var line = !all && box(pane, x, y), now;
      if (line) {
        now = { icon: box(line, 20, 4, 34, 23), text: words(line, '', 'letterica25', t.LIGHT, 62, 3, w - 112) };
        now.text.style.overflow = 'hidden';
        var aim = find(T, 'btn_task_focus');
        tap(picture(line, shown(aim, '_e'), w - 40, 4, 22, 22), function () { focus(active()); }, 'plain-tap', hint(aim));
      }
      var bar = box(pane, x, y + head), bw = Math.min(170, (w - 170) / 5), draw;
      if (!all) { draw = buttons(); } else {
      draw = t.flat(bar, { t: 'w', a: {}, c: [{ t: 'texture', a: {}, x: 'ui_inGame2_pda_smallbutton' }, find(T, 'btn_second_task/text')] }, 0, 0, bw, m.list,
        function () { toggle(); return m.list; });
      each(FILTERS, function (pair, i) {
        var kind = pair[1];
        t.flat(bar, find(T, 'filter_' + pair[0]), (i + 1) * (bw + 2), 0, bw, m.kinds[kind], function () {
          m.kinds[kind] = !m.kinds[kind];
          map.setSpots();
          return m.kinds[kind];
        });
      });
      }
      var levels = null, place = all && words(bar, '', 'letterica18', t.LIGHT, 5 * (bw + 2) + 6, 4, w - 5 * (bw + 2) - 12);
      if (all) {
      place.style.textAlign = 'right';
      place.style.overflow = 'hidden';
      place.style.textOverflow = 'ellipsis';
      }
      function buttons() {
        // Рядок кнопок під рамкою: краї, список завдань і чотири перемикачі на місцях із розмітки.
        var C = find(T, 'center_background'), B = find(T, 'btn_second_task'), L0 = area.at(num(B.a.x)) - x, bw = num(B.a.width) / 764 * area.w, el, skins, label;
        var edges = kids(C, 'auto_static'), tail = kids(C, 'auto_frameline')[0], end = num(edges[1].a.x);
        stretched(bar, find(edges[0], 'texture').x, area.at(28) - x, -2, 24, 29);
        t.strip(bar, find(tail, 'texture').x, area.at(28 + num(tail.a.x)) - x, 4, num(tail.a.width) / 764 * area.w, 21);
        stretched(bar, find(edges[1], 'texture').x, area.at(28 + end) - x, 0, area.at(792) - area.at(28 + end), 27);
        each(FILTERS, function (pair) {
          var node = find(T, 'filter_' + pair[0]), kind = pair[1];
          t.flat(bar, node, area.at(num(node.a.x)) - x, 2, num(node.a.width) / 764 * area.w, m.kinds[kind], function () {
            m.kinds[kind] = !m.kinds[kind];
            map.setSpots();
            return m.kinds[kind];
          });
        });
        el = box(bar, L0, 1, bw, 28);
        skins = ['texture_e', 'texture_t'].map(function (n) { return t.strip(el, find(B, n).x, 0, 3, bw, 21); });
        label = words(el, find(B, 'text').x, 'letterica16', t.PLAIN, 0, 5, bw);
        label.style.textAlign = 'center';
        function show(on) {
          skins[0].style.visibility = on ? 'hidden' : 'inherit';
          skins[1].style.visibility = on ? 'inherit' : 'hidden';
          label.style.color = tint(B, 'text_color/' + (on ? 't' : 'e'), t.LIGHT);
        }
        show(m.list);
        tap(el, function () { toggle(); }, '', hint(B));
        return show;
      }
      if (all) {
        tap(place, function () {
          if (levels) { m.close = null; shut(); return; }
          var names = Object.keys(ui.maps).filter(function (n) { return ui.maps[n].global; }), h = names.length * 34 + 26;
          levels = framed(pane, 'ui_icons_PDA_dialog', x + w - 270, y + top + 8, 260, h);
          levels.style.zIndex = 7;
          var into = list(levels, 10, 12, 240, h - 24);
          each(names, function (n) { choice(into, ui.maps[n].name, n === map.place, function () { m.close = null; shut(); map.pin = null; map.go(n); }); });
          into.refresh();
          kit.opened(m, shut);
        });
      }
      function shut() { if (levels) { pane.removeChild(levels); levels = null; } }
      map.moved.push(function () {
        if (!all) { return; }
        var name = ui.maps[map.level()] ? ui.maps[map.level()].name : '';
        if (place.textContent !== name) { fill(place, name); if (all) { place.style.color = t.ORANGE; } }
      });

      // Кнопки карти сіткою три на три, як у грі.
      var cell = 36, pad = box(pane, x + w - 3 * cell - 22, y + area.h - 3 * cell - 22, 3 * cell, 3 * cell, 'tools');
      function step(dx, dy) {
        return function () { map.center[0] += dx * map.w / 4 / map.scale; map.center[1] += dy * map.h / 4 / map.scale; map.follow = false; map.draw(); };
      }
      var moves = [legend, step(0, -1), function () { map.zoom(1.5); }, step(-1, 0), all ? null : function () { map.toActor(); under(); }, step(1, 0),
        function () { map.zoom(1 / 1.5); }, step(0, 1), function () { map.toGlobalMap(); }];
      each(moves, function (move, i) {
        var node = find(T, 'btn_nav_parent/btn_nav_' + i), r = node && shown(node, '_e');
        if (move && r) { tap(picture(pad, r, i % 3 * cell + 2, Math.floor(i / 3) * cell + 2, cell - 4, cell - 4), move, 'plain-tap', hint(node)); }
      });
      var signs = null;
      function legend() {
        if (signs) { m.close = null; hide(); return; }
        // Точки людей із мінікарти на цій карті не з'являються, тому їх тут немає.
        var node = find(T, 'map_legend_wnd'), items = kids(find(node, 'legend_list'), 'item').filter(function (i) { return !/minimap/.test(find(i, 'image/texture').x); });
        var h = items.length * 26 + 54;
        signs = framed(pane, 'ui_icons_PDA_dialog', x + w - 230, y + top + 8, 216, h);
        signs.style.zIndex = 8;
        words(signs, find(node, 't_caption/text').x, 'letterica16', t.DIM, 14, 12);
        t.strip(signs, 'ui_inGame2_pda_map_devider', 11, 34, 194, 3);
        each(items, function (i, n) {
          var image = find(i, 'image/texture'), r = region(image.x);
          if (r) { tinted(signs, r, image.a, 14, 44 + n * 26, 16, 20); }
          words(signs, find(i, 'text_static/text').x, 'letterica16', t.PLAIN, 42, 46 + n * 26);
        });
        tap(signs, function () { m.close = null; hide(); });
        kit.opened(m, hide);
      }
      function hide() { if (signs) { pane.removeChild(signs); signs = null; } }

      // Список завдань
      var panel = box(pane, x + 12, y + top + 11, side, fh - 10), L = find(T, 'second_task_wnd');
      panel.style.zIndex = 6;
      framed(panel, 'ui_icons_PDA_dialog', 0, 0, side, fh - 10);
      var title = words(panel, '', 'letterica16', t.DIM, 16, 12, side - 60), cross = region('ui_task_bt_close_e');
      if (cross) { tap(picture(panel, cross, side - 32, 10, 18, 20), function () { if (all && m.chosen) { back(); } else { toggle(); } }); }
      t.strip(panel, 'ui_inGame2_pda_map_devider', 12, 34, side - 24, 3);
      var into = list(panel, 10, 40, side - 20, fh - 66), count = words(panel, '', 'letterica16', tint(L, 't_counter/text', t.LIGHT), side - 130, 12, 76);
      count.style.textAlign = 'right';

      function active() { return (state.tasks || []).filter(function (one) { return one.id === state.active; })[0]; }
      function toggle() { m.list = !m.list; m.chosen = null; m.close = null; draw(m.list); render(); map.setSpots(); }
      function back() { m.chosen = null; m.close = null; map.setSpots(); render(true); }
      function focus(task) {
        var s = spots(task)[0];
        if (!s) { return; }
        map.pin = null;
        map.setSpots();
        if (map.show(s[0], s[1]) && m.list) { map.center[0] -= (side + 10) / 2 / map.scale; map.draw(); }
      }
      function under() {
        // Підземелля на загальній карті крихітне, тому карта одразу наближається до нього.
        var g = !all && ui.maps[state.level] && ui.maps[state.level].global;
        if (g && g[2] - g[0] < 10) { map.scale = Math.min(map.w, map.h) / (g[2] - g[0]) * 1.4; map.draw(); }
        else if (g && map.scale > ui.maps.global_map.max_zoom) { map.scale = 2.2; map.draw(); }
      }
      function choose(id) {
        m.wait = id;
        render();
        // Гра прийняла вибір, але новий стан приходить на мить пізніше.
        kit.order(id, function (problem) { setTimeout(function () { if (m.wait === id) { m.wait = null; render(); } }, problem ? 0 : 2000); });
      }
      function open(task) { pick(m, task.id); render(true); focus(task); }
      function touched(task) {
        // Перший дотик показує місце й розгортає опис, другий робить завдання активним у грі.
        // Опис чекає на другий дотик, бо інакше рядки зсунуться просто під пальцем.
        var same = m.last === task.id && m.timer;
        clearTimeout(m.timer);
        m.timer = null;
        m.last = task.id;
        if (same) { if (task.id !== state.active && m.wait !== task.id) { choose(task.id); } return; }
        focus(task);
        m.timer = setTimeout(function () {
          m.timer = null;
          if (m.chosen === task.id) { m.chosen = null; m.close = null; } else { pick(m, task.id); }
          render();
        }, 400);
      }
      function about(task) {
        if (!spots(task).length && task.note) { paragraph(into, say('page.goal', task.note), t.DIM, 'letterica16', 6); }
        if (task.where && ui.maps[state.level] && task.where !== ui.maps[state.level].name) { paragraph(into, task.where, t.DIM, 'letterica16', 4); }
        if (task.text) { paragraph(into, task.text, t.PLAIN, 'letterica16', 8); }
      }
      function render(home) {
        var task = all && chosen(state.tasks, m), items = state.tasks || [];
        if (line) {
          var main = active();
          now.icon.textContent = '';
          if (main && main.icon) { kit.inside(now.icon, main.icon, 0, 0, 34, 23); }
          fill(now.text, main ? main.title : '');
        }
        panel.style.display = m.list ? '' : 'none';
        if (!m.list) { return; }
        clear(into, home);
        fill(title, task ? '' : find(L, 't_caption/text').x);
        fill(count, task ? '' : items.length);
        if (task) {
          if (task.icon) { kit.inside(row(into, 54), task.icon, 10, 4, 83, 47); }
          paragraph(into, task.title, t.WHITE, null, 2);
          if (task.received) { paragraph(into, task.received, t.DIM, 'letterica16', 2); }
          about(task);
          each(task.steps, function (s) {
            var name = plain(s.title).replace(task.title.split(': ')[0] + ': ', ''), el = name && name !== task.title && paragraph(into, name, t.ORANGE, 'letterica16', 14);
            if (el && s.spot) { tap(el, function () { map.pin = null; map.setSpots(); map.show(s.spot[0], s.spot[1]); map.center[0] -= (side + 10) / 2 / map.scale; map.draw(); }, 'row-tap'); }
            if (s.text) { paragraph(into, s.text, t.PLAIN, 'letterica16', el ? 4 : 12); }
          });
          if (task.steps) {
            paragraph(into, say('page.reward'), t.ORANGE, 'letterica16', 14);
            paragraph(into, task.reward || say('page.no_reward'), task.reward ? t.LIGHT : t.DIM, 'letterica16', 4);
          }
        } else {
          each(items, function (one) {
            var el = choice(into, one.title, one.id === state.active, function () { if (all) { open(one); } else { touched(one); } }, all && !one.story ? t.PLAIN : t.LIGHT, 34);
            if (!all && spots(one).length) {
              el.firstChild.style.right = '40px';
              tap(picture(el, shown(aim, '_e'), side - 64, 7, 19, 19), function (event) { event.stopPropagation(); focus(one); }, 'plain-tap').style.zIndex = 1;
              el.style.height = Math.max(32, el.firstChild.offsetHeight + 13) + 'px';
            }
            var icon = region(one.story ? 'ui_inGame2_PDA_icon_Primary_mission' : 'ui_inGame2_PDA_icon_Secondary_mission');
            if (icon) { picture(el, icon, 10, 7, 15, 19); }
            // Надіслано, але гра ще не підтвердила: рядок виділено блідіше.
            if (m.wait === one.id && one.id !== state.active) { el.style.backgroundColor = 'rgba(120,125,130,.14)'; }
            if (!all && m.chosen === one.id) {
              if (one.received) { paragraph(into, one.received, t.DIM, 'letterica16', 2); }
              about(one);
            }
          });
        }
        into.refresh();
      }
      return function (changed) {
        var full = changed === state || changed.locations !== undefined || changed.tasks !== undefined || changed.level !== undefined;
        if (full) { map.setSpots(); } else if (changed.motion) { map.move(); }
        if (!all && state.level && m.level !== state.level) { m.level = state.level; map.follow = true; map.toActor(); under(); }
        if (changed === state || changed.tasks !== undefined || changed.active !== undefined) { render(); }
        if (all && all.words.length && changed.locations !== undefined && (state.locations || []).length) { map.meet(); }
      };
    } };

    // Рейтинг: особиста статистика, досягнення, улюблена зброя

    function prize(into, one, w, open, fn) {
      var el = row(into), name = words(el, one.name, 'letterica18', 'rgb(200,200,200)', 92, 8, w - 122, 'text');
      name.style.lineHeight = '22px';
      t.portrait(el, one.icon, 8, 8, 74, 74);
      var y = 10 + name.offsetHeight;
      function more(text, tint) {
        if (!text) { return; }
        var body = words(el, plain(text), 'letterica16', tint, 92, y, w - 122, 'text');
        body.style.lineHeight = '20px';
        y += body.offsetHeight + 6;
      }
      if (one.how) { more(one.how, t.ORANGE); }
      if (!one.how || open) { more(one.text, 'rgb(150,150,150)'); }
      if (open) { more(one.about, t.LIGHT); }
      el.style.height = Math.max(92, y + 6) + 'px';
      tap(el, fn, 'row-tap');
    }

    panes.ranking = { find: ['people', 'achievements', 'factions'], needs: ['achievements', 'statistics', 'player', 'people', 'factions'], build: function (pane, m) {
      return (book() ? known : mine)(pane, m);
    } };

    function mine(pane, m) {
      var R = W.ranking, area = t.area(), at = area.at, stats = kids(find(R, 'stat_info'), 'stat').concat([find(R, 'money_caption')]);
      var top = area.y + 4, step = 38, y = top + 3 * step + 6, h = area.y + area.h - y, OVER = 'ui_inGame2_pda_ranking_icon_over', values = [];
      crown(pane, y - 4 - area.top);
      var hero = box(pane, at(56), top - 2, 144, 3 * step), value = tint(R, 'stat_info/value', t.WHITE);
      // Рядки гри: час, викиди, завдання, гроші; мутанти й артефакти; сталкери й тайники.
      each(stats, function (stat, i) {
        var line = Math.round((num(stat.a.y) - 103) / 47), left = at(num(stat.a.x)), name = words(pane, find(stat, 'text').x, 'letterica18', t.LIGHT, left, top + 8 + line * step);
        values.push(words(pane, '', 'letterica18', i < stats.length - 1 ? value : tint(R, 'money_value/text', t.PLAIN), left + name.offsetWidth + 6, top + 8 + line * step));
      });
      across(pane, at(216), top + step - 1, at(767) - at(216));
      across(pane, at(216), top + 2 * step - 1, at(767) - at(216));
      upright(pane, at(438), top + step, 2 * step);
      framed(pane, t.BACK, area.x, y, area.w, h);
      var title = banner(pane, y), inner = y + 42, tall = h - 54, a = at(42), b = at(458), wa = at(445) - a, wb = at(777) - b, first = Math.round((tall - 8) * 0.58);
      framed(pane, OVER, a, inner, wa, tall);
      var prizes = list(pane, a + 6, inner + 6, wa - 12, tall - 12), right = box(pane, b, inner, wb, tall);
      function show(into, node, y, h, back, icon, most) {
        // Рамка з підписом, у ній рамка з картинкою.
        framed(into, OVER, 0, y, wb, h);
        words(into, find(node, 'auto_static/text').x, 'letterica16', t.LIGHT, 7, y + 5);
        var bw = wb - 4, bh = h - 28;
        if (back) { picture(into, back, 2, y + 26, bw, bh); }
        framed(into, OVER, 2, y + 26, bw, bh);
        if (icon) { kit.inside(into, icon, 2 + bw * (1 - most) / 2, y + 26 + bh * (1 - most) / 2, bw * most, bh * most); }
      }
      return function render() {
        var p = state.player, s = state.statistics;
        hero.textContent = '';
        if (p) {
          if (p.icon) { kit.inside(hero, p.icon, 2, 2, 140, 3 * step - 28); }
          words(hero, p.name, 'graffiti19', tint(R, 'actor_ch_info/name_static/text', t.LIGHT), 0, 3 * step - 24, 144).style.textAlign = 'center';
        }
        framed(hero, OVER, 0, 0, 144, 3 * step);
        each(values, function (el, i) { fill(el, i < values.length - 1 ? s ? s.values[i] : '–' : p ? p.money + ' RU' : '–'); });
        var items = state.achievements || [];
        fill(title, ui.words.ui_ranking_center_caption + ': ' + items.length);
        clear(prizes);
        each(items, function (one) {
          prize(prizes, one, wa - 12, m.chosen === one.id, function () { if (m.chosen === one.id) { m.chosen = null; m.close = null; } else { pick(m, one.id); } render(); });
        });
        prizes.refresh();
        right.textContent = '';
        if (!s) { return; }
        show(right, find(R, 'monster_background'), 0, first, null, s.monster, 1);
        show(right, find(R, 'favorite_weapon_ramka'), first + 8, tall - first - 8, region('ui_inGame2_pda_favorite_weapon_background'), s.weapon, 0.8);
      };
    }

    function known(pane, m) {
      var s = t.sheet(pane, say('page.ranking_title', ui.words.ui_ranking_center_caption), say('page.counters_note'));
      var a = Math.round(s.w * 0.4), b = Math.round(s.w * 0.27);
      upright(s.el, s.x + a, s.y, s.h);
      upright(s.el, s.x + a + b, s.y, s.h);
      var prizes = list(s.el, s.x, s.y + 1, a, s.h - 2), people = list(s.el, s.x + a + 1, s.y + 1, b - 1, s.h - 2), card = list(s.el, s.x + a + b + 1, s.y + 1, s.w - a - b - 1, s.h - 2);
      function choose(id) { pick(m, id); render(); }
      function render() {
        clear(prizes);
        rows(prizes, state.achievements, function (one) {
          prize(prizes, one, a, m.prize === one.id, function () { m.prize = m.prize === one.id ? null : one.id; render(); });
        });
        prizes.refresh();
        var crowd = state.people || [], groups = state.factions || [], items = [], last = null;
        each(crowd, function (p) {
          if (p.community !== last) { last = p.community; items.push(groups.filter(function (g) { return g.name === last; })[0] || { name: last }); }
          items.push(p);
        });
        each(groups, function (g) { if (items.indexOf(g) < 0) { items.push(g); } });
        var now = chosen(crowd, m) || chosen(groups, m) || crowd[0] || groups[0];
        clear(people);
        rows(people, items, function (p) {
          var group = p.relations || !p.id;
          choice(people, p.name, p === now, function () { if (p.id) { choose(p.id); } }, group ? t.ORANGE : null, group ? 10 : 24);
        });
        people.refresh();
        clear(card, true);
        if (now && now.relations) {
          paragraph(card, now.name, t.WHITE, null, 6);
          paragraph(card, say('page.at_start'), t.DIM, 'letterica16', 4);
          each(now.relations, function (r) {
            var el = row(card, 28);
            words(el, r.name, 'letterica18', t.PLAIN, 10, 6);
            var text = words(el, r.text, 'letterica16', r.color, 0, 7, s.w - a - b - 40);
            text.style.textAlign = 'right';
          });
        } else if (now) {
          var el = row(card, 100);
          t.portrait(el, now.icon, 10, 10, 123, 87);
          each([[now.name, t.WHITE], [now.community, t.PLAIN], [now.rank, t.PLAIN], [now.reputation, t.PLAIN]], function (one, i) {
            words(el, one[0], i ? 'letterica16' : 'letterica18', one[1], 144, 10 + i * 23, s.w - a - b - 180).style.overflow = 'hidden';
          });
          if (now.spot) { link(card, say('page.show_on_map'), function () { kit.showOnMap(now.spot); }); }
          if (now.note) { paragraph(card, now.note, t.DIM, 'letterica16', 6); }
          paragraph(card, now.bio || say('page.no_bio'), now.bio ? t.PLAIN : t.DIM, null, 8);
        }
        card.refresh();
      }
      return render;
    }

    // Журнал

    panes.logs = { find: ['messages'], needs: ['news', 'messages'], build: function (pane, m) { return (book() ? told : diary)(pane, m); } };

    function told(pane) {
      var s = t.sheet(pane, ui.words.ui_logs_center_caption, say('page.logs_note')), into = list(s.el, s.x, s.y + 1, s.w, s.h - 2);
      return function render() {
        clear(into);
        rows(into, state.messages, function (one) { paragraph(into, one.text, 'rgb(189,189,224)', null, 10); });
        into.refresh();
      };
    }

    function diary(pane, m) {
      var G = W.logs, area = t.area(), at = area.at, y = area.y + 40, h = area.y + area.h - y, NEWS = ['filter_news', 'filter_talk'];
      m.on = m.on || [true, true];
      crown(pane, y - 4 - area.top, true);
      each(NEWS, function (name, i) {
        var node = find(G, name), el = box(pane, at(num(node.a.x)), area.y + 1, null, 32), mark = box(el, 0, 7, 17, 17), text = words(el, find(node, 'text').x, 'letterica16', t.PLAIN, 26, 9);
        function show() { mark.textContent = ''; picture(mark, shown(node, m.on[i] ? '_t' : '_e'), 0, 0); }
        show();
        el.style.width = text.offsetWidth + 34 + 'px';
        tap(el, function () { m.on[i] = !m.on[i]; show(); render(true); });
      });
      function turn(node, x, by) {
        tap(picture(pane, shown(find(G, node), '_e'), x, area.y, 32, 32), function () {
          var last = ((state.news || {}).days || []).length - 1;
          m.day = Math.max(0, Math.min(last, day() + by));
          if (m.day === last) { m.day = null; }
          render(true);
        }, 'plain-tap');
      }
      turn('btn_next_period', at(760) - 2, 1);
      turn('btn_prev_period', at(616) - 2, -1);
      var date = words(pane, '', 'letterica18', t.PLAIN, at(640), area.y + 7, at(760) - at(640)), cap = words(pane, find(G, 'period_caption/text').x, 'letterica18', t.LIGHT, at(616) - 110, area.y + 7, 100);
      date.style.textAlign = 'center';
      cap.style.textAlign = 'right';
      framed(pane, t.BACK, area.x, y, area.w, h);
      var title = banner(pane, y), into = list(pane, at(36), y + 38, at(785) - at(36), h - 48), wide = at(785) - at(36), k = area.w / 764;
      var DATE = tint(G, 'logs_item/date_static/text', t.DIM), NAME = tint(G, 'logs_item/caption_static/text', t.WHITE), BODY = tint(G, 'logs_item/text_static/text', t.LIGHT);
      // Останній день змінюється разом із грою, вибраний раніше лишається.
      function day() { return m.day === undefined || m.day === null ? ((state.news || {}).days || []).length - 1 : m.day; }
      function render(home) {
        var news = state.news || { days: [], words: [], icons: [], rows: [] }, now = day();
        var items = news.rows.filter(function (r) { return r[0] === now && m.on[r[2]]; }).reverse();
        fill(date, news.days[now] || '–');
        fill(title, ui.words.ui_logs_center_caption + ': ' + items.length);
        clear(into, home === true);
        rows(into, items, function (r) {
          var el = row(into), icon = news.icons[r[5]], left = 44 * k + 4;
          if (icon) { kit.inside(el, icon, 2, 6, 39 * k, 34); }
          words(el, r[1], 'letterica16', DATE, left, 4);
          words(el, news.words[r[3]], 'letterica16', NAME, 124 * k + 4, 4, wide - 124 * k - 30).style.overflow = 'hidden';
          var text = words(el, String(news.words[r[4]]).replace(/\\n/g, '\n').replace(/\n[ \t]*(\n[ \t]*)+/g, '\n'), 'letterica16', BODY, left, 23, wide - left - 28, 'text');
          text.style.lineHeight = '20px';
          el.style.height = Math.max(46, 30 + text.offsetHeight) + 'px';
        });
        into.refresh();
      }
      return function (changed) { render(changed === state && m.day === undefined); };
    }
  });
};
