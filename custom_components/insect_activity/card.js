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

const mothStudy = ['Jonason et al. (2014) · moth light traps', 'https://doi.org/10.1371/journal.pone.0092453'];
const diapauseStudy = ['Field and lab study (2022) · mosquito winter dormancy', 'https://doi.org/10.1038/s42003-022-04276-x'];
const rainStudy = ['Holyoak et al. (1997) · weather and moth catches', 'https://www.des.ucdavis.edu/faculty/holyoak/MHpubs/Holyoak_et_al_Ent_Exp_Appl_1997.pdf'];
const explanations = {
  'Flight temperature': {
    summary: 'The original central Virginia lighting plan used about 45 °F as a practical starting point for low activity. The model uses 44.6 °F (7 °C) as its zero point and ramps to full flight suitability at 75.2 °F (24 °C), a warm-evening reference that caps the effect of rising temperature. A field study caught more moths on warmer nights, and some winter moths fly near freezing. The exact endpoints were chosen for this model.',
    sources: [mothStudy, ['USDA research proceedings · cold-weather moth flight', 'https://www.nrs.fs.usda.gov/pubs/gtr/gtr_nrs-p-75.pdf#page=96']],
  },
  Population: {
    summary: 'Short days and cool temperatures promote winter dormancy in Culex mosquitoes. The model keeps a small winter baseline (×0.08) to allow for cold-active species and reaches ×1 in summer. Only hours at 53.6 °F (12 °C) or warmer accrue toward the 96-hour warm-spell target. A single warm day can fill at most a quarter of that target. Even sustained warmth can lift the winter baseline only as high as ×0.65. These are model defaults.',
    sources: [diapauseStudy, mothStudy],
  },
  Persistence: {
    summary: 'The past week gets 60% of the warmth weighting to respond to a sustained change. The two-week mean gets 40% to carry earlier conditions through a brief thaw. The two windows overlap. Each mean scales from 41 °F (5 °C), representing prolonged cold, to 68 °F (20 °C), representing sustained warmth. A ×0.25 floor keeps cold history from zeroing the score. Research supports the role of temperature in development. The exact scales and weights are model defaults.',
    sources: [['Rueda et al. (1990) · temperature and mosquito development', 'https://academic.oup.com/jme/article-abstract/27/5/892/1024884']],
  },
  'Recent freeze': {
    summary: '32 °F (0 °C) marks the freezing point of water and gives the model a practical weather signal. The initial ×0.55 allows for a substantial short-term reduction while retaining possible activity. The discount fades over the same one-week window used to look for a freeze. Some mosquito eggs survive subfreezing exposure, and the exact discount and duration are model defaults.',
    sources: [['Cold-exposure experiment (2020) · mosquito egg survival', 'https://pmc.ncbi.nlm.nih.gov/articles/PMC7140351/']],
  },
  Wind: {
    summary: 'The 1.5 m/s lower bound leaves light breezes undiscounted. The factor ramps down through stronger wind and stops at ×0.70 at 8 m/s (about 18 mph) to keep a weather sensor reading from dominating the score near a sheltered light. One study found a wind effect in moth bait traps and no detectable effect in its light traps. The bounds and cap are model defaults.',
    sources: [['Yela & Holyoak (1997) · wind and moth catches', 'https://doi.org/10.1093/ee/26.6.1283']],
  },
  Humidity: {
    summary: '40% and 90% relative humidity bracket the model’s dry-to-very-humid range. The model gives more humid air a small upward adjustment and caps the effect at 5% in either direction. Studies disagree on the direction, so the adjustment is intentionally weak. Both the direction and the endpoints are model defaults.',
    sources: [mothStudy],
  },
  Rain: {
    summary: 'The 15% discount (×0.85) treats present rain as one reason to expect lower activity while leaving the other factors in charge of most of the score. One field study found fewer catches on rainy days for 11 of 20 moth species, and mosquitoes can survive raindrop collisions. The exact discount is a model default.',
    sources: [rainStudy, ['Dickerson et al. (2012) · insect flight in rain', 'https://pmc.ncbi.nlm.nih.gov/articles/PMC3382494/']],
  },
  Sensitivity: {
    summary: 'This is your tuning setting. ×1.0 leaves the score as calculated. ×1.2 raises it by 20% before the 100-point cap, so the light is less likely to turn on. Sensitivity is a preference you set in Configure.',
    sources: [['Insect Activity model guide · score formula', 'https://github.com/GoHoos1/ha-insect-activity/blob/main/MODEL.md#formula']],
  },
};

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
    const expanded = new Set(Array.from(root.querySelectorAll('details[open]'), detail => detail.getAttribute('data-factor')));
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
    this.add(body, 'p', 'Select a factor for its explanation and sources.', 'muted');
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
      const cell = this.add(row, 'th');
      cell.setAttribute('scope', 'row');
      const more = this.add(cell, 'details');
      more.setAttribute('data-factor', name);
      more.open = expanded.has(name);
      this.add(more, 'summary', name);
      this.add(more, 'p', explanations[name].summary, 'explanation');
      const references = this.add(more, 'ul', null, 'sources');
      for (const [label, url] of explanations[name].sources) {
        const link = this.add(this.add(references, 'li'), 'a', label);
        link.setAttribute('href', url);
        link.setAttribute('target', '_blank');
        link.setAttribute('rel', 'noopener noreferrer');
      }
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
      td { vertical-align: top; }
      tbody th { padding-inline-end: 8px; }
      small { display: block; font-weight: normal; }
      summary { cursor: pointer; color: var(--primary-text-color); }
      summary:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .explanation, .sources { font-weight: normal; font-size: .9rem; }
      .sources { margin: 6px 0; padding-inline-start: 18px; }
      .sources a { color: var(--link-text-color, var(--primary-color)); }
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
