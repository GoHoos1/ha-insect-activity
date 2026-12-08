const tag = 'insect-activity-card';

const lightingLabels = {
  outside_schedule: 'Outside the lighting window',
  insects_or_settling: 'Waiting for low activity to settle',
  monitoring_only: 'Automatic lighting is off',
  light_allowed: 'Automatic lighting is allowed',
  temperature_unavailable: 'Outdoor temperature unavailable',
  no_light_selected: 'No automatic lighting target selected',
};
const stateLabels = { on: 'On', off: 'Off', unavailable: 'Unavailable', unknown: 'Unknown' };
const measurement = (value, unit, digits = 1) =>
  Number.isFinite(value) ? `${value.toFixed(digits)}${unit}` : '—';
const multiplier = value => Number.isFinite(value) ? `×${value.toFixed(3)}` : '—';

class InsectActivityCard extends HTMLElement {
  static getStubConfig() { return {}; }
  getCardSize() { return 9; }

  setConfig(config) {
    if (config.lights !== undefined && (!Array.isArray(config.lights) ||
        config.lights.some(id => typeof id !== 'string' || !/^(light|switch)\.[\w]+$/.test(id)))) {
      throw new Error('lights must be a list of light or switch entity IDs');
    }
    this.config = config;
    this.renderInputs = undefined;
    this.render();
  }

  set hass(hass) {
    this.home = hass;
    this.render();
  }

  render() {
    if (!this.config || !this.home) return;
    const states = this.home.states;
    const savedStatus = this.statusId && states[this.statusId];
    const status = savedStatus?.attributes?.insect_activity_index ? savedStatus :
      Object.values(states).find(state => state.attributes?.insect_activity_index);
    this.statusId = status?.entity_id;
    const index = states[status?.attributes?.insect_activity_index];
    const data = index?.attributes ?? {};
    const factors = data.factors ?? {};
    const lights = [...new Set([...(status?.attributes?.targets ?? []), ...(this.config.lights ?? [])])];
    const inputs = [status, index, this.home.config?.unit_system?.temperature,
      ...lights.map(id => states[id])];
    if (this.renderInputs?.length === inputs.length &&
        inputs.every((input, position) => input === this.renderInputs[position])) return;
    this.renderInputs = inputs;
    const score = Number(index?.state);
    const valid = Number.isFinite(score) && score >= 0 && score <= 100;
    const warming = data.confidence === 'warming_up';
    const fahrenheit = this.home.config?.unit_system?.temperature === '°F';
    const temperature = value => Number.isFinite(value)
      ? measurement(fahrenheit ? value * 1.8 + 32 : value, fahrenheit ? ' °F' : ' °C') : '—';
    const root = this.shadowRoot ?? this.attachShadow({ mode: 'open' });
    const card = document.createElement('ha-card');
    card.header = 'Insect Activity';
    const body = this.add(card, 'div', null, 'body');
    if (!status) {
      this.add(body, 'p', 'Set up the Insect Activity integration to display its index and lights.');
      root.replaceChildren(this.styles(), card);
      return;
    }

    this.add(body, 'h3', 'Light status');
    const lightList = this.add(body, 'ul', null, 'lights');
    for (const id of lights) {
      const item = this.add(lightList, 'li');
      this.add(item, 'span', states[id]?.attributes?.friendly_name ?? id);
      this.add(item, 'strong', stateLabels[states[id]?.state] ?? 'Unknown');
    }
    if (!lights.length) this.add(lightList, 'li', 'No lights selected');
    this.add(body, 'p', lightingLabels[status.state] ?? 'Controller status unavailable', 'muted');
    if (status.attributes.error) this.add(body, 'p', status.attributes.error, 'muted');

    this.add(body, 'h3', 'Insect index');
    if (valid) {
      const level = score < 10 ? 'Minimal' : score < 25 ? 'Low' : score < 50 ? 'Moderate' : 'High';
      const value = this.add(body, 'div', null, 'score');
      this.add(value, 'strong', `${score} / 100`);
      this.add(value, 'span', `${level} estimated activity`);
      const bar = this.add(body, 'meter');
      bar.setAttribute('min', '0');
      bar.setAttribute('max', '100');
      bar.setAttribute('value', String(score));
      bar.setAttribute('aria-label', 'Insect index');
    } else {
      this.add(body, 'p', 'Index unavailable. Waiting for a valid outdoor temperature.');
    }
    if (warming) this.add(body, 'p', 'History is still building. Both windows need 70% coverage.', 'muted');
    const backfill = {
      waiting: 'Waiting for Home Assistant to start', reading: 'Reading Recorder history…',
      imported: `Added ${status.attributes.backfilled_minutes ?? 0} minutes from Recorder`,
      partial: `Added ${status.attributes.backfilled_minutes ?? 0} minutes. Some Recorder reads failed.`,
      no_additional_history: 'Recorder has no additional usable history',
      recorder_unavailable: 'Recorder is unavailable', already_established: 'Existing history meets the coverage thresholds',
      failed: 'Recorder backfill failed. Check the Home Assistant logs.',
    }[status.attributes.backfill_status];
    if (backfill) {
      const line = this.add(body, 'p', `History import · ${backfill}`, 'history muted');
      line.setAttribute('role', 'status');
    }

    this.add(body, 'h3', 'What makes up the index');
    const table = this.add(body, 'table');
    const heading = this.add(table, 'thead');
    const head = this.add(heading, 'tr');
    this.add(head, 'th', 'Factor').setAttribute('scope', 'col');
    this.add(head, 'th', 'Multiplier').setAttribute('scope', 'col');
    const rows = this.add(table, 'tbody');
    const breakdown = [
      ['Flight temperature', temperature(data.temperature_c), factors.flight],
      ['Population', `Seasonal baseline ${multiplier(factors.season)}, adjusted for recent warmth`, factors.population],
      ['Persistence', 'Sustained warmth', factors.persistence],
      ['Recent freeze', warming ? 'Waiting for history' : Number.isFinite(data.freeze_age_days)
        ? `${data.freeze_age_days.toFixed(1)} days ago` : valid ? 'None observed' : 'Unavailable', factors.recent_freeze],
      ['Wind', measurement(data.wind_mps, ' m/s'), factors.wind],
      ['Humidity', measurement(data.humidity, '%', 0), factors.humidity],
      ['Rain', data.raining === true ? 'Raining' : data.raining === false ? 'Dry' : 'No current reading', factors.rain],
      ['Sensitivity', 'Configured multiplier', data.sensitivity],
    ];
    for (const [name, detail, value] of breakdown) {
      const row = this.add(rows, 'tr');
      const cell = this.add(row, 'th', name);
      cell.setAttribute('scope', 'row');
      this.add(cell, 'small', detail, 'muted');
      this.add(row, 'td', multiplier(value));
    }
    this.add(body, 'p', `7 days · ${temperature(data.mean7)} mean · ${measurement(data.coverage7, '%')} coverage · ${measurement(data.warm_hours7, ' h')} at or above ${fahrenheit ? '54 °F' : '12 °C'}`, 'history');
    this.add(body, 'p', `14 days · ${temperature(data.mean14)} mean · ${measurement(data.coverage14, '%')} coverage`, 'history');
    this.add(body, 'p', 'The score multiplies 100 by the eight factors above and caps the result at 100. Displayed factors are rounded.', 'muted');
    root.replaceChildren(this.styles(), card);
  }

  add(parent, tagName, text, className) {
    const node = document.createElement(tagName);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }

  styles() {
    const style = document.createElement('style');
    style.textContent = `
      .body { padding: 0 16px 16px; color: var(--primary-text-color); }
      h3 { font-size: 1rem; margin: 18px 0 8px; }
      p { margin: 8px 0; }
      .muted { color: var(--secondary-text-color); }
      .lights { padding: 0; margin: 0; list-style: none; }
      .lights li, .score { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; flex-wrap: wrap; }
      .lights li { padding: 4px 0; }
      .score strong { font-size: 1.5rem; }
      meter { display: block; width: 100%; height: 12px; margin: 5px 0; }
      table { width: 100%; border-collapse: collapse; }
      th, td { text-align: start; padding: 7px 0; border-bottom: 1px solid var(--divider-color); }
      td, thead th:last-child { text-align: end; white-space: nowrap; }
      tbody th { padding-inline-end: 8px; }
      small { display: block; font-weight: normal; }
      .history { font-size: .9rem; }
    `;
    return style;
  }
}

if (!customElements.get(tag)) {
  customElements.define(tag, InsectActivityCard);
  window.customCards ??= [];
  window.customCards.push({ type: tag, name: 'Insect Activity',
    description: 'See your light states, insect index, and all eight score factors.' });
}
