'use strict';
const $ = selector => document.querySelector(selector);
const statuses = {available: 'Есть', unavailable: 'Нет топлива', low: 'Осталось мало',
  limited: 'Лимит', queue: 'Очередь', unknown: 'Нет отметок'};
const formatter = new Intl.NumberFormat('ru-RU', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const keys = new Map();
let stations = [], selected, selection, pending = false;
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js')
    .then(() => navigator.serviceWorker.ready)
    .then(() => { $('#offline').textContent = 'Точки и GPX сохранены для поездки без сети. На iPhone в Safari выберите «Поделиться» → «На экран Домой».'; })
    .catch(() => { $('#offline').textContent = 'Скачайте GPX заранее для поездки без сети.'; });
}
function age(timestamp) {
  const ms = Date.now() - Date.parse(timestamp);
  if (!Number.isFinite(ms) || ms < -30000 || ms >= 3600000) return null;
  return Math.max(0, Math.floor(ms / 60000));
}
function clientId(id) {
  const name = 'livefuel-day-' + id;
  const day = String(Math.floor(Date.now()/86400000));
  if (!keys.has(name + day)) {
    let value = crypto.randomUUID();
    try {
      const previous = localStorage.getItem(name);
      if (previous && previous.startsWith(day + '/')) value = previous.slice(day.length + 1);
      localStorage.setItem(name, day + '/' + value);
    } catch { /* Session-only key if local storage is unavailable. */ }
    keys.set(name + day, value);
  }
  return keys.get(name + day);
}
function draw() {
  const code = $('#fuel').value;
  const cards = stations.map(s => {
    const card = $('#station').content.firstElementChild.cloneNode(true);
    const get = selector => card.querySelector(selector);
    const fuel = s.fuels?.find(f => f.code === code) || {status: 'unknown'};
    get('.secondary').disabled = !s.fuels;
    get('.secondary').hidden = !s.fuels;
    get('.check').hidden = !s.fuels;
    const minutes = age(fuel.last_report_at);
    const status = minutes == null ? 'unknown' : fuel.status;
    const costAge = age(fuel.price_at);
    const hasPrice = status !== 'unknown' && costAge != null && Number.isFinite(fuel.price_median);
    get('.km').textContent = 'М-4 · ' + s.km + ' км';
    get('.tag').dataset.status = status;
    get('.tag').textContent = status === 'unknown' && fuel.reports && !fuel.last_report_at ?
      'Разные мнения' : statuses[status];
    get('h2').textContent = 'Роснефть · ' + s.name;
    get('.address').textContent = s.address + (s.verified ? '' : ' · Номер по каталогу партнёра');
    get('.price').textContent = hasPrice ? formatter.format(fuel.price_median) + ' ₽/л' : 'Цена неизвестна';
    get('.price').classList.toggle('empty', !hasPrice);
    get('.updated').textContent = status === 'unknown' ? 'Наличие не подтверждено' :
      'Статус ' + minutes + ' мин назад' + (hasPrice ? ' · Цена ' + costAge + ' мин назад' : '');
    get('.primary').href = 'cm://map?ll=' + s.lat + ',' + s.lon + '&n=' + encodeURIComponent('Роснефть ' + s.name);
    get('.check').href = s.check_url;
    get('.secondary').onclick = () => {
      selected = s;
      selection = fuel;
      $('form').reset();
      $('#error').textContent = '';
      $('#price-field').hidden = false;
      $('#caption').textContent = s.name + ' · ' + fuel.name;
      $('dialog').showModal();
    };
    return card;
  });
  $('#stations').replaceChildren(...cards);
}
async function load() {
  if (pending) return;
  pending = true;
  $('#refresh').disabled = true;
  $('#info').textContent = 'Обновляем отметки…';
  try {
    if (!navigator.onLine) throw new Error();
    const response = await fetch('/api/v1/stations', {cache: 'no-store', signal: AbortSignal.timeout(85000)});
    if (!response.ok) throw new Error();
    stations = await response.json();
    draw();
    $('#info').textContent = 'Роснефть · 3 остановки · Отметки за последний час';
  } catch {
    stations = [];
    try {
      const fallback = await fetch('/stops.json', {signal: AbortSignal.timeout(6000)});
      if (fallback.ok) stations = await fallback.json();
    } catch { /* The offline page might not have finished installing. */ }
    if (!Array.isArray(stations)) stations = [];
    draw();
    $('#info').textContent = stations.length ? 'Без связи · Доступны точки и GPX. Для цен и отметок нужна сеть.' :
      'Не удалось обновить отметки. Повторите запрос.';
  } finally {
    pending = false;
    $('#refresh').disabled = false;
  }
}
window.addEventListener('offline', () => {
  stations = stations.map(({fuels, ...place}) => place);
  draw();
  $('#info').textContent = 'Без связи · Для цен и отметок нужна сеть.';
});
window.addEventListener('online', () => {
  if (!$('dialog').open) load();
});
$('#fuel').onchange = draw;
$('#refresh').onclick = load;
$('#cancel').onclick = () => $('dialog').close();
$('#status').onchange = () => { $('#price-field').hidden = $('#status').value === 'unavailable'; };
$('form').onsubmit = async event => {
  event.preventDefault();
  const status = $('#status').value;
  const price = status === 'unavailable' ? '' : $('#amount').value.trim().replace(',', '.');
  if (price && (!/^[0-9]{1,3}(\.[0-9]{1,2})?$/.test(price) || Number(price) <= 0)) {
    $('#error').textContent = 'Введите цену от 0,01 до 999,99 ₽/л или оставьте поле пустым.';
    return;
  }
  $('#submit').disabled = $('#cancel').disabled = true;
  $('#error').textContent = 'Отправляем…';
  try {
    const response = await fetch('/api/v1/reports', {method:'POST',
      headers:{'Content-Type':'application/json','X-Device-Id':clientId(selected.id)},
      signal: AbortSignal.timeout(85000),
      body:JSON.stringify({platform:'web', observed_at:new Date().toISOString(), general_status:status,
        station_id:selected.id, route_stop_id:selected.route_stop_id,
        fuels:[{type:selection.code,availability:status,price:price ? Number(price) : null}]})});
    if (response.status === 429) { $('#error').textContent = 'Повторите через минуту.'; return; }
    if (!response.ok) throw new Error();
    const result = await response.json();
    const target = stations.find(s => s.id === result.station.id);
    if (target && navigator.onLine) target.fuels = result.station.fuels;
    draw();
    $('dialog').close();
    $('#info').textContent = 'Отметка принята · ' + selected.name + ' · ' + selection.name;
  } catch {
    $('#error').textContent = 'Не удалось подтвердить отправку. Проверьте сеть и время на телефоне.';
  } finally { $('#submit').disabled = $('#cancel').disabled = false; }
};
$('dialog').oncancel = event => { if ($('#submit').disabled) event.preventDefault(); };
function expire() {
  if (stations.length && !document.hidden && !$('dialog').open) draw();
}
document.addEventListener('visibilitychange', expire);
setInterval(expire, 30000);
load();
