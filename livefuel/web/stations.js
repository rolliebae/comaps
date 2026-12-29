import {grades, statuses, markerValue, parsePrice, shortlist} from './route.mjs';

import {anchor, directoryResults, indexCatalog, pageRows} from './directory.mjs';

const $ = selector => document.querySelector(selector);
const money = new Intl.NumberFormat('ru-RU', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const keys = new Map(), cards = new Map();
let stations = [], selected, pending = false, writing = false, generation = 0;
let grade = 'ai95';
let country = false, point = null, offset = 0, index = [], activity = null, bundle;
const pageSize = 12;
const count = number => number.toLocaleString('ru-RU');
const favorites = new Set();
try {
  const local = JSON.parse(localStorage.getItem('livefuel-saved') || '[]');
  if (Array.isArray(local)) for (const id of local) if (Number.isSafeInteger(id)) favorites.add(id);
} catch { /* Favourites still work for the current page. */ }
const dialog = $('dialog');
const info = message => { $('#info').textContent = message; };

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js')
    .then(() => navigator.serviceWorker.ready)
    .then(() => { $('#offline').textContent = 'Точки и GPX доступны без сети. На iPhone откройте в Safari меню «Поделиться» и выберите «На экран Домой». Сохраните GPX отдельно перед поездкой.'; })
    .catch(() => { $('#offline').textContent = 'Скачайте GPX заранее для поездки без сети.'; });
}

function clientId(id) {
  const name = 'livefuel-day-' + id;
  const day = String(Math.floor(Date.now()/86400000));
  if (!keys.has(name + day)) {
    let value = crypto.randomUUID();
    try {
      const previous = localStorage.getItem(name);
      if (previous?.startsWith(day + '/')) value = previous.slice(day.length + 1);
      localStorage.setItem(name, day + '/' + value);
    } catch { /* Session-only key if local storage is unavailable. */ }
    keys.set(name + day, value);
  }
  return keys.get(name + day);
}

function showRoute() {
  const nodes = [];
  for (const [index, stop] of stations.entries()) {
    if (index) {
      const leg = document.createElement('span');
      leg.textContent = stations[index-1].km - stop.km + ' км';
      nodes.push(leg);
    }
    const button = document.createElement('button');
    button.textContent = stop.km + ' км';
    button.setAttribute('aria-label', 'Показать ' + stop.name + ', ' + stop.km + ' км');
    button.onclick = () => {
      reset();
      const card = cards.get(stop.id);
      card.focus({preventScroll: true});
      card.scrollIntoView({block: 'center'});
    };
    nodes.push(button);
  }
  $('#route').replaceChildren(...nodes);
}

function makeCard(stop) {
  const card = $('#station').content.firstElementChild.cloneNode(true);
  const point = stop.lat + ',' + stop.lon;
  const title = stop.osm ? stop.name : 'Роснефть · ' + stop.name;
  card.querySelector('.km').textContent = stop.osm ?
    (stop.town ? (stop.approx ? 'Ориентир · ' : '') + stop.town : 'АЗС · ' + stop.osm) :
    'М-4 · ' + stop.km + ' км';
  card.querySelector('h2').textContent = title;
  const coordinates = stop.lat.toFixed(5) + ', ' + stop.lon.toFixed(5);
  card.querySelector('.address').textContent = stop.osm ? (stop.address || coordinates) :
    stop.address + (stop.verified ? '' : ' · Номер по каталогу партнёра');
  if (country) {
    const favorite = card.querySelector('.favorite');
    favorite.hidden = false;
    favorite.setAttribute('aria-label', 'Избранное · ' + title);
    favorite.onclick = () => {
      if (favorites.has(stop.id)) favorites.delete(stop.id);
      else favorites.add(stop.id);
      try { localStorage.setItem('livefuel-saved', JSON.stringify([...favorites])); }
      catch { info('Избранное доступно до закрытия страницы.'); }
      draw();
    };
    const range = card.querySelector('.range');
    range.hidden = false;
    range.textContent = stop.grades?.length ? 'В OSM · ' + stop.grades.map(code => grades[code]).join(' · ') :
      (stop.osm ? 'Ассортимент не указан' : 'Плановая остановка на М-4');
  }
  card.querySelector('.coordinates').textContent = stop.lat.toFixed(6) + ', ' + stop.lon.toFixed(6);
  card.querySelector('.primary').href = 'cm://map?ll=' + point + '&n=' + encodeURIComponent(stop.osm ? stop.name : 'Роснефть ' + stop.name);
  card.querySelector('.near').href = 'cm://search?query=' + encodeURIComponent('АЗС') + '&locale=ru&cll=' + point + '&map=1';
  const source = card.querySelector('.check');
  if (stop.osm) {
    const type = {n:'node', w:'way', r:'relation'}[stop.osm[0]];
    source.href = 'https://www.openstreetmap.org/' + type + '/' + stop.osm.slice(1);
    source.textContent = 'Посмотреть в OpenStreetMap ↗';
    card.querySelector('summary').textContent = 'Координаты и карта';
  } else source.href = stop.check_url;
  card.querySelector('.secondary').onclick = () => {
    if (pending || writing || !navigator.onLine || !stop.fuels) return;
    selected = {stop, code: grade};
    $('form').reset();
    $('#error').textContent = '';
    $('#price-field').hidden = false;
    $('#caption').textContent = stop.name + ' · ' + grades[grade];
    $('#place').textContent = stop.osm ? (stop.address || coordinates) + ' · ' + stop.osm :
      'М-4, ' + stop.km + ' км · ' + stop.address;
    dialog.showModal();
  };
  return card;
}

function renderCard({stop, fuel, status, minutes, price, priceAge, distance, expired}) {
  if (!cards.has(stop.id)) cards.set(stop.id, makeCard(stop));
  const card = cards.get(stop.id);
  const get = selector => card.querySelector(selector);
  get('.secondary').hidden = !stop.fuels;
  get('.secondary').disabled = pending || writing || !stop.fuels;
  get('.check').hidden = !stop.fuels;
  if (country) {
    get('.favorite').setAttribute('aria-pressed', String(favorites.has(stop.id)));
    get('.favorite').textContent = favorites.has(stop.id) ? '★' : '☆';
  }
  get('.tag').dataset.status = status;
  get('.tag').textContent = statuses[status];
  get('.distance').hidden = distance == null;
  get('.distance').textContent = country && distance != null ?
    (distance < 1 ? Math.round(distance * 1000) + ' м' : distance.toLocaleString('ru-RU', {maximumFractionDigits: 1}) + ' км') + ' по прямой' :
    distance === 0 ? 'На вашем километре' : 'Примерно через ' + distance + ' км';
  get('.price').textContent = price != null ? money.format(price) + ' ₽/л' :
    (status === 'unavailable' ? grades[grade] + ' нет' : 'Цена неизвестна');
  get('.price').classList.toggle('empty', price == null);
  const stamp = [];
  if (minutes != null) stamp.push('Статус ' + minutes + ' мин назад');
  if (price != null) stamp.push('Цена ' + priceAge + ' мин назад');
  get('.updated').textContent = stamp.join(' · ') || (expired ? 'Обновите отметки' :
    status === 'disputed' ? 'Нет большинства голосов' : stop.fuels ? 'Наличие не подтверждено' : 'Нет связи');
  const facts = [];
  if (minutes != null) facts.push('Совпало отметок ' + (fuel.supporting_reports ?? fuel.reports) + ' из ' + fuel.reports);
  if (status === 'disputed') facts.push('Всего отметок ' + fuel.reports);
  if (price != null && fuel.price_reports > 1 && fuel.price_min < fuel.price_max)
    facts.push('От ' + money.format(fuel.price_min) + ' до ' + money.format(fuel.price_max) + ' ₽/л');
  get('.evidence').textContent = facts.join(' · ');
  return card;
}

function showCards(rows) {
  const container = $('#stations');
  const current = new Set(rows.map(row => row.stop.id));
  for (const id of cards.keys()) if (!current.has(id)) cards.delete(id);
  const nodes = rows.map(renderCard);
  // A timer tick must not close expanded cards or steal keyboard focus.
  if (container.children.length !== nodes.length || nodes.some((n, i) => n !== container.children[i]))
    container.replaceChildren(...nodes);
}

function drawDirectory() {
  const query = $('#query').value.trim(), order = $('#order').value;
  const available = $('#available').checked, listed = $('#listed').checked;
  const saved = $('#saved').getAttribute('aria-pressed') === 'true';
  $('#saved').textContent = (saved ? '★' : '☆') + ' Избранное' + (favorites.size ? ' · ' + favorites.size : '');
  $('#hint').hidden = !point;
  $('#hint').textContent = point ? 'От выбранной точки в CoMaps · ' + point.lat.toFixed(5) + ', ' +
    point.lon.toFixed(5) + '. Расстояние по прямой без учёта дорог.' : '';
  $('#reset').hidden = !query && !point && !available && !listed && !saved && order === 'route';
  const hits = directoryResults(index, activity, {grade, query, order, point, available, listed, saved, favorites});
  const total = hits.length;
  offset = Math.min(offset, Math.max(0, Math.floor((total - 1) / pageSize) * pageSize));
  const rows = pageRows(hits, offset, pageSize, activity);
  showCards(rows);
  $('#result').textContent = index.length ? 'Найдено АЗС · ' + count(total) : 'Каталог АЗС';
  $('#empty').hidden = !!total || !index.length;
  $('#empty h2').textContent = saved && !favorites.size ? 'В избранном пока пусто' : 'Подходящих АЗС нет';
  $('#empty p').textContent = saved && !favorites.size ? 'Нажмите звезду рядом с названием АЗС.' :
    available ? 'Нет свежих подтверждений для выбранного топлива. Попробуйте снять фильтр «Только есть».' :
    'Измените запрос или снимите фильтры. У части АЗС нет данных об ассортименте.';
  $('#pages').hidden = total <= pageSize;
  $('#pages span').textContent = (offset + 1) + '–' + (offset + rows.length) + ' из ' + count(total);
  $('#back').disabled = offset === 0;
  $('#next').disabled = offset + pageSize >= total;
}

function draw() {
  if (country) { drawDirectory(); return; }
  const marker = markerValue($('#marker').value);
  const query = $('#query').value.trim(), order = $('#order').value;
  const available = $('#available').checked;
  const invalid = Number.isNaN(marker);
  $('#marker').setAttribute('aria-invalid', String(invalid));
  $('#hint').hidden = marker == null;
  $('#hint').textContent = invalid ? 'Укажите целый километр на дорожном знаке, например 600.' :
    'До Москвы километраж убывает. Расстояния по отметкам М-4 приблизительные, без учёта съездов.';
  $('#reset').hidden = !query && marker == null && !available && order === 'route';
  const rows = shortlist(stations, {grade, marker, query, available, order});
  showCards(rows);
  $('#empty h2').textContent = 'Подходящих остановок нет';
  $('#result').textContent = stations.length ? 'АЗС на маршруте · ' + rows.length + ' из ' + stations.length : '';
  $('#empty').hidden = rows.length > 0 || !stations.length || invalid;
  $('#empty p').textContent = marker != null && !stations.some(s => s.km <= marker) ?
    'Все три точки уже позади. Поищите другие АЗС в CoMaps.' :
    available ? 'Нет свежих отметок «Есть» для выбранного топлива. Посмотрите другие статусы.' :
    'Проверьте название, адрес или километр на М-4.';
}

function setGrade(value) {
  offset = 0;
  grade = Object.hasOwn(grades, value) ? value : 'ai95';
  for (const button of document.querySelectorAll('[data-code]'))
    button.setAttribute('aria-pressed', String(button.dataset.code === grade));
  draw();
}
function reset() {
  offset = 0;
  if (point) {
    point = null;
    if (bundle) index = indexCatalog(bundle.directory.rows, bundle.route, null);
    history.replaceState(null, '', '#view=ru&fuel=' + grade);
    $('#order option').textContent = 'С отметками';
  }
  $('#listed').checked = false;
  $('#saved').setAttribute('aria-pressed', 'false');
  $('#marker').value = $('#query').value = '';
  $('#order').value = 'route';
  $('#available').checked = false;
  draw();
}
function replaceStops(list) {
  stations = list;
  cards.clear();
  const live = country ? !!activity : list.some(s => s.fuels);
  if (!live) $('#available').checked = false;
  $('#available').disabled = !live;
  $('#order').disabled = !live;
  if (!live) $('#order').value = 'route';
  if (!country) showRoute();
  draw();
}
function offline() {
  activity = null;
  ++generation;
  pending = false;
  $('#refresh').disabled = false;
  replaceStops(stations.map(({fuels, ...place}) => place));
  if (dialog.open) $('#error').textContent = 'Нет связи. Отметки не отправляются автоматически.';
  info('Без связи · Для цен и отметок нужна сеть.');
}

async function fetchJSON(path, timeout, options = {}) {
  const controller = new AbortController();
  const abort = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, {cache: 'no-store', signal: controller.signal, ...options});
    if (!response.ok) throw new Error(String(response.status));
    return await response.json();
  } finally { clearTimeout(abort); }
}
async function load() {
  if (pending || writing || dialog.open) return;
  const ticket = ++generation;
  pending = true;
  $('#refresh').disabled = true;
  info('Обновляем отметки…');
  draw();
  if (country) {
    try {
      // Load static geography and time-sensitive reports independently.
      const reports = navigator.onLine ? fetchJSON('/api/v1/activity', 90000).catch(() => null) : Promise.resolve(null);
      if (!bundle) {
        const [directory, route] = await Promise.all([fetchJSON('/ru.json', 90000), fetchJSON('/stops.json', 90000)]);
        if (ticket !== generation) return;
        bundle = {directory, route};
      }
      index = indexCatalog(bundle.directory.rows, bundle.route, point);
      $('#edition').textContent = count(index.length) + ' АЗС · Карта от ' +
        new Date(bundle.directory.as_of).toLocaleDateString('ru-RU');
      if (!activity) replaceStops(bundle.route);
      const data = await reports;
      if (ticket !== generation) return;
      activity = data && navigator.onLine ? data : null;
      replaceStops(bundle.route);
      info(activity ? 'Отметки за час · Обновлено в ' +
        new Date().toLocaleTimeString('ru-RU', {hour:'2-digit', minute:'2-digit'}) :
        'Без связи · Сохранённые точки доступны. Для цен и отметок нужна сеть.');
    } catch {
      if (ticket !== generation) return;
      activity = null;
      replaceStops(stations);
      info('Не удалось обновить каталог. Проверьте сеть и повторите запрос.');
    } finally {
      if (ticket === generation) {
        pending = false;
        $('#refresh').disabled = false;
        draw();
      }
    }
    return;
  }
  const saved = stations.map(({fuels, ...place}) => place);
  const fallback = saved.length ? Promise.resolve(saved) : fetchJSON('/stops.json', 8000).catch(() => []);
  fallback.then(list => {
    if (ticket === generation && pending && !stations.length && list.length) replaceStops(list);
  });
  const slow = setTimeout(() => {
    if (ticket === generation) info('Сервер запускается. Открыть точки в CoMaps можно уже сейчас.');
  }, 4500);
  try {
    if (!navigator.onLine) throw new Error('offline');
    const list = await fetchJSON('/api/v1/stations', 90000);
    if (!Array.isArray(list) || !list.length || !list.every(s => Array.isArray(s.fuels))) throw new Error();
    if (ticket !== generation || !navigator.onLine) return;
    replaceStops(list);
    info('Отметки за час · Обновлено в ' +
      new Date().toLocaleTimeString('ru-RU', {hour:'2-digit', minute:'2-digit'}));
  } catch {
    const list = await fallback;
    if (ticket !== generation) return;
    replaceStops(list);
    info(list.length ? 'Без связи · Доступны точки и GPX. Для цен и отметок нужна сеть.' :
      'Не удалось загрузить список. Повторите запрос.');
  } finally {
    clearTimeout(slow);
    if (ticket === generation) {
      pending = false;
      $('#refresh').disabled = false;
      draw();
    }
  }
}

$('form').onsubmit = async event => {
  event.preventDefault();
  if (writing || !selected) return;
  if (!navigator.onLine) { $('#error').textContent = 'Нет связи. Проверьте подключение.'; return; }
  const {stop, code} = selected;
  const status = $('#status').value;
  const price = status === 'unavailable' ? null : parsePrice($('#amount').value);
  if (Number.isNaN(price)) {
    $('#error').textContent = 'Введите цену от 0,01 до 999,99 ₽/л или оставьте поле пустым.';
    return;
  }
  writing = true;
  $('#submit').disabled = $('#cancel').disabled = $('#amount').disabled = $('#status').disabled = true;
  $('#error').textContent = 'Отправляем…';
  try {
    const result = await fetchJSON('/api/v1/reports', 85000, {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Device-Id': clientId(stop.id)},
      body: JSON.stringify({platform:'web', observed_at:new Date().toISOString(), general_status:status,
        station_id: stop.id, route_stop_id: stop.route_stop_id, fuels:[{type:code, availability:status, price}]})});
    if (result.station.id !== stop.id || result.station.route_stop_id !== stop.route_stop_id) throw new Error();
    const target = stations.find(s => s.id === stop.id);
    if (navigator.onLine && country && activity) activity[stop.id] = result.station.fuels;
    else if (target && navigator.onLine && !country) target.fuels = result.station.fuels;
    dialog.close();
    info('Отметка принята · ' + stop.name + ' · ' + grades[code]);
  } catch (error) {
    $('#error').textContent = error.message === '429' ? 'Подождите минуту до повторной отправки.' :
      'Не удалось подтвердить отправку. Проверьте сеть и время на телефоне.';
  } finally {
    writing = false;
    $('#submit').disabled = $('#cancel').disabled = $('#amount').disabled = $('#status').disabled = false;
    draw();
  }
};

window.addEventListener('offline', offline);
window.addEventListener('online', load);
dialog.onclose = () => {
  if (navigator.onLine && (country ? !activity : !stations.every(s => s.fuels))) load();
};
dialog.oncancel = event => { if (writing) event.preventDefault(); };
$('#cancel').onclick = () => dialog.close();
$('#status').onchange = () => { $('#price-field').hidden = $('#status').value === 'unavailable'; };
for (const button of document.querySelectorAll('[data-code]')) button.onclick = () => {
  setGrade(button.dataset.code);
  const params = new URLSearchParams(location.hash.slice(1));
  params.set('fuel', grade);
  history.replaceState(null, '', '#' + params);
};
for (const id of ['#query','#marker','#available','#order','#listed']) {
  $(id).oninput = () => { offset = 0; draw(); };
}
$('#reset').onclick = $('#empty button').onclick = reset;
$('#refresh').onclick = load;
$('#saved').onclick = () => {
  $('#saved').setAttribute('aria-pressed', String($('#saved').getAttribute('aria-pressed') !== 'true'));
  offset = 0;
  draw();
};
for (const choice of document.querySelectorAll('#towns button')) choice.onclick = () => {
  reset();
  $('#query').value = choice.textContent;
  draw();
};
for (const [id, delta] of [['#back', -1], ['#next', 1]]) $(id).onclick = () => {
  offset += delta * pageSize;
  draw();
  $('#stations').focus({preventScroll:true});
  $('#stations').scrollIntoView({block:'start'});
};
function expire() {
  if (!document.hidden && stations.length && (!country || activity && Object.keys(activity).length)) draw();
}
document.addEventListener('visibilitychange', expire);
window.addEventListener('pageshow', expire);
setInterval(expire, 10000);

function openView() {
  if (writing) return;
  const params = new URLSearchParams(location.hash.slice(1));
  ++generation;
  pending = false;
  if (dialog.open) dialog.close();
  country = params.get('view') === 'ru';
  index = [];
  point = null;
  activity = null;
  stations = [];
  cards.clear();
  document.body.classList.toggle('catalog', country);
  $('#country').setAttribute('aria-pressed', String(country));
  $('#trip').setAttribute('aria-pressed', String(!country));
  $('#explore').hidden = $('#extras').hidden = $('#area-note').hidden = $('#attribution').hidden = !country;
  $('#itinerary').hidden = $('#marker-field').hidden = $('.download').hidden = $('#trip-note').hidden = country;
  $('#pages').hidden = true;
  $('#query').placeholder = country ? 'Город, адрес, сеть или номер АЗС' : 'Номер, город или адрес';
  reset();
  point = country ? anchor(params.get('near')) : null;
  $('#order option').textContent = country ? (point ? 'По расстоянию' : 'С отметками') : 'По пути';
  setGrade(params.get('fuel'));
  load();
}
$('#trip').onclick = () => { if (country) location.hash = 'fuel=' + grade; };
$('#country').onclick = () => { if (!country) location.hash = 'view=ru&fuel=' + grade; };
window.addEventListener('hashchange', openView);
openView();
