const assert = require('node:assert/strict');
const test = require('node:test');

class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.text = ''; }
  append(child) { this.children.push(child); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { (this.attributes ??= {})[name] = value; }
  getAttribute(name) { return this.attributes?.[name]; }
  querySelectorAll(selector) {
    assert.equal(selector, 'details[open]');
    return this.all('details').filter(detail => detail.open);
  }
  attachShadow() { return this.shadowRoot = new Element('shadow-root'); }
  set textContent(text) { this.text = text; }
  get textContent() { return [this.text, ...this.children.map(child => child.textContent)].join(' '); }
  find(tag) { return this.tag === tag ? this : this.children.map(child => child.find(tag)).find(Boolean); }
  all(tag) { return [...(this.tag === tag ? [this] : []), ...this.children.flatMap(child => child.all(tag))]; }
}

const registered = new Map();
global.HTMLElement = Element;
global.document = { createElement: tag => new Element(tag) };
global.window = {};
global.customElements = { get: tag => registered.get(tag), define: (tag, cls) => registered.set(tag, cls) };
require('../custom_components/insect_activity/card.js');
const Card = registered.get('insect-activity-card');

function home(indexState = '0') {
  return { config: { unit_system: { temperature: '°F' } }, states: {
    'sensor.renamed_status': { entity_id: 'sensor.renamed_status', state: 'light_allowed',
      attributes: { insect_activity_index: 'sensor.renamed_index', targets: ['light.porch'] } },
    'sensor.renamed_index': { state: indexState, attributes: { confidence: 'warming_up',
      temperature_c: 0, raining: false, wind_mps: 0, humidity: 0, sensitivity: 1.25,
      coverage7: 50, coverage14: 25, factors: { flight: 0, season: .1, rain: 1 } } },
    'light.porch': { state: 'off', attributes: { friendly_name: 'Front porch' } },
    'switch.patio': { state: 'unavailable', attributes: { friendly_name: '<Patio>' } },
  } };
}

test('picker registration and read-only rendering with renamed entities and actual light state', () => {
  assert.equal(window.customCards[0].name, 'Insect Activity');
  const card = new Card();
  card.setConfig({ lights: ['switch.patio'] });
  card.hass = home();
  const text = card.shadowRoot.textContent;
  assert.match(text, /Front porch Off/);
  assert.match(text, /<Patio> Unavailable/);
  assert.match(text, /Automatic lighting is allowed/);
  assert.match(text, /0 \/ 100/);
  assert.match(text, /32.0 °F/);
  assert.match(text, /Configured multiplier ×1.250/);
  assert.match(text, /Seasonal baseline ×0.100/);
  assert.match(text, /Dry/);
  assert.equal(card.shadowRoot.find('meter').attributes.value, '0');
});

test('updates target state and handles missing index or installation', () => {
  const card = new Card();
  card.setConfig({});
  const hass = home('unavailable');
  hass.states['light.porch'].state = 'on';
  card.hass = hass;
  assert.match(card.shadowRoot.textContent, /Front porch On/);
  assert.match(card.shadowRoot.textContent, /Index unavailable/);
  assert.equal(card.shadowRoot.find('meter'), undefined);
  card.hass = { states: {} };
  assert.match(card.shadowRoot.textContent, /Set up the Insect Activity integration/);
  assert.throws(() => card.setConfig({ lights: 'light.porch' }), /list/);
});

test('shows import progress and replaces it with the import result', () => {
  const card = new Card();
  card.setConfig({});
  let hass = home();
  hass.states['sensor.renamed_status'].attributes.backfill_status = 'reading';
  card.hass = hass;
  assert.match(card.shadowRoot.textContent, /History import · Reading Recorder history/);
  hass = home();
  Object.assign(hass.states['sensor.renamed_status'].attributes, {
    backfill_status: 'imported', backfilled_minutes: 187,
  });
  card.hass = hass;
  assert.match(card.shadowRoot.textContent, /History import · Added 187 minutes from Recorder/);
});

test('all eight explanations have sources and an open factor survives a weather update', () => {
  const card = new Card();
  card.setConfig({});
  card.hass = home();
  const details = card.shadowRoot.all('details');
  assert.equal(details.length, 8);
  assert.match(details[0].textContent, /Virginia lighting plan.*45 °F.*44\.6 °F.*75\.2 °F.*warm-evening reference/);
  assert.match(details[1].textContent, /96-hour warm-spell target.*at most a quarter/);
  assert.ok(details.every(detail => detail.find('summary') && detail.find('a').getAttribute('href').startsWith('https://')));
  details[0].open = true;
  card.hass = home('20');
  const updated = card.shadowRoot.all('details');
  assert.equal(updated[0].open, true);
  assert.equal(updated[1].open, false);
});
