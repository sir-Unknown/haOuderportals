/*
 * Planner card of the Ouderportals integration.
 *
 * The calendar card of Home Assistant, with two additions: a click on an item
 * that can be changed offers to sign a child off or up, and a button books
 * something on a day. It also has the week view of the calendar panel, and the
 * text of the items follows the font size of the theme. Everything else is left
 * to Home Assistant.
 *
 * It takes the options of the calendar card, and:
 *
 *   type: custom:ouderportals-planner-card
 *   entities:                   # optional; default: every Ouderportals agenda
 *     - calendar.kovnet_agenda
 *     - entity: calendar.school_agenda
 *       children: [Sam]         # optional; for booking, when no item of the
 *                               # agenda names the child
 */

const TAG = "ouderportals-planner-card";
const PLATFORM = "ouderportals";
const DAY_MS = 24 * 60 * 60 * 1000;
// The days around today that the integration reads, with a day to spare.
const AGENDA_PAST = 8;
const AGENDA_AHEAD = 61;
// mdiPlus
const ICON_ADD = "M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z";

// Only what Home Assistant has no translation for.
const TEXT = {
  nl: {
    done: "Doorgegeven.",
    actionFailed: "Dat is niet gelukt.",
    reason: "Reden (optioneel)",
    reasonHint: "Bijvoorbeeld Ziek of Vakantie",
    actions: {
      lesson: { accept: "Weer aanmelden", decline: "Afmelden" },
      activity: { accept: "Aanmelden", decline: "Afmelden" },
      meeting: { decline: "Gesprek annuleren" },
      care: { absence: "Opvang afzeggen" },
    },
    notes: {
      care: "Geldt voor alle opvang van het kind op deze dag. Terugdraaien kan niet vanuit de planner.",
      meeting: "Een andere tijd kies je met Aanmelden.",
    },
    add: "Aanmelden",
    day: "Dag",
    searching: "Mogelijkheden zoeken…",
    noOptions: "Geen mogelijkheden op deze dag.",
    book: "Boeken",
    changed: "De mogelijkheden zijn veranderd. Kies opnieuw.",
    costs: {
      extra_day: "Een extra dag komt op de factuur. De opvang kan de aanvraag nog afwijzen.",
      makeup_lesson: "Een inhaalles kost een inhaalcredit.",
      meeting: "Een al geboekt gesprek van dezelfde ronde verhuist naar deze tijd.",
    },
  },
  en: {
    done: "Sent.",
    actionFailed: "That did not work.",
    reason: "Reason (optional)",
    reasonHint: "For example Illness or Vacation",
    actions: {
      lesson: { accept: "Sign up again", decline: "Sign off" },
      activity: { accept: "Accept", decline: "Decline" },
      meeting: { decline: "Cancel the meeting" },
      care: { absence: "Report absent" },
    },
    notes: {
      care: "Applies to all care of the child on this day. The planner cannot undo it.",
      meeting: "Choose another time with Sign up.",
    },
    add: "Sign up",
    day: "Day",
    searching: "Looking for options…",
    noOptions: "No options on this day.",
    book: "Book",
    changed: "The options have changed. Choose again.",
    costs: {
      extra_day: "An extra day is billed. The childcare can still refuse the request.",
      makeup_lesson: "A makeup lesson takes a credit.",
      meeting: "A meeting already booked in the same round moves to this time.",
    },
  },
};

/** What can be done with an item of `get_agenda`, per child. */
const actionsOf = (item) => {
  switch (item.kind) {
    case "activity":
      return item.cancelled ? [] : ["accept", "decline"];
    case "lesson":
      // With several children `cancelled` does not tell who is signed off.
      if (item.child_ids.length > 1) return ["accept", "decline"];
      return [item.cancelled ? "accept" : "decline"];
    case "meeting":
      return ["decline"];
    case "care":
      return item.cancelled ? [] : ["absence"];
    default:
      return [];
  }
};

/** The names of the children of an item by ID, from the text of the calendar. */
const namesOf = (item, description = "") => {
  // The calendar entity puts the names before the description of the item.
  const names = description
    .slice(0, description.length - (item.description?.length ?? 0))
    .trim()
    .split(", ");
  if (!names[0] || names.length !== item.child_ids.length) return [];
  return item.child_ids.map((id, index) => [id, names[index]]);
};

/** Whether two booking options are the same, also when asked for again. */
const sameOption = (a, b) =>
  ["id", "child_id", "summary", "start", "end"].every((key) => a[key] === b[key]) &&
  ["group", "location", "pool"].every((key) => a.extra?.[key] === b.extra?.[key]);

/** The agendas of a config, as `{entity, children}`. */
const agendasOf = (config) =>
  config.entities.map((item) => (typeof item === "string" ? { entity: item } : item));

/** The agendas of the integration. */
const ownAgendas = (hass) =>
  Object.values(hass.entities)
    .filter((e) => e.platform === PLATFORM && e.entity_id.startsWith("calendar.") && !e.hidden)
    .map((e) => e.entity_id)
    .sort();

/** Load the dialog of Home Assistant and its fields, without showing one. */
const loadDialog = (helpers) =>
  new Promise((resolve) => {
    const probe = new EventTarget();
    probe.addEventListener("show-dialog", ({ detail }) => resolve(detail.dialogImport()));
    helpers.showAlertDialog(probe, {});
  });

/** Build an element: `h("div", {class: "a", ".prop": 1}, "text", child)`. */
const h = (tag, attributes, ...children) => {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name.startsWith(".")) element[name.slice(1)] = value;
    else if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...children.flat().filter((child) => child || child === 0));
  return element;
};

const STYLE = `
  :host { display: block; }
  /* One card around the calendar card and the button, so the inner one has no frame. */
  ha-card { display: flex; flex-direction: column; overflow: clip; }
  :host(.fixed), :host(.fixed) ha-card { height: 100%; }
  hui-calendar-card { flex: 1; min-height: 0; --ha-card-border-width: 0; --ha-card-box-shadow: none; }
  /* In view at the bottom of a long list. */
  .add {
    position: sticky; bottom: var(--ha-space-4); z-index: 1; align-self: flex-end;
    margin: 0 var(--ha-space-4) var(--ha-space-4); --ha-button-box-shadow: var(--ha-box-shadow-l);
  }

  ha-dialog { font-size: var(--ha-font-size-m); line-height: var(--ha-line-height-normal); }
  [hidden] { display: none; }
  .body > *, ha-input + .body { margin-top: var(--ha-space-3); }
  .secondary { color: var(--secondary-text-color); }
  .description { white-space: pre-line; overflow-wrap: anywhere; }
  ha-alert { display: block; }
  .child { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ha-space-2); }
  .child .name { flex: 1; }
  .option {
    display: flex; gap: var(--ha-space-3); padding: var(--ha-space-2) var(--ha-space-3); cursor: pointer;
    border: var(--ha-border-width-sm) solid var(--divider-color); border-radius: var(--ha-border-radius-md);
  }
  .option input { flex: none; width: 1.2em; height: 1.2em; margin: 0.2em 0 0; accent-color: var(--primary-color); }
`;

// Two changes to the calendar inside the calendar card. When a new Home Assistant
// names its parts differently, they only stop having effect.
//
// The calendar card leaves out the week, which the calendar panel does offer.
const CALENDAR_VIEWS = ["dayGridMonth", "dayGridWeek", "dayGridDay", "listWeek"];
// The calendar draws the text of its items in a small, fixed size.
const CALENDAR_STYLE = new CSSStyleSheet();
CALENDAR_STYLE.replaceSync(`
  .ha-fc-event, .ha-fc-event *, .ha-fc-more-link, .ha-fc-more-link *, .ha-fc-day-number {
    font-size: var(--ha-font-size-m); line-height: var(--ha-line-height-normal);
  }
`);

const adjustCalendar = (calendar) => {
  const root = calendar.shadowRoot;
  if (root.adoptedStyleSheets.includes(CALENDAR_STYLE)) return;
  root.adoptedStyleSheets.push(CALENDAR_STYLE);
  // The calendar card sets its own views again whenever it draws: ignore that.
  Object.defineProperty(calendar, "views", { get: () => CALENDAR_VIEWS, set: () => {} });
  calendar.requestUpdate();
};

class OuderportalsPlannerCard extends HTMLElement {
  constructor() {
    super();
    this._card = h("ha-card", {
      "onshow-dialog": (event) => this._onDialog(event),
      "onview-changed": (event) => {
        const { detail } = event;
        adjustCalendar(event.composedPath()[0]);
        // Noon, as the start is midnight in the time zone of the calendar.
        const noon = new Date(detail.start.getTime() + DAY_MS / 2);
        this._shownDay = detail.view === "dayGridDay" ? this._dayOf(noon) : null;
      },
    });
    this._shownDay = null;
    // The state of the open dialog. Its day field stays put while the rest is
    // drawn again, or it would lose the focus while typing.
    this._open = null;
    this._day = h("ha-input", {
      type: "date",
      onchange: () => {
        if (this._day.value) this._book(this._day.value);
      },
    });
    this._body = h("div", { class: "body" });
    this._footer = h("ha-dialog-footer", { slot: "footer" });
    this._dialog = h(
      "ha-dialog",
      {
        onclosed: () => {
          this._dialog.open = false;
          this._open = null;
        },
      },
      this._day,
      this._body,
      this._footer
    );
    this.attachShadow({ mode: "open" }).append(h("style", {}, STYLE), this._card, this._dialog);
  }

  static async getConfigElement() {
    const helpers = await window.loadCardHelpers();
    helpers.createCardElement({ type: "calendar", entities: ["calendar.planner"] });
    const calendar = await customElements.whenDefined("hui-calendar-card");
    return calendar.getConfigElement();
  }

  static getStubConfig(hass) {
    return { initial_view: "dayGridWeek", entities: ownAgendas(hass) };
  }

  setConfig(config) {
    if (config.entities !== undefined && !Array.isArray(config.entities)) {
      throw new Error("entities must be a list");
    }
    this._given = config;
    this._config = null;
    if (this._hass) this._build();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._calendar) this._calendar.hass = hass;
    if (!this._config && this._given) this._build();
  }

  disconnectedCallback() {
    this._dialog.open = false;
  }

  getCardSize() {
    return 13;
  }

  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 4, min_rows: 5 };
  }

  /** Make the calendar card of Home Assistant from the config. */
  async _build() {
    const config = { ...this._given, entities: this._given.entities ?? ownAgendas(this._hass) };
    this._config = config;
    // Days grow with their items, unless the dashboard sets a height.
    const rows = config.grid_options?.rows ?? "auto";
    const helpers = await window.loadCardHelpers();
    const calendar = helpers.createCardElement({
      ...config,
      type: "calendar",
      entities: agendasOf(config).map(({ entity }) => entity),
      grid_options: { rows },
    });
    await Promise.all([customElements.whenDefined("hui-calendar-card"), loadDialog(helpers)]);
    if (this._config !== config) return;
    calendar.hass = this._hass;
    calendar.layout = "grid";
    this.classList.toggle("fixed", rows !== "auto");
    this._calendar = calendar;
    this._card.replaceChildren(
      calendar,
      h(
        "ha-button",
        { class: "add", size: "s", onclick: () => this._book(this._shownDay ?? this._dayOf(new Date())) },
        h("ha-svg-icon", { slot: "start", ".path": ICON_ADD }),
        this._text.add
      )
    );
  }

  get _text() {
    return TEXT[this._hass.locale.language.slice(0, 2)] ?? TEXT.en;
  }

  _nameOf(entity) {
    return this._hass.states[entity]?.attributes.friendly_name ?? entity;
  }

  /** The day ("YYYY-MM-DD") of a moment for the portals: in Home Assistant's time zone. */
  _dayOf(date) {
    return new Intl.DateTimeFormat("en-CA", { timeZone: this._hass.config.time_zone }).format(date);
  }

  /** A period in words; days without a time have an exclusive end. */
  _period(start, end, options = { weekday: "long", day: "numeric", month: "long" }) {
    const { language, time_format: format, time_zone: zone } = this._hass.locale;
    if (!start.includes("T")) {
      const last = Math.max(new Date(start), new Date(end) - DAY_MS);
      return new Intl.DateTimeFormat(language, { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" })
        .formatRange(new Date(start), last);
    }
    return new Intl.DateTimeFormat(language, {
      ...options,
      hour: "2-digit",
      minute: "2-digit",
      hour12: { 12: true, 24: false }[format],
      timeZone: zone === "server" ? this._hass.config.time_zone : undefined,
    }).formatRange(new Date(start), new Date(end));
  }

  /** Run an action of the integration for an account. */
  async _call(service, entry, data, returnResponse = true) {
    const result = await this._hass.callWS({
      type: "call_service",
      domain: PLATFORM,
      service,
      service_data: { config_entry_id: entry, ...data },
      return_response: returnResponse,
    });
    return result.response;
  }

  /** The account of an agenda with its items; null for another integration. */
  async _account({ entity, children }) {
    if (this._hass.entities[entity]?.platform !== PLATFORM) return null;
    const registered = await this._hass.callWS({ type: "config/entity_registry/get", entity_id: entity });
    const entry = registered.config_entry_id;
    const { items } = await this._call("get_agenda", entry, {
      start_date: this._dayOf(Date.now() - AGENDA_PAST * DAY_MS),
      end_date: this._dayOf(Date.now() + AGENDA_AHEAD * DAY_MS),
    });
    return { entity, entry, items, children };
  }

  /** Take over the dialog of an item that can be changed. */
  _onDialog(event) {
    if (event.detail.dialogTag !== "dialog-calendar-event-detail") return;
    event.stopPropagation();
    this._showItem(event.detail);
  }

  async _showItem(detail) {
    const { entry: event, calendarId: entity } = detail.dialogParams;
    // Without the account, the item is only shown.
    const account = await this._account({ entity }).catch(() => null);
    const item = account?.items.find(({ uid }) => uid === event.uid);
    const ended = event.dtend.includes("T")
      ? new Date(event.dtend) <= new Date()
      : event.dtend <= this._dayOf(new Date());
    const actions = item?.child_ids.length && !ended ? actionsOf(item) : [];
    if (!actions.length) {
      this.dispatchEvent(new CustomEvent("show-dialog", { detail, bubbles: true, composed: true }));
      return;
    }
    this._show({ event, account, item, actions, names: new Map(namesOf(item, event.description)) });
  }

  _show(state) {
    this._open = state;
    this._render();
    this._dialog.open = true;
  }

  /** Draw a dialog again, unless another one took its place. */
  _update(state, changes) {
    Object.assign(state, changes);
    if (this._open === state) this._render();
  }

  async _errorText(error) {
    const { translation_domain: domain, translation_key: key } = error ?? {};
    if (domain && key) {
      const localize = await this._hass.loadBackendTranslation("exceptions", domain);
      const message = localize(`component.${domain}.exceptions.${key}.message`, error.translation_placeholders);
      if (message) return message;
    }
    return error?.message || this._text.actionFailed;
  }

  /** Run what a button (`busy`) of a dialog does; the calendar updates itself. */
  async _submit(state, busy, run) {
    this._update(state, { busy, error: null });
    try {
      const done = (await run()) !== false;
      this._update(state, { busy: null, done });
    } catch (error) {
      this._update(state, { busy: null, error: await this._errorText(error) });
    }
  }

  _act(state, action, child) {
    const { event, account, reason } = state;
    return this._submit(state, `${child}/${action}`, () =>
      action === "absence"
        ? this._call("report_absence", account.entry, {
            child,
            start_date: this._dayOf(new Date(event.dtstart)),
            ...(reason?.trim() && { reason: reason.trim() }),
          })
        : this._call("respond", account.entry, { uid: event.uid, child, accepted: action === "accept" }, false)
    );
  }

  /** Show what can be booked on a day. */
  async _book(day) {
    const state = { day, choices: null, warnings: [] };
    this._show(state);
    await this._loadChoices(state);
  }

  /** Ask an account what a child can be booked into on a day. */
  async _optionsOf(account, child, day) {
    const { options } = await this._call("get_booking_options", account.entry, { child, start_date: day });
    return options.map((option) => ({ option, account, child }));
  }

  /** The children of an account to book for, by the ID or name to ask with. */
  async _childrenOf({ entity, items, children }) {
    if (children) return new Map(children.map((name) => [name, name]));
    const events = await this._hass.callApi(
      "GET",
      `calendars/${entity}?start=${this._dayOf(Date.now() - AGENDA_PAST * DAY_MS)}&end=${this._dayOf(Date.now() + AGENDA_AHEAD * DAY_MS)}`
    );
    const texts = new Map(events.map(({ uid, description }) => [uid, description ?? ""]));
    return new Map([
      ...items.flatMap((item) => item.child_ids.map((id) => [id, id])),
      ...items.flatMap((item) => namesOf(item, texts.get(item.uid))),
    ]);
  }

  async _loadChoices(state) {
    const choices = [];
    const warnings = [];
    const agendas = state.day < this._dayOf(new Date()) ? [] : agendasOf(this._config);
    await Promise.all(
      agendas.map(async (agenda) => {
        try {
          const account = await this._account(agenda);
          if (!account) return;
          for (const [child, name] of await this._childrenOf(account)) {
            const options = await this._optionsOf(account, child, state.day);
            choices.push(...options.map((choice) => ({ ...choice, name })));
          }
        } catch (error) {
          // Not every portal has something to book.
          if (error?.translation_key === "not_supported") return;
          warnings.push(`${this._nameOf(agenda.entity)}: ${await this._errorText(error)}`);
        }
      })
    );
    choices.sort((a, b) => a.option.start.localeCompare(b.option.start));
    this._update(state, { choices, warnings, selected: null });
  }

  _bookSelected(state) {
    const { selected, day } = state;
    return this._submit(state, "book", async () => {
      // An account only books options of its last answer, which can have been
      // for another child or another screen: ask again.
      const fresh = await this._optionsOf(selected.account, selected.child, day);
      const match = fresh.find(({ option }) => sameOption(option, selected.option));
      if (!match) {
        await this._loadChoices(state);
        state.error = this._text.changed;
        return false;
      }
      return this._call("book", selected.account.entry, { option_id: match.option.id });
    });
  }

  _render() {
    const state = this._open;
    const { event, error, done } = state;
    const text = this._text;
    this._dialog.setAttribute("header-title", event ? event.summary : text.add);
    this._day.hidden = Boolean(event);
    if (!event) Object.assign(this._day, { label: text.day, value: state.day, disabled: Boolean(state.busy || done) });
    this._body.replaceChildren(
      ...(event ? this._itemBody(state) : this._bookingBody(state)).filter(Boolean),
      ...(error ? [h("ha-alert", { "alert-type": "error" }, error)] : []),
      ...(done ? [h("ha-alert", { "alert-type": "success" }, text.done)] : [])
    );
    this._footer.replaceChildren(...this._buttons(state));
  }

  _buttons(state) {
    const { event, item, done, choices, selected, busy } = state;
    if (done) {
      const close = () => {
        this._dialog.open = false;
      };
      return [h("ha-button", { slot: "primaryAction", onclick: close }, this._hass.localize("ui.common.close"))];
    }
    if (event) return item.child_ids.length === 1 ? this._actionButtons(state, item.child_ids[0], true) : [];
    if (!choices?.length) return [];
    return [
      h(
        "ha-button",
        {
          slot: "primaryAction",
          disabled: !selected || Boolean(busy),
          loading: Boolean(busy),
          onclick: () => this._bookSelected(state),
        },
        this._text.book
      ),
    ];
  }

  /** The buttons for what can be done with an item for a child. */
  _actionButtons(state, child, footer) {
    const { item, actions, busy } = state;
    return actions.map((action) => {
      const main = action === "accept" || actions.length === 1;
      return h(
        "ha-button",
        {
          slot: footer && (main ? "primaryAction" : "secondaryAction"),
          size: !footer && "s",
          variant: action !== "accept" && "danger",
          appearance: !main && "plain",
          disabled: Boolean(busy),
          loading: busy === `${child}/${action}`,
          onclick: () => this._act(state, action, child),
        },
        this._text.actions[item.kind][action]
      );
    });
  }

  _itemBody(state) {
    const { event, account, item, actions, names, done, busy } = state;
    const text = this._text;
    const parts = [
      h("div", {}, this._period(event.dtstart, event.dtend)),
      h("div", { class: "secondary" }, [this._nameOf(account.entity), event.location].filter(Boolean).join(" · ")),
      event.description && h("div", { class: "description" }, event.description),
    ];
    if (done) return parts;
    if (text.notes[item.kind]) parts.push(h("div", { class: "secondary" }, text.notes[item.kind]));
    if (actions.includes("absence")) {
      const input = h("ha-input", {
        label: text.reason,
        hint: text.reasonHint,
        ".value": state.reason ?? "",
        disabled: Boolean(busy),
        oninput: () => {
          state.reason = input.value;
        },
      });
      parts.push(input);
    }
    if (item.child_ids.length > 1) {
      for (const child of item.child_ids) {
        parts.push(
          h(
            "div",
            { class: "child" },
            h("span", { class: "name" }, names.get(child) ?? child),
            this._actionButtons(state, child, false)
          )
        );
      }
    }
    return parts;
  }

  _bookingBody(state) {
    const { choices, warnings, selected, busy, done } = state;
    const text = this._text;
    if (!choices) return [h("div", {}, text.searching)];
    if (done) return [this._option(selected)];
    const costs = selected && text.costs[selected.option.kind];
    return [
      !choices.length && !warnings.length && h("div", {}, text.noOptions),
      ...warnings.map((warning) => h("ha-alert", { "alert-type": "warning" }, warning)),
      ...choices.map((choice) =>
        this._option(
          choice,
          h("input", {
            type: "radio",
            name: "option",
            checked: choice === selected,
            disabled: Boolean(busy),
            onchange: () => {
              this._update(state, { selected: choice, error: null });
              this._body.querySelector("input:checked")?.focus();
            },
          })
        )
      ),
      costs && h("div", { class: "secondary" }, costs),
    ];
  }

  _option({ option, account, name }, input) {
    const { group, location, pool } = option.extra ?? {};
    return h(
      "label",
      { class: "option" },
      input,
      h(
        "span",
        {},
        h("div", {}, `${option.summary}, ${this._period(option.start, option.end, {})}`),
        h("div", { class: "secondary" }, [name, this._nameOf(account.entity), location, group, pool].filter(Boolean).join(" · "))
      )
    );
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, OuderportalsPlannerCard);

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === TAG)) {
  window.customCards.push({
    type: TAG,
    name: "Ouderportals planner",
    description: "The calendar card, with signing off, signing up and booking for the parent portals.",
    preview: false,
  });
}
