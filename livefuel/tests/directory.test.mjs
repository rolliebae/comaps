import test from 'node:test';
import assert from 'node:assert/strict';
import {anchor, directoryResults, indexCatalog, pageRows} from '../web/directory.mjs';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';

const rows = JSON.parse(gunzipSync(readFileSync(new URL('../data/ru.json.gz', import.meta.url)))).rows;
const items = indexCatalog(rows, [], null);
const options = {grade:'ai95', query:'', favorites:new Set()};
const find = (patch, data=null) => directoryResults(items, data, {...options,...patch});

test('place, brand and grade filters search the whole country', () => {
  for (const query of ['Калининград', 'КАЗАНЬ', 'Владивосток', 'Москва Лукойл', 'Петропавловск Камчатский'])
    assert.ok(find({query}).length > 0);
  assert.ok(find({query:'Москва', listed:true}).every(r=>r.item.stop.grades.includes('ai95')));
  assert.equal(find({available:true}).length, 0);
  assert.equal(find({saved:true, favorites:new Set([rows[1].id])})[0].item.stop.id, rows[1].id);
});
test('distances use map coordinates and ignore invalid fragments', () => {
  for (const input of ['91,20','0,188','NaN,0','',',','1','-1,','1.2,2&x=3']) assert.equal(anchor(input), null);
  const target = rows.at(-1), point = anchor(target.lat + ',' + target.lon);
  const result = directoryResults(indexCatalog(rows, [], point), null, {...options, point});
  assert.equal(result[0].item.distance, 0);
  assert.equal(result[0].item.stop.id, target.id);
  assert.equal(pageRows(result, 12, 12, null).length, 12);
});
test('no invented availability, separate selection and live status, expiry', () => {
  const now = Date.now();
  const entry = rows.at(-1);
  const data = {[entry.id]:[{code:'ai95',status:'available', reports:1, price_median:62.60,
    price_at:new Date(now).toISOString(),last_report_at:new Date(now).toISOString(),valid_until:new Date(now+10000).toISOString()}]};
  const result = find({available:true}, data);
  assert.equal(result.length, 1);
  const card = pageRows(result, 0, 12, data)[0];
  assert.equal(card.stop.route_stop_id, 'osm-' + entry.osm);
  assert.equal(card.price, 62.60);
  assert.equal(find({available:true,grade:'diesel'}, data).length, 0);
  assert.equal(directoryResults(items, data, {...options,available:true}, now+10000).length, 0);
});
test('a pump and its planned waypoint resolve to one report and one favourite', () => {
  const pump = {lat:50.175651,lon:40.4045055,osm:'n392895296'};
  const stop = {id:1, name:'АЗС №50', lat:50.174728, lon:40.407089,
    grades:['ai95'], pump, route_stop_id:'rosneft-50'};
  for (const point of [pump, stop]) {
    const index = indexCatalog([], [stop], point);
    const hits = directoryResults(index, {}, {...options, point, listed:true, saved:true,
      favorites:new Set([1]), query:'n392895296'});
    const card = pageRows(hits,0,12,{})[0];
    assert.equal(card.distance, 0);
    assert.equal(card.stop.route_stop_id,'rosneft-50');
  }
});
test('a city query excludes distant roads named after that city', () => {
  const stops = [
    {id:3, name:'MJ247', address:'Московская область, Ступинский район, а/д Москва-Ростов-Дон'},
    {id:1, name:'АЗС №50', address:'Воронежская область, Верхний Мамон, ул. Дорожная, 30'}
  ];
  const index = indexCatalog(rows, stops, null);
  const search = query => directoryResults(index, {}, {...options, query});
  for (const city of ['Москва','Санкт-Петербург','Казань','Новосибирск','Владивосток']) {
    const matches = search(city);
    assert.ok(matches.length > 10);
    assert.ok(matches.every(m => m.item.town === city.toLowerCase().replace('-', ' ')));
  }
  assert.ok(search('Верхний Мамон').some(m => m.item.stop.id === 1));
  assert.ok(search('Москва Ростов Дон').some(m => m.item.stop.id === 3));
  assert.ok(search('Москва Лукойл').length > 0);
});
