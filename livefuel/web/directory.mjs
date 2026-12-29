import {reading} from './route.mjs';

export const normalize = value => value.toLowerCase().replace(/ё/g, 'е')
  .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

export function anchor(value) {
  if (!value || !/^-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?$/.test(value)) return null;
  const [lat, lon] = value.split(',').map(Number);
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? {lat, lon} : null;
}

function km(a, b) {
  const rad = Math.PI / 180;
  const h = Math.sin((a.lat - b.lat) * rad / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin((a.lon - b.lon) * rad / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function indexCatalog(rows, route, point) {
  return [...route, ...rows].map(stop => {
    const title = stop.osm ? stop.name : 'Роснефть ' + stop.name;
    // A route address lists the region and then the locality. Match it as a place,
    // never as a highway name like «Москва – Ростов-на-Дону».
    const town = stop.town?.split(',')[0] || (!stop.osm && stop.address?.split(',')[1]) || '';
    return {
      town: normalize(town.replace(/^(?:г[.]\s*|город\s+)/i, '')),
      stop, distance: point ? Math.min(km(point, stop), stop.pump ? km(point, stop.pump) : Infinity) : null,
      terms: normalize([title, stop.town, stop.address, stop.km, stop.osm || stop.pump?.osm].join(' '))
    };
  });
}

// Keep search, filters, favourites and distances on the device. Only expand matching cards.
export function directoryResults(index, activity, options, now = Date.now()) {
  const {grade, query, order, available, listed, saved, favorites, point} = options;
  const phrase = normalize(query);
  const city = phrase && index.some(item => item.town === phrase);
  const words = phrase.split(' ').filter(Boolean);
  const hits = [];
  for (const item of index) {
    const {stop, terms} = item;
    if (saved && !favorites.has(stop.id)) continue;
    if (listed && !stop.grades?.includes(grade)) continue;
    if (city ? item.town !== phrase : words.length && !words.every(word => terms.includes(word))) continue;
    const fuel = activity?.[stop.id]?.find(f => f.code === grade);
    const state = fuel && reading(fuel, now);
    if (available && state?.status !== 'available') continue;
    hits.push({item, fuel, state});
  }
  hits.sort((a, b) => {
    if (order === 'price') {
      const byPrice = (a.state?.price ?? Infinity) - (b.state?.price ?? Infinity);
      if (byPrice) return byPrice;
    }
    if (point) return a.item.distance - b.item.distance;
    const age = (a.state?.minutes ?? Infinity) - (b.state?.minutes ?? Infinity);
    return age || a.item.stop.id - b.item.stop.id;
  });
  return hits;
}

export function pageRows(hits, offset, limit, activity) {
  return hits.slice(offset, offset + limit).map(({item, fuel, state}) => {
    const {stop} = item;
    const place = {...stop, route_stop_id: stop.osm ? 'osm-' + stop.osm : stop.route_stop_id,
                   fuels: activity ? activity[stop.id] || [] : null};
    return {stop: place, distance: item.distance, fuel, ...(state || {status: 'unknown', price: null})};
  });
}
