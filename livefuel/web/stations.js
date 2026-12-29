'use strict';
const $ = selector => document.querySelector(selector);
const statuses = {available: 'Есть', unavailable: 'Нет топлива', low: 'Осталось мало',
  limited: 'Лимит', queue: 'Очередь', unknown: 'Нет отметок'};
const formatter = new Intl.NumberFormat('ru-RU', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const keys = new Map();
let stations = [], selected, selection, pending = false;
function age(timestamp) {
  const ms = Date.now() - Date.parse(timestamp);
  if (!Number.isFinite(ms) || ms < -30000 || ms >= 3600000) return null;
  return Math.max(0, Math.floor(ms / 60000));
}
function clientId(id) {
  const name = 'livefuel-' + id + '-' + Math.floor(Date.now()/86400000);
  if (!keys.has(name)) {
    let value = crypto.randomUUID();
    try {
      value = localStorage.getItem(name) || value;
      localStorage.setItem(name, value);
    } catch { /* Session-only key if local storage is unavailable. */ }
    keys.set(name, value);
  }
  return keys.get(name);
}
function draw() {
  const code = $('#fuel').value;
  const cards = stations.map(s => {
    const card = $('#station').content.firstElementChild.cloneNode(true);
    const get = selector => card.querySelector(selector);
    const fuel = s.fuels.find(f => f.code === code);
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
    const response = await fetch('/api/v1/stations', {cache: 'no-store', signal: AbortSignal.timeout(85000)});
    if (!response.ok) throw new Error();
    stations = await response.json();
    draw();
    $('#info').textContent = 'Роснефть · 3 остановки · Отметки за последний час';
  } catch {
    $('#info').textContent = 'Не удалось обновить отметки. Повторите запрос.';
  } finally {
    pending = false;
    $('#refresh').disabled = false;
  }
}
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
    target.fuels = result.station.fuels;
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
