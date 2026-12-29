export const grades = {ai95: 'АИ-95', ai92: 'АИ-92', diesel: 'ДТ'};
export const statuses = {available: 'Есть', unavailable: 'Нет топлива', low: 'Осталось мало',
  limited: 'Лимит', queue: 'Очередь', unknown: 'Нет отметок', disputed: 'Мнения разделились'};

function age(timestamp, now) {
  const ms = now - Date.parse(timestamp);
  if (!Number.isFinite(ms) || ms < -30000 || ms >= 3600000) return null;
  return Math.max(0, Math.floor(ms / 60000));
}
export function reading(fuel, now) {
  const empty = {status: 'unknown', price: null};
  if (!fuel?.reports || fuel.reports < 1) return empty;
  // Any expiring vote may change the majority or median. Drop the whole snapshot.
  if (fuel.valid_until != null && !(Date.parse(fuel.valid_until) > now)) return {...empty, expired: true};
  if (fuel.status === 'unknown' && fuel.valid_until) return {...empty, status: 'disputed'};
  const minutes = age(fuel.last_report_at, now);
  if (minutes == null || !Object.hasOwn(statuses, fuel.status) || ['unknown','disputed'].includes(fuel.status)) return empty;
  const priceAge = age(fuel.price_at, now);
  const value = fuel.price_median;
  const price = priceAge != null && fuel.status !== 'unavailable' && Number.isFinite(value)
    && value > 0 && value <= 999.99 ? value : null;
  return {status: fuel.status, price, minutes, priceAge};
}
export function markerValue(text) {
  if (!text.trim()) return null;
  return /^[0-9]{1,4}$/.test(text.trim()) ? Number(text) : NaN;
}
function normalize(text) {
  return text.toLowerCase().replace(/ё/g, 'е').replace(/[^а-яa-z0-9]+/g, ' ').trim();
}
export function shortlist(stations, {grade, marker, query, available, order}, now = Date.now()) {
  const terms = normalize(query).split(' ');
  const rows = [];
  for (const stop of stations) {
    if (marker != null && !(marker >= stop.km)) continue;
    const search = normalize(['Роснефть', stop.name, stop.km, stop.address].join(' '));
    if (!terms.every(term => search.includes(term))) continue;
    const fuel = stop.fuels?.find(f => f.code === grade);
    const state = reading(fuel, now);
    if (available && state.status !== 'available') continue;
    rows.push({stop, fuel, ...state, distance: marker == null ? null : marker - stop.km});
  }
  return rows.sort((a, b) => {
    if (order === 'price' && a.price !== b.price) return (a.price ?? Infinity) - (b.price ?? Infinity);
    return b.stop.km - a.stop.km;
  });
}
export function parsePrice(text) {
  const value = text.trim().replace(',', '.');
  if (!value) return null;
  return /^[0-9]{1,3}(\.[0-9]{1,2})?$/.test(value) && Number(value) > 0 ? Number(value) : NaN;
}
