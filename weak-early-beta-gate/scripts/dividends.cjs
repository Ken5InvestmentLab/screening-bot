'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const history = require('./dividend-history.json');
const cutoff = '2026-12-25';

function paymentsFor(manifest, calendar, directory = path.resolve(__dirname,'../../.cache/weak_early_beta/dividends/generations')) {
  const {as_of: day, source_version: version} = manifest;
  const dates = new Set(calendar);
  let events = history;
  if (day > cutoff) {
    assert(/^[a-f0-9]{64}$/.test(version), 'Invalid payment source');
    const batch = JSON.parse(readFileSync(path.join(directory,version+'.json'),'utf8'));
    assert(batch.source === version && batch.as_of === day && Array.isArray(batch.payments));
    const normalized = batch.payments.map(r => [r.symbol,r.ex,r.pub,r.pay,r.name,Math.round(r.yen*10000),r.source]);
    assert(createHash('sha256').update(JSON.stringify(normalized)).digest('hex') === batch.content,
      'Dividend receipt differs');
    assert(batch.payments.every(r => r.ex > cutoff && r.pay <= day && r.pub <= day));
    events = events.concat(batch.payments);
  }
  return events.filter(e => dates.has(e.ex) && e.pub <= day && e.pay <= day)
    .map(({symbol,ex,pay,yen,name}) => ({symbol,ex,pay,yen,name}));
}
module.exports = { paymentsFor };
