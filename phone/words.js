// Підписи сторінки мовою телефона. Самі тексти з lang/*.json, їх віддає /lang.js.
// Навмисно ES5, як і решта сторінки.
(function () {
  'use strict';

  var all = window.PdaLang || {}, spare = all.en || {}, app = window.PdaApp;
  var named = /[?&]lang=(\w+)/.exec(location.search); // /?lang=en у браузері
  var asked = named && named[1] || app && JSON.parse(app.setup()).language || navigator.language || '';
  var code = asked.toLowerCase().split(/[-_]/)[0], mine = all[code] || spare;

  function word(key) {
    var values = arguments;
    return (mine[key] || spare[key] || key).replace(/\{(\d)\}/g, function (_, i) {
      var value = values[+i + 1];
      return value === undefined || value === null ? '' : value;
    });
  }
  // Клієнт не знає мови телефона, тому шле позначки: \x01ключ\x03значення\x02. Вони можуть бути вкладені.
  function plain(text) {
    for (var i = 0; i < 8 && text.indexOf('\x01') >= 0; i++) {
      text = text.replace(/\x01([^\x01\x02]*)\x02/g, function (_, inner) { return word.apply(null, inner.split('\x03')); });
    }
    return text;
  }
  function unfold(value) {
    if (typeof value === 'string') { return value.indexOf('\x01') < 0 ? value : plain(value); }
    if (value && typeof value === 'object') {
      Object.keys(value).forEach(function (key) {
        var old = value[key];
        if (old && (typeof old === 'object' || typeof old === 'string')) { value[key] = unfold(old); }
      });
    }
    return value;
  }

  document.documentElement.lang = all[code] ? code : 'en';
  document.getElementById('loading').textContent = word('page.waiting');
  window.PdaWords = { word: word, unfold: unfold };
}());
