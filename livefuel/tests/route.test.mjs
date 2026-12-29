import test from 'node:test';
import assert from 'node:assert/strict';
import {markerValue, parsePrice, reading, shortlist} from '../web/route.mjs';

const now = Date.parse('2026-09-10T10:00:00Z');
const at = seconds => new Date(now + seconds * 1000).toISOString();
const fuel = {code:'ai95', status:'available', reports:3, supporting_reports:2,
  last_report_at:at(-60), price_at:at(-120), price_median:62.50, valid_until:at(300)};
const route = [
  {km:711, name:'АЗС №50', address:'Верхний Мамон', fuels:[fuel]},
  {km:424, name:'АЗК №281', address:'Большое Панарино', fuels:[{...fuel, price_median:60.35, status:'limited'}]},
  {km:108, name:'MJ247', address:'Ступинский район'}
];
function find(options) {
  return shortlist(route, {marker:null, query:'', order:'route', grade:'ai95', ...options}, now);
}
test('northbound markers, including exact stop and end of trip', () => {
  assert.deepEqual(find({marker:711}).map(r=>r.distance), [0,287,603]);
  assert.deepEqual(find({marker:600}).map(r=>r.distance), [176,492]);
  assert.deepEqual(find({marker:107}), []);
  assert.equal(markerValue(' '), null);
  assert.equal(markerValue(' 0'), 0);
  for (const input of ['-1','1e2','7.5','a','12345']) assert.ok(Number.isNaN(markerValue(input)));
});
test('number, area and multiline combined search', () => {
  for (const query of ['роснефть 281', 'панарино', 'АЗК №281', '424']) assert.equal(find({query})[0].stop.km, 424);
  assert.equal(find({query:'mj247'})[0].stop.km, 108);
  assert.equal(find({query:'№280'}).length, 0);
});
test('unknowns last, separate grades, strict availability', () => {
  assert.deepEqual(find({order:'price'}).map(r=>r.stop.km),[424,711,108]);
  assert.deepEqual(find({available:true}).map(r=>r.stop.km), [711]);
  assert.deepEqual(find({available:true, grade:'diesel'}), []);
  assert.ok(find({grade:'ai92'}).every(r=>r.price===null));
});
test('invalid, expired and disputed prices cannot win sorting', () => {
  assert.equal(reading(fuel,now).price,62.5);
  for (const patch of [{reports:0},{price_at:at(-3600)},{status:'unavailable'},{status:'unknown'},
    {last_report_at:at(31)},{status:'other'},{valid_until:at(0)},{price_median:-1},{price_median:Infinity}])
    assert.equal(reading({...fuel,...patch},now).price,null);
  assert.equal(reading({...fuel,status:'unknown'},now).status,'disputed');
  assert.equal(reading({...fuel,status:'unknown'},now+300000).status,'unknown');
});
test('optional price input in rubles', () => {
  assert.equal(parsePrice(' 65,10 '),65.1);
  assert.equal(parsePrice('0.01'),0.01);
  assert.equal(parsePrice(''),null);
  for (const raw of ['+1','0','1.234','1e2','1000','-65']) assert.ok(Number.isNaN(parsePrice(raw)));
});
